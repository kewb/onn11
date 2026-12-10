#!/usr/bin/env python3
"""Bake the Magisk module onn11_cos_port into the ColorOS 17 images (host only).

    scripts/bake-release.py OUTDIR [--compat-jar out/compat/onn11compat.jar]

Reads the running system side (out/cos17-vndk, each image hash-checked) and writes rebuilt
my_product, my_stock, product and system_ext images to OUTDIR, plus OUTDIR/baked.list:
the input list for scripts/build-release.sh (unchanged partitions as in the snapshot list).
Every change and the module piece it replaces is listed in port/release/README.md.
"""

import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
FUSE = ROOT / 'tools/erofsfuse-deb/root'
REL = ROOT / 'port/release'
SRC = {
    'my_product': ('out/cos17-vndk/unpacked/my_product_b.img', '1d9b9f6de971332d2f9e85d1285098c19e28e8469d1c1edeeff349045304d148'),
    'my_stock': ('out/cos17-vndk/unpacked/my_stock_b.img', '67dda911fdf60e5a21fd37568ab06b73c47d129268b548564a473f8606fc240b'),
    'product': ('out/cos17-vndk/unpacked/product_b.img', '295637e50c29e1fd8ead09980ac1235b98f1daa26285db0c437dffe0d98bf4c5'),
    'system_ext': ('out/cos17-vndk/system_ext.img', '07b1e2a9aba526d0916fad508247b31aa1d583ce955d6fc63594437fec24c7a8'),
}
# my_product/build.prop: value per key; an existing line is rewritten, a missing key appended.
# From the module's system.prop and the resetprop lines of post-fs-data.sh (comments there).
PROPS = [
    ('ro.sf.lcd_density', '280'),                     # panel ~208 dpi, vendor declares 280; donor 420 = phone layout
    ('dalvik.vm.heapgrowthlimit', '192m'),            # AOSP phone-xhdpi-4096 profile; donor 384m > heapsize
    ('dalvik.vm.heapsize', '512m'),
    ('dalvik.vm.heaptargetutilization', '0.6'),
    ('dalvik.vm.heapmaxfree', '16m'),
    ('ro.mediaserver.64b.enable', 'true'),            # OPLUS mediaserverwrapper else execs absent 32-bit mediaserver
    ('ro.debuggable', '0'),                           # the debug init_boot sets 1 for its logger; run the system as user
    ('persist.oplus.display.vrr', '0'),               # onn. panel: two fixed modes (60/90 Hz), no VRR
    ('persist.oplus.display.ogfr.exclusive', '90'),
    ('dalvik.vm.systemuicompilerfilter', 'speed'),
    ('vendor.perf.dolphin.enable', 'false'),          # Dolphin needs AIDL IPerf; onn. vendor has HIDL perf@2.3 only
    ('persist.sys.saupwk_test', 'true'),              # skips the IOplusProject lookup per power key press (5 s stall)
    ('ro.radio.noril', 'yes'),                        # Wi-Fi only; donor "no" polls IRadioConfig once a second
    ('debug.sf.high_fps_late_sf_phase_offset_ns', '1000000'),
    ('debug.sf.high_fps_late_app_phase_offset_ns', '-4000000'),
    ('debug.sf.high_fps_early_app_phase_offset_ns', '1000000'),
    ('debug.sf.high_fps_early_gl_app_phase_offset_ns', '1000000'),
    ('debug.sf.enable_advanced_sf_phase_offset', '0'),
    ('ro.carrier', 'wifi-only'),                      # with virtualcomm=0 gates QtiImsExtConnector rebinding
    ('persist.vendor.radio.virtualcomm', '0'),
    ('persist.radio.multisim.config', 'ssss'),        # one phone object (no SIM slots)
]


NOTE = ('note     the Magisk module onn11_cos_port is disabled (in Android: adb shell su -c '
        '"touch /data/adb/modules/onn11_cos_port/disable", then adb reboot bootloader); '
        'otherwise its binds, props and a second compat daemon apply on top of the baked images')


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


