import importlib.util
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('clo', Path(__file__).resolve().parents[1] / 'scripts' / 'v2-check-blob-closure.py')
clo = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(clo)

NEEDED = {
    'bin/hw/svc': ['liba.so', 'libvndk.so', 'libsrc.so'],
    'lib64/liba.so': ['libstock_only.so'],
    'lib64/libb.so': ['libnowhere.so'],
}


class ClosureTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        v = Path(self.tmp.name) / 'vendor'
        for rel in list(NEEDED) + ['lib64/libstock_only.so', 'bin/present']:
            (v / rel).parent.mkdir(parents=True, exist_ok=True)
            (v / rel).write_bytes(b'x')
        (v / 'etc/init').mkdir(parents=True)
        (v / 'etc/init/svc.rc').write_text('service svc /vendor/bin/hw/svc\nservice x /vendor/bin/present\nservice y /vendor/bin/gone\n')
        self.stock = {'vendor': v, 'odm': Path(self.tmp.name) / 'odm'}

        def fake_needed(path):
            return NEEDED.get(str(path.relative_to(v)))
        self.needed = fake_needed

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self, entries, rc_absent=frozenset()):
        return clo.check(self.stock, entries, {'libvndk.so'}, {'libsrc.so'}, set(), rc_absent=rc_absent, needed_fn=self.needed)

    def test_classification(self):
        entries = [(p, p) for p in ('vendor/bin/hw/svc', 'vendor/lib64/liba.so', 'vendor/lib64/libb.so', 'vendor/etc/init/svc.rc')]
        r = self.run_check(entries)
        self.assertEqual(r['checked_elfs'], 3)
        self.assertEqual(set(r['ref-source']), {'libstock_only.so'})
        self.assertEqual(set(r['missing']), {'libnowhere.so'})
        self.assertEqual(set(r['rc']['ref-source']), {'vendor/bin/present'})
        self.assertEqual(set(r['rc']['missing']), {'vendor/bin/gone'})

    def test_rc_absent_allowlist(self):
        entries = [('vendor/etc/init/svc.rc', 'vendor/etc/init/svc.rc'), ('vendor/bin/hw/svc', 'vendor/bin/hw/svc')]
        r = self.run_check(entries, rc_absent={'vendor/bin/gone', 'vendor/bin/present'})
        self.assertEqual(r['rc'], {'ref-source': {}, 'missing': {}})

    def test_needed_fixups(self):
        # liba.so installed under another name; svc's NEEDED is edited to point at it
        entries = [('vendor/bin/hw/svc', 'vendor/bin/hw/svc'), ('vendor/lib64/liba.so', 'vendor/lib64/liba-x.so')]
        r = clo.check(self.stock, entries, {'libvndk.so'}, {'libsrc.so'}, set(), needed_fn=self.needed,
                      needed_fixups={'vendor/bin/hw/svc': {'liba.so': 'liba-x.so'}})
        self.assertNotIn('liba.so', r['ref-source'])
        self.assertNotIn('liba.so', r['missing'])
        r = clo.check(self.stock, entries, {'libvndk.so'}, {'libsrc.so'}, set(), needed_fn=self.needed)
        self.assertIn('liba.so', r['ref-source'])
        with self.assertRaises(ValueError):
            clo.check(self.stock, entries, set(), set(), set(), needed_fn=self.needed,
                      needed_fixups={'vendor/bin/hw/svc': {'libnot.so': 'x.so'}})
        with self.assertRaises(ValueError):
            clo.check(self.stock, entries, set(), set(), set(), needed_fn=self.needed,
                      needed_fixups={'vendor/bin/hw/gone': {'liba.so': 'x.so'}})

    def test_needed_fixups_add(self):
        entries = [('vendor/bin/hw/svc', 'vendor/bin/hw/svc'), ('vendor/lib64/liba.so', 'vendor/lib64/liba.so')]
        r = clo.check(self.stock, entries, {'libvndk.so'}, {'libsrc.so'}, set(), needed_fn=self.needed,
                      needed_fixups={'vendor/bin/hw/svc': {'+': ['libadded.so']}})
        self.assertEqual(r['missing'].get('libadded.so'), ['vendor/bin/hw/svc'])
        r = clo.check(self.stock, entries, {'libvndk.so'}, {'libsrc.so', 'libadded.so'}, set(), needed_fn=self.needed,
                      needed_fixups={'vendor/bin/hw/svc': {'+': ['libadded.so']}})
        self.assertNotIn('libadded.so', r['missing'])
        with self.assertRaises(ValueError):  # adding a library it already needs
            clo.check(self.stock, entries, set(), set(), set(), needed_fn=self.needed,
                      needed_fixups={'vendor/bin/hw/svc': {'+': ['liba.so']}})
        p = Path(self.tmp.name) / 'nf.tsv'
        p.write_text('# c\nvendor/bin/hw/svc\t+\tlibadded.so\tr\nvendor/bin/hw/svc\tliba.so\tliba-x.so\tr\n')
        self.assertEqual(clo.read_needed_fixups(p), {'vendor/bin/hw/svc': {'+': ['libadded.so'], 'liba.so': 'liba-x.so'}})

    def test_parse_list_dest(self):
        p = Path(self.tmp.name) / 'list.txt'
        p.write_text('# c\n-vendor/a.so:vendor/b.so;MODULE_SUFFIX=x\nvendor/c\n')
        self.assertEqual(clo.parse_list(p), [('vendor/a.so', 'vendor/b.so'), ('vendor/c', 'vendor/c')])


if __name__ == '__main__':
    unittest.main()
