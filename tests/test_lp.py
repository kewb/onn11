import importlib
import json
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
lp = importlib.import_module('plan-lp-metadata')
GIB, MIB = 1024**3, 1024**2


GEO = {'active_slot': '_b', 'metadata_max_bytes': 65536, 'metadata_slots': 3, 'virtual_ab': True, 'group_base': 'qti_dynamic_partitions',
       'group_slack_bytes': 4 * MIB, 'first_usable_byte': MIB}


class LpPlanTests(unittest.TestCase):
    def test_first_usable_matches_stock_metadata(self):
        self.assertEqual(lp.first_usable(65536, 3, MIB), MIB)

    def test_profile_headroom_and_fit(self):
        contents = {'system': 7 * GIB}
        six, ten = lp.profile(GEO, 6, contents, MIB), lp.profile(GEO, 10, contents, MIB)
        self.assertFalse(six['fits'])
        self.assertEqual(ten['group_max_bytes'], 10 * GIB - 4 * MIB)
        self.assertEqual(ten['group_headroom_bytes'], 3 * GIB - 4 * MIB)

    def test_lpmake_keeps_stock_geometry(self):
        args = lp.lpmake_args(GEO, 10, {'system': 4096, 'vendor': 8192}, {}, 'out.img')
        joined = ' '.join(args)
        self.assertIn('--metadata-size 65536 --metadata-slots 3', joined)
        self.assertIn('--device super:10737418240', joined)
        self.assertIn('--group qti_dynamic_partitions_b:10733223936', joined)
        self.assertIn('--virtual-ab', args)
        self.assertIn('vendor_b:readonly:8192:qti_dynamic_partitions_b', joined)   # active slot populated
        self.assertIn('vendor_a:readonly:0:qti_dynamic_partitions_a', joined)      # other slot empty

    def test_folded_layout_moves_my_trees_into_system(self):
        donor = {'partitions': {n: {'target': {'size': s}} for n, s in
                                {'system': 10, 'system_ext': 1, 'product': 1, 'my_stock': 5, 'my_product': 7}.items()}}
        sets = lp.donor_sets(donor, {})
        self.assertEqual(sets['folded'], {'system': 22, 'system_ext': 1, 'product': 1})

    def test_live_lpdump_if_present(self):
        dumps = sorted(ROOT.glob('reports/physical-super-live*/lpdump-all.txt'))
        if not dumps:
            self.skipTest('no live lpdump')
        geo = lp.live_geometry(dumps[-1].read_text())
        self.assertEqual((geo['metadata_slots'], geo['group_slack_bytes'], geo['first_usable_byte']), (3, 4 * MIB, MIB))
        self.assertTrue(geo['virtual_ab'])


if __name__ == '__main__':
    unittest.main()
