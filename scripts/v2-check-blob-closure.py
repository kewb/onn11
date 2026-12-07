#!/usr/bin/env python3
"""Check that the V2 blob list is self-consistent before any build or device test.

For every ELF in proprietary-files.txt, each DT_NEEDED library must be provided by:
  blob        another entry of the list (lib64 of vendor/odm, or a same-dir path)
  vndk        the API-33 VNDK / LLNDK set (AOSP build/make target/product/gsi/33.txt)
  source      a library the V2 build makes from source (--source-libs, one name per line)
Anything else is reported:
  ref-source  shipped by onn. 049, not in the list, and not declared as built from source:
              either add it to the list or confirm a source module builds it
  missing     not found anywhere in the 049 trees: a real hole

For every init .rc in the list (plus extra --rc files), each `service` executable
under /vendor or /odm must be in the list or declared in --source-bins.

Exit status 1 when anything is `missing`, or `ref-source` without --allow-ref-source.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOTS = ('vendor', 'odm')
SERVICE_RE = re.compile(r'^\s*service\s+\S+\s+(/(?:vendor|odm)/\S+)', re.M)


def parse_list(path):
    entries = []
    for raw in Path(path).read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        spec = line.lstrip('-').split(';', 1)[0]
        src, _, dest = spec.partition(':')
        entries.append((src, dest or src))
    return entries


def read_names(path):
    if not path:
        return set()
    return {l.strip() for l in Path(path).read_text().splitlines() if l.strip() and not l.startswith('#')}


def read_vndk(path):
    out = set()
    for line in Path(path).read_text().splitlines():
        kind, _, lib = line.partition(': ')
        if kind in ('LLNDK', 'VNDK-SP', 'VNDK-core', 'VNDK-private') and lib:
            out.add(lib.strip())
    return out


def needed(elf_path):
    """DT_NEEDED of an ELF, or None if it is not an ELF."""
    with open(elf_path, 'rb') as f:
        head = f.read(20)
    # only AArch64 objects go through the Android linker; Hexagon DSP images (rfsa/) do not
    if head[:4] != b'\x7fELF' or int.from_bytes(head[18:20], 'little') != 183:
        return None
    p = subprocess.run(['readelf', '-dW', str(elf_path)], capture_output=True, text=True)
    return re.findall(r'\(NEEDED\)\s+Shared library: \[([^\]]+)\]', p.stdout)


def read_needed_fixups(path):
    """needed-fixups.tsv: installed path<TAB>library<TAB>replacement<TAB>reason.

    library '+' adds replacement as a new DT_NEEDED; the adds are collected under key '+'.
    """
    out = {}
    if path:
        for n, line in enumerate(Path(path).read_text().splitlines(), 1):
            if not line.strip() or line.startswith('#'):
                continue
            parts = line.split('\t')
            if len(parts) != 4:
                raise ValueError(f'{path}:{n}: expected path<TAB>library<TAB>replacement<TAB>reason')
            if parts[1] == '+':
                out.setdefault(parts[0], {}).setdefault('+', []).append(parts[2])
            else:
                out.setdefault(parts[0], {})[parts[1]] = parts[2]
    return out


def check(stock, entries, vndk, source_libs, source_bins, extra_rc=(), rc_absent=frozenset(), needed_fn=needed,
          needed_fixups=None):
    """needed_fixups: {installed path: {library: replacement}}, DT_NEEDED edits made at extraction."""
    needed_fixups = needed_fixups or {}
    unlisted = set(needed_fixups) - {d for _, d in entries}
    if unlisted:
        raise ValueError(f'needed fixups for files not in the list: {sorted(unlisted)}')
    stock = {k: Path(v) for k, v in stock.items()}

    def stock_path(p):
        part, _, rel = p.partition('/')
        return stock[part] / rel if part in stock else None

    def lib_dirs(p):
        part = p.split('/', 1)[0]
        return [f'{r}/lib64' for r in ROOTS] + ([str(Path(p).parent)] if part in ROOTS else [])

    dests = {d for _, d in entries}
    blob_libs = {Path(d).name for d in dests if re.match(r'^(vendor|odm)/lib64/', d)}
    stock_libs = {}
    for part in ROOTS:
        base = stock.get(part)
        if base and (base / 'lib64').is_dir():
            for f in (base / 'lib64').rglob('*.so'):
                stock_libs.setdefault(f.name, f'{part}/lib64/{f.relative_to(base / "lib64")}')

    result = {'ref-source': {}, 'missing': {}, 'checked_elfs': 0, 'rc': {'ref-source': {}, 'missing': {}}}
    for src, dest in entries:
        sp = stock_path(src)
        if sp is None or not sp.is_file():
            continue
        libs = needed_fn(sp)
        if libs is None:
            continue
        result['checked_elfs'] += 1
        edits = dict(needed_fixups.get(dest, {}))
        adds = edits.pop('+', [])
        if set(edits) - set(libs):
            raise ValueError(f'{dest}: needed fixups for libraries it does not need: {sorted(set(edits) - set(libs))}')
        if set(adds) & set(libs):
            raise ValueError(f'{dest}: needed fixups add libraries it already needs: {sorted(set(adds) & set(libs))}')
        for lib in [edits.get(l, l) for l in libs] + adds:
            if lib in blob_libs or lib in vndk or lib in source_libs:
                continue
            if any(f'{d}/{lib}' in dests for d in lib_dirs(dest)):
                continue
            kind = 'ref-source' if lib in stock_libs else 'missing'
            result[kind].setdefault(lib, []).append(dest)

    rcs = [(d, stock_path(s)) for s, d in entries if d.endswith('.rc')] + [(str(p), Path(p)) for p in extra_rc]
    for name, path in rcs:
        if path is None or not path.is_file():
            continue
        for exe in SERVICE_RE.findall(path.read_text(errors='replace')):
            rel = exe.lstrip('/')
            if rel in dests or Path(rel).name in source_bins or rel in rc_absent:
                continue
            sp = stock_path(rel)
            kind = 'ref-source' if sp is not None and sp.is_file() else 'missing'
            result['rc'][kind].setdefault(rel, []).append(name)
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--list', required=True, help='proprietary-files.txt')
    ap.add_argument('--vendor', required=True, help='extracted 049 vendor root')
    ap.add_argument('--odm', required=True, help='extracted 049 odm root')
    ap.add_argument('--vndk', required=True, help='AOSP target/product/gsi/33.txt')
    ap.add_argument('--source-libs', help='libraries the V2 build makes from source')
    ap.add_argument('--source-bins', help='executables the V2 build makes from source')
    ap.add_argument('--rc', action='append', default=[], help='extra init rc to check (tree rootdir)')
    ap.add_argument('--rc-absent', help='service executables accepted as not shipped, one per line')
    ap.add_argument('--output', help='write the full JSON report here')
    ap.add_argument('--needed-fixups', help='DT_NEEDED edits made at extraction (needed-fixups.tsv)')
    ap.add_argument('--allow-ref-source', action='store_true')
    args = ap.parse_args(argv)
    r = check({'vendor': args.vendor, 'odm': args.odm}, parse_list(args.list), read_vndk(args.vndk),
              read_names(args.source_libs), read_names(args.source_bins), args.rc, read_names(args.rc_absent),
              needed_fixups=read_needed_fixups(args.needed_fixups))
    if args.output:
        Path(args.output).write_text(json.dumps(r, indent=2, sort_keys=True) + '\n')
    print(f"ELFs checked: {r['checked_elfs']}")
    for kind in ('missing', 'ref-source'):
        print(f"NEEDED {kind}: {len(r[kind])}")
        for lib, users in sorted(r[kind].items()):
            print(f'  {lib}  <- {", ".join(sorted(users)[:3])}{" ..." if len(users) > 3 else ""}')
        print(f"rc service {kind}: {len(r['rc'][kind])}")
        for exe, users in sorted(r['rc'][kind].items()):
            print(f'  {exe}  <- {", ".join(sorted(users))}')
    bad = r['missing'] or r['rc']['missing'] or (not args.allow_ref_source and (r['ref-source'] or r['rc']['ref-source']))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
