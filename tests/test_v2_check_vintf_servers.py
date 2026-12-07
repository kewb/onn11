import os, subprocess, sys, tempfile, textwrap, unittest

SCRIPT = os.path.join(os.path.dirname(__file__), '..', 'scripts', 'v2-check-vintf-servers.py')

MANIFEST = '''<manifest version="2.0" type="device" target-level="7">
    <hal format="hidl">
        <name>vendor.qti.hardware.perf</name>
        <transport>hwbinder</transport>
        <fqname>@2.3::IPerf/default</fqname>
    </hal>
{extra}</manifest>
'''
ANT = '''    <hal format="hidl">
        <name>com.dsi.ant</name>
        <transport>hwbinder</transport>
        <fqname>@1.0::IAnt/default</fqname>
    </hal>
'''


class V2CheckVintfServers(unittest.TestCase):
    def run_check(self, declare_ant, ship_bt=True):
        with tempfile.TemporaryDirectory() as d:
            tree, stock = os.path.join(d, 'tree'), os.path.join(d, 'stock')
            os.makedirs(os.path.join(tree, 'configs', 'vintf'))
            os.makedirs(os.path.join(stock, 'vendor', 'etc', 'vintf', 'manifest'))
            with open(os.path.join(tree, 'configs', 'vintf', 'manifest.xml'), 'w') as f:
                f.write(MANIFEST.format(extra=ANT if declare_ant else ''))
            blobs = ['vendor/bin/hw/vendor.qti.hardware.perf-hal-service']
            if ship_bt:
                blobs.append('vendor/bin/hw/android.hardware.bluetooth@1.0-service-qti')
            with open(os.path.join(tree, 'proprietary-files.txt'), 'w') as f:
                f.write('\n'.join(blobs) + '\n')
            open(os.path.join(tree, 'source-built.txt'), 'w').close()
            open(os.path.join(tree, 'device.mk'), 'w').close()
            servers = os.path.join(d, 'servers.txt')
            with open(servers, 'w') as f:
                f.write(textwrap.dedent('''\
                    hidl vendor.qti.hardware.perf@2.3::IPerf/default 10 /vendor/bin/hw/vendor.qti.hardware.perf-hal-service
                    hidl vendor.qti.hardware.perf@2.0::IPerf/default 10 /vendor/bin/hw/vendor.qti.hardware.perf-hal-service
                    hidl android.hidl.base@1.0::IBase/default 10 /vendor/bin/hw/vendor.qti.hardware.perf-hal-service
                    hidl com.dsi.ant@1.0::IAnt/default 11 /vendor/bin/hw/android.hardware.bluetooth@1.0-service-qti
                    '''))
            return subprocess.run([sys.executable, SCRIPT, '--tree', tree, '--stock', stock,
                                   '--servers', servers], capture_output=True, text=True)

    def test_shipped_blob_with_undeclared_instance_fails(self):
        r = self.run_check(declare_ant=False)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('registers undeclared instance: com.dsi.ant@1.0::IAnt/default', r.stdout)

    def test_declared_instance_passes(self):
        r = self.run_check(declare_ant=True)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn('0 errors', r.stdout)

    def test_declared_but_server_not_shipped_fails(self):
        r = self.run_check(declare_ant=True, ship_bt=False)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn('declared, server not shipped: com.dsi.ant@1.0::IAnt/default', r.stdout)


if __name__ == '__main__':
    unittest.main()
