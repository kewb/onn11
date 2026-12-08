#!/usr/bin/env python3
"""Compare the V2 built vendor SELinux policy with the onn. 049 vendor policy.

The V2 vendor is mostly 049 blobs, labelled and confined by policy built from source
(device/qcom/sepolicy_vndr/sm6225 + the device directories). Under enforcing, every 049
blob needs the same label and the same domain rules it had on 049. Checks:

  version     the built vendor/etc/selinux/plat_sepolicy_vers.txt has a mapping cil in every
              system-side partition (--system-root: system, system_ext, product). 049
              declares 33.0; the A16 tree builds 202504, which ColorOS 17 maps.
  permissive  no typepermissive in the built vendor cil (SELinux stays enforcing), except
              the known userdebug test domains (KNOWN_TEST_PERMISSIVE)
  types       types declared by 049's vendor cil and not by the built one
  labels      for every file shipped in both trees: the 049 label vs the V2 label
  contexts    hwservice/service/property names 049 labels that V2 does not (or labels
              differently)
  genfscon    genfscon (sysfs/proc/...) paths 049's vendor and odm policy label that no V2
              policy (vendor, odm, or the system-side cils) labels. Board sysfs nodes
              (power_supply, typec) live here; missing ones fail the check.

Labels are computed, not read from images. /vendor and /odm are read-only and never
relabelled on the device, so a file's label is what its build's file_contexts gave it.
Matching follows libselinux label_file: exact specs (no regex metacharacters) win over
regex specs; among regex specs the last match in file order wins; a file-type field other
than '--' (regular file) or none does not apply to regular files.

Host-only. Exit 1 if version, permissive or genfscon fails (an unexpected permissive domain); the
gaps are reported for review.
"""
import argparse
import json
import re
import sys
from pathlib import Path

META = re.compile(r'[.^$?*+|\[({\\]')

# Permissive domains from Qualcomm's vendor/test policy, which SEPolicy.mk adds on userdebug
# and eng only. None is reachable in V2: no testscripts or debugutils binary is shipped and
# no pdt/cta/logkit/aontest app is installed. The directories also hold the diag policy 049
# ships, so they are not filtered out (device README open item 8). Any other permissive
# domain fails the check.
KNOWN_TEST_PERMISSIVE = frozenset({
    'vendor_pdt_app', 'vendor-qti-testscripts', 'aoncameraservice_app',
    'vendor_hal_debugutils_default', 'vendor_cta_app', 'vendor_logkit_app'})


def read_contexts(paths):
    """file_contexts lines -> [(regex, is_exact, label)] for regular files, in file order."""
    specs = []
    for p in paths:
        for line in Path(p).read_text(errors='replace').splitlines():
            line = line.split('#', 1)[0].strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) == 3:
                path, ftype, label = parts
                if ftype != '--':
                    continue
            elif len(parts) == 2:
                path, label = parts
            else:
                continue
            exact = not META.search(path.replace('\\.', ''))
            try:
                rx = re.compile(r'\A(?:' + path + r')\Z')
            except re.error:
                continue
            specs.append((rx, exact, label))
    return specs


def label_of(path, specs):
    for rx, exact, label in specs:
        if exact and rx.match(path):
            return label
    for rx, exact, label in reversed(specs):
        if not exact and rx.match(path):
            return label
    return None


def files_under(root, mount):
    """Regular files under root, as absolute device paths below mount ('/vendor')."""
    root = Path(root)
    return {f'{mount}/{p.relative_to(root)}' for p in root.rglob('*') if p.is_file() and not p.is_symlink()}


def cil_types(path):
    return set(re.findall(r'^\(type ([^\s)]+)\)', Path(path).read_text(errors='replace'), re.M))


def cil_permissive(path):
    return re.findall(r'^\(typepermissive ([^\s)]+)\)', Path(path).read_text(errors='replace'), re.M)


