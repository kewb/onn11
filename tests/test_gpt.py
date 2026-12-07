"""Offline tests for the onn11 GPT reader and physical super expansion generator.

The fixture reproduces the measured LUN0 geometry: 4 KiB native sectors, a
57,436,798,976-byte LUN and the sysfs offsets captured from the tablet in
reports/physical-super-live/storage.json.  Only the head and tail of the disk are
materialised, so no test needs a 57 GB file.
"""

import importlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import uuid
import zlib


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
gptlib = importlib.import_module('onn11_gpt')
expander = importlib.import_module('expand-super')

SECTOR = 4096
DISK_BYTES = 57436798976
LBAS = DISK_BYTES // SECTOR                 # 14,022,656
ENTRIES, ENTRY_SIZE = 128, 128
TABLE_LBAS = ENTRIES * ENTRY_SIZE // SECTOR  # 4
FIRST_USABLE = 2 + TABLE_LBAS               # 6
LAST_USABLE = LBAS - 1 - TABLE_LBAS - 1     # 14,022,650 == measured userdata end
LINUX = '0fc63daf-8483-4772-8e79-3d69d8477de4'
GIB = 1024**3

# name, first LBA, last LBA (super..userdata from the live capture; earlier entries synthetic)
LAYOUT = [
    ('ssd', 6, 7), ('persist', 8, 8199), ('misc', 8200, 8455), ('keystore', 8456, 8583), ('frp', 8584, 8711),
    ('super', 8712, 1581575), ('vbmeta_system_a', 1581576, 1581591), ('vbmeta_system_b', 1581592, 1581607),
    ('metadata', 1581608, 1597991), ('userdata', 1597992, LAST_USABLE),
]


def crc(data):
    return zlib.crc32(data) & 0xffffffff


def entry_table(layout, attributes=None):
    table = bytearray(ENTRIES * ENTRY_SIZE)
    for index, (name, first, last) in enumerate(layout):
        guid = uuid.uuid5(uuid.NAMESPACE_URL, f'onn11/{name}')
        attr = (attributes or {}).get(name, 1 << 60 if name.startswith('vbmeta') else 0)
        struct.pack_into('<16s16sQQQ72s', table, index * ENTRY_SIZE, uuid.UUID(LINUX).bytes_le, guid.bytes_le,
                         first, last, attr, name.encode('utf-16-le'))
    return bytes(table)


def header(current, alternate, table_lba, table_crc):
    data = bytearray(SECTOR)
    struct.pack_into('<8sIIIIQQQQ16sQIII', data, 0, b'EFI PART', 0x10000, 92, 0, 0, current, alternate,
                     FIRST_USABLE, LAST_USABLE, uuid.UUID(int=0x0011).bytes_le, table_lba, ENTRIES, ENTRY_SIZE, table_crc)
    struct.pack_into('<I', data, 16, crc(bytes(data[:92])))
    return data


def disk(layout=LAYOUT, **kwargs):
    """Return (head bytes covering LBA 0..5, tail bytes covering the last 5 LBAs)."""
    table = entry_table(layout, **kwargs)
    head = bytearray(FIRST_USABLE * SECTOR)
    struct.pack_into('<B3sB3sII', head, 446, 0, b'\0\x02\0', 0xEE, b'\xff\xff\xff', 1, min(LBAS - 1, 0xffffffff))
    head[510:512] = b'\x55\xaa'
    head[SECTOR:2 * SECTOR] = header(1, LBAS - 1, 2, crc(table))
    head[2 * SECTOR:2 * SECTOR + len(table)] = table
    tail = bytearray((TABLE_LBAS + 1) * SECTOR)
    tail[:len(table)] = table
    tail[-SECTOR:] = header(LBAS - 1, 1, LBAS - 1 - TABLE_LBAS, crc(table))
    return bytes(head), bytes(tail)


def observed():
    parts = {}
    for index, (name, first, last) in enumerate(LAYOUT):
        if name in gptlib.AFFECTED:
            parts[name] = {'offset_bytes': first * SECTOR, 'size_bytes': (last - first + 1) * SECTOR,
                           'partn': index + 1, 'partname': name}
    return {'logical_sector_bytes': SECTOR, 'disk_bytes': DISK_BYTES, 'partitions': parts}


class Fixture(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix='onn11-gpt-test-'))
        self.addCleanup(shutil.rmtree, self.dir)

    def dumps(self, head_tail=None):
        head, tail = head_tail or disk()
        (self.dir / 'head.bin').write_bytes(head)
        (self.dir / 'tail.bin').write_bytes(tail)
        return self.dir / 'head.bin', self.dir / 'tail.bin'

    def read(self, head_tail=None):
        primary, backup = self.dumps(head_tail)
        return gptlib.GPT.read(SECTOR, primary=primary, backup=backup, disk_bytes=DISK_BYTES)


