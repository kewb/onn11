import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
SPEC = importlib.util.spec_from_file_location('csl', SCRIPTS / 'v2-check-service-labels.py')
csl = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(csl)

CONTEXTS = r"""
/(vendor|system/vendor)(/.*)?                       u:object_r:vendor_file:s0
/(vendor|system/vendor)/bin/hw/android\.hardware\.power-service    u:object_r:hal_power_default_exec:s0
/vendor/bin/hw/labelled                             u:object_r:labelled_exec:s0
/vendor/bin/hw/dironly                  -d          u:object_r:dir_type:s0
"""


class ServiceLabels(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vendor = Path(self.tmp.name) / 'vendor'
        (self.vendor / 'etc/init/hw').mkdir(parents=True)
        (self.vendor / 'etc/selinux').mkdir(parents=True)
        (self.vendor / 'bin/hw').mkdir(parents=True)
        (self.vendor / 'etc/selinux/vendor_file_contexts').write_text(CONTEXTS)

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self, rc, binaries):
        for b in binaries:
            (self.vendor / 'bin/hw' / b).write_text('')
        (self.vendor / 'etc/init/test.rc').write_text(rc)
        return csl.check(self.vendor, None)

    def problems(self, rc, binaries):
        return {p['name']: p['problem'] for p in self.run_check(rc, binaries)[1]}

    def test_labelled_service_passes(self):
        checked, probs = self.run_check('service a /vendor/bin/hw/labelled\n    class hal\n', ['labelled'])
        self.assertEqual((checked, probs), (1, []))

    def test_catch_all_only_is_reported(self):
        # the V2 attempt 3 failure: -qti suffix not covered by the sm6225 entry
        p = self.problems('service vendor.power /vendor/bin/hw/android.hardware.power-service-qti\n',
                          ['android.hardware.power-service-qti'])
        self.assertIn('vendor_file', p['vendor.power'])

    def test_seclabel_skips(self):
        p = self.problems('service s /vendor/bin/hw/unlabelled\n    seclabel u:r:x:s0\n', ['unlabelled'])
        self.assertEqual(p, {})

    def test_missing_binary(self):
        p = self.problems('service m /vendor/bin/hw/absent\n', [])
        self.assertEqual(p['m'], 'binary not in image')

    def test_directory_only_entry_ignored(self):
        p = self.problems('service d /vendor/bin/hw/dironly\n', ['dironly'])
        self.assertIn('vendor_file', p['d'])

    def test_system_paths_not_checked(self):
        checked, probs = self.run_check('service s /system/bin/foo\n', [])
        self.assertEqual((checked, probs), (0, []))

    def test_system_vendor_path_is_checked_as_vendor(self):
        checked, probs = self.run_check('service s /system/vendor/bin/hw/missing\n', [])
        self.assertEqual(checked, 1)
        self.assertEqual(probs[0]['problem'], 'binary not in image')

    def test_seclabel_after_on_block_not_attached(self):
        rc = 'service a /vendor/bin/hw/unlabelled\n\non boot\n    seclabel u:r:x:s0\n'
        p = self.problems(rc, ['unlabelled'])
        self.assertIn('a', p)


if __name__ == '__main__':
    unittest.main()
