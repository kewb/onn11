#!/usr/bin/env python3
"""Check device/boe/onn11TabletPro/source-built.txt against a Lineage build.

source-built.txt names the vendor libraries and executables the V2 blobs need but
that are built from source instead of extracted from 049. Each entry is confirmed
only when the build installs it at the path the blobs expect:

  lib  X.so  ->  <PRODUCT_OUT>/vendor/lib64/X.so
  bin  X     ->  <PRODUCT_OUT>/vendor/bin/X or vendor/bin/hw/X

  --targets   print the module names to build (one per line), from module-info.json
  (default)   after the build: report each entry as built, not-installed (the module
              exists but nothing installs the vendor file) or no-module (no module of
              that name: needs a keep blob or another source). Exit 1 unless all built.

Host-only; reads module-info.json and the out directory, builds nothing itself.
"""

import argparse
import json
import sys
from pathlib import Path


def read_entries(path):
    out = []
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line and not line.startswith('#'):
            out.append(line)
    return out


def vendor_paths(entry):
    if entry.endswith('.so'):
        return [f'/vendor/lib64/{entry}']
    return [f'/vendor/bin/{entry}', f'/vendor/bin/hw/{entry}']


def module_for(entry, info):
    """Module that installs one of vendor_paths(entry), or the best-named candidate."""
    want = vendor_paths(entry)
    base = entry[:-3] if entry.endswith('.so') else entry
    names = [base, base + '.vendor', entry]
    for name in names:
        for p in info.get(name, {}).get('installed', []):
            if any(p.endswith(w) for w in want):
                return name, p
    # any module installing that path, whatever its name
    for name, m in info.items():
        for p in m.get('installed', []):
            if any(p.endswith(w) for w in want):
                return name, p
    for name in names:
        if name in info:
            return name, None
    return None, None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--list', required=True, help='source-built.txt')
    ap.add_argument('--module-info', required=True, help='<PRODUCT_OUT>/module-info.json')
    ap.add_argument('--root', default='.', help='Lineage tree root (installed paths are relative to it)')
    ap.add_argument('--targets', action='store_true', help='print module names to build')
    ap.add_argument('--report', help='also write the report here')
    args = ap.parse_args(argv)

    info = json.loads(Path(args.module_info).read_text())
    entries = read_entries(args.list)
    rows = []
    for e in entries:
        name, installed = module_for(e, info)
        rows.append((e, name, installed))

    if args.targets:
        for name in sorted({n for _, n, _ in rows if n}):
            print(name)
        return 0

    out, counts = [], {'built': 0, 'not-installed': 0, 'no-module': 0}
    for e, name, installed in rows:
        if name is None:
            status = 'no-module'
        elif installed and (Path(args.root) / installed).is_file():
            status = 'built'
        else:
            status = 'not-installed'
        counts[status] += 1
        src = ','.join(info.get(name, {}).get('path', [])) if name else '-'
        out.append(f'{status:13} {e:50} {name or "-":42} {src:50} {installed or "-"}')
    out.append(f'{len(rows)} entries: ' + ', '.join(f'{v} {k}' for k, v in counts.items()))
    text = '\n'.join(out) + '\n'
    sys.stdout.write(text)
    if args.report:
        Path(args.report).write_text(text)
    return 0 if counts['built'] == len(rows) else 1


if __name__ == '__main__':
    sys.exit(main())
