import importlib.util
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('vlink', Path(__file__).resolve().parents[1] / 'scripts' / 'v2-check-vendor-linking.py')
vlink = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vlink)

NEEDED = {
    'bin/hw/svc': ['libc.so', 'liba.so', 'libmissing.so'],
    'lib64/liba.so': ['libb.so', 'liblog.so'],
    'lib64/camera/libb.so': [],
    'lib64/hw/x.impl.so': ['libsame.so', 'libodm.so'],
    'lib64/hw/libsame.so': [],
}


class VendorLinkingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.vendor, self.odm = d / 'vendor', d / 'odm'
        for rel in NEEDED:
            (self.vendor / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.vendor / rel).write_bytes(b'x')
        (self.odm / 'lib64').mkdir(parents=True)
        (self.odm / 'lib64/libodm.so').write_bytes(b'x')
        (self.vendor / 'build.prop').write_text('ro.board.api_level=202504\n')

    def tearDown(self):
        self.tmp.cleanup()

    def needed(self, path):
        for root in (self.vendor, self.odm):
            try:
                rel = str(Path(path).relative_to(root))
            except ValueError:
                continue
            return NEEDED.get(rel, [] if rel.endswith('.so') else None)
        return None

    def test_resolution(self):
        r = vlink.check({'/vendor': self.vendor, '/odm': self.odm}, {'libc.so', 'liblog.so'}, needed_fn=self.needed)
        self.assertEqual(r['unresolved'], {'libmissing.so': ['/vendor/bin/hw/svc']})
        self.assertEqual(r['checked'], 6)

    def test_vndk_prop(self):
        self.assertIsNone(vlink.read_prop(self.vendor / 'build.prop', 'ro.vndk.version'))
        (self.vendor / 'build.prop').write_text('ro.vndk.version=33\n')
        self.assertEqual(vlink.read_prop(self.vendor / 'build.prop', 'ro.vndk.version'), '33')


if __name__ == '__main__':
    unittest.main()
