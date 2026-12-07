import importlib.util
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('gen', Path(__file__).resolve().parents[1] / 'scripts' / 'v2-gen-vendor-config.py')
gen = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gen)

PROPS = """# comment
import /vendor/x.prop
ro.product.vendor.brand=onn
ro.vendor.build.fingerprint=onn/x:14/y/049:user/release-keys
ro.board.api_level=33
ro.product.first_api_level=34
ro.zygote=zygote64_32
persist.vendor.radio.custom_ecc=1
ro.hardware.egl=adreno
ro.vendor.perf-hal.ver=2.2
ro.vendor.perf-hal.ver=2.3
debug.sf.hw=0
vendor.usb.controller=4e00000.dwc3
vendor.usb.diag.func.name=diag
"""

MANIFEST = """<manifest version="5.0" type="device" target-level="7">
  <hal format="hidl"><name>android.hardware.media.omx</name><transport>hwbinder</transport></hal>
  <hal format="hidl"><name>android.hardware.gatekeeper</name><transport>hwbinder</transport></hal>
  <sepolicy><version>33.0</version></sepolicy>
</manifest>"""


class GenTest(unittest.TestCase):
    def test_props(self):
        kept, dropped = gen.gen_props(PROPS)
        self.assertEqual(kept, ['ro.hardware.egl=adreno', 'ro.vendor.perf-hal.ver=2.3', 'vendor.usb.controller=4e00000.dwc3'])
        names = {k for k, _ in dropped}
        for k in ('ro.product.vendor.brand', 'ro.vendor.build.fingerprint', 'ro.board.api_level',
                  'ro.product.first_api_level', 'ro.zygote', 'persist.vendor.radio.custom_ecc',
                  'debug.sf.hw', 'vendor.usb.diag.func.name'):
            self.assertIn(k, names)

    def test_manifest(self):
        xml, dropped = gen.gen_manifest(MANIFEST)
        self.assertNotIn('media.omx', xml)
        self.assertIn('android.hardware.gatekeeper', xml)
        self.assertIn('target-level="7"', xml)
        self.assertNotIn('sepolicy', xml)  # filled by assemble_vintf from BOARD_SEPOLICY_VERS
        self.assertEqual([n for n, _ in dropped], ['android.hardware.media.omx'])

    def test_manifest_refuses_level_change(self):
        with self.assertRaises(ValueError):
            gen.gen_manifest(MANIFEST.replace('target-level="7"', 'target-level="8"'))


if __name__ == '__main__':
    unittest.main()
