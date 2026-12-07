import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
SPEC = importlib.util.spec_from_file_location('ibd', SCRIPTS / 'init_boot_diag.py')
ibd = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ibd)
from vendor_boot import cpio_entries  # noqa: E402


def archive(entries):
    out = b''
    for i, (name, data, mode) in enumerate(entries, 1):
        out += ibd.newc(name, data, mode, i)
    return out + ibd.newc('TRAILER!!!', b'', 0, 0)


def read(arc):
    out = {}
    for name, start, *_ in cpio_entries(arc):
        if name == 'TRAILER!!!':
            break
        ns, fs = int(arc[start + 94:start + 102], 16), int(arc[start + 54:start + 62], 16)
        h = start + 110 + ns
        h += -h % 4
        out[name] = (arc[start + 6:start + 54], arc[h:h + fs])
    return out


class ReplaceTest(unittest.TestCase):
    def setUp(self):
        self.arc = archive([('overlay.d', b'', 0o40750), ('overlay.d/a.sh', b'old', 0o100755),
                            ('overlay.d/b.rc', b'keep me', 0o100644)])

    def test_same_data_is_identity(self):
        self.assertEqual(ibd.cpio_replace(self.arc, [('overlay.d/a.sh', b'old')]), self.arc)

    def test_replace_changes_only_target(self):
        new = read(ibd.cpio_replace(self.arc, [('overlay.d/a.sh', b'a longer script\n')]))
        old = read(self.arc)
        self.assertEqual(new['overlay.d/a.sh'][1], b'a longer script\n')
        self.assertEqual(new['overlay.d/a.sh'][0][:8], old['overlay.d/a.sh'][0][:8])  # ino
        self.assertEqual(new['overlay.d/b.rc'], old['overlay.d/b.rc'])
        self.assertEqual(list(new), list(old))

    def test_missing_and_directory_refused(self):
        with self.assertRaises(ValueError):
            ibd.cpio_replace(self.arc, [('overlay.d/none', b'x')])
        with self.assertRaises(ValueError):
            ibd.cpio_replace(self.arc, [('overlay.d', b'x')])


if __name__ == '__main__':
    unittest.main()
