#!/usr/bin/env python3
"""Calculate offline capacity bounds for replacing Android system-side images."""

import argparse
import json
from pathlib import Path
import re
import sys

from firmware import write_json


SECTOR = 512
BLOCK = 4096
MIB = 1024 * 1024
HARDWARE = ('odm', 'vendor', 'system_dlkm', 'vendor_dlkm')
CORE = ('system', 'system_ext', 'product')
EXTENT = re.compile(r'^\s+(\d+) \.\. (\d+) (linear \S+ \d+|zero)\s*$', re.M)


def layout_for_slot(text, slot):
    slots = re.split(r'^Slot (\d+):\s*$', text, flags=re.M)
    sections = dict(zip(slots[1::2], slots[2::2]))
    if slot not in sections:
        raise ValueError(f'No metadata dump for slot {slot}')
    section = sections[slot]
    partition_text, remainder = section.split('Super partition layout:', 1)
    physical_text, remainder = remainder.split('Block device table:', 1)
    device_text, group_text = remainder.split('Group table:', 1)
    device = re.search(r'Partition name: super\s+First sector: (\d+)\s+Size: (\d+) bytes', device_text)
    if not device or len(re.findall(r'^\s+Partition name:', device_text, re.M)) != 1:
        raise ValueError('Expected a single physical super block device')
    first, capacity = int(device[1]) * SECTOR, int(device[2])
    block_names = list(re.finditer(r'^\s+Name: ([\w-]+)\s*$', partition_text, re.M))
    partitions = {}
    for index, match in enumerate(block_names):
        end = block_names[index + 1].start() if index + 1 < len(block_names) else len(partition_text)
        entry = partition_text[match.end():end]
        group = re.search(r'^\s+Group: ([\w-]+)\s*$', entry, re.M)
        if group is None or match[1] in partitions:
            raise ValueError(f'Invalid logical partition declaration: {match[1]}')
        expected = 0
        physical = 0
        for extent in EXTENT.finditer(entry):
            start, last = int(extent[1]), int(extent[2])
            if start != expected or last < start:
                raise ValueError(f'Invalid logical extents in {match[1]}')
            expected = last + 1
            if extent[3].startswith('linear super '):
                physical += (last + 1 - start) * SECTOR
            elif extent[3] != 'zero':
                raise ValueError('Unsupported physical extent target')
        partitions[match[1]] = {'group': group[1], 'logical_bytes': expected * SECTOR, 'allocated_bytes': physical}
    groups = {name: int(size) for name, size in re.findall(r'Name: ([\w-]+)\s+Maximum size: (\d+) bytes', group_text)}
    ranges = [(int(start) * SECTOR, int(end) * SECTOR, name, int(count) * SECTOR)
              for start, end, name, count in re.findall(r'^super: (\d+) \.\. (\d+): ([\w-]+) \((\d+) sectors\)', physical_text, re.M)]
    allocated = {name: 0 for name in partitions}
    last_end = first
    largest_gap = 0
    for start, end, name, length in sorted(ranges):
        if not last_end <= start < end <= capacity or end - start != length or name not in allocated:
            raise ValueError('Invalid or overlapping physical extents')
        largest_gap = max(largest_gap, start - last_end)
        allocated[name] += length
        last_end = end
    if not ranges or any(allocated[name] != item['allocated_bytes'] for name, item in partitions.items()):
        raise ValueError('Physical extent summary does not match partition table')
    return {'physical_bytes': capacity, 'first_usable_byte': first, 'partitions': partitions, 'group_max_bytes': groups,
            'allocated_bytes': sum(allocated.values()), 'largest_free_gap_bytes': max(largest_gap, capacity - last_end)}


def rounded(size):
    return (size + BLOCK - 1) // BLOCK * BLOCK


