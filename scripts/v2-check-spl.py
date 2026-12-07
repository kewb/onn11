#!/usr/bin/env python3
"""Refuse security patch levels below the device's anti-rollback floors.

KeyMint on this device is bound to boot SPL 2026-09-05 (the running GKI) and vendor SPL
2025-05-05 (onn. 049). An image below either floor makes KeyMint refuse its keys, which
loses the lock-screen credential binding and all app keystore keys. Checks:

  --board BoardConfig.mk     BOOT_SECURITY_PATCH and VENDOR_SECURITY_PATCH
  --boot-img boot.img        AVB property com.android.build.boot.security_patch (day level,
                             what the bootloader passes to KeyMint) and, as a secondary
                             check, os_patch_level in the header (year-month only; unset on GKI
                             images, which is reported, not failed). An image without the AVB
                             property fails: the header alone cannot show the day.
A value above a floor passes with a warning: KeyMint ratchets up, so it becomes the new floor.
  --vendor-avb-img IMG       AVB property com.android.build.vendor.security_patch
                             (the vendor.img footer, or the top-level vbmeta; not vendor_boot)
  --vendor-prop build.prop   ro.vendor.build.security_patch

avbtool is taken from $AVBTOOL, else from PATH.

Exit 1 on any value below its floor or missing.
"""

import argparse
import os
import re
import subprocess
import struct
import sys
from pathlib import Path

BOOT_FLOOR = '2026-09-05'
VENDOR_FLOOR = '2025-05-05'


def board_values(text):
    vals = {}
    for key in ('BOOT_SECURITY_PATCH', 'VENDOR_SECURITY_PATCH'):
        m = re.search(rf'^\s*{key}\s*:?=\s*(\S+)', text, re.M)
        vals[key] = m.group(1) if m else None
    return vals


def boot_img_patch_level(data):
    """'YYYY-MM' from a boot image header (v0-v4), or None."""
    if data[:8] != b'ANDROID!':
        raise ValueError('not an Android boot image')
    version = struct.unpack_from('<I', data, 40)[0]
    # v3/v4: os_version at offset 16; v0-v2: offset 44
    os_version = struct.unpack_from('<I', data, 16 if version >= 3 else 44)[0]
    level = os_version & 0x7ff
    if level == 0:
        return None
    return f'{2000 + (level >> 4):04d}-{level & 0xf:02d}'


def avb_props(info_text):
    """{name: value} from `avbtool info_image` output."""
    return dict(re.findall(r"Prop: (\S+) -> '([^']*)'", info_text))


def avb_info(image):
    tool = os.environ.get('AVBTOOL', 'avbtool')
    p = subprocess.run([tool, 'info_image', '--image', str(image)], capture_output=True, text=True)
    return p.stdout if p.returncode == 0 else ''


def prop_value(text, key):
    m = re.search(rf'^{re.escape(key)}=(.*)$', text, re.M)
    return m.group(1).strip() if m else None


def at_least(value, floor):
    """Compare ISO dates; a YYYY-MM value is compared at month granularity."""
    if not value or not re.fullmatch(r'\d{4}-\d{2}(-\d{2})?', value):
        return False
    return value >= floor[:len(value)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--board')
    ap.add_argument('--boot-img')
    ap.add_argument('--vendor-avb-img')
    ap.add_argument('--vendor-prop')
    args = ap.parse_args(argv)
    checks = []
    if args.board:
        v = board_values(Path(args.board).read_text())
        checks.append(('BoardConfig BOOT_SECURITY_PATCH', v['BOOT_SECURITY_PATCH'], BOOT_FLOOR))
        checks.append(('BoardConfig VENDOR_SECURITY_PATCH', v['VENDOR_SECURITY_PATCH'], VENDOR_FLOOR))
    if args.boot_img:
        props = avb_props(avb_info(args.boot_img))
        checks.append(('boot.img AVB com.android.build.boot.security_patch',
                       props.get('com.android.build.boot.security_patch'), BOOT_FLOOR))
        header = boot_img_patch_level(Path(args.boot_img).read_bytes())
        if header is None:
            print('  info  boot.img header os_patch_level unset (normal for GKI boot images; AVB property decides)')
        else:
            checks.append(('boot.img header os_patch_level', header, BOOT_FLOOR))
    if args.vendor_avb_img:
        props = avb_props(avb_info(args.vendor_avb_img))
        checks.append(('vendor AVB com.android.build.vendor.security_patch',
                       props.get('com.android.build.vendor.security_patch'), VENDOR_FLOOR))
    if args.vendor_prop:
        checks.append(('vendor ro.vendor.build.security_patch',
                       prop_value(Path(args.vendor_prop).read_text(), 'ro.vendor.build.security_patch'), VENDOR_FLOOR))
    if not checks:
        ap.error('nothing to check')
    ok = True
    for name, value, floor in checks:
        good = at_least(value, floor)
        ok &= good
        print(f"  {'PASS' if good else 'FAIL'}  {name}: {value} (floor {floor})")
        if good and len(value) == len(floor) and value > floor:
            print(f'  WARN  {name}: flashing this raises the KeyMint floor to {value} for good; '
                  f'every later image must then be >= {value}')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
