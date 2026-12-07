#!/usr/bin/env python3
"""Find extracted V2 prebuilts whose module name is also defined by a source module.

extract-utils writes each blob as a prebuilt with `prefer: true`. When a source module
of the same name exists and is only vendor_available (a system module with a vendor
variant), Soong refuses the replacement ("partition is different") and analysis stops,
a few names per run. This lists all of them in one pass, with the listed blobs that
NEED each library, so each can be decided: drop the blob (the source module is used),
or keep it under another name.

  v2-find-prebuilt-clashes.py --lineage ~/android/lineage --stock work/stock-049-trees \
      --list device/onn/onn11TabletPro/proprietary-files.txt

Host-only, read-only.
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

NAME = re.compile(r'^\s*name:\s*"([^"]+)"', re.M)
SKIP = {'out', '.repo', 'prebuilts', 'vendor/onn'}


def prebuilt_names(bp):
    text = Path(bp).read_text()
    out = {}
    for m in re.finditer(r'^(cc_prebuilt_\w+|prebuilt_\w+|android_app_import|dex_import|java_import)\s*\{(.*?)^\}', text, re.M | re.S):
        n = NAME.search(m.group(2))
        if n:
            src = re.search(r'"(proprietary/[^"]+)"', m.group(2))
            out[n.group(1)] = (m.group(1), src.group(1)[len('proprietary/'):] if src else None)
    return out


def source_modules(root, wanted):
    found = {}
    for dirpath, dirnames, filenames in os.walk(root):
        rel = os.path.relpath(dirpath, root)
        if rel in SKIP or rel.split(os.sep)[0] in ('out', '.repo'):
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if not d.startswith('.')]
        if 'Android.bp' in filenames:
            try:
                text = open(os.path.join(dirpath, 'Android.bp'), errors='replace').read()
            except OSError:
                continue
            ns = bool(re.search(r'^soong_namespace\s*\{', text, re.M))
            for m in re.finditer(r'^(\w+)\s*\{(.*?)^\}', text, re.M | re.S):
                n = NAME.search(m.group(2))
                if not n or n.group(1) not in wanted:
                    continue
                body = m.group(2)
                # A source module the prebuilt cannot replace: a system module with a
                # vendor variant, in the global namespace (namespaced ones are only seen
                # when their namespace is exported; flagged separately).
                # hidl_interface libraries are always vendor_available. A module may also
                # get it from `defaults`, which this does not follow (undercounts).
                va = m.group(1) == 'hidl_interface' or (
                    re.search(r'\b(vendor_available|double_loadable|llndk)\b\s*:\s*(true|\{)', body)
                    and not re.search(r'\b(vendor|soc_specific|proprietary)\s*:\s*true', body))
                found.setdefault(n.group(1), []).append((rel, bool(va), ns))
    return found


def needed(path):
    try:
        out = subprocess.run(['readelf', '-d', path], capture_output=True, text=True).stdout
    except OSError:
        return []
    return re.findall(r'NEEDED.*\[(.+?)\]', out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--lineage', required=True)
    ap.add_argument('--stock', required=True, help='extracted 049 trees')
    ap.add_argument('--list', required=True, help='proprietary-files.txt')
    args = ap.parse_args(argv)

    bp = Path(args.lineage) / 'vendor/onn/onn11TabletPro/Android.bp'
    pre = prebuilt_names(bp)
    clashes = source_modules(args.lineage, set(pre))

    users = {}
    for line in Path(args.list).read_text().splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        f = line.lstrip('-').split(';', 1)[0].split(':', 1)[0]
        p = Path(args.stock) / f
        if p.is_file() and f.endswith('.so') or '/bin/' in f:
            for lib in needed(str(p)):
                users.setdefault(lib, []).append(f)

    hard = 0
    for name in sorted(clashes):
        kind, blob = pre[name]
        lib = Path(blob).name if blob else name
        u = users.get(lib, [])
        defs = clashes[name]
        # Fatal: a vendor_available source module in the global namespace.
        fatal = any(va and not ns for _, va, ns in defs)
        hard += fatal
        where = ','.join(f'{r}{"[va]" if va else ""}{"[ns]" if ns else ""}' for r, va, ns in defs)
        print(f'{"FATAL" if fatal else "ok   "}\t{name}\t{blob}\tsource: {where}\t'
              f'NEEDED by {len(u)}: {" ".join(u[:6])}{" ..." if len(u) > 6 else ""}')
    print(f'{len(clashes)} name clashes of {len(pre)} prebuilts; {hard} with a vendor_available '
          f'global source module (Soong "partition is different")', file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
