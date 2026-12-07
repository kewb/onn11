import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

SPEC = importlib.util.spec_from_file_location('mkvb', Path(__file__).resolve().parents[1] / 'scripts' / 'v2-make-vbmeta.py')
mkvb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mkvb)


def prop(k, v):
    return NS(key=k, value=v.encode())


def part(n, tag='old'):
    return NS(partition_name=n, tag=tag)


def chain(n):
    return NS(partition_name=n, public_key=b'k', rollback_index_location=2)


class MakeVbmetaTest(unittest.TestCase):
    def setUp(self):
        self.base = [chain('vbmeta_system'),
                     prop('com.android.build.boot.security_patch', '2026-09-05'),
                     prop('com.android.build.vendor.security_patch', '2025-05-05'),
                     prop('com.android.build.vendor.fingerprint', 'old'),
                     part('boot'), part('vendor'), part('odm')]

    def test_prop_partition(self):
        self.assertEqual(mkvb.prop_partition('com.android.build.vendor.security_patch'), 'vendor')
        self.assertEqual(mkvb.prop_partition('com.android.build.vendor_dlkm.os_version'), 'vendor_dlkm')
        self.assertIsNone(mkvb.prop_partition('other.prop'))

    def test_no_replacement_keeps_everything(self):
        self.assertEqual(mkvb.plan(self.base, {}), self.base)

    def test_replace_vendor(self):
        new = [part('vendor', 'v2'), prop('com.android.build.vendor.security_patch', '2025-05-05')]
        out = mkvb.plan(self.base, {'vendor': new})
        self.assertEqual(out[0].partition_name, 'vbmeta_system')  # chain untouched
        self.assertEqual([getattr(d, 'tag', None) for d in out if getattr(d, 'partition_name', '') == 'vendor'], ['v2'])
        self.assertNotIn('old', [d.value.decode() for d in out if hasattr(d, 'value')])
        self.assertEqual(sum(getattr(d, 'partition_name', '') == 'boot' for d in out), 1)
        self.assertEqual(len(out), len(self.base) - 3 + 2)

    def test_keep_props(self):
        new = [part('vendor', 'v2'), prop('com.android.build.vendor.security_patch', '2099-01-01')]
        out = mkvb.plan(self.base, {'vendor': new}, keep_props=True)
        self.assertEqual([d.value.decode() for d in out if hasattr(d, 'key')],
                         ['2026-09-05', '2025-05-05', 'old'])  # base props, in order
        self.assertEqual([getattr(d, 'tag', None) for d in out if getattr(d, 'partition_name', '') == 'vendor'], ['v2'])
        self.assertEqual(len(out), len(self.base))

    def test_replacement_without_base_is_appended(self):
        out = mkvb.plan(self.base, {'vendor_dlkm': [part('vendor_dlkm', 'v2')]})
        self.assertEqual(out[-1].partition_name, 'vendor_dlkm')

    def test_chain_is_never_replaced(self):
        with self.assertRaises(ValueError):
            mkvb.plan(self.base, {'vbmeta_system': [part('vbmeta_system', 'x')]})

    def test_expect(self):
        self.assertEqual(mkvb.check_expect(self.base, {'com.android.build.boot.security_patch': '2026-09-05'}), [])
        self.assertTrue(mkvb.check_expect(self.base, {'com.android.build.boot.security_patch': '2027-03-05'}))
        self.assertTrue(mkvb.check_expect(self.base, {'com.android.build.init_boot.security_patch': '2026-09-05'}))
        dup = self.base + [prop('com.android.build.boot.security_patch', '2027-03-05')]
        self.assertTrue(mkvb.check_expect(dup, {'com.android.build.boot.security_patch': '2026-09-05'}))


if __name__ == '__main__':
    unittest.main()
