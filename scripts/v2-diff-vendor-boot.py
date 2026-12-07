#!/usr/bin/env python3
"""Compare two vendor_boot images field by field (host-only).

A vendor_boot that fails in first stage leaves no adb, so before the V2 vendor_boot is
flashed every difference from the one that boots today must be explained. Compared:

  header      version, page size, kernel/ramdisk/tags addresses, cmdline, bootconfig
  dtb         count, order, size and root model/compatible of each concatenated DTB
  ramdisks    vendor ramdisk table entries (name, type) and the file list of each
  modules     modules.load (order matters), modules.load.recovery, the .ko set and the
              hash of every .ko present in both
  files       hash of every other regular file present in both (fstab, init, ...)

Uses unpack_bootimg.py from the Lineage tree. Exit 1 if anything differs; the report
lists each difference so it can be explained in the device-test plan.
"""
import argparse
import hashlib
import lzma
import gzip
import json
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_UNPACK = Path.home() / 'android/lineage/system/tools/mkbootimg/unpack_bootimg.py'
FDT_MAGIC = b'\xd0\x0d\xfe\xed'


def split_dtbs(blob):
    """Concatenated FDT blob -> list of FDT blobs (by header totalsize)."""
    out, off = [], 0
    while off + 8 <= len(blob):
        if blob[off:off + 4] != FDT_MAGIC:
            raise ValueError(f'no FDT magic at {off}')
        size = struct.unpack_from('>I', blob, off + 4)[0]
        out.append(blob[off:off + size])
        off += size
    return out


def fdt_root_props(fdt, names=('model', 'compatible', 'qcom,msm-id', 'qcom,board-id')):
    """Root-node properties of one FDT (strings decoded, cells as hex)."""
    off_struct, off_strings = struct.unpack_from('>II', fdt, 8)
    pos, depth, props = off_struct, 0, {}
    while True:
        tok = struct.unpack_from('>I', fdt, pos)[0]
        pos += 4
        if tok == 1:  # BEGIN_NODE
            end = fdt.index(b'\0', pos)
            pos = (end + 4) & ~3
            depth += 1
            if depth > 1:
                break  # root properties come before the first child
        elif tok == 3:  # PROP
            ln, nameoff = struct.unpack_from('>II', fdt, pos)
            pos += 8
            name = fdt[off_strings + nameoff:fdt.index(b'\0', off_strings + nameoff)].decode()
            val = fdt[pos:pos + ln]
            pos = (pos + ln + 3) & ~3
            if depth == 1 and name in names:
                if name in ('model', 'compatible'):
                    props[name] = [s.decode(errors='replace') for s in val.split(b'\0') if s]
                else:
                    props[name] = val.hex()
        elif tok in (2, 9):  # END_NODE, END
            break
        elif tok == 4:  # NOP
            continue
        else:
            raise ValueError(f'bad FDT token {tok}')
    return props


def decompress(data):
    if data[:4] == b'\x02\x21\x4c\x18':  # legacy lz4
        return subprocess.run(['lz4', '-dc'], input=data, capture_output=True, check=True).stdout
    if data[:4] == b'\x04\x22\x4d\x18':
        return subprocess.run(['lz4', '-dc'], input=data, capture_output=True, check=True).stdout
    if data[:2] == b'\x1f\x8b':
        return gzip.decompress(data)
    if data[:6] == b'\xfd7zXZ\x00':
        return lzma.decompress(data)
    return data


def cpio_files(data):
    """newc cpio -> {path: bytes} for regular files (symlinks as '-> target')."""
    out, off = {}, 0
    while off + 110 <= len(data):
        hdr = data[off:off + 110]
        if hdr[:6] not in (b'070701', b'070702'):
            raise ValueError(f'bad cpio magic at {off}')
        f = [int(hdr[6 + 8 * i:14 + 8 * i], 16) for i in range(13)]
        mode, filesize, namesize = f[1], f[6], f[11]
        name = data[off + 110:off + 110 + namesize - 1].decode()
        off = (off + 110 + namesize + 3) & ~3
        body = data[off:off + filesize]
        off = (off + filesize + 3) & ~3
        if name == 'TRAILER!!!':
            break
        kind = mode & 0o170000
        if kind == 0o100000:
            out[name] = body
        elif kind == 0o120000:
            out[name] = b'-> ' + body
    return out


