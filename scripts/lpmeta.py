#!/usr/bin/env python3
"""Independent reader/validator for Android liblp ("super") metadata.

Written from fs_mgr/liblp/include/liblp/metadata_format.h, not from lpmake, so it can
cross-check images that lpmake produced.  It reads a raw (non-sparse) super image or a
metadata-only prefix of one, verifies the geometry and header/table SHA-256 checksums
for every metadata slot (primary and backup copies), checks extents for overlap and
bounds, and optionally compares each partition's bytes with a source image file.

    lpmeta.py super.img                        # print layout as JSON
    lpmeta.py super.img --verify system_a=system.img vendor_a=vendor.img
"""

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys


GEOMETRY_MAGIC = 0x616C4467          # "gDla"
HEADER_MAGIC = 0x414C5030            # "0PLA"
RESERVED = 4096
GEOMETRY_SIZE = 4096
SECTOR = 512
GEOMETRY = struct.Struct('<II32sIII')
HEADER_V1_0 = struct.Struct('<IHHI32sI32s12I')          # 128 bytes
PARTITION = struct.Struct('<36sIIII')                   # 52
EXTENT = struct.Struct('<QIQI')                          # 24
GROUP = struct.Struct('<36sIQ')                          # 48
BLOCK_DEVICE = struct.Struct('<QIIQ36sI')               # 64
TARGET = {0: 'linear', 1: 'zero'}
PARTITION_ATTRS = {1: 'readonly', 2: 'slot_suffixed', 4: 'updated', 8: 'disabled'}
HEADER_FLAGS = {1: 'virtual_ab_device', 2: 'overlays_active'}


def cstr(raw):
    return raw.split(b'\0', 1)[0].decode('ascii')


def flags(value, table):
    names = [name for bit, name in table.items() if value & bit]
    return names or ['none']


def parse_geometry(block):
    magic, size, checksum, max_size, slots, logical_block = GEOMETRY.unpack_from(block)
    if magic != GEOMETRY_MAGIC or size != GEOMETRY.size:
        raise ValueError('Not a liblp geometry block')
    zeroed = bytearray(block[:size])
    zeroed[8:40] = b'\0' * 32
    if hashlib.sha256(zeroed).digest() != checksum:
        raise ValueError('Geometry checksum mismatch')
    if max_size % SECTOR or not 0 < slots <= 8 or logical_block % SECTOR:
        raise ValueError('Implausible geometry values')
    return {'metadata_max_size': max_size, 'metadata_slot_count': slots, 'logical_block_size': logical_block}


def parse_metadata(blob):
    fields = HEADER_V1_0.unpack_from(blob)
    magic, major, minor, header_size, header_sum, tables_size, tables_sum = fields[:7]
    descriptors = [fields[7 + 3 * i:10 + 3 * i] for i in range(4)]
    if magic != HEADER_MAGIC or major != 10 or header_size not in (128, 256):
        raise ValueError(f'Unsupported metadata header {major}.{minor} size {header_size}')
    header = bytearray(blob[:header_size])
    header[12:44] = b'\0' * 32
    if hashlib.sha256(header).digest() != header_sum:
        raise ValueError('Metadata header checksum mismatch')
    tables = blob[header_size:header_size + tables_size]
    if len(tables) != tables_size or hashlib.sha256(tables).digest() != tables_sum:
        raise ValueError('Metadata tables checksum mismatch')
    header_flags = struct.unpack_from('<I', blob, 128)[0] if header_size == 256 else 0

    def table(index, layout):
        offset, count, size = descriptors[index]
        if size != layout.size or offset + count * size > tables_size:
            raise ValueError('Bad metadata table descriptor')
        return [layout.unpack_from(tables, offset + i * size) for i in range(count)]

    extents = [{'sectors': n, 'type': TARGET.get(t, t), 'target_sector': d, 'source': s} for n, t, d, s in table(1, EXTENT)]
    groups = [{'name': cstr(n), 'flags': f, 'maximum_size': m} for n, f, m in table(2, GROUP)]
    devices = [{'first_logical_sector': first, 'alignment': align, 'alignment_offset': off, 'size': size,
                'partition_name': cstr(name), 'flags': f} for first, align, off, size, name, f in table(3, BLOCK_DEVICE)]
    partitions = []
    for name, attrs, first, count, group in table(0, PARTITION):
        if first + count > len(extents) or group >= len(groups):
            raise ValueError(f'Partition {cstr(name)} references missing extents or group')
        partitions.append({'name': cstr(name), 'attributes': flags(attrs, PARTITION_ATTRS), 'group': groups[group]['name'],
                           'extents': extents[first:first + count],
                           'size': sum(e['sectors'] for e in extents[first:first + count]) * SECTOR})
    return {'version': f'{major}.{minor}', 'header_flags': flags(header_flags, HEADER_FLAGS),
            'partitions': partitions, 'groups': groups, 'block_devices': devices}