class ReadTests(Fixture):
    def test_measured_geometry_round_trips(self):
        gpt = self.read()
        self.assertEqual(gpt.primary.last, 14022650)
        self.assertEqual(gpt.partitions['super'].size(SECTOR), 6 * GIB)
        self.assertEqual(gpt.partitions['userdata'].first * SECTOR, 6545375232)
        self.assertEqual(gpt.partitions['metadata'].size(SECTOR), 64 * 1024**2)

    def test_matches_live_capture_when_present(self):
        captures = sorted((Path(__file__).resolve().parents[1] / 'reports').glob('physical-super-live*/storage.json'))
        captures = [path for path in captures if 'partn' in path.read_text()]
        if not captures:
            self.skipTest('no live capture with GPT entry numbers in this checkout')
        capture = json.loads(captures[-1].read_text())
        compared = gptlib.check_observed(self.read(), capture)
        self.assertEqual(compared['extent'], list(gptlib.AFFECTED))

    def test_observed_cross_check_reports_unverifiable_guids(self):
        compared = gptlib.check_observed(self.read(), observed())
        self.assertEqual(compared['entry_number'], list(gptlib.AFFECTED))
        self.assertEqual(compared['guid_unavailable'], list(gptlib.AFFECTED))

    def test_observed_cross_check_refuses_wrong_entry_number(self):
        capture = observed()
        capture['partitions']['metadata']['partn'] = 3
        with self.assertRaisesRegex(ValueError, 'entry number'):
            gptlib.check_observed(self.read(), capture)

    def test_qualcomm_ptool_protective_mbr_accepted(self):
        head, tail = disk()
        head = bytearray(head)
        struct.pack_into('<I', head, 446 + 12, 0xffffffff)
        self.assertEqual(self.read((bytes(head), tail)).primary.last, LAST_USABLE)
        struct.pack_into('<I', head, 446 + 12, 12345)
        with self.assertRaisesRegex(ValueError, 'Protective MBR'):
            self.read((bytes(head), tail))

    def test_header_crc_tamper_refused(self):
        head, tail = disk()
        head = bytearray(head)
        head[SECTOR + 40] ^= 1          # first_usable_lba byte, header CRC now stale
        with self.assertRaisesRegex(ValueError, 'header CRC'):
            self.read((bytes(head), tail))

    def test_table_crc_tamper_refused(self):
        head, tail = disk()
        head = bytearray(head)
        head[2 * SECTOR + 60] ^= 1      # inside an entry; table CRC now stale
        with self.assertRaisesRegex(ValueError, 'entry CRC'):
            self.read((bytes(head), tail))

    def test_primary_backup_disagreement_refused(self):
        head, _ = disk()
        _, other_tail = disk(attributes={'misc': 4})
        with self.assertRaisesRegex(ValueError, 'entry CRC|disagree'):
            self.read((head, other_tail))

    def test_overlapping_entries_refused(self):
        layout = [item if item[0] != 'vbmeta_system_a' else ('vbmeta_system_a', 1581575, 1581591) for item in LAYOUT]
        with self.assertRaisesRegex(ValueError, 'Overlapping'):
            self.read(disk(layout))


