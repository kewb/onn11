import importlib
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zipfile


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
planner = importlib.import_module('plan-super')
dependencies = importlib.import_module('inspect-donor-deps')


def lpdump_fixture():
    partitions = ['system_b', 'odm_b', 'vendor_b', 'system_dlkm_b', 'vendor_dlkm_b', 'system_b-cow']
    declarations = []
    extents = []
    for index, name in enumerate(partitions):
        group = 'cow' if name.endswith('-cow') else 'qti_dynamic_partitions_b'
        begin = 2048 + index * 8
        declarations.append(f'  Name: {name}\n  Group: {group}\n  Extents:\n    0 .. 7 linear super {begin}\n')
        extents.append(f'super: {begin} .. {begin + 8}: {name} (8 sectors)\n')
    return ('Current slot: _b\nSlot 1:\nPartition table:\n' + ''.join(declarations) +
            'Super partition layout:\n' + ''.join(extents) + 'Block device table:\n'
            '  Partition name: super\n  First sector: 2048\n  Size: 1114112 bytes\n'
            'Group table:\n  Name: qti_dynamic_partitions_b\n  Maximum size: 61440 bytes\n'
            '  Name: cow\n  Maximum size: 0 bytes\n')


class PartitionPlanningTests(unittest.TestCase):
    def test_preserve_hardware_and_existing_cow_allocations(self):
        donor = {'partitions': {name: {'target': {'size': size}} for name, size in
                 {'system': 4097, 'system_ext': 4096, 'product': 4096, 'my_stock': 16384}.items()}}
        result = planner.plan(lpdump_fixture(), donor, 0, {'my_stock': 4096})
        self.assertEqual(result['other_group_allocated_bytes'], 4096)
        self.assertEqual(result['physical_free_bytes_now'], 40960)
        self.assertEqual(result['maximum_donor_bytes_group_only'], 45056)
        self.assertEqual(result['scenarios'][0]['group_headroom_bytes'], 12288)
        self.assertEqual(result['scenarios'][2]['group_headroom_bytes'], 24576)

    def test_overlapping_extent_stops_analysis(self):
        with self.assertRaisesRegex(ValueError, 'Invalid or overlapping'):
            planner.layout_for_slot(lpdump_fixture().replace('2056 .. 2064: odm_b', '2048 .. 2056: odm_b'), '1')


class DonorDependencyTests(unittest.TestCase):
    def test_binary_apk_package_name(self):
        strings = ('manifest', 'package', 'com.example.test')
        table = b''
        offsets = []
        for string in strings:
            offsets.append(len(table))
            table += bytes([len(string), len(string)]) + string.encode() + b'\0'
        offset = 28 + 4 * len(strings)
        pool = struct.pack('<HH6I', 1, 28, offset + len(table), len(strings), 0, 0x100, offset, 0)
        pool += struct.pack('<3I', *offsets) + table
        attrs = struct.pack('<IIHHHHHH', 0xffffffff, 0, 20, 20, 1, 0, 0, 0)
        attrs += struct.pack('<IIIHBBI', 0xffffffff, 1, 2, 8, 0, 3, 2)
        chunk = struct.pack('<HHIII', 0x0102, 16, len(attrs) + 16, 1, 0xffffffff) + attrs
        data = struct.pack('<HHI', 3, 8, 8 + len(pool) + len(chunk)) + pool + chunk
        self.assertEqual(list(dependencies.manifest_elements(data)), [('manifest', {'package': 'com.example.test'})])

    def test_offline_app_and_mount_inventory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'system_ext/etc').mkdir(parents=True)
            (root / 'system_ext/etc/link.xml').write_text('<library file="/my_product/framework/test.jar"/>')
            apk = root / 'system_ext/test.apk'
            with zipfile.ZipFile(apk, 'w') as archive:
                archive.writestr('AndroidManifest.xml', '<manifest package="com.example.test"/>')
            result = dependencies.inspect_tree(root)
            self.assertEqual(result['apks'][0]['package'], 'com.example.test')
            self.assertEqual(result['mount_references'][0]['line'], 1)


if __name__ == '__main__':
    unittest.main()