class Mount:
    def __init__(self, image):
        self.image, self.path = image, Path(tempfile.mkdtemp(prefix='bake-'))

    def __enter__(self):
        env = dict(os.environ, LD_LIBRARY_PATH=str(FUSE / 'lib/x86_64-linux-gnu'))
        subprocess.run([str(FUSE / 'usr/bin/erofsfuse'), str(self.image), str(self.path)],
                       check=True, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            if os.path.ismount(self.path):
                return self.path
            time.sleep(0.1)
        raise RuntimeError(f'erofsfuse did not mount {self.image}')

    def __exit__(self, *exc):
        subprocess.run(['fusermount', '-u', str(self.path)], check=False)
        self.path.rmdir()


def set_props(text):
    lines = text.splitlines()
    for key, value in PROPS:
        pat = re.compile(rf'^{re.escape(key)}=')
        hits = [i for i, l in enumerate(lines) if pat.match(l)]
        if hits:
            for i in hits:
                lines[i] = f'{key}={value}'
        else:
            if not any(l.startswith('# onn11') for l in lines):
                lines += ['', '# onn11: onn. 11 Tablet Pro (port/release, scripts/bake-release.py)']
            lines.append(f'{key}={value}')
    return '\n'.join(lines) + '\n'


def drop_lines(text, needle):
    out = [l for l in text.splitlines(keepends=True) if needle not in l]
    if len(out) == len(text.splitlines(keepends=True)):
        raise SystemExit(f'nothing to drop: {needle}')
    return ''.join(out)


def refresh_rate(text):
    # Settings "High" writes column 1 on a panel whose top mode is 90 Hz; the donor table (for
    # 60/90/120 panels) has 60 Hz there for 1844 of 2150 apps. Column 1 takes the high-mode
    # value (column 4; 120 requests fall back to the 90 Hz max).
    new, n = re.subn(r'rateId="([0-9]+)-([0-9]+)-([0-9]+)-([0-9]+)"', r'rateId="\1-\4-\3-\4"', text)
    if n == 0:
        raise SystemExit('refresh_rate_config.xml: no rateId entries')
    return new


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('outdir', type=Path)
    ap.add_argument('--compat-jar', type=Path, default=ROOT / 'out/compat/onn11compat.jar')
    args = ap.parse_args()
    out = args.outdir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    work = out / 'files'
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    os.chdir(ROOT)

    for name, (path, want) in SRC.items():
        got = sha256(path)
        if got != want:
            raise SystemExit(f'{name}: {path} is {got}, expected {want}')
    if not args.compat_jar.is_file():
        raise SystemExit(f'missing {args.compat_jar} (port/compat/build.sh)')

    def write(rel, text):
        p = work / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    ops = {k: [] for k in SRC}
    # my_product
    with Mount(SRC['my_product'][0]) as m:
        ops['my_product'] += [
            '--replace', f'build.prop={write("my_product/build.prop", set_props((m / "build.prop").read_text()))}',
            '--replace', 'etc/refresh_rate_config.xml=' + str(write(
                'my_product/refresh_rate_config.xml', refresh_rate((m / 'etc/refresh_rate_config.xml').read_text()))),
            # Virtual modem needs the OPLUS communication-center HAL (absent): DmtpClient retried ~40/s.
            '--replace', 'etc/extension/com.oplus.oplus-feature.xml=' + str(write(
                'my_product/oplus-feature.xml',
                drop_lines((m / 'etc/extension/com.oplus.oplus-feature.xml').read_text(), 'oplus.software.radio.virtualmodem'))),
        ]
        # OPLUS camera SDK: on OnePlus devices /my_product/product_overlay is overlaid onto /product
        # early in boot; that mount does not exist here, so OplusCamera failed (NoClassDefFoundError).
        po = m / 'product_overlay'
        cam = work / 'product_overlay'
        shutil.copytree(po, cam)
    for rel in ('framework/com.oplus.camera.unit.sdk.jar', 'framework/com.oplus.camera.unit.sdk.adapter.jar',
                'framework/oat/arm64/com.oplus.camera.unit.sdk.odex', 'framework/oat/arm64/com.oplus.camera.unit.sdk.vdex',
                'framework/oat/arm64/com.oplus.camera.unit.sdk.adapter.odex',
                'framework/oat/arm64/com.oplus.camera.unit.sdk.adapter.vdex',
                'etc/permissions/com.oplus.camera.unit.sdk_product.xml',
                'etc/permissions/oplus_camera_default_grant_permissions_list.xml'):
        ops['product'] += ['--add', f'{rel}={cam / rel}']
    # my_stock: no face HAL; FaceService would wait forever for the virtual face HAL. ColorOS reads
    # /my_stock permissions after AOSP applies <unavailable-feature>, so the OPLUS file itself drops it.
    with Mount(SRC['my_stock'][0]) as m:
        f = 'etc/permissions/com.oplus.android-features.xml'
        ops['my_stock'] += ['--replace', f'{f}=' + str(write(
            'my_stock/android-features.xml', drop_lines((m / f).read_text(), 'name="android.hardware.biometrics.face"')))]
    # system_ext
    with Mount(SRC['system_ext'][0]) as m:
        sel = 'etc/selinux'
        cil = (REL / 'sepolicy/onn11.cil').read_text()
        for f in ('system_ext_sepolicy.cil', 'system_ext_sepolicy_debug.cil'):
            ops['system_ext'] += ['--replace', f'{sel}/{f}=' + str(write(f'system_ext/{f}', (m / sel / f).read_text() + '\n' + cil))]
        for f, extra in (('system_ext_service_contexts', 'sepolicy/service_contexts'),
                         ('system_ext_file_contexts', 'sepolicy/file_contexts')):
            ops['system_ext'] += ['--replace', f'{sel}/{f}=' + str(write(
                f'system_ext/{f}', (m / sel / f).read_text().rstrip('\n') + '\n' + (REL / extra).read_text()))]
        loc = m / 'etc/init/loc_sys_service.rc'
        if 'start loc_sys_service' not in loc.read_text():
            raise SystemExit('loc_sys_service.rc is not the donor file')
    se = REL / 'system_ext'
    ops['system_ext'] += [
        '--replace', f'etc/init/loc_sys_service.rc={se / "etc/init/loc_sys_service.rc"}',
        '--add', f'etc/init/onn11.rc={se / "etc/init/onn11.rc"}',
        '--add', f'bin/onn11_compat={se / "bin/onn11_compat"}:0755:u:object_r:onn11_compat_exec:s0',
        '--add', f'bin/onn11_zram.sh={se / "bin/onn11_zram.sh"}:0755:u:object_r:nandswap_exec:s0',
        '--add', f'framework/onn11compat.jar={args.compat_jar.resolve()}',
        '--add', 'etc/permissions/onn11-unavailable-features.xml='
                 f'{se / "etc/permissions/onn11-unavailable-features.xml"}',
    ]

    results = {}
    for name, extra in ops.items():
        dst = out / f'{name}.img'
        print(f'== {name}: {len(extra) // 2} changes', flush=True)
        subprocess.run([sys.executable, 'scripts/erofs-add-files.py', SRC[name][0], str(dst)] + extra, check=True)
        results[name] = sha256(dst)
        if name == 'system_ext':
            with Mount(dst) as m:
                for rel, want in (('bin/onn11_compat', b'u:object_r:onn11_compat_exec:s0'),
                                  ('bin/onn11_zram.sh', b'u:object_r:nandswap_exec:s0')):
                    got = os.getxattr(m / rel, 'security.selinux').rstrip(b'\0')
                    if got != want:
                        raise SystemExit(f'{rel} is labelled {got}, want {want}')
    shutil.rmtree(work)

    snap = (ROOT / 'config/release/snapshot.list').read_text().splitlines()
    lines = ['# Package B (debug): the snapshot stack with the Magisk module baked into the system side.',
             f'# Generated by scripts/bake-release.py into {out}.', '#', NOTE]
    for l in snap:
        f = l.split()
        if len(f) == 4 and f[0] == 'super' and f[1] in results:
            lines.append(f'super    {f[1]:<14} {out / (f[1] + ".img")}  {results[f[1]]}')
        elif not l.startswith('# Package A') and not l.startswith('# Every live') and not l.startswith('# (I:'):
            lines.append(l)
    (out / 'baked.list').write_text('\n'.join(lines) + '\n')
    for k, v in results.items():
        print(f'{v}  {k}.img')
    return 0


if __name__ == '__main__':
    sys.exit(main())