class ExpandTests(Fixture):
    def test_every_profile(self):
        gpt = self.read()
        for size in gptlib.PROFILES:
            with self.subTest(size=size):
                result = gpt.expand(size, 1024 * 1024)
                old, new = gpt.partitions, result.partitions
                delta = (size - 6) * GIB // SECTOR
                self.assertEqual(new['super'].first, old['super'].first)
                self.assertEqual(new['super'].size(SECTOR), size * GIB)
                for name in gptlib.RELOCATE:
                    self.assertEqual(new[name].first, old[name].first + delta)
                    self.assertEqual(new[name].size(SECTOR), old[name].size(SECTOR))
                self.assertEqual(new['userdata'].first, old['userdata'].first + delta)
                self.assertEqual(new['userdata'].last, old['userdata'].last)
                for name in old:
                    self.assertEqual((new[name].index, new[name].guid, new[name].type_guid, new[name].attributes),
                                     (old[name].index, old[name].guid, old[name].type_guid, old[name].attributes))
                for name in ('ssd', 'persist', 'misc', 'keystore', 'frp'):
                    self.assertEqual(new[name], old[name])
                for name in gptlib.AFFECTED:
                    self.assertEqual(new[name].first * SECTOR % (1024 * 1024), old[name].first * SECTOR % (1024 * 1024))
                # untouched GPT regions outside the table and headers
                self.assertEqual(result.primary_bytes[:SECTOR], gpt.primary_bytes[:SECTOR])
                self.assertEqual(len(result.backup_bytes), len(gpt.backup_bytes))

    def test_expanded_dumps_reparse_independently(self):
        result = self.read().expand(10, 1024 * 1024)
        reread = self.read((result.primary_bytes, result.backup_bytes))
        self.assertEqual(reread.partitions, result.partitions)
        table = reread.entries
        self.assertEqual(crc(table), struct.unpack_from('<I', reread.primary_bytes, SECTOR + 88)[0])
        self.assertEqual(crc(table), struct.unpack_from('<I', reread.backup_bytes, len(reread.backup_bytes) - SECTOR + 88)[0])

    def test_refusals(self):
        gpt = self.read()
        with self.assertRaisesRegex(ValueError, 'profile'):
            gpt.expand(7, 1024 * 1024)
        with self.assertRaisesRegex(ValueError, 'alignment residues'):
            gpt.expand(10, 8 * GIB)
        with self.assertRaisesRegex(ValueError, 'power-of-two'):
            gpt.expand(10, 3 * SECTOR)
        small = [item if item[0] != 'super' else ('super', 8712, 1581574) for item in LAYOUT]
        small = [item if item[0] != 'vbmeta_system_a' else ('vbmeta_system_a', 1581575, 1581591) for item in small]
        with self.assertRaisesRegex(ValueError, '6 GiB'):
            self.read(disk(small)).expand(10, 1024 * 1024)
        swapped = [item for item in LAYOUT if item[0] != 'metadata']
        swapped.insert(swapped.index(('vbmeta_system_a', 1581576, 1581591)), ('metadata', 1581576, 1597959))
        swapped = [('vbmeta_system_a', 1597960, 1597975) if n == 'vbmeta_system_a' else
                   ('vbmeta_system_b', 1597976, 1597991) if n == 'vbmeta_system_b' else (n, f, l) for n, f, l in swapped]
        with self.assertRaisesRegex(ValueError, 'topology'):
            self.read(disk(swapped)).expand(10, 1024 * 1024)

    def test_independent_parser_agrees(self):
        fdisk = shutil.which('fdisk') or shutil.which('/usr/sbin/fdisk')
        if not fdisk:
            self.skipTest('util-linux fdisk not installed')
        result = self.read().expand(10, 1024 * 1024)
        image = self.dir / 'lun0.img'
        with image.open('wb') as stream:     # sparse: only head and tail occupy blocks
            stream.write(result.primary_bytes)
            stream.seek(result.backup_offset)
            stream.write(result.backup_bytes)
        listing = subprocess.run([fdisk, '-b', str(SECTOR), '-l', '-o', 'Start,End,Name', str(image)],
                                 capture_output=True, text=True, check=True)
        self.assertNotIn('corrupt', listing.stdout + listing.stderr)
        rows = {line.split()[-1]: tuple(map(int, line.split()[:2])) for line in listing.stdout.splitlines()
                if line.strip() and line.split()[0].isdigit()}
        for name, part in result.partitions.items():
            self.assertEqual(rows[name], (part.first, part.last))


class CommandTests(Fixture):
    def run_cli(self, *args):
        primary, backup = self.dumps()
        return expander.main([args[0], '--sector-size', str(SECTOR), '--primary', str(primary), '--backup', str(backup),
                              '--disk-bytes', str(DISK_BYTES), *args[1:]])

    def test_plan_bundle_with_vbmeta_payloads(self):
        for name in ('vbmeta_system_a', 'vbmeta_system_b'):
            (self.dir / f'{name}.img').write_bytes(name.encode().ljust(65536, b'\0'))
        out = self.dir / 'plan'
        self.assertEqual(self.run_cli('plan', '--size-gib', '10', '--output', str(out),
                                      '--partition-image', f'vbmeta_system_a={self.dir / "vbmeta_system_a.img"}',
                                      '--partition-image', f'vbmeta_system_b={self.dir / "vbmeta_system_b.img"}'), 0)
        manifest = json.loads((out / 'manifest.json').read_text())
        self.assertEqual(manifest['payloads_missing'], [])
        self.assertEqual(manifest['userdata_shrink_bytes'], 4 * GIB)
        self.assertEqual((out / 'expanded/vbmeta_system_b.img').read_bytes()[:15], b'vbmeta_system_b')
        self.assertTrue(all(step['destructive'] for step in manifest['procedure']))
        reread = gptlib.GPT.read(SECTOR, primary=out / 'expanded/gpt-primary.bin', backup=out / 'expanded/gpt-backup.bin',
                                 disk_bytes=DISK_BYTES)
        self.assertEqual(reread.partitions['super'].size(SECTOR), 10 * GIB)

    def test_wrong_size_partition_dump_refused(self):
        (self.dir / 'short.img').write_bytes(b'\0' * 4096)
        self.assertEqual(self.run_cli('plan', '--partition-image', f'vbmeta_system_a={self.dir / "short.img"}'), 1)

    def test_formatted_partitions_are_never_copied(self):
        (self.dir / 'metadata.img').write_bytes(b'\0' * 4096)
        self.assertEqual(self.run_cli('restore', '--partition-image', f'metadata={self.dir / "metadata.img"}'), 1)

    def test_restore_refuses_incomplete_bundle(self):
        self.assertEqual(self.run_cli('restore', '--output', str(self.dir / 'restore')), 1)
        self.assertFalse((self.dir / 'restore').exists())
        self.assertEqual(self.run_cli('restore', '--dry-run'), 0)


if __name__ == '__main__':
    unittest.main()