GENFSCON = re.compile(r'^\(genfscon (\S+) "?([^"\s]+)"? \(\S+ \S+ (\S+)', re.M)


def cil_genfscon(paths):
    """(fs, path) -> type for every genfscon in the given cil files that exist."""
    out = {}
    for p in paths:
        p = Path(p)
        if p.is_file():
            for fs, path, t in GENFSCON.findall(p.read_text(errors='replace')):
                out[(fs, path)] = t
    return out


def compare_genfscon(old, new):
    """Entries of old that new lacks, and entries labelled differently."""
    missing = sorted(f'{fs} {path} {t}' for (fs, path), t in old.items() if (fs, path) not in new)
    relabelled = sorted(f'{fs} {path}: {t} -> {new[(fs, path)]}'
                        for (fs, path), t in old.items() if (fs, path) in new and new[(fs, path)] != t)
    return missing, relabelled


def genfscon_conflicts(device, system):
    """Paths the device (vendor/odm) policy labels differently from the system side.
    secilc refuses to link such a pair ("Found conflicting genfscon rules")."""
    return sorted(f'{fs} {path}: system {system[(fs, path)]}, device {t}'
                  for (fs, path), t in device.items() if (fs, path) in system and system[(fs, path)] != t)


def read_named_contexts(paths):
    """service/hwservice/property contexts -> {name: label} (property type fields ignored)."""
    out = {}
    for p in paths:
        if not Path(p).is_file():
            continue
        for line in Path(p).read_text(errors='replace').splitlines():
            line = line.split('#', 1)[0].strip()
            parts = line.split()
            if len(parts) >= 2:
                out[parts[0]] = parts[1]
    return out


def strip_label(label):
    return label.split(':')[2] if label and label.count(':') >= 3 else label


