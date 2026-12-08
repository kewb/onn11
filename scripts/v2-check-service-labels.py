#!/usr/bin/env python3
"""Find vendor/odm init services that init cannot start under SELinux Enforcing.

For every `service NAME PATH` in the built vendor and odm init scripts (etc/init/*.rc,
etc/init/hw/*.rc, and the rc files they import) the binary's label is looked up in the
built vendor/odm file_contexts. A service is reported when:

  * its binary is missing from the image (unless it is an /system or /apex path), or
  * no file_contexts entry more specific than the catch-all `/(vendor|system/vendor)(/.*)?`
    (or `/(odm|vendor/odm)(/.*)?`) matches the path, so the binary is `vendor_file` and,
    without a `seclabel`, init has no domain to transition to.

Services with an explicit `seclabel` are skipped (init uses that label).
Exit 1 if anything is reported.

    v2-check-service-labels.py --vendor OUT/vendor --odm OUT/odm --system-root COS17_TREES [--report JSON]
"""

import argparse
import json
import re
import sys
from pathlib import Path

CATCH_ALL = re.compile(r'^/\((vendor\|system/vendor|odm\|vendor/odm)\)\(/\.\*\)\?$')


def read_contexts(paths):
    entries = []
    for p in paths:
        if not p.exists():
            continue
        for line in p.read_text(errors='replace').splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            regex, label = parts[0], parts[-1]
            ftype = parts[1] if len(parts) == 3 else None
            if ftype not in (None, '--'):
                continue
            try:
                entries.append((regex, re.compile('^' + regex + '$'), label))
            except re.error:
                continue
    return entries


def label_for(path, entries):
    """Return (label, specific) using the last specific match (file_contexts order is
    not specificity order, so report every specific match and take the last)."""
    specific = [(r, l) for r, rx, l in entries if rx.match(path) and not CATCH_ALL.match(r)]
    if specific:
        return specific[-1][1], True
    generic = [l for r, rx, l in entries if rx.match(path)]
    return (generic[-1] if generic else None), False


def services(rc_files):
    out = []
    for rc in rc_files:
        cur = None
        for raw in rc.read_text(errors='replace').splitlines():
            line = raw.strip()
            if line.startswith('service '):
                parts = line.split()
                if len(parts) >= 3:
                    cur = {'name': parts[1], 'path': parts[2], 'rc': rc.name, 'seclabel': None}
                    out.append(cur)
                continue
            if line.startswith('on ') or line.startswith('import '):
                cur = None
                continue
            if cur and line.startswith('seclabel '):
                cur['seclabel'] = line.split()[1]
    return out


def check(vendor, odm, extra_contexts=()):
    rc_files = []
    for root in (vendor, odm):
        if root and root.exists():
            rc_files += sorted((root / 'etc/init').glob('*.rc'))
            rc_files += sorted((root / 'etc/init/hw').glob('*.rc'))
    entries = read_contexts(list(extra_contexts) +
                            [vendor / 'etc/selinux/vendor_file_contexts',
                             odm / 'etc/selinux/odm_file_contexts' if odm else Path('/nonexistent')])
    problems = []
    checked = 0
    for svc in services(rc_files):
        path = svc['path']
        # /system/vendor is a symlink to /vendor on every Treble device.
        if path.startswith('/system/vendor/'):
            path = path[len('/system'):]
        if not (path.startswith('/vendor/') or path.startswith('/odm/')):
            continue
        checked += 1
        root = vendor if path.startswith('/vendor/') else odm
        rel = path.split('/', 2)[2]
        exists = (root / rel).exists() or (root / rel).is_symlink()
        if not exists:
            problems.append({**svc, 'problem': 'binary not in image'})
            continue
        if svc['seclabel']:
            continue
        label, specific = label_for(path, entries)
        if not specific:
            problems.append({**svc, 'problem': f'no specific file_contexts entry (label {label})'})
    return checked, problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--vendor', type=Path, required=True)
    ap.add_argument('--odm', type=Path)
    ap.add_argument('--system-root', type=Path,
                    help='tree with system/system, system_ext, product: their file_contexts also label /vendor paths')
    ap.add_argument('--report', type=Path)
    args = ap.parse_args(argv)
    extra = []
    if args.system_root:
        r = args.system_root
        extra = [r / 'system/system/etc/selinux/plat_file_contexts',
                 r / 'system_ext/etc/selinux/system_ext_file_contexts',
                 r / 'product/etc/selinux/product_file_contexts']
        missing = [str(p) for p in extra if not p.exists()]
        if missing:
            raise SystemExit(f'missing: {missing}')
    checked, problems = check(args.vendor, args.odm, extra)
    for p in problems:
        print(f"{p['rc']}: service {p['name']} {p['path']}: {p['problem']}")
    print(f'{checked} vendor/odm services checked, {len(problems)} problems')
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps({'checked': checked, 'problems': problems}, indent=1) + '\n')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
