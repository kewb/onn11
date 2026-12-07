import importlib
from pathlib import Path
import struct
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
vb = importlib.import_module('vendor_boot')
fstab = importlib.import_module('patch-fstab')

ONN = """system  /system  ext4  ro,barrier=1,discard  wait,slotselect,avb=vbmeta_system,logical,first_stage_mount
system_ext  /system_ext  ext4  ro,barrier=1,discard  wait,slotselect,avb=vbmeta_system,logical,first_stage_mount
vendor  /vendor  ext4  ro,barrier=1,discard  wait,slotselect,avb,logical,first_stage_mount
product  /product  ext4  ro,barrier=1,discard  wait,slotselect,avb=vbmeta_system,logical,first_stage_mount
/dev/block/by-name/metadata  /metadata  f2fs  noatime  wait,check,formattable,first_stage_mount
"""


def newc(name, data, uid=0, mode=0o100644, ino=1):
    name_b = name.encode() + b'\0'
    fields = [ino, mode, uid, 0, 1, 1234, len(data), 0, 0, 0, 0, len(name_b), 0]
    head = b'070701' + b''.join(b'%08X' % f for f in fields) + name_b
    head += b'\0' * (-len(head) % 4)
    return head + data + b'\0' * (-len(data) % 4)


def archive(files):
    blob = b''.join(newc(n, d, ino=i + 1) for i, (n, d) in enumerate(files)) + newc('TRAILER!!!', b'', mode=0, ino=0)
    return blob + b'\0' * (-len(blob) % 512)


class FstabTests(unittest.TestCase):
    def test_adds_only_lines(self):
        out = fstab.patch(ONN).splitlines()
        original = ONN.splitlines()
        self.assertEqual([line for line in out if line in original], original)
        erofs = [line.split() for line in out if ' erofs ' in line]
        self.assertEqual([f[0] for f in erofs[:3]], ['system', 'system_ext', 'product'])
        self.assertEqual(erofs[0][4], 'wait,slotselect,avb=vbmeta_system,logical,first_stage_mount')
        self.assertEqual(len([f for f in erofs if f[0].startswith('my_')]), 8)
        self.assertTrue(all('avb' not in f[4] for f in erofs if f[0].startswith('my_')))

    def test_erofs_line_follows_its_ext4_line(self):
        out = fstab.patch(ONN).splitlines()
        index = next(i for i, line in enumerate(out) if line.startswith('system_ext') and ' ext4 ' in line)
        self.assertTrue(out[index + 1].startswith('system_ext') and ' erofs ' in out[index + 1])

    def test_refuses_double_patch(self):
        with self.assertRaisesRegex(ValueError, 'already'):
            fstab.patch(fstab.patch(ONN))


class CpioTests(unittest.TestCase):
    def setUp(self):
        self.files = [('first_stage_ramdisk', b''), ('first_stage_ramdisk/fstab.default', b'old\n'), ('lib/x.ko', b'\x7fELF' * 5)]
        self.blob = archive(self.files)

    def test_unchanged_rewrite_is_identical(self):
        self.assertEqual(vb.cpio_replace(self.blob, {}), self.blob)

    def test_replace_keeps_other_entries_and_metadata(self):
        out = vb.cpio_replace(self.blob, {'first_stage_ramdisk/fstab.default': b'new contents, longer\n'})
        self.assertEqual(vb.cpio_read(out, 'first_stage_ramdisk/fstab.default'), b'new contents, longer\n')
        self.assertEqual(vb.cpio_read(out, 'lib/x.ko'), b'\x7fELF' * 5)
        entry = next(e for e in vb.cpio_entries(out) if e[0] == 'first_stage_ramdisk/fstab.default')
        header = out[entry[1]:entry[1] + 110]
        self.assertEqual(int(header[6 + 2 * 8:6 + 3 * 8], 16), 0)       # uid still root
        self.assertEqual(int(header[6 + 5 * 8:6 + 6 * 8], 16), 1234)    # mtime preserved

    def test_missing_file_refused(self):
        with self.assertRaisesRegex(ValueError, 'Not in ramdisk'):
            vb.cpio_replace(self.blob, {'nope': b''})


class VendorBootTests(unittest.TestCase):
    def image(self, ramdisk, dtb=b'D' * 5000, bootconfig=b'androidboot.x=1\n'):
        page = 4096
        header = bytearray(2128)
        header[:8] = b'VNDRBOOT'
        struct.pack_into('<II', header, 8, 4, page)
        struct.pack_into('<I', header, 24, len(ramdisk))
        struct.pack_into('<II', header, 2096, 2128, len(dtb))
        struct.pack_into('<IIII', header, 2112, 108, 1, 108, len(bootconfig))
        table = bytearray(108)
        struct.pack_into('<III', table, 0, len(ramdisk), 0, 1)
        pad = lambda b: bytes(b) + b'\0' * (-len(b) % page)
        return pad(header) + pad(ramdisk) + pad(dtb) + pad(table) + pad(bootconfig)

    def test_rebuild_round_trip_and_resize(self):
        image = self.image(b'R' * 10000)
        boot = vb.VendorBoot(image)
        self.assertEqual(boot.rebuild(boot.ramdisk), image)
        bigger = vb.VendorBoot(boot.rebuild(b'S' * 13000))
        self.assertEqual(bigger.ramdisk, b'S' * 13000)
        self.assertEqual(bigger.section(bigger.dtb_at, bigger.dtb_size), b'D' * 5000)
        self.assertEqual(bigger.section(bigger.bootconfig_at, bigger.bootconfig_size), b'androidboot.x=1\n')


if __name__ == '__main__':
    unittest.main()