def unpack(image, unpack_tool, workdir):
    out = Path(workdir)
    info = subprocess.run([sys.executable, str(unpack_tool), '--boot_img', str(image), '--out', str(out),
                           '--format', 'mkbootimg'], capture_output=True, text=True, check=True).stdout
    text = subprocess.run([sys.executable, str(unpack_tool), '--boot_img', str(image), '--out', str(out)],
                          capture_output=True, text=True, check=True).stdout
    header = {}
    for line in text.splitlines():
        m = re.match(r'^([a-z][a-z0-9 _]+?):\s*(.*)$', line.strip())
        if m and not m.group(1).startswith('vendor ramdisk table'):
            header.setdefault(m.group(1), m.group(2))
    files = {}
    ramdisks = sorted(out.glob('vendor_ramdisk*'))
    for r in ramdisks:
        files.update(cpio_files(decompress(r.read_bytes())))
    dtb = out / 'dtb'
    dtbs = split_dtbs(dtb.read_bytes()) if dtb.is_file() else []
    bootconfig = (out / 'bootconfig').read_text() if (out / 'bootconfig').is_file() else ''
    return {
        'header': {k: v for k, v in header.items() if 'size' not in k or k == 'page size'},
        'mkbootimg_args': info.strip(),
        'bootconfig': bootconfig,
        'dtbs': [{'size': len(d), **fdt_root_props(d)} for d in dtbs],
        'ramdisks': [r.name for r in ramdisks],
        'files': files,
    }


def modules_view(files):
    load = {n: files[n].decode().split() for n in files if n.endswith(('modules.load', 'modules.load.recovery'))}
    kos = {n: hashlib.sha256(b).hexdigest() for n, b in files.items() if n.endswith('.ko')}
    return load, kos


def compare(a, b):
    """Two unpack() results -> list of difference strings."""
    diffs = []
    for k in sorted(set(a['header']) | set(b['header'])):
        if a['header'].get(k) != b['header'].get(k):
            diffs.append(f'header {k}: {a["header"].get(k)!r} -> {b["header"].get(k)!r}')
    if a['bootconfig'] != b['bootconfig']:
        diffs.append(f'bootconfig: {a["bootconfig"]!r} -> {b["bootconfig"]!r}')
    if len(a['dtbs']) != len(b['dtbs']):
        diffs.append(f'dtb count: {len(a["dtbs"])} -> {len(b["dtbs"])}')
    for i, (x, y) in enumerate(zip(a['dtbs'], b['dtbs'])):
        if x != y:
            diffs.append(f'dtb[{i}]: {x} -> {y}')
    if a['ramdisks'] != b['ramdisks']:
        diffs.append(f'ramdisk table: {a["ramdisks"]} -> {b["ramdisks"]}')
    la, ka = modules_view(a['files'])
    lb, kb = modules_view(b['files'])
    for n in sorted(set(la) | set(lb)):
        if la.get(n) != lb.get(n):
            x, y = la.get(n) or [], lb.get(n) or []
            diffs.append(f'{n}: {len(x)} -> {len(y)} entries; only old {sorted(set(x) - set(y))[:20]}, '
                         f'only new {sorted(set(y) - set(x))[:20]}, same set but reordered: {set(x) == set(y)}')
    only_a, only_b = sorted(set(ka) - set(kb)), sorted(set(kb) - set(ka))
    if only_a or only_b:
        diffs.append(f'.ko only old: {only_a[:30]}; only new: {only_b[:30]}')
    changed = sorted(n for n in set(ka) & set(kb) if ka[n] != kb[n])
    if changed:
        diffs.append(f'.ko differing bytes: {len(changed)} {changed[:30]}')
    fa = {n for n in a['files'] if not n.endswith('.ko')}
    fb = {n for n in b['files'] if not n.endswith('.ko')}
    if fa - fb or fb - fa:
        diffs.append(f'files only old: {sorted(fa - fb)[:40]}; only new: {sorted(fb - fa)[:40]}')
    for n in sorted(fa & fb):
        if a['files'][n] != b['files'][n]:
            diffs.append(f'file differs: {n}')
    return diffs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('old', type=Path, help='the vendor_boot that boots today')
    ap.add_argument('new', type=Path, help='the candidate (V2) vendor_boot')
    ap.add_argument('--unpack-bootimg', type=Path, default=DEFAULT_UNPACK)
    ap.add_argument('--report', type=Path)
    args = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as t:
        a = unpack(args.old, args.unpack_bootimg, Path(t) / 'old')
        b = unpack(args.new, args.unpack_bootimg, Path(t) / 'new')
    diffs = compare(a, b)
    if args.report:
        args.report.write_text(json.dumps({
            'old': str(args.old), 'new': str(args.new), 'differences': diffs,
            'old_dtbs': a['dtbs'], 'new_dtbs': b['dtbs'],
            'old_header': a['header'], 'new_header': b['header']}, indent=2) + '\n')
    for d in diffs:
        print(d)
    print(f'{len(diffs)} differences')
    return 1 if diffs else 0


if __name__ == '__main__':
    sys.exit(main())