def read(path, fresh=True):
    """fresh=True: every slot must be identical (a newly built image).  fresh=False: a
    live device, where slots may differ but each primary must equal its backup."""
    with Path(path).open('rb') as stream:
        stream.seek(RESERVED)
        primary_geo, backup_geo = stream.read(GEOMETRY_SIZE), stream.read(GEOMETRY_SIZE)
        geometry = parse_geometry(primary_geo)
        if parse_geometry(backup_geo) != geometry:
            raise ValueError('Primary and backup geometry differ')
        size, slots = geometry['metadata_max_size'], geometry['metadata_slot_count']
        base = RESERVED + 2 * GEOMETRY_SIZE
        copies = []
        for copy in range(2):                       # primary slots, then backup slots
            for slot in range(slots):
                stream.seek(base + (copy * slots + slot) * size)
                copies.append(stream.read(size))
    metadata = [parse_metadata(blob) for blob in copies]
    for slot in range(slots):
        if metadata[slot] != metadata[slots + slot]:
            raise ValueError(f'Primary and backup metadata differ in slot {slot}')
    first = metadata[0]
    if fresh and any(other != first for other in metadata[1:slots]):
        raise ValueError('Metadata slots disagree (expected identical slots in a freshly built image)')
    for slot in range(slots):
        validate(metadata[slot], base + 2 * slots * size)
    result = {'geometry': geometry, 'metadata': first, 'copies_checked': len(copies)}
    if not fresh:
        result['slots'] = metadata[:slots]
    return result


def validate(meta, metadata_end):
    device = meta['block_devices'][0]
    if device['first_logical_sector'] * SECTOR < metadata_end:
        raise ValueError('First logical sector overlaps metadata')
    used = []
    for group in meta['groups']:
        total = sum(p['size'] for p in meta['partitions'] if p['group'] == group['name'])
        if group['maximum_size'] and total > group['maximum_size']:
            raise ValueError(f'Group {group["name"]} exceeds its maximum size')
    for part in meta['partitions']:
        for extent in part['extents']:
            if extent['type'] != 'linear':
                continue
            if extent['source'] != 0:
                raise ValueError('Extent on a secondary block device (unexpected for onn11)')
            start, end = extent['target_sector'], extent['target_sector'] + extent['sectors']
            if start < device['first_logical_sector'] or end * SECTOR > device['size']:
                raise ValueError(f'Extent of {part["name"]} outside the super device')
            used.append((start, end, part['name']))
    used.sort()
    for (s1, e1, n1), (s2, e2, n2) in zip(used, used[1:]):
        if s2 < e1:
            raise ValueError(f'Extents overlap: {n1} and {n2}')


def verify_payload(image, part, source):
    """Compare the partition's bytes inside the super image with a source file."""
    expected = Path(source).stat().st_size
    if expected > part['size']:
        raise ValueError(f'{source} is larger than partition {part["name"]}')
    digest_image, digest_source = hashlib.sha256(), hashlib.sha256()
    remaining = expected
    with Path(image).open('rb') as img, Path(source).open('rb') as src:
        for extent in part['extents']:
            take = min(remaining, extent['sectors'] * SECTOR)
            if take <= 0:
                break
            img.seek(extent['target_sector'] * SECTOR)
            left = take
            while left:
                chunk = img.read(min(left, 8 * 1024**2))
                if not chunk:
                    raise ValueError('Image truncated inside an extent')
                digest_image.update(chunk)
                left -= len(chunk)
            remaining -= take
        for chunk in iter(lambda: src.read(8 * 1024**2), b''):
            digest_source.update(chunk)
    if remaining or digest_image.digest() != digest_source.digest():
        raise ValueError(f'Partition {part["name"]} bytes differ from {source}')
    return digest_source.hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('image', type=Path)
    parser.add_argument('--verify', action='append', default=[], metavar='PARTITION=FILE')
    parser.add_argument('--live', action='store_true', help='image dumped from a device: slots may differ')
    args = parser.parse_args(argv)
    try:
        result = read(args.image, fresh=not args.live)
        parts = {p['name']: p for p in result['metadata']['partitions']}
        result['verified'] = {}
        for item in args.verify:
            name, _, source = item.partition('=')
            result['verified'][name] = verify_payload(args.image, parts[name], source)
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, KeyError, struct.error) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
