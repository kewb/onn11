#!/usr/bin/env python3
"""Report OTA source/target image identities and verify locally extracted partitions."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
from zipfile import ZipFile

from firmware import identify, payload_fields, write_json, zip_metadata


INDEPENDENT_OPS = {0, 1, 6, 7, 8}


def partition_info(payload):
    fields = dict(payload_fields(payload))
    if not isinstance(fields.get(1), int) or not isinstance(fields.get(2), bytes) or len(fields[2]) != 32:
        raise ValueError('Invalid PartitionInfo')
    return {'size': fields[1], 'sha256': fields[2].hex()}


def parse_archive(archive):
    partitions = {}
    version_flags = {'minor_version': 0, 'partial_update': False}
    with archive.open('payload.bin') as source:
        header = source.read(24)
        if len(header) != 24 or header[:4] != b'CrAU':
            raise ValueError('Invalid OTA payload signature')
        major, length, signature_size = struct.unpack_from('>QQI', header, 4)
        if major != 2 or not 0 < length <= 64 * 1024 * 1024:
            raise ValueError('Unsupported OTA payload header')
        if 24 + length + signature_size > archive.getinfo('payload.bin').file_size:
            raise ValueError('Truncated OTA payload metadata')
        manifest = source.read(length)
    if len(manifest) != length:
        raise ValueError('Truncated OTA payload manifest')
    for key, field in payload_fields(manifest):
        if key in (12, 16):
            if not isinstance(field, int):
                raise ValueError('Invalid OTA manifest flag')
            version_flags['minor_version' if key == 12 else 'partial_update'] = field if key == 12 else bool(field)
        if key != 13 or not isinstance(field, bytes):
            continue
        partition = {'source': None, 'target': None}
        operations = Counter()
        source_required = False
        for part_key, value in payload_fields(field):
            if part_key == 1 and isinstance(value, bytes):
                partition['name'] = value.decode('ascii')
            if part_key in (6, 7) and isinstance(value, bytes):
                partition['source' if part_key == 6 else 'target'] = partition_info(value)
            if part_key == 8 and isinstance(value, bytes):
                operation = dict(payload_fields(value))
                kind = operation.get(1)
                if not isinstance(kind, int):
                    raise ValueError('Invalid OTA install operation')
                operations[kind] += 1
                source_required |= kind not in INDEPENDENT_OPS or any(k in operation for k in (4, 5, 9))
        name = partition.pop('name', '')
        if not re.fullmatch(r'[a-zA-Z0-9_]+', name) or name in partitions or not operations:
            raise ValueError('Missing or duplicate OTA partition')
        partition.update(operation_counts=dict(sorted(operations.items())), requires_source=source_required or partition['source'] is not None)
        partitions[name] = partition
    if not partitions:
        raise ValueError('OTA manifest has no partitions')
    return {'metadata': zip_metadata(archive), 'payload_version': major, **version_flags, 'partitions': partitions}


def prefix_hash(path, size):
    digest = hashlib.sha256()
    with path.open('rb') as source:
        remaining = size
        while remaining:
            block = source.read(min(remaining, 1024 * 1024))
            if not block:
                raise ValueError(f'Short read: {path.name}')
            digest.update(block)
            remaining -= len(block)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ota', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--images', type=Path, help='verify target images present in this directory')
    parser.add_argument('--base', type=Path, help='compare source image identities in this directory')
    args = parser.parse_args()
    try:
        with ZipFile(args.ota) as archive:
            report = parse_archive(archive)
        report['input'] = args.ota.name
        partitions = report['partitions']
        if args.images:
            results = {}
            for path in sorted(args.images.glob('*.img')):
                target = partitions.get(path.stem, {}).get('target')
                if not target:
                    results[path.stem] = {'verified': False, 'reason': 'target not in manifest'}
                    continue
                size = path.stat().st_size
                checksum = prefix_hash(path, size)
                results[path.stem] = {'verified': size == target['size'] and checksum == target['sha256'],
                                      'size': size, 'sha256': checksum, 'format': identify(path)}
            report['verified_target_images'] = results
        if args.base:
            base_results = {}
            for name, metadata in partitions.items():
                expected = metadata['source']
                if not expected:
                    continue
                candidates = []
                for filename in (f'{name}.img', f'{name}_a.img', f'{name}_b.img'):
                    path = args.base / filename
                    if path.is_file():
                        length = path.stat().st_size
                        match = length >= expected['size'] and prefix_hash(path, expected['size']) == expected['sha256']
                        candidates.append({'filename': filename, 'size': length, 'matches_source_prefix': match})
                if candidates:
                    base_results[name] = candidates
            report['base_candidates'] = base_results
        if args.output:
            write_json(args.output, report)
        else:
            print(json.dumps(report, indent=2))
        if args.images and (not results or not all(item['verified'] for item in results.values())):
            return 2
        return 0
    except (OSError, KeyError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
