"""Read and rebuild both GPT copies using ordinary local files only."""

from dataclasses import dataclass
from pathlib import Path
import hashlib
import os
import stat
import struct
from uuid import UUID
import zlib


GIB = 1024**3
PROFILES = (8, 9, 10, 12)
RELOCATE = ('vbmeta_system_a', 'vbmeta_system_b', 'metadata')
AFFECTED = ('super', *RELOCATE, 'userdata')
HEADER = struct.Struct('<8sIIIIQQQQ16sQIII')
ENTRY = struct.Struct('<16s16sQQQ72s')
MAX_TABLE = 16 * 1024**2


def crc(data):
    return zlib.crc32(data) & 0xffffffff


def round_up(value, block):
    return (value + block - 1) // block * block


def regular(path):
    info = Path(path).stat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f'Expected a regular local file: {path}')
    return info


def read_exact(stream, offset, length):
    stream.seek(offset)
    data = stream.read(length)
    if len(data) != length:
        raise ValueError('Truncated GPT data')
    return data


@dataclass(frozen=True)
class Header:
    sector: bytes
    size: int
    current: int
    alternate: int
    first: int
    last: int
    disk_guid: bytes
    table_lba: int
    count: int
    entry_size: int
    table_crc: int

    @property
    def table_size(self):
        return self.count * self.entry_size

    @classmethod
    def decode(cls, data, lba, other, disk_lbas):
        sig, revision, size, checksum, reserved, current, alternate, first, last, guid, table, count, entry_size, table_crc = HEADER.unpack_from(data)
        if sig != b'EFI PART' or revision != 0x10000 or not HEADER.size <= size <= len(data) or reserved:
            raise ValueError('Unsupported or invalid GPT header')
        if crc(data[:16] + b'\0' * 4 + data[20:size]) != checksum:
            raise ValueError('GPT header CRC mismatch')
        if (current, alternate) != (lba, other) or not 1 < first <= last < disk_lbas - 1 or not any(guid):
            raise ValueError('Invalid GPT header locations or usable range')
        if entry_size < 128 or entry_size % 128 or (entry_size // 128) & (entry_size // 128 - 1) or not 0 < count * entry_size <= MAX_TABLE:
            raise ValueError('Unsupported GPT entry geometry')
        table_end = table + round_up(count * entry_size, len(data)) // len(data)
        if lba == 1 and not 2 <= table < table_end <= first:
            raise ValueError('Primary GPT array overlaps the header or usable LBAs')
        if lba != 1 and not last < table < table_end <= lba:
            raise ValueError('Backup GPT array overlaps the header or usable LBAs')
        return cls(data, size, current, alternate, first, last, guid, table, count, entry_size, table_crc)

    def encode(self, table_crc):
        result = bytearray(self.sector)
        struct.pack_into('<I', result, 88, table_crc)
        struct.pack_into('<I', result, 16, 0)
        struct.pack_into('<I', result, 16, crc(result[:self.size]))
        return bytes(result)


@dataclass(frozen=True)
class Partition:
    index: int
    name: str
    first: int
    last: int
    type_guid: str
    guid: str
    attributes: int

    def size(self, sector):
        return (self.last - self.first + 1) * sector

    def describe(self, sector):
        return {**self.__dict__, 'offset_bytes': self.first * sector, 'size_bytes': self.size(sector),
                'attributes': f'0x{self.attributes:016x}'}


def parse_entries(data, header):
    parts = {}
    identifiers = set()
    for index in range(header.count):
        kind, guid, start, end, attributes, name = ENTRY.unpack_from(data, index * header.entry_size)
        if not any(kind):
            continue
        name = name.decode('utf-16-le').split('\0', 1)[0]
        if not name or name in parts or not any(guid) or guid in identifiers:
            raise ValueError('Missing or duplicate GPT name/GUID')
        identifiers.add(guid)
        parts[name] = Partition(index, name, start, end, str(UUID(bytes_le=kind)), str(UUID(bytes_le=guid)), attributes)
    next_lba = header.first
    for part in sorted(parts.values(), key=lambda item: item.first):
        if not next_lba <= part.first <= part.last <= header.last:
            raise ValueError(f'Overlapping or out-of-bounds partition: {part.name}')
        next_lba = part.last + 1
    return parts


@dataclass(frozen=True)
class GPT:
    sector: int
    disk_bytes: int
    primary: Header
    backup: Header
    primary_bytes: bytes
    backup_bytes: bytes
    backup_offset: int
    entries: bytes
    partitions: dict

    @classmethod
    def read(cls, sector, image=None, primary=None, backup=None, disk_bytes=None):
        if sector not in (512, 4096):
            raise ValueError('Native GPT sector size must be 512 or 4096 bytes')
        if image:
            disk_bytes = regular(image).st_size
        if not disk_bytes or disk_bytes % sector or disk_bytes < 64 * sector:
            raise ValueError('Invalid disk capacity for the selected sector size')
        last = disk_bytes // sector - 1

        def get_headers(primary_sector, backup_sector):
            return (Header.decode(primary_sector, 1, last, last + 1),
                    Header.decode(backup_sector, last, 1, last + 1))

        if image:
            with Path(image).open('rb') as stream:
                p, b = get_headers(read_exact(stream, sector, sector), read_exact(stream, last * sector, sector))
                auxiliary = b.table_lba * sector
                head_end = p.table_lba * sector + round_up(p.table_size, sector)
                if max(head_end, disk_bytes - auxiliary) > MAX_TABLE + 32 * sector:
                    raise ValueError('Unusually large or displaced GPT regions')
                head = read_exact(stream, 0, head_end)
                tail = read_exact(stream, auxiliary, disk_bytes - auxiliary)
        else:
            head_size, tail_size = regular(primary).st_size, regular(backup).st_size
            if any(size % sector or size < (2 if i == 0 else 1) * sector or size > MAX_TABLE + 32 * sector
                   for i, size in enumerate((head_size, tail_size))):
                raise ValueError('Expected sector-aligned primary-head and backup-tail GPT dumps')
            head, tail = Path(primary).read_bytes(), Path(backup).read_bytes()
            p, b = get_headers(head[sector:2 * sector], tail[-sector:])
            auxiliary = disk_bytes - len(tail)
        return cls.checked(sector, disk_bytes, p, b, head, tail, auxiliary)

    @classmethod
    def checked(cls, sector, disk_bytes, p, b, head, tail, auxiliary):
        pmbr = head[:512]
        mbr_parts = [pmbr[446 + index * 16:462 + index * 16] for index in range(4)]
        protective = [entry for entry in mbr_parts if entry[4] == 0xee]
        if pmbr[510:] != b'\x55\xaa' or len(protective) != 1 or any(e[4] not in (0, 0xee) for e in mbr_parts):
            raise ValueError('Expected a non-hybrid protective MBR')
        # Qualcomm ptool writes 0xffffffff as the size even when the LUN fits; UEFI permits it.
        if struct.unpack_from('<II', protective[0], 8) not in ((1, min(disk_bytes // sector - 1, 0xffffffff)), (1, 0xffffffff)):
            raise ValueError('Protective MBR capacity differs from the GPT device')
        if (p.disk_guid, p.first, p.last, p.count, p.entry_size) != (b.disk_guid, b.first, b.last, b.count, b.entry_size):
            raise ValueError('Primary and backup GPT geometry disagree')
        head_offset = p.table_lba * sector
        backup_table = b.table_lba * sector - auxiliary
        if (len(head) > p.first * sector or auxiliary < (b.last + 1) * sector or not 0 <= backup_table
                or backup_table + round_up(b.table_size, sector) > len(tail) - sector
                or head_offset + round_up(p.table_size, sector) > len(head)):
            raise ValueError('GPT dumps omit their arrays or overlap usable LBAs')
        table = head[head_offset:head_offset + p.table_size]
        copy = tail[backup_table:backup_table + b.table_size]
        if crc(table) != p.table_crc or crc(copy) != b.table_crc or table != copy:
            raise ValueError('GPT entry CRC mismatch or primary/backup disagreement')
        return cls(sector, disk_bytes, p, b, head, tail, auxiliary, table, parse_entries(table, p))

    def expand(self, size_gib, alignment):
        if size_gib not in PROFILES:
            raise ValueError('Unsupported onn11 super profile')
        if alignment < self.sector or alignment % self.sector or alignment & (alignment - 1):
            raise ValueError('Alignment must be a power-of-two multiple of the native sector')
        original = [self.partitions[name] for name in AFFECTED]
        ordered = sorted(self.partitions.values(), key=lambda part: part.first)
        index = ordered.index(original[0])
        if ordered[index:index + len(original)] != original:
            raise ValueError('Unexpected onn11 GPT topology between super and userdata')
        if original[0].size(self.sector) != 6 * GIB:
            raise ValueError('Expected the measured original 6 GiB onn11 super partition')
        extra = size_gib * GIB - original[0].size(self.sector)
        if extra % alignment:
            raise ValueError('Requested shift would change device alignment residues')
        delta = extra // self.sector
        table = bytearray(self.entries)
        for part in original:
            start = part.first + (delta if part.name != 'super' else 0)
            end = part.last + (delta if part.name != 'userdata' else 0)
            struct.pack_into('<QQ', table, part.index * self.primary.entry_size + 32, start, end)
        partitions = parse_entries(table, self.primary)
        check = crc(table)
        head, tail = bytearray(self.primary_bytes), bytearray(self.backup_bytes)
        head_offset = self.primary.table_lba * self.sector
        tail_offset = self.backup.table_lba * self.sector - self.backup_offset
        head[head_offset:head_offset + len(table)] = table
        tail[tail_offset:tail_offset + len(table)] = table
        head[self.sector:2 * self.sector] = self.primary.encode(check)
        tail[-self.sector:] = self.backup.encode(check)
        candidate = GPT.checked(self.sector, self.disk_bytes,
                                Header.decode(bytes(head[self.sector:2 * self.sector]), 1, self.backup.current, self.disk_bytes // self.sector),
                                Header.decode(bytes(tail[-self.sector:]), self.backup.current, 1, self.disk_bytes // self.sector),
                                bytes(head), bytes(tail), self.backup_offset)
        if candidate.partitions != partitions:
            raise ValueError('GPT round-trip did not preserve the candidate entries')
        return candidate


def hash_bytes(blob):
    return hashlib.sha256(blob).hexdigest()


def check_observed(gpt, observed):
    """Cross-check a GPT against the read-only sysfs capture and say exactly what was compared.

    The Android kernel exposes PARTN (1-based GPT entry number) and PARTNAME in each
    partition uevent, but this tablet does not expose PARTUUID.  A GUID comparison is
    therefore reported as unavailable instead of being silently skipped.
    """
    if observed['logical_sector_bytes'] != gpt.sector or observed['disk_bytes'] != gpt.disk_bytes:
        raise ValueError('GPT native geometry differs from the supplied device capture')
    compared = {'extent': [], 'entry_number': [], 'name': [], 'guid': [], 'guid_unavailable': []}
    for name in AFFECTED:
        part = gpt.partitions[name]
        expected = observed['partitions'].get(name)
        if expected is None:
            raise ValueError(f'Device capture lacks required partition: {name}')
        if (part.first * gpt.sector, part.size(gpt.sector)) != (expected['offset_bytes'], expected['size_bytes']):
            raise ValueError(f'GPT partition extent differs from the device capture: {name}')
        compared['extent'].append(name)
        if 'partn' in expected:
            if int(expected['partn']) != part.index + 1:
                raise ValueError(f'GPT entry number differs from the device capture: {name}')
            compared['entry_number'].append(name)
        if 'partname' in expected:
            if expected['partname'] != part.name:
                raise ValueError(f'GPT partition name differs from the device capture: {name}')
            compared['name'].append(name)
        if expected.get('guid'):
            if part.guid.lower() != expected['guid'].lower():
                raise ValueError(f'GPT partition GUID differs from the device capture: {name}')
            compared['guid'].append(name)
        else:
            compared['guid_unavailable'].append(name)
    if not compared['entry_number'] and not compared['name']:
        raise ValueError('Device capture has neither GPT entry numbers nor names; re-run audit-super-device.py')
    return compared


def stream_partition(image, partition, sector, destination):
    digest = hashlib.sha256()
    remaining = partition.size(sector)
    with Path(image).open('rb') as source, destination.open('xb') as output:
        source.seek(partition.first * sector)
        while remaining:
            block = source.read(min(remaining, 4 * 1024**2))
            if not block:
                raise ValueError(f'Truncated source data for {partition.name}')
            output.write(block)
            digest.update(block)
            remaining -= len(block)
    with destination.open('rb') as output:
        if hashlib.file_digest(output, 'sha256').hexdigest() != digest.hexdigest():
            raise ValueError(f'Copy verification failed for {partition.name}')
    return {'file': destination.name, 'size_bytes': partition.size(sector), 'sha256': digest.hexdigest()}
