import importlib.util
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('ih', Path(__file__).resolve().parents[1] / 'scripts' / 'v2-check-interface-hashes.py')
ih = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ih)

H_OLD = 'aa' * 32
H_NEW = 'bb' * 32
H_TYPES = 'cc' * 32


class InterfaceHashTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        src = d / 'src'
        (src / 'iface').mkdir(parents=True)
        (src / 'iface/current.txt').write_text(
            '# comment\n'
            f'{H_TYPES} vendor.x@1.0::types\n'
            f'{H_OLD} vendor.x@1.0::IFoo\n'
            f'{H_NEW} vendor.x@1.0::IFoo # approved fix\n'
            f'{H_TYPES} vendor.t@1.0::types\n')
        api = src / 'aidl/aidl_api/vendor.y/2'
        api.mkdir(parents=True)
        (api / '.hash').write_text('0123456789abcdef0123456789abcdef01234567\n')
        lib = d / 'vendor/lib64'
        lib.mkdir(parents=True)
        (lib / 'vendor.x@1.0.so').write_bytes(b'xx' + bytes.fromhex(H_NEW) + b'yy')
        (lib / 'vendor.t@1.0.so').write_bytes(b'types only')
        (lib / 'vendor.y-V2-ndk.so').write_bytes(b'..notfrozen..')
        self.src, self.lib = src, lib

    def tearDown(self):
        self.tmp.cleanup()

    def test_rows(self):
        libs = ['vendor.x@1.0.so', 'vendor.t@1.0.so', 'vendor.y-V2-ndk.so', 'vendor.z@1.0.so', 'sh']
        rows = {r[0]: r[1] for r in ih.check(libs, self.lib, [self.src])}
        self.assertEqual(rows['vendor.x@1.0.so'], 'match')       # any of an interface's hashes
        self.assertEqual(rows['vendor.t@1.0.so'], 'types-only')
        self.assertEqual(rows['vendor.y-V2-ndk.so'], 'differs')
        self.assertEqual(rows['vendor.z@1.0.so'], 'no-049-copy')
        self.assertNotIn('sh', rows)                              # not an interface library
        (self.lib / 'vendor.y-V2-ndk.so').write_bytes(b'0123456789abcdef0123456789abcdef01234567')
        rows = {r[0]: r[1] for r in ih.check(libs, self.lib, [self.src])}
        self.assertEqual(rows['vendor.y-V2-ndk.so'], 'match')


if __name__ == '__main__':
    unittest.main()
