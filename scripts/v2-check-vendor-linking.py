#!/usr/bin/env python3
"""Check that every V2 vendor/odm ELF can link against the ColorOS 17 system (host-only).

The V2 vendor is VNDK-less: the A16 build sets no ro.vndk.version, so linkerconfig on the
system side gives the vendor namespace no com.android.vndk.v* apex. (049 set 33, and the
running port adds com.android.vndk.v33 to system_ext for it.) Every DT_NEEDED of a vendor
or odm ELF must then be:

  * a library shipped in the built vendor or odm trees: lib64, any directory below it,
    or the ELF's own directory; or
  * an LLNDK library of the running system (system/etc/llndk.libraries.txt of ColorOS 17).

This is stricter than the blob closure check, which counts VNDK v33 libraries as present.
Exit 1 on any unresolved library, or if the built vendor declares a VNDK version that the
system side has no apex for.
"""
import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('closure', HERE / 'v2-check-blob-closure.py')
closure = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(closure)


def read_prop(path, key):
    if not Path(path).is_file():
        return None
    m = re.search(rf'^{re.escape(key)}=(.*)$', Path(path).read_text(errors='replace'), re.M)
    return m.group(1).strip() if m else None


def provided(trees):
    """{library name: [paths]} for every .so under the trees' lib64 directories."""
    out = {}
    for mount, root in trees.items():
        lib = Path(root) / 'lib64'
        if lib.is_dir():
            for f in lib.rglob('*.so'):
                out.setdefault(f.name, []).append(f'{mount}/{f.relative_to(root)}')
    return out


def check(trees, llndk, needed_fn=closure.needed):
    """trees: {'/vendor': root, '/odm': root} -> {'checked': n, 'unresolved': {lib: [elf]}}."""
    libs = provided(trees)
    result = {'checked': 0, 'unresolved': {}}
    for mount, root in trees.items():
        root = Path(root)
        for f in sorted(root.rglob('*')):
            if not f.is_file() or f.is_symlink():
                continue
            deps = needed_fn(f)
            if deps is None:
                continue
            result['checked'] += 1
            for lib in deps:
                if lib in llndk or lib in libs or (f.parent / lib).is_file():
                    continue
                result['unresolved'].setdefault(lib, []).append(f'{mount}/{f.relative_to(root)}')
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--vendor', required=True, help='built PRODUCT_OUT/vendor')
    ap.add_argument('--odm', required=True, help='built PRODUCT_OUT/odm')
    ap.add_argument('--system-root', required=True,
                    help='extracted system-side trees (system/system and system_ext below it)')
    ap.add_argument('--vndk-apexes', nargs='*', default=[],
                    help='com.android.vndk.v* apexes the running system side carries (e.g. v33)')
    ap.add_argument('--report', type=Path)
    args = ap.parse_args(argv)

    sr = Path(args.system_root)
    llndk = set((sr / 'system/system/etc/llndk.libraries.txt').read_text().split())
    vndk = read_prop(Path(args.vendor) / 'build.prop', 'ro.vndk.version')
    ok_vndk = vndk is None or f'v{vndk}' in args.vndk_apexes
    r = check({'/vendor': args.vendor, '/odm': args.odm}, llndk)
    r['ro.vndk.version'] = vndk
    r['llndk'] = sorted(llndk)
    if args.report:
        args.report.write_text(json.dumps(r, indent=2) + '\n')
    print(f'ro.vndk.version: {vndk or "unset (VNDK-less vendor)"}  {"OK" if ok_vndk else "NO MATCHING APEX"}')
    print(f'ELFs checked: {r["checked"]}; LLNDK libraries: {len(llndk)}')
    print(f'unresolved libraries: {len(r["unresolved"])}')
    for lib, users in sorted(r['unresolved'].items()):
        print(f'  {lib}: {len(users)} users, e.g. {users[:3]}')
    return 0 if ok_vndk and not r['unresolved'] else 1


if __name__ == '__main__':
    sys.exit(main())
