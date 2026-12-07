import importlib.util
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('imp', Path(__file__).resolve().parents[1] / 'scripts' / 'v2-import-stock-config.py')
imp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(imp)

IMPORTS = [('vendor', 'etc/a.rc', 'rootdir/etc/a.rc'), ('vendor', 'etc/b.xml', 'configs/b.xml')]


class ImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.vendor = d / 'vendor'
        (self.vendor / 'etc').mkdir(parents=True)
        (self.vendor / 'etc/a.rc').write_text('on boot\n')
        (self.vendor / 'etc/b.xml').write_text('<x/>\n')
        self.tree = d / 'tree'
        self.roots = {'vendor': self.vendor}

    def tearDown(self):
        self.tmp.cleanup()

    def test_copy_then_unchanged(self):
        r, ok = imp.run(self.roots, self.tree, imports=IMPORTS)
        self.assertTrue(ok)
        self.assertEqual(sorted(r['copied']), ['configs/b.xml', 'rootdir/etc/a.rc'])
        self.assertIn('rootdir/etc/a.rc', (self.tree / imp.MANIFEST).read_text())
        r, ok = imp.run(self.roots, self.tree, imports=IMPORTS)
        self.assertEqual(len(r['unchanged']), 2)

    def test_tree_edit_is_kept(self):
        imp.run(self.roots, self.tree, imports=IMPORTS)
        (self.tree / 'rootdir/etc/a.rc').write_text('on boot\n    # onn11 edit\n')
        (self.vendor / 'etc/a.rc').write_text('on boot\n    # new stock\n')
        r, _ = imp.run(self.roots, self.tree, imports=IMPORTS)
        self.assertEqual(r['kept-edited'], ['rootdir/etc/a.rc'])
        self.assertIn('onn11 edit', (self.tree / 'rootdir/etc/a.rc').read_text())
        r, _ = imp.run(self.roots, self.tree, force=True, imports=IMPORTS)
        self.assertIn('rootdir/etc/a.rc', r['copied'])
        self.assertIn('new stock', (self.tree / 'rootdir/etc/a.rc').read_text())

    def test_stock_update_refreshes_untouched_file(self):
        imp.run(self.roots, self.tree, imports=IMPORTS)
        (self.vendor / 'etc/b.xml').write_text('<y/>\n')
        r, _ = imp.run(self.roots, self.tree, imports=IMPORTS)
        self.assertEqual(r['copied'], ['configs/b.xml'])

    def test_cos17_fstab_transform(self):
        (self.vendor / 'fstab').write_text(''.join(
            f'{n:<10} /{n:<10} ext4 ro wait,slotselect,logical,first_stage_mount\n'
            for n in ('system', 'system_ext', 'product', 'vendor')))
        imports = [('vendor', 'fstab', 'rootdir/etc/fstab.default', 'cos17-fstab')]
        r, ok = imp.run(self.roots, self.tree, imports=imports)
        self.assertTrue(ok)
        text = (self.tree / 'rootdir/etc/fstab.default').read_text()
        self.assertEqual(sum(' erofs ' in l for l in text.splitlines()), 3 + 8)
        self.assertIn('my_stock', text)
        r, _ = imp.run(self.roots, self.tree, imports=imports)  # transformed content is "unchanged"
        self.assertEqual(r['unchanged'], ['rootdir/etc/fstab.default'])

    def test_missing_source_fails_without_manifest(self):
        r, ok = imp.run(self.roots, self.tree, imports=IMPORTS + [('vendor', 'etc/none', 'x')])
        self.assertFalse(ok)
        self.assertEqual(r['missing'], ['vendor:etc/none'])
        self.assertFalse((self.tree / imp.MANIFEST).exists())


if __name__ == '__main__':
    unittest.main()
