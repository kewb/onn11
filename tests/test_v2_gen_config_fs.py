import importlib.util
import struct
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('cfs', Path(__file__).resolve().parents[1] / 'scripts' / 'v2-gen-config-fs.py')
cfs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cfs)


def record(path, mode, uid, gid, caps):
    body = path.encode() + b'\0'
    body += b'\0' * (-(cfs.HDR.size + len(body)) % 8)
    return struct.pack('<HHHHQ', cfs.HDR.size + len(body), mode, uid, gid, caps) + body


class ConfigFsTest(unittest.TestCase):
    def test_roundtrip(self):
        data = record('vendor/bin/pd-mapper', 0o755, 1000, 1000, 1 << 10) + \
            record('vendor/bin/hw/weaver', 0o755, 2911, 1000, (1 << 21) | (1 << 23))
        recs = cfs.read_fs_config(data)
        self.assertEqual(recs[0], ('vendor/bin/pd-mapper', 0o755, 1000, 1000, 1 << 10))
        vendor = cfs.read_ids('vendor_nxp_weaver::2911:\nvendor_qtr::2909:\n')
        out = cfs.gen(vendor, recs, {1000: 'AID_SYSTEM'})
        self.assertIn('[vendor/bin/pd-mapper]\nmode: 0755\nuser: AID_SYSTEM\ngroup: AID_SYSTEM\ncaps: NET_BIND_SERVICE', out)
        self.assertIn('user: AID_VENDOR_NXP_WEAVER', out)
        self.assertIn('caps: SYS_ADMIN SYS_NICE', out)
        self.assertIn('[AID_VENDOR_QTR]\nvalue: 2909', out)

    def test_rejects_unknown_ids_and_bad_records(self):
        with self.assertRaises(ValueError):
            cfs.aid_name(4242, {}, {1000: 'AID_SYSTEM'})
        with self.assertRaises(ValueError):
            cfs.read_fs_config(struct.pack('<HHHHQ', 200, 0, 0, 0, 0))


if __name__ == '__main__':
    unittest.main()