def plan(text, donor, reserve, overrides):
    slot = re.search(r'^Current slot: (_[ab])\s*$', text, re.M)
    if not slot:
        raise ValueError('Active slot is missing from lpdump')
    suffix = slot[1]
    selected = '0' if suffix == '_a' else '1'
    layout = layout_for_slot(text, selected)
    hardware = {name: layout['partitions'][name + suffix]['logical_bytes'] for name in HARDWARE}
    active_group = layout['partitions']['system' + suffix]['group']
    group_limit = layout['group_max_bytes'][active_group]
    if not group_limit or any(value == 0 for value in hardware.values()):
        raise ValueError('Missing required target hardware partition or group capacity')
    hardware_bytes = sum(rounded(size) for size in hardware.values())
    other_group_bytes = sum(item['allocated_bytes'] for item in layout['partitions'].values()
                            if item['group'] != active_group)
    available_physical = layout['physical_bytes'] - layout['first_usable_byte'] - other_group_bytes
    effective = min(group_limit, available_physical) - reserve
    if effective <= hardware_bytes:
        raise ValueError('Budget is smaller than the required hardware side')
    images = {name: partition['target']['size'] for name, partition in donor['partitions'].items()
              if (name in CORE or name.startswith('my_')) and partition.get('target')}
    if any(name not in images for name in CORE):
        raise ValueError('Donor manifest is missing a core system partition')

    def budget(name, sizes):
        system_bytes = sum(rounded(size) for size in sizes.values())
        required = hardware_bytes + system_bytes
        return {'name': name, 'image_sizes': sizes, 'donor_aligned_bytes': system_bytes,
                'group_required_bytes': required, 'group_headroom_bytes': group_limit - required,
                'physical_headroom_with_existing_other_groups_bytes': available_physical - required,
                'headroom_with_selected_reserve_bytes': effective - required}

    for name, size in overrides.items():
        if name not in images or size <= 0:
            raise ValueError(f'Invalid measured image override: {name}')
    scenarios = [budget('all donor system-side partitions', images),
                 budget('system, system_ext and product size reference', {name: images[name] for name in CORE})]
    if overrides:
        scenarios.append(budget('full layout with measured repack sizes', {**images, **overrides}))
    return {'source': 'live lpdump metadata and donor payload image lengths', 'active_slot': suffix,
            'metadata_slot': int(selected), 'layout': layout, 'preserved_hardware': hardware,
            'physical_free_bytes_now': layout['physical_bytes'] - layout['first_usable_byte'] - layout['allocated_bytes'],
            'group': active_group, 'group_limit_bytes': group_limit, 'other_group_allocated_bytes': other_group_bytes,
            'user_selected_reserve_bytes': reserve, 'maximum_donor_bytes_with_current_other_groups': effective - hardware_bytes,
            'maximum_donor_bytes_group_only': group_limit - reserve - hardware_bytes,
            'scenarios': scenarios}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('lpdump', type=Path)
    parser.add_argument('donor_audit', type=Path)
    parser.add_argument('--image', action='append', default=[], metavar='PARTITION=PATH', help='substitute a locally measured image in a separate scenario')
    parser.add_argument('--image-bytes', action='append', default=[], metavar='PARTITION=BYTES', help='substitute a measured size without retaining the image')
    parser.add_argument('--reserve-mib', type=int, default=0)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    try:
        if args.reserve_mib < 0:
            raise ValueError('Reserve must be nonnegative')
        overrides = {}
        for image in args.image:
            name, filename = image.split('=', 1)
            overrides[name] = Path(filename).stat().st_size
        for image in args.image_bytes:
            name, size = image.split('=', 1)
            if name in overrides:
                raise ValueError(f'Duplicate image override: {name}')
            overrides[name] = int(size)
        report = plan(args.lpdump.read_text(), json.loads(args.donor_audit.read_text()), args.reserve_mib * MIB, overrides)
        if args.output:
            write_json(args.output, report)
        else:
            print(json.dumps(report, indent=2))
        return 0
    except (OSError, ValueError, KeyError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