def compare_labels(old_files, new_files, old_specs, new_specs):
    rows = []
    for f in sorted(old_files & new_files):
        a, b = strip_label(label_of(f, old_specs)), strip_label(label_of(f, new_specs))
        if a != b:
            rows.append((f, a, b))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--old-vendor', required=True, help='extracted 049 vendor root')
    ap.add_argument('--old-odm', required=True, help='extracted 049 odm root')
    ap.add_argument('--new-vendor', required=True, help='built PRODUCT_OUT/vendor')
    ap.add_argument('--new-odm', required=True, help='built PRODUCT_OUT/odm')
    ap.add_argument('--plat-contexts', required=True,
                    help='plat file_contexts (applied to both sides: its /vendor rules are generic)')
    ap.add_argument('--new-contexts', action='append', default=[],
                    help='extra built file_contexts (odm), after the built vendor one')
    ap.add_argument('--system-root', required=True,
                    help='extracted system-side trees (system/system, system_ext, product below it)')
    ap.add_argument('--report', help='write the full JSON report here')
    args = ap.parse_args(argv)

    ov, nv = Path(args.old_vendor) / 'etc/selinux', Path(args.new_vendor) / 'etc/selinux'
    r = {}
    r['version'] = {'049': (ov / 'plat_sepolicy_vers.txt').read_text().strip(),
                    'v2': (nv / 'plat_sepolicy_vers.txt').read_text().strip()}
    sr = Path(args.system_root)
    r['mappings'] = {part: (sr / part / 'etc/selinux/mapping' / f"{r['version']['v2']}.cil").is_file()
                     for part in ('system/system', 'system_ext', 'product')}
    r['permissive'] = cil_permissive(nv / 'vendor_sepolicy.cil')
    t_old, t_new = cil_types(ov / 'vendor_sepolicy.cil'), cil_types(nv / 'vendor_sepolicy.cil')
    r['types_only_049'] = sorted(t_old - t_new)
    r['types_only_v2'] = sorted(t_new - t_old)

    old_specs = read_contexts([args.plat_contexts, ov / 'vendor_file_contexts'])
    new_specs = read_contexts([args.plat_contexts, nv / 'vendor_file_contexts', *args.new_contexts])
    old_files = files_under(args.old_vendor, '/vendor') | files_under(args.old_odm, '/odm')
    new_files = files_under(args.new_vendor, '/vendor') | files_under(args.new_odm, '/odm')
    r['labels'] = [{'path': f, '049': a, 'v2': b} for f, a, b in compare_labels(old_files, new_files, old_specs, new_specs)]
    r['labelled_files_compared'] = len(old_files & new_files)

    r['contexts'] = {}
    for kind in ('hwservice', 'service', 'property'):
        old = read_named_contexts([ov / f'vendor_{kind}_contexts'] + ([ov / 'vndservice_contexts'] if kind == 'service' else []))
        new = read_named_contexts([nv / f'vendor_{kind}_contexts'] + ([nv / 'vndservice_contexts'] if kind == 'service' else []))
        r['contexts'][kind] = {
            'missing': sorted(k for k in old if k not in new),
            'relabelled': sorted(f'{k}: {old[k]} -> {new[k]}' for k in old if k in new and old[k] != new[k]),
        }

    g_old = cil_genfscon([ov / 'vendor_sepolicy.cil', Path(args.old_odm) / 'etc/selinux/odm_sepolicy.cil'])
    g_dev = cil_genfscon([nv / 'vendor_sepolicy.cil', Path(args.new_odm) / 'etc/selinux/odm_sepolicy.cil'])
    # The system side also labels through plat_sepolicy_genfs_<vendor version>.cil (newer
    # platform genfs labels, e.g. /power/mem_sleep), which init links with the vendor policy.
    g_sys = cil_genfscon([sr / 'system/system/etc/selinux/plat_sepolicy.cil',
                          sr / f"system/system/etc/selinux/plat_sepolicy_genfs_{r['version']['v2']}.cil",
                          sr / 'system_ext/etc/selinux/system_ext_sepolicy.cil',
                          sr / 'product/etc/selinux/product_sepolicy.cil'])
    g_new = {**g_sys, **g_dev}
    missing, relabelled = compare_genfscon(g_old, g_new)
    conflicts = genfscon_conflicts(g_dev, g_sys)
    r['genfscon'] = {'missing': missing, 'relabelled': relabelled, 'conflicts': conflicts}

    if args.report:
        Path(args.report).write_text(json.dumps(r, indent=2) + '\n')
    ok_version = all(r['mappings'].values())
    print(f"version: 049 {r['version']['049']}, v2 {r['version']['v2']}; system-side mappings "
          f"{r['mappings']}  {'OK' if ok_version else 'MISSING'}")
    unexpected = sorted(set(r['permissive']) - KNOWN_TEST_PERMISSIVE)
    print(f"permissive domains in v2: {len(r['permissive'])} "
          f"({len(r['permissive']) - len(unexpected)} known userdebug test domains); unexpected: {unexpected}")
    print(f"types only in 049: {len(r['types_only_049'])}; only in v2: {len(r['types_only_v2'])}")
    print(f"labels: {len(r['labels'])} of {r['labelled_files_compared']} shared files differ")
    for kind, d in r['contexts'].items():
        print(f"{kind} contexts: {len(d['missing'])} missing in v2, {len(d['relabelled'])} relabelled")
    print(f"genfscon: {len(missing)} of 049's {len(g_old)} missing in v2  {'OK' if not missing else 'FAIL'}; "
          f"{len(relabelled)} relabelled")
    for m in missing:
        print(f'  missing genfscon {m}')
    print(f"genfscon conflicts (device vs system side): {len(conflicts)}  {'OK' if not conflicts else 'FAIL'}")
    for c in conflicts:
        print(f'  conflict {c}')
    return 0 if ok_version and not unexpected and not missing and not conflicts else 1


if __name__ == '__main__':
    sys.exit(main())
