#!/usr/bin/env python3
"""Add files to a (Magisk-patched) boot header v4 init_boot image.

    init_boot_diag.py SOURCE OUTPUT [--add RAMDISK_PATH=FILE:MODE ...] [--replace RAMDISK_PATH=FILE ...]

* Only header v4 images with no kernel (init_boot) and no boot signature are accepted.
* New cpio entries (root:root, octal MODE) are inserted before TRAILER!!!; every
  existing entry is copied byte-for-byte.  Missing parent directories must already
  exist in the ramdisk (overlay.d/ and overlay.d/sbin/ do in a Magisk ramdisk).
* The ramdisk is recompressed as lz4 legacy and the image keeps its partition size.
* The existing AVB vbmeta blob is moved, unchanged, to the first 4 KiB boundary after
  the new ramdisk, and the AVBf footer's original_image_size and vbmeta_offset are
  updated.  The hash descriptor inside is not recomputed (Magisk does not either;
  vbmeta_b has verification disabled, flags=3).
"""

import argparse
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vendor_boot import cpio_entries, lz4_decompress, lz4_legacy_compress, round_up  # noqa: E402

PAGE = 4096
FOOTER = 64


def newc(name, data, mode, ino):
    name_b = name.encode() + b'\0'
    fields = [ino, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(name_b), 0]
    head = b'070701' + b''.join(b'%08X' % f for f in fields) + name_b
    head += b'\0' * (-len(head) % 4)
    return head + data + b'\0' * (-len(data) % 4)


def cpio_add(archive, files):
    """files: list of (name, data, mode).  Returns the new archive."""
    names, inos, trailer_at = set(), set(), None
    for name, start, _, _, _ in cpio_entries(archive):
        if name == 'TRAILER!!!':
            trailer_at = start
            break
        names.add(name)
        inos.add(int(archive[start + 6:start + 14], 16))
    for name, _, mode in files:
        if name in names:
            raise ValueError(f'Already in ramdisk: {name}')
        parent = name.rpartition('/')[0]
        if parent and parent not in names:
            raise ValueError(f'Parent directory not in ramdisk: {parent}')
    ino = max(inos | {0}) + 1
    added = b''
    for name, data, mode in files:
        added += newc(name, data, mode, ino)
        ino += 1
    rest = archive[trailer_at:]
    return archive[:trailer_at] + added + rest


def cpio_replace(archive, files):
    """files: list of (name, data).  Replaces the data of existing regular-file entries,
    keeping every other header field (ino, mode, uid, gid, mtime...).  Returns the new archive."""
    want = dict(files)
    out, pos, done = b'', 0, set()
    for name, start, _, _, _ in cpio_entries(archive):
        if name == 'TRAILER!!!':
            break
        if name not in want:
            continue
        mode = int(archive[start + 14:start + 22], 16)
        if mode & 0o170000 != 0o100000:
            raise ValueError(f'Not a regular file: {name}')
        namesize = int(archive[start + 94:start + 102], 16)
        filesize = int(archive[start + 54:start + 62], 16)
        head_end = start + 110 + namesize
        head_end += -head_end % 4
        data_end = head_end + filesize
        data_end += -data_end % 4
        data = want[name]
        head = bytearray(archive[start:head_end])
        head[54:62] = b'%08X' % len(data)
        out += archive[pos:start] + bytes(head) + data + b'\0' * (-len(data) % 4)
        pos = data_end
        done.add(name)
    missing = set(want) - done
    if missing:
        raise ValueError(f'Not in ramdisk: {sorted(missing)}')
    return out + archive[pos:]


class InitBoot:
    def __init__(self, data):
        if data[:8] != b'ANDROID!':
            raise ValueError('Not an Android boot image')
        self.kernel_size, self.ramdisk_size = struct.unpack_from('<II', data, 8)
        self.header_version = struct.unpack_from('<I', data, 40)[0]
        self.signature_size = struct.unpack_from('<I', data, 1580)[0]
        if self.header_version != 4 or self.kernel_size or self.signature_size:
            raise ValueError('Expected header v4 with no kernel and no boot signature')
        self.data = data
        footer = data[-FOOTER:]
        if footer[:4] != b'AVBf':
            raise ValueError('No AVB footer')
        self.original_size, self.vbmeta_offset, self.vbmeta_size = struct.unpack_from('>QQQ', footer, 12)
        self.ramdisk = data[PAGE:PAGE + self.ramdisk_size]

    def rebuild(self, ramdisk):
        header = bytearray(self.data[:PAGE])
        struct.pack_into('<I', header, 12, len(ramdisk))
        body = bytes(header) + ramdisk + b'\0' * (round_up(len(ramdisk), PAGE) - len(ramdisk))
        vbmeta = self.data[self.vbmeta_offset:self.vbmeta_offset + self.vbmeta_size]
        offset = len(body)
        image = body + vbmeta
        if len(image) > len(self.data) - FOOTER:
            raise ValueError('New image does not fit the partition')
        footer = bytearray(self.data[-FOOTER:])
        struct.pack_into('>QQ', footer, 12, offset, offset)
        return image + b'\0' * (len(self.data) - FOOTER - len(image)) + bytes(footer)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--add', action='append', default=[], metavar='PATH=FILE:MODE')
    parser.add_argument('--replace', action='append', default=[], metavar='PATH=FILE',
                        help='replace the data of an existing file entry (header fields kept)')
    args = parser.parse_args(argv)
    boot = InitBoot(args.source.read_bytes())
    if boot.rebuild(boot.ramdisk) != boot.data:
        raise SystemExit('Unchanged rebuild is not byte-identical; refusing')
    archive = lz4_decompress(boot.ramdisk)
    files = []
    for spec in args.add:
        path, _, rest = spec.partition('=')
        file, _, mode = rest.rpartition(':')
        files.append((path, Path(file).read_bytes(), 0o100000 | int(mode, 8)))
    replace = []
    for spec in args.replace:
        path, _, file = spec.partition('=')
        replace.append((path, Path(file).read_bytes()))
    patched = archive
    if replace:
        patched = cpio_replace(patched, replace)
    if files:
        patched = cpio_add(patched, files)
    ramdisk = lz4_legacy_compress(patched)
    if lz4_decompress(ramdisk) != patched:
        raise SystemExit('lz4 round-trip failed')
    image = boot.rebuild(ramdisk)
    check = InitBoot(image)
    if lz4_decompress(check.ramdisk) != patched:
        raise SystemExit('Read-back mismatch')
    args.output.write_bytes(image)
    print(f'ramdisk {boot.ramdisk_size} -> {len(ramdisk)} B; vbmeta at {check.vbmeta_offset}; image {len(image)} B')
    return 0


if __name__ == '__main__':
    sys.exit(main())
