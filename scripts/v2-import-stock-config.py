#!/usr/bin/env python3
"""Import onn. 049 text configuration into the V2 device tree, reproducibly.

The V2 (source-built vendor) tree starts from onn.'s own init scripts, fstabs and
HAL configuration, not from the reference device's. This tool copies a fixed list
of text files from extracted stock trees into the device tree and records the
SHA-256 of each source in `stock-config.sha256`.

Re-running is safe:
  * a destination that still matches its recorded source hash is refreshed;
  * a destination that was edited in the tree (differs from the recorded hash)
    is left alone and reported, unless --force is given;
  * a source missing from the stock tree is an error.

Only text files are imported: executables and libraries go through
proprietary-files.txt instead.
"""

import argparse
import hashlib
import shutil
import sys
from pathlib import Path

# (stock root key, path inside that root, destination inside the device tree)
IMPORTS = [
    # init
    ('vendor', 'etc/init/hw/init.qcom.rc', 'rootdir/etc/init.qcom.rc'),
    ('vendor', 'etc/init/hw/init.qcom.usb.rc', 'rootdir/etc/init.qcom.usb.rc'),
    ('vendor', 'etc/init/hw/init.qti.kernel.rc', 'rootdir/etc/init.qti.kernel.rc'),
    ('vendor', 'etc/init/hw/init.qti.ufs.rc', 'rootdir/etc/init.qti.ufs.rc'),
    ('vendor', 'etc/init/hw/init.target.rc', 'rootdir/etc/init.target.rc'),
    ('vendor', 'etc/ueventd.rc', 'rootdir/etc/ueventd.qcom.rc'),
    ('vendor_ramdisk', 'first_stage_ramdisk/fstab.default', 'rootdir/etc/fstab.default'),
    ('vendor_ramdisk', 'first_stage_ramdisk/fstab.emmc', 'rootdir/etc/fstab.emmc'),
] + [
    ('vendor', f'bin/{n}', f'rootdir/bin/{n}') for n in (
        'init.class_main.sh', 'init.kernel.post_boot-bengal.sh', 'init.kernel.post_boot.sh',
        'init.qcom.class_core.sh', 'init.qcom.early_boot.sh', 'init.qcom.post_boot.sh',
        'init.qcom.sensors.sh', 'init.qcom.sh', 'init.qcom.usb.sh', 'init.qti.chg_policy.sh',
        'init.qti.dcvs.sh', 'init.qti.display_boot.sh', 'init.qti.early_init.sh', 'init.qti.kernel.sh',
        'init.qti.media.sh', 'init.qti.write.sh', 'system_dlkm_modprobe.sh', 'vendor_modprobe.sh',
    )
] + [
    # media
    ('vendor', f'etc/{n}', f'configs/media/{n}') for n in (
        'media_codecs.xml', 'media_codecs_c2_audio.xml', 'media_codecs_vendor_audio.xml',
        'media_codecs_khaje_v0.xml', 'media_codecs_performance_khaje_v0.xml',
        'media_profiles.xml', 'media_profiles_V1_0.xml', 'media_profiles_khaje_v0.xml',
    )
] + [
    # audio
    ('vendor', f'etc/{n}', f'configs/audio/{n}') for n in (
        'audio_policy_configuration.xml', 'audio_policy_volumes.xml', 'card-defs.xml',
        'mixer_paths_bengal_idp.xml', 'resourcemanager_bengal_idp.xml', 'usecaseKvManager.xml',
    )
] + [
    # perf, thermal
    ('vendor', 'etc/msm_irqbalance.conf', 'configs/perf/msm_irqbalance.conf'),
    ('vendor', 'etc/perf/perfboostsconfig.xml', 'configs/perf/perfboostsconfig.xml'),
    ('vendor', 'etc/perf/perfconfigstore.xml', 'configs/perf/perfconfigstore.xml'),
    ('vendor', 'etc/powerhint.xml', 'configs/perf/powerhint.xml'),
    ('vendor', 'etc/thermal-engine.conf', 'configs/thermal/thermal-engine.conf'),
    # wifi
    ('vendor', 'etc/wifi/WCNSS_qcom_cfg.ini', 'configs/wifi/WCNSS_qcom_cfg.ini'),
    ('vendor', 'etc/wifi/p2p_supplicant_overlay.conf', 'configs/wifi/p2p_supplicant_overlay.conf'),
    ('vendor', 'etc/wifi/wpa_supplicant_overlay.conf', 'configs/wifi/wpa_supplicant_overlay.conf'),
    ('vendor', 'etc/wifi/icm.conf', 'configs/wifi/icm.conf'),
    # vintf: reference only, never installed as is (the build generates the real manifest)
    ('vendor', 'etc/vintf/manifest.xml', 'configs/vintf/stock-049-manifest.xml'),
]

MANIFEST = 'stock-config.sha256'


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def load_manifest(path):
    recorded = {}
    if path.exists():
        for line in path.read_text().splitlines():
            digest, _, dest = line.partition('  ')
            if dest:
                recorded[dest] = digest
    return recorded


def run(roots, tree, force=False, dry_run=False, imports=IMPORTS):
    tree = Path(tree)
    recorded = load_manifest(tree / MANIFEST)
    result = {'copied': [], 'unchanged': [], 'kept-edited': [], 'missing': []}
    new_manifest = {}
    for key, rel, dest_rel in imports:
        src = Path(roots[key]) / rel
        if not src.is_file():
            result['missing'].append(f'{key}:{rel}')
            continue
        src_hash = sha256(src)
        dest = tree / dest_rel
        if dest.exists():
            dest_hash = sha256(dest)
            if dest_hash == src_hash:
                result['unchanged'].append(dest_rel)
                new_manifest[dest_rel] = src_hash
                continue
            if dest_hash != recorded.get(dest_rel) and not force:
                # edited inside the tree: keep the edit, keep the old record
                result['kept-edited'].append(dest_rel)
                new_manifest[dest_rel] = recorded.get(dest_rel, src_hash)
                continue
        if not dry_run:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
        result['copied'].append(dest_rel)
        new_manifest[dest_rel] = src_hash
    if result['missing']:
        return result, False
    if not dry_run:
        (tree / MANIFEST).write_text(''.join(f'{h}  {d}\n' for d, h in sorted(new_manifest.items())))
    return result, True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--vendor', required=True, help='extracted stock vendor root')
    ap.add_argument('--vendor-ramdisk', required=True, help='extracted stock vendor_boot ramdisk root')
    ap.add_argument('--tree', required=True, help='device tree directory')
    ap.add_argument('--force', action='store_true', help='overwrite files edited in the tree')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args(argv)
    result, ok = run({'vendor': args.vendor, 'vendor_ramdisk': args.vendor_ramdisk}, args.tree, args.force, args.dry_run)
    for k, v in result.items():
        print(f'{k}: {len(v)}')
        for item in v if k in ('kept-edited', 'missing') else []:
            print(f'  {item}')
    if not ok:
        print('error: stock files missing; nothing recorded', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
