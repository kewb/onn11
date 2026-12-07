#!/usr/bin/env python3
"""Capture read-only onn11 UFS geometry and Virtual A/B allocation evidence."""

import argparse
import importlib
import re
import subprocess
import sys
from pathlib import Path

from firmware import write_json
from onn11_gpt import AFFECTED


LAYOUT = importlib.import_module('plan-super')
STORAGE = '''for k in logical_block_size physical_block_size minimum_io_size optimal_io_size; do
    printf '%s=' "$k"; cat /sys/class/block/sda/queue/$k
done
printf 'disk_512_sectors='; cat /sys/class/block/sda/size
for p in super vbmeta_system_a vbmeta_system_b metadata userdata; do
    path=$(readlink -f /dev/block/by-name/$p)
    n=${path##*/}
    printf 'partition=%s:%s:%s:%s\\n' "$p" "$n" "$(cat /sys/class/block/$n/start)" "$(cat /sys/class/block/$n/size)"
    printf 'guid='; sed -n 's/^PARTUUID=//p' /sys/class/block/$n/uevent; printf '\\n'
    printf 'partn='; sed -n 's/^PARTN=//p' /sys/class/block/$n/uevent; printf '\\n'
    printf 'partname='; sed -n 's/^PARTNAME=//p' /sys/class/block/$n/uevent; printf '\\n'
done
printf 'ufs_vendor='; cat /sys/class/block/sda/device/vendor; printf '\\n'
printf 'ufs_model='; cat /sys/class/block/sda/device/model; printf '\\n'
for n in sda sda6 sda7 sda8 sda9 sda10; do
    if [ -r /dev/block/$n ]; then printf 'raw=%s:readable\\n' "$n";
    else printf 'raw=%s:restricted\\n' "$n"; fi
done
printf 'ufs='; ls -d /sys/devices/platform/soc/*ufshc /sys/bus/platform/drivers/ufshcd-qcom 2>/dev/null
'''


def storage_geometry(output):
    root = {}
    parts = {}
    access = {}
    recent = None
    for line in output.splitlines():
        key, _, value = line.strip().partition('=')
        if key == 'partition':
            recent, node, start, count = value.split(':')
            if recent not in AFFECTED or not node.startswith('sda'):
                raise ValueError('Storage source differs from the expected onn11 UFS LUN')
            parts[recent] = {'node': node, 'offset_bytes': int(start) * 512, 'size_bytes': int(count) * 512}
        elif key == 'guid' and recent and value:
            parts[recent]['guid'] = value
        elif key == 'partn' and recent and value:
            parts[recent]['partn'] = int(value)
        elif key == 'partname' and recent and value:
            parts[recent]['partname'] = value
        elif key == 'raw':
            node, state = value.split(':')
            access[node] = state
        elif key:
            root[key] = value
    sector = int(root['logical_block_size'])
    for part in parts.values():
        part['first_native_lba'], remainder = divmod(part['offset_bytes'], sector)
        length, tail = divmod(part['size_bytes'], sector)
        if remainder or tail:
            raise ValueError('Kernel sector reports are incompatible with native GPT sector size')
        part['last_native_lba'] = part['first_native_lba'] + length - 1
    return {'logical_sector_bytes': sector, 'physical_sector_bytes': int(root['physical_block_size']),
            'disk_bytes': int(root['disk_512_sectors']) * 512, 'optimal_io_bytes': int(root['optimal_io_size']),
            'partitions': parts, 'raw_shell_access': access, 'gpt_copies': 'not acquired by this read-only metadata probe',
            'guid_source': 'PARTUUID' if any('guid' in p for p in parts.values()) else 'unavailable: kernel uevent omits PARTUUID',
            'ufs_device': {'vendor': root.get('ufs_vendor', '').strip(), 'model': root.get('ufs_model', '').strip()},
            'qcom_ufs_controller_observed': bool(root.get('ufs'))}


