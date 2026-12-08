import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
SPEC = importlib.util.spec_from_file_location('cs', SCRIPTS / 'v2-check-sepolicy.py')
cs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cs)

OLD = '''(type sysfs_boe_charge)
(genfscon sysfs "/class/typec" (u object_r vendor_sysfs_usb_c ((s0) (s0))))
(genfscon sysfs "/devices/x/power_supply/battery" (u object_r vendor_sysfs_battery_supply ((s0) (s0))))
(genfscon sysfs /power/mem_sleep (u object_r vendor_sysfs_suspend ((s0) (s0))))
(genfscon proc "/sys/vm/a" (u object_r proc_a ((s0) (s0))))
'''
NEW = '''(genfscon sysfs "/devices/x/power_supply/battery" (u object_r vendor_sysfs_battery_supply ((s0) (s0))))
(genfscon proc "/sys/vm/a" (u object_r proc_b ((s0) (s0))))
'''
PLAT = '''(genfscon sysfs "/power/mem_sleep" (u object_r vendor_sysfs_suspend ((s0) (s0))))
'''


class GenfsconTest(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        for name, text in (('old.cil', OLD), ('new.cil', NEW), ('plat.cil', PLAT)):
            (self.d / name).write_text(text)

    def test_parse_quoted_and_bare_paths(self):
        g = cs.cil_genfscon([self.d / 'old.cil'])
        self.assertEqual(g[('sysfs', '/class/typec')], 'vendor_sysfs_usb_c')
        self.assertEqual(g[('sysfs', '/power/mem_sleep')], 'vendor_sysfs_suspend')
        self.assertEqual(len(g), 4)

    def test_missing_file_is_skipped(self):
        self.assertEqual(cs.cil_genfscon([self.d / 'none.cil']), {})

    def test_missing_and_relabelled(self):
        old = cs.cil_genfscon([self.d / 'old.cil'])
        new = cs.cil_genfscon([self.d / 'new.cil', self.d / 'plat.cil'])
        missing, relabelled = cs.compare_genfscon(old, new)
        self.assertEqual(missing, ['sysfs /class/typec vendor_sysfs_usb_c'])
        self.assertEqual(relabelled, ['proc /sys/vm/a: proc_a -> proc_b'])

    def test_conflict_with_system_side(self):
        dev = {('sysfs', '/power/mem_sleep'): 'vendor_sysfs_suspend', ('sysfs', '/x'): 't'}
        sys_ = {('sysfs', '/power/mem_sleep'): 'sysfs_mem_sleep', ('sysfs', '/x'): 't'}
        self.assertEqual(cs.genfscon_conflicts(dev, sys_),
                         ['sysfs /power/mem_sleep: system sysfs_mem_sleep, device vendor_sysfs_suspend'])


if __name__ == '__main__':
    unittest.main()
