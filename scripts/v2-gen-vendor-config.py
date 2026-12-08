#!/usr/bin/env python3
"""Generate the V2 tree's vendor.prop, odm.prop and VINTF manifest from onn. 049 stock.

Stock files are inputs, not templates to copy: the build system writes identity,
ABI, API-level, SPL and A/B properties itself, and the device manifest must list
only HALs that the V2 vendor actually provides. Every dropped property and HAL is
dropped by a named rule, so the output can be regenerated when stock changes.

  v2-gen-vendor-config.py --stock-vendor-prop .../vendor/build.prop \
      --stock-odm-prop .../odm/etc/build.prop \
      --stock-manifest .../vendor/etc/vintf/manifest.xml --tree device/boe/onn11TabletPro
"""

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

# Properties the build generates or the V2 makefiles set: never copied from stock.
PROP_DROP = [
    (r'^ro\.product\.(vendor|odm)\.(brand|device|manufacturer|model|name)$', 'identity: set by product makefile'),
    (r'^ro\.(vendor|odm)\.product\.cpu\.abilist', 'ABI list: generated (64-bit only)'),
    (r'^ro\.(vendor|odm)\.build\.', 'build metadata: generated'),
    (r'^ro\.vndk\.version$', 'generated from BOARD_VNDK_VERSION'),
    (r'^ro\.bionic\.', 'generated from TARGET_ARCH'),
    (r'^persist\.sys\.dalvik\.vm\.lib\.2$', 'generated'),
    (r'^dalvik\.vm\.isa\.', 'generated from TARGET_ARCH'),
    (r'^dalvik\.vm\.heap', 'set by dalvik heap config in device.mk'),
    (r'^ro\.(product\.first_api_level|board\.first_api_level|board\.api_level)$', 'generated from shipping API levels'),
    (r'^ro\.product\.board$|^ro\.board\.platform$', 'generated from TARGET_BOARD_PLATFORM'),
    (r'^ro\.(build\.ab_update|virtual_ab\.|boot\.dynamic_partitions$)', 'generated from A/B and VAB config'),
    (r'^ro\.zygote$', 'generated: core_64_bit_only'),
    (r'^ro\.hwui\.use_vulkan$', 'empty in stock'),
    (r'^(persist\.vendor\.radio\.|persist\.radio\.|persist\.vendor\.rcs\.|persist\.vendor\.dpm\.)', 'telephony: Wi-Fi-only tablet'),
    (r'^ro\.(carrier|com\.android\.dataroaming)$|^keyguard\.no_require_sim$', 'telephony: Wi-Fi-only tablet'),
    (r'^vendor\.usb\.(rndis|rmnet|dpl|qdss|diag)\.', 'modem USB functions: not used'),
    (r'^ro\.config\.(ringtone|notification_sound|alarm_alert)$', 'product sounds: set by ROM'),
    (r'^ro\.adb\.secure$|^ro\.oem_unlock_supported$', 'set by build type'),
    (r'^debug\.(sf|egl)\.hw=?$', 'legacy GPU-composition switch'),
    # No vendor property context: vendor_init may not set these, so init drops them with a
    # denial (V2 attempt 3). The BT offload cap is kept as persist.vendor.qcom.bluetooth.*.
    (r'^(persist\.backup\.ntpServer|ro\.qc\.sdk\.audio\.(ssr|fluencetype)|persist\.audio\.fluence\.'
     r'|persist\.demo\.hdmirotationlock|persist\.vendor\.bt\.a2dp_offload_cap$)', 'not settable by vendor_init'),
]