def snapshot_summary(text, queries):
    appearances = re.findall(r'^Slot (\d+):', text, re.M)
    declared = re.search(r'^Metadata slot count: (\d+)', text, re.M)
    metadata_max = re.search(r'^Metadata max size: (\d+) bytes', text, re.M)
    active = re.search(r'^Current slot: (_[ab])', text, re.M)
    if not declared or not metadata_max or not active:
        raise ValueError('Incomplete logical partition discovery')
    active_metadata_slot = '0' if active[1] == '_a' else '1'
    layouts = {slot: LAYOUT.layout_for_slot(text, slot) for slot in appearances}
    live = layouts[active_metadata_slot]
    cow = {name: value['allocated_bytes'] for name, value in live['partitions'].items() if value['group'] == 'cow'}
    inactive = {name: value['allocated_bytes'] for name, value in live['partitions'].items()
                if name.endswith('_b' if active[1] == '_a' else '_a') and value['group'] != 'cow'}
    update = re.search(r'^Update state: (.+)$', text, re.M)
    return {'active_slot': active[1], 'metadata_max_bytes': int(metadata_max[1]), 'metadata_slot_count': int(declared[1]),
            'metadata_slots_visible': list(map(int, appearances)), 'metadata_slots': layouts, 'individual_slot_queries': queries,
            'virtual_ab': 'virtual_ab_device' in text, 'lpdump_update_state': update[1].strip() if update else None,
            'active_cow_partitions_bytes': cow, 'total_cow_bytes': sum(cow.values()), 'inactive_extents_in_active_map_bytes': inactive,
            'physical_free_bytes': live['physical_bytes'] - live['first_usable_byte'] - live['allocated_bytes'],
            'clean_layout_assumption': 'Rebuild a single populated slot from verified immutable images, without copying any existing snapshot allocations.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--adb', required=True)
    parser.add_argument('--serial')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    prefix = [args.adb, '-s', args.serial] if args.serial else [args.adb, '-d']

    def shell(command):
        return subprocess.run([*prefix, 'shell', '-T', command], capture_output=True, text=True, errors='replace', timeout=25, check=False)

    try:
        model = shell('getprop ro.product.model')
        product = shell('getprop ro.product.device')
        if model.returncode or model.stdout.strip() != '100146660' or product.returncode or product.stdout.strip() != 'onn11TabletPro':
            raise ValueError('Expected an authorized onn11TabletPro; use --serial if multiple USB devices are present')
        args.output.mkdir(mode=0o700)

        def capture(name, command):
            result = shell(command)
            (args.output / f'{name}.txt').write_text(result.stdout, encoding='utf-8')
            (args.output / f'{name}.stderr').write_text(result.stderr, encoding='utf-8')
            return result

        storage = storage_geometry(capture('storage', STORAGE).stdout)
        layout = capture('lpdump-all', 'lpdump --all')
        slots = re.search(r'^Metadata slot count: (\d+)', layout.stdout, re.M)
        if layout.returncode or not slots or not 1 <= int(slots[1]) <= 8:
            raise ValueError('Could not read lpdump metadata')
        queries = {}
        for slot in range(int(slots[1])):
            result = capture(f'lpdump-slot-{slot}', f'lpdump --slot={slot}')
            queries[slot] = {'exit_code': result.returncode, 'stdout_bytes': len(result.stdout.encode()),
                             'stderr_bytes': len(result.stderr.encode())}
        for name, cmd in (('bootctl', 'bootctl get-snapshot-merge-status'), ('update-engine', 'update_engine_client --status'),
                          ('snapshotctl', 'snapshotctl dump'), ('snapshot-directory', 'ls -ld /metadata/ota /metadata/ota/snapshots')):
            result = capture(name, cmd)
            queries[name] = {'exit_code': result.returncode, 'stdout_bytes': len(result.stdout.encode()),
                             'stderr_bytes': len(result.stderr.encode())}
        write_json(args.output / 'storage.json', storage)
        write_json(args.output / 'snapshots.json', snapshot_summary(layout.stdout, queries))
        print(args.output)
        return 0
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
