import importlib.util
import struct
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('spl', Path(__file__).resolve().parents[1] / 'scripts' / 'v2-check-spl.py')
spl = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(spl)


def boot_v4(year, month):
    hdr = bytearray(4096)
    hdr[:8] = b'ANDROID!'
    os_version = (14 << 25) | ((year - 2000) << 4) | month
    struct.pack_into('<I', hdr, 16, os_version)
    struct.pack_into('<I', hdr, 40, 4)
    return bytes(hdr)


class SplTest(unittest.TestCase):
    def test_board(self):
        v = spl.board_values('BOOT_SECURITY_PATCH := 2026-09-05\nVENDOR_SECURITY_PATCH := 2025-05-05\n')
        self.assertTrue(spl.at_least(v['BOOT_SECURITY_PATCH'], spl.BOOT_FLOOR))
        self.assertTrue(spl.at_least(v['VENDOR_SECURITY_PATCH'], spl.VENDOR_FLOOR))
        self.assertFalse(spl.at_least('2026-09-01', spl.BOOT_FLOOR))
        self.assertFalse(spl.at_least(None, spl.BOOT_FLOOR))

    def test_boot_img_month_granularity(self):
        self.assertEqual(spl.boot_img_patch_level(boot_v4(2026, 9)), '2026-09')
        self.assertTrue(spl.at_least('2026-09', spl.BOOT_FLOOR))
        self.assertFalse(spl.at_least(spl.boot_img_patch_level(boot_v4(2026, 8)), spl.BOOT_FLOOR))

    def test_avb_props(self):
        info = ("Footer version: 1.0\n    Prop: com.android.build.boot.os_version -> '13'\n"
                "    Prop: com.android.build.boot.security_patch -> '2026-09-05'\n")
        props = spl.avb_props(info)
        self.assertEqual(props['com.android.build.boot.security_patch'], '2026-09-05')
        self.assertIsNone(spl.avb_props('').get('com.android.build.boot.security_patch'))
        self.assertFalse(spl.at_least(None, spl.BOOT_FLOOR))  # no property: fail

    def test_not_boot_img(self):
        with self.assertRaises(ValueError):
            spl.boot_img_patch_level(b'\0' * 64)


if __name__ == '__main__':
    unittest.main()