# HALs in the stock manifest that the V2 vendor does not provide.
# Rule: a HAL is dropped only together with its server. hwservicemanager refuses to register
# an undeclared instance, so dropping the declaration of a HAL whose service is still shipped
# breaks that service. scripts/v2-check-vintf-servers.py enforces this (v2-regen.sh).
# Kept on purpose, because shipped services register them (docs/vintf-audit.md section 7):
#   com.dsi.ant (Bluetooth HAL), vendor.qti.data.factory, vendor.qti.hardware.data.latency,
#   vendor.qti.hardware.mwqemadapter (all three by cnd, kept for Wi-Fi CNE/WQE).
HAL_DROP = {
    'android.hardware.media.omx': 'OMX disabled (Codec2 only)',
    'android.hardware.renderscript': 'deprecated; not in current framework matrices',
    'android.hardware.drm': 'only the WFD HDCP instance (wfdhdcp) is here: WFD not shipped',
    'com.qualcomm.qti.dpm.api': 'telephony data policy',
    'com.qualcomm.qti.imscmservice': 'IMS: Wi-Fi-only tablet',
    'com.qualcomm.qti.uceservice': 'IMS: Wi-Fi-only tablet',
    'vendor.qti.hardware.dpmservice': 'telephony data policy',
    'vendor.qti.ims.callinfo': 'IMS: Wi-Fi-only tablet',
    'vendor.qti.ims.factory': 'IMS: Wi-Fi-only tablet',
    'vendor.qti.esepowermanager': 'no eSE (blob-decisions drop)',
    'vendor.qti.hardware.soter': 'WeChat SOTER, no fingerprint sensor (service dropped in blob-decisions)',
    'vendor.qti.hardware.wifi.wifilearner': 'no provider in proprietary-files',
    'vendor.qti.hardware.wifidisplaysession': 'no provider in proprietary-files',
}


def gen_props(text, extra_drop=()):
    """Return (lines kept, [(prop, reason)] dropped). Later duplicates win, as in init."""
    rules = [(re.compile(r), why) for r, why in list(PROP_DROP) + list(extra_drop)]
    kept, dropped = {}, []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or line.startswith('import ') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        reason = next((why for rx, why in rules if rx.search(key) or rx.search(line)), None)
        if reason:
            dropped.append((key, reason))
            continue
        kept.pop(key, None)
        kept[key] = value
    return [f'{k}={v}' for k, v in kept.items()], dropped


def gen_manifest(xml_text, target_level='7', hal_drop=HAL_DROP):
    root = ET.fromstring(xml_text)
    if root.get('type') != 'device':
        raise ValueError('not a device manifest')
    if root.get('target-level') != target_level:
        raise ValueError(f"stock target-level {root.get('target-level')} != {target_level}: refusing to change FCM level")
    dropped = []
    for hal in list(root.findall('hal')):
        name = hal.findtext('name')
        if name in hal_drop:
            root.remove(hal)
            dropped.append((name, hal_drop[name]))
    # 049 declares <sepolicy><version>33.0</version>. V2's vendor policy is compiled at the
    # tree's BOARD_SEPOLICY_VERS (202504 in the A16 tree, not overridable); assemble_vintf
    # fills the element from it, so the manifest always states the version actually built.
    for sp in root.findall('sepolicy'):
        root.remove(sp)
    ET.indent(root, space='    ')
    return ET.tostring(root, encoding='unicode') + '\n', dropped


HEADER = '# Generated by scripts/v2-gen-vendor-config.py from onn. 049 {src}. Do not edit by hand.\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--stock-vendor-prop', required=True)
    ap.add_argument('--stock-odm-prop', required=True)
    ap.add_argument('--stock-manifest', required=True)
    ap.add_argument('--tree', required=True)
    args = ap.parse_args(argv)
    tree = Path(args.tree)
    report = []
    for src, dest in ((args.stock_vendor_prop, 'configs/properties/vendor.prop'),
                      (args.stock_odm_prop, 'configs/properties/odm.prop')):
        kept, dropped = gen_props(Path(src).read_text())
        out = tree / dest
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(HEADER.format(src=Path(src).name) + '\n'.join(kept) + '\n')
        report.append(f'{dest}: {len(kept)} kept, {len(dropped)} dropped')
    xml, dropped = gen_manifest(Path(args.stock_manifest).read_text())
    out = tree / 'configs/vintf/manifest.xml'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('<!-- Generated by scripts/v2-gen-vendor-config.py from onn. 049 manifest.xml. -->\n' + xml)
    report.append(f'configs/vintf/manifest.xml: dropped {len(dropped)} HALs: ' + ', '.join(n for n, _ in dropped))
    print('\n'.join(report))
    return 0


if __name__ == '__main__':
    sys.exit(main())
