import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('vbm', Path(__file__).resolve().parents[1] / 'scripts' / 'vendor-blob-map.py')
vbm = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vbm)


class VendorBlobMapTest(unittest.TestCase):
    def test_classification_and_draft(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'vendor.files').write_text('\n'.join([
                'lib64/egl/libEGL_adreno.so',      # blob in ref, with options
                'bin/hw/android.hardware.health-service.qti',  # ref stock, ref builds it
                'firmware/focaltech_ts_fw.bin',    # onn-only
                'lib/modules/focaltech_fts.ko',    # kernel
                'build.prop',                      # generated
                'app/CneApp/oat/arm64/CneApp.odex',  # generated
                'bin/cat',                         # toybox symlink -> generated
                'lib/libfoo.so',                   # 32-bit -> dropped
                'bin/boringssl_self_test32',       # 32-bit -> dropped
            ]))
            (d / 'links.txt').write_text('vendor/bin/cat\ttoybox_vendor\n')
            (d / 'odm.files').write_text('etc/build.prop\n')
            (d / 'blobs.txt').write_text(
                '# GPU\nvendor/lib64/egl/libEGL_adreno.so;SYMLINK=vendor/lib64/libEGL_adreno.so\n'
                '-vendor/lib64/only_on_ref.so\n')
            (d / 'all.txt').write_text('vendor/bin/hw/android.hardware.health-service.qti\nvendor/lib64/egl/libEGL_adreno.so\n')
            rc = vbm.main(['--onn', 'vendor', str(d / 'vendor.files'), '--onn', 'odm', str(d / 'odm.files'),
                           '--ref-blobs', str(d / 'blobs.txt'), '--ref-stock', str(d / 'all.txt'),
                           '--output', str(d / 'r.json'), '--draft', str(d / 'p.txt'),
                           '--links', str(d / 'links.txt'), '--arm64-only'])
            self.assertEqual(rc, 0)
            r = json.loads((d / 'r.json').read_text())
            f = r['files']
            self.assertEqual(f['vendor/lib64/egl/libEGL_adreno.so'], 'blob')
            self.assertEqual(f['vendor/bin/hw/android.hardware.health-service.qti'], 'ref-source')
            self.assertEqual(f['vendor/firmware/focaltech_ts_fw.bin'], 'onn-only')
            self.assertEqual(f['vendor/lib/modules/focaltech_fts.ko'], 'kernel')
            self.assertEqual(f['vendor/build.prop'], 'generated')
            self.assertEqual(f['odm/etc/build.prop'], 'generated')
            self.assertEqual(f['vendor/app/CneApp/oat/arm64/CneApp.odex'], 'generated')
            self.assertEqual(f['vendor/bin/cat'], 'generated')
            self.assertEqual(f['vendor/lib/libfoo.so'], 'drop-32bit')
            self.assertEqual(f['vendor/bin/boringssl_self_test32'], 'drop-32bit')
            self.assertEqual(r['reference_blobs_missing_on_onn_list'], ['vendor/lib64/only_on_ref.so'])
            draft = (d / 'p.txt').read_text()
            self.assertIn('vendor/lib64/egl/libEGL_adreno.so;SYMLINK=vendor/lib64/libEGL_adreno.so', draft)
            self.assertIn('# REVIEW onn-only: vendor/firmware', draft)
            self.assertNotIn('health-service', draft)

    def test_decisions(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'vendor.files').write_text('firmware/novatek_ts_fw.bin\nfirmware/wlan/qca_cld/wlan_mac.bin\nbin/nqnfcinfo\n')
            (d / 'blobs.txt').write_text('')
            (d / 'all.txt').write_text('')
            (d / 'dec.tsv').write_text('# comment\n'
                                       r'wlan_mac\.bin$' '\tdrop\tper-device identifier\n'
                                       r'^vendor/firmware/' '\tkeep\tonn. firmware\n')
            vbm.main(['--onn', 'vendor', str(d / 'vendor.files'), '--ref-blobs', str(d / 'blobs.txt'),
                      '--ref-stock', str(d / 'all.txt'), '--decisions', str(d / 'dec.tsv'),
                      '--output', str(d / 'r.json'), '--draft', str(d / 'p.txt')])
            r = json.loads((d / 'r.json').read_text())
            self.assertEqual(r['onn_only_decisions']['vendor/firmware/wlan/qca_cld/wlan_mac.bin']['action'], 'drop')
            self.assertEqual(r['onn_only_decisions']['vendor/firmware/novatek_ts_fw.bin']['action'], 'keep')
            self.assertEqual(r['onn_only_undecided'], ['vendor/bin/nqnfcinfo'])
            draft = (d / 'p.txt').read_text()
            self.assertIn('vendor/firmware/novatek_ts_fw.bin', draft)
            self.assertNotIn('wlan_mac.bin', draft)
            self.assertIn('# REVIEW onn-only: vendor/bin', draft)

    def test_049_symlinks(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'vendor.files').write_text('\n'.join([
                'app/CneApp/CneApp.apk',
                'app/CneApp/lib/arm64/libjni_vendor.so',   # link to a listed blob
                'lib64/libjni_vendor.so',
                'firmware/wlanmdsp.otaupdate',             # link to /data, kept by mistake
                'firmware/fw.ini',                         # link, covered by a generated rule
            ]))
            (d / 'links.txt').write_text(
                'vendor/app/CneApp/lib/arm64/libjni_vendor.so\t/vendor/lib64/libjni_vendor.so\n'
                'vendor/firmware/wlanmdsp.otaupdate\t/data/vendor/firmware/wlanmdsp.mbn\n'
                'vendor/firmware/fw.ini\t/vendor/etc/wifi/fw.ini\n')
            (d / 'blobs.txt').write_text('vendor/app/CneApp/CneApp.apk;REQUIRED=CneApp.libjni_symlink,libother\n')
            (d / 'all.txt').write_text('')
            (d / 'dec.tsv').write_text(r'fw\.ini$' '\tgenerated\tinstall_symlink in Android.bp\n'
                                       '^vendor/\tkeep\tonn.\n')
            vbm.main(['--onn', 'vendor', str(d / 'vendor.files'), '--ref-blobs', str(d / 'blobs.txt'),
                      '--ref-stock', str(d / 'all.txt'), '--decisions', str(d / 'dec.tsv'),
                      '--links', str(d / 'links.txt'),
                      '--output', str(d / 'r.json'), '--draft', str(d / 'p.txt')])
            lines = (d / 'p.txt').read_text().splitlines()
            self.assertIn('vendor/lib64/libjni_vendor.so;SYMLINK=vendor/app/CneApp/lib/arm64/libjni_vendor.so', lines)
            self.assertIn('vendor/app/CneApp/CneApp.apk;REQUIRED=libother', lines)
            self.assertNotIn('vendor/app/CneApp/lib/arm64/libjni_vendor.so', lines)
            self.assertNotIn('vendor/firmware/fw.ini', lines)
            i = lines.index('vendor/firmware/wlanmdsp.otaupdate')
            self.assertTrue(lines[i - 1].startswith('# REVIEW 049 symlink'))
        # a 049 link the tree generates (not in the list) also replaces the reference module
        self.assertEqual(vbm.add_symlinks('vendor/app/X/X.apk;REQUIRED=X.l_symlink', {},
                                          {'vendor/app/X/lib/arm64/l.so': '/vendor/lib64/l.so'}),
                         'vendor/app/X/X.apk')

    def test_options(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'vendor.files').write_text('lib64/libalsautils.so\n')
            (d / 'blobs.txt').write_text('vendor/lib64/libalsautils.so\n')
            (d / 'all.txt').write_text('')
            (d / 'opt.tsv').write_text('# c\nvendor/lib64/libalsautils.so\tMODULE_SUFFIX=-onn049\tABI\n')
            args = ['--onn', 'vendor', str(d / 'vendor.files'), '--ref-blobs', str(d / 'blobs.txt'),
                    '--ref-stock', str(d / 'all.txt'), '--output', str(d / 'r.json'), '--draft', str(d / 'p.txt')]
            vbm.main(args + ['--options', str(d / 'opt.tsv')])
            self.assertIn('vendor/lib64/libalsautils.so;MODULE_SUFFIX=-onn049', (d / 'p.txt').read_text().splitlines())
            (d / 'opt.tsv').write_text('vendor/lib64/libalsautils.so\tDEST=vendor/lib64/libalsautils-onn049.so;FIX_SONAME\tABI\n')
            vbm.main(args + ['--options', str(d / 'opt.tsv')])
            self.assertIn('vendor/lib64/libalsautils.so:vendor/lib64/libalsautils-onn049.so;FIX_SONAME',
                          (d / 'p.txt').read_text().splitlines())
            (d / 'opt.tsv').write_text('vendor/lib64/gone.so\tMODULE_SUFFIX=-x\tstale\n')
            with self.assertRaises(ValueError):
                vbm.main(args + ['--options', str(d / 'opt.tsv')])

    def test_bad_decision_line(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'dec.tsv'
            p.write_text('x\tmaybe\tno\n')
            with self.assertRaises(ValueError):
                vbm.read_decisions(p)


if __name__ == '__main__':
    unittest.main()
