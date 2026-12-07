#!/usr/bin/env python3
"""Rebuild an Android vendor_boot (header v4) with a modified first-stage fstab.

Only the vendor ramdisk changes.  The header, DTB, ramdisk table (except its size
fields) and bootconfig are carried over byte-for-byte.  Inside the ramdisk the cpio
(newc) archive is edited in place: only the named files' data and size fields change,
so every other entry keeps its original owner, mode, inode and mtime.

    vendor_boot.py roundtrip vendor_boot.img          # must reproduce the image exactly
    vendor_boot.py extract   vendor_boot.img FILE...  # print files from the ramdisk
    vendor_boot.py patch     vendor_boot.img --replace first_stage_ramdisk/fstab.default=new.fstab \
                             --output new_vendor_boot.img
"""

import argparse
import hashlib
from pathlib import Path
import struct
import subprocess
import sys


MAGIC = b'VNDRBOOT'
CPIO_MAGIC = b'070701'
CPIO_FIELDS = 13


def round_up(value, page):
    return (value + page - 1) // page * page


class VendorBoot:
    def __init__(self, data):
        if data[:8] != MAGIC or struct.unpack_from('<I', data, 8)[0] != 4:
            raise ValueError('Expected a vendor_boot header v4 image')
        self.data = data
        self.page = struct.unpack_from('<I', data, 12)[0]
        self.ramdisk_size = struct.unpack_from('<I', data, 24)[0]
        self.header_size, self.dtb_size = struct.unpack_from('<II', data, 2096)
        self.table_size, self.table_count, self.entry_size, self.bootconfig_size = struct.unpack_from('<IIII', data, 2112)
        if self.table_count != 1 or self.entry_size != 108:
            raise ValueError('Only a single vendor ramdisk fragment is supported')
        p = self.page
        self.ramdisk_at = round_up(self.header_size, p)
        self.dtb_at = self.ramdisk_at + round_up(self.ramdisk_size, p)
        self.table_at = self.dtb_at + round_up(self.dtb_size, p)
        self.bootconfig_at = self.table_at + round_up(self.table_size, p)
        self.end = self.bootconfig_at + round_up(self.bootconfig_size, p)
        entry_size, entry_offset = struct.unpack_from('<II', data, self.table_at)
        if (entry_size, entry_offset) != (self.ramdisk_size, 0):
            raise ValueError('Ramdisk table entry does not match the header')

    def section(self, offset, size):
        return self.data[offset:offset + size]

    @property
    def ramdisk(self):
        return self.section(self.ramdisk_at, self.ramdisk_size)

    def rebuild(self, ramdisk):
        """Return the image bytes (without any AVB footer) with a new ramdisk."""
        p = self.page

        def padded(blob):
            return blob + b'\0' * (round_up(len(blob), p) - len(blob))

        header = bytearray(self.section(0, round_up(self.header_size, p)))
        struct.pack_into('<I', header, 24, len(ramdisk))
        table = bytearray(self.section(self.table_at, self.table_size))
        struct.pack_into('<I', table, 0, len(ramdisk))
        return (bytes(header) + padded(ramdisk) + padded(self.section(self.dtb_at, self.dtb_size))
                + padded(bytes(table)) + padded(self.section(self.bootconfig_at, self.bootconfig_size)))


def lz4_decompress(blob):
    return subprocess.run(['lz4', '-dc'], input=blob, capture_output=True, check=True).stdout


def lz4_legacy_compress(blob):
    return subprocess.run(['lz4', '-l', '-12', '--favor-decSpeed', '-c'], input=blob, capture_output=True, check=True).stdout


def cpio_entries(archive):
    """Yield (name, header_start, data_start, data_end, next_start) for each newc entry."""
    offset = 0
    while True:
        if archive[offset:offset + 6] != CPIO_MAGIC:
            raise ValueError(f'Bad cpio header at {offset}')
        fields = [int(archive[offset + 6 + i * 8:offset + 14 + i * 8], 16) for i in range(CPIO_FIELDS)]
        file_size, name_size = fields[6], fields[11]
        name_at = offset + 110
        name = archive[name_at:name_at + name_size - 1].decode()
        data_at = round_up(name_at + name_size, 4)
        data_end = data_at + file_size
        following = round_up(data_end, 4)
        yield name, offset, data_at, data_end, following
        if name == 'TRAILER!!!':
            return
        offset = following


def cpio_replace(archive, replacements):
    out = bytearray()
    seen = set()
    last = 0
    for name, start, data_at, data_end, following in cpio_entries(archive):
        last = following
        if name not in replacements:
            out += archive[start:following]
            continue
        seen.add(name)
        new = replacements[name]
        header = bytearray(archive[start:data_at])
        header[6 + 6 * 8:6 + 7 * 8] = b'%08X' % len(new)          # c_filesize
        out += header + new + b'\0' * (round_up(len(new), 4) - len(new))
    missing = set(replacements) - seen
    if missing:
        raise ValueError(f'Not in ramdisk: {sorted(missing)}')
    return bytes(out) + archive[last:]                             # keep trailing padding


def cpio_read(archive, name):
    for entry, _, data_at, data_end, _ in cpio_entries(archive):
        if entry == name:
            return archive[data_at:data_end]
    raise KeyError(name)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    rt = sub.add_parser('roundtrip')
    rt.add_argument('image', type=Path)
    ex = sub.add_parser('extract')
    ex.add_argument('image', type=Path)
    ex.add_argument('files', nargs='+')
    pa = sub.add_parser('patch')
    pa.add_argument('image', type=Path)
    pa.add_argument('--replace', action='append', required=True, metavar='RAMDISK_PATH=FILE')
    pa.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        boot = VendorBoot(args.image.read_bytes())
        archive = lz4_decompress(boot.ramdisk)
        if args.command == 'roundtrip':
            same_image = boot.rebuild(boot.ramdisk) == boot.data[:boot.end]
            same_cpio = cpio_replace(archive, {}) == archive
            print(f'image rebuild identical: {same_image}; cpio rewrite identical: {same_cpio}; '
                  f'image bytes {boot.end}; ramdisk {boot.ramdisk_size} -> cpio {len(archive)}')
            return 0 if same_image and same_cpio else 1
        if args.command == 'extract':
            for name in args.files:
                sys.stdout.write(cpio_read(archive, name).decode())
            return 0
        replacements = {}
        for item in args.replace:
            name, _, source = item.partition('=')
            replacements[name] = Path(source).read_bytes()
        patched = cpio_replace(archive, replacements)
        ramdisk = lz4_legacy_compress(patched)
        if lz4_decompress(ramdisk) != patched:
            raise ValueError('lz4 round-trip of the patched ramdisk failed')
        image = boot.rebuild(ramdisk)
        if args.output.exists():
            raise ValueError(f'Output exists: {args.output}')
        args.output.write_bytes(image)
        check = VendorBoot(image)
        if lz4_decompress(check.ramdisk) != patched or check.dtb_size != boot.dtb_size:
            raise ValueError('Re-read of the output disagrees')
        print(f'{args.output}: {len(image)} bytes, ramdisk {boot.ramdisk_size} -> {len(ramdisk)}, '
              f'sha256 {hashlib.sha256(image).hexdigest()}')
        return 0
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
