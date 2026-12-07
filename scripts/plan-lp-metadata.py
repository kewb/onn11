#!/usr/bin/env python3
"""Plan liblp metadata for an expanded onn11 super and emit the matching lpmake invocation.

Geometry is taken from the live lpdump (metadata size, slot count, Virtual A/B flag,
group naming, the 4 MiB group slack used by stock), so the new layout differs from
stock only in device size.  The onn. hardware partitions (vendor, odm, vendor_dlkm,
system_dlkm) keep their measured sizes; the system side comes from the ColorOS donor.

Two donor layouts are evaluated:
  separate  every donor partition (system, system_ext, product, my_*) is its own
            logical partition, as on the OnePlus donor; needs my_* fstab entries
  folded    my_* trees live inside system (pipa-style); size is estimated as the sum

Without --build nothing is written except the optional JSON report.  --build runs a
pinned lpmake on local image files and validates the result with lpdump; both tools
must be on PATH (they are not installed yet: see docs/super-expansion.md).
"""

import argparse
import importlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

from firmware import write_json


LAYOUT = importlib.import_module('plan-super')
GIB, MIB = 1024**3, 1024**2
PROFILES = (6, 8, 9, 10, 12)
HARDWARE = ('vendor', 'odm', 'vendor_dlkm', 'system_dlkm')
CORE = ('system', 'system_ext', 'product')
RESERVED = 4096                 # LP_PARTITION_RESERVED_BYTES
GEOMETRY = 4096                 # LP_METADATA_GEOMETRY_SIZE, stored twice


def round_up(value, block):
    return (value + block - 1) // block * block


def live_geometry(text):
    active = re.search(r'^Current slot: (_[ab])', text, re.M)
    size = re.search(r'^Metadata max size: (\d+) bytes', text, re.M)
    slots = re.search(r'^Metadata slot count: (\d+)', text, re.M)
    if not (active and size and slots):
        raise ValueError('lpdump lacks slot, metadata size or slot count')
    layout = LAYOUT.layout_for_slot(text, '0' if active[1] == '_a' else '1')
    group = layout['partitions']['system' + active[1]]['group']
    base = group[:-2] if group.endswith(active[1]) else group
    hardware = {name: layout['partitions'][name + active[1]]['logical_bytes'] for name in HARDWARE}
    return {'active_slot': active[1], 'metadata_max_bytes': int(size[1]), 'metadata_slots': int(slots[1]),
            'virtual_ab': 'virtual_ab_device' in text, 'group_base': base,
            'group_slack_bytes': layout['physical_bytes'] - layout['group_max_bytes'][group],
            'first_usable_byte': layout['first_usable_byte'], 'stock_super_bytes': layout['physical_bytes'],
            'hardware_bytes': hardware}


def first_usable(metadata_max, slots, alignment):
    return round_up(RESERVED + 2 * GEOMETRY + 2 * slots * metadata_max, alignment)


def donor_sets(donor, overrides):
    sizes = {name: part['target']['size'] for name, part in donor['partitions'].items()
             if (name in CORE or name.startswith('my_')) and part.get('target')}
    if any(name not in sizes for name in CORE):
        raise ValueError('Donor audit lacks system, system_ext or product')
    sizes.update(overrides)
    folded = {name: size for name, size in sizes.items() if not name.startswith('my_')}
    folded['system'] += sum(size for name, size in sizes.items() if name.startswith('my_'))
    return {'separate': sizes, 'folded': folded}


def profile(geo, gib, contents, alignment):
    device = gib * GIB
    start = first_usable(geo['metadata_max_bytes'], geo['metadata_slots'], alignment)
    if start != geo['first_usable_byte']:
        raise ValueError(f'liblp first-usable calculation {start} disagrees with live metadata {geo["first_usable_byte"]}')
    group_max = device - geo['group_slack_bytes']
    allocated = {name: round_up(size, alignment) for name, size in contents.items()}
    required = sum(allocated.values())
    return {'profile_gib': gib, 'device_bytes': device, 'group_max_bytes': group_max,
            'required_bytes': required, 'group_headroom_bytes': group_max - required,
            'physical_headroom_bytes': device - start - required,
            'fits': required <= group_max and required <= device - start}


def lpmake_args(geo, gib, contents, images, output, sparse=True):
    # Populate the slot the device boots from (live: _b, which holds the verified 049 boot
    # chain); the other slot's partitions are declared empty, as fastbootd/OTA expect.
    suffix = geo['active_slot']
    other = '_a' if suffix == '_b' else '_b'
    group_max = gib * GIB - geo['group_slack_bytes']
    args = ['lpmake', '--metadata-size', str(geo['metadata_max_bytes']), '--metadata-slots', str(geo['metadata_slots']),
            '--super-name', 'super', '--device', f'super:{gib * GIB}',
            '--group', f'{geo["group_base"]}_a:{group_max}', '--group', f'{geo["group_base"]}_b:{group_max}']
    if geo['virtual_ab']:
        args.append('--virtual-ab')
    for name in contents:
        image = images.get(name)
        size = Path(image).stat().st_size if image else contents[name]
        args += ['--partition', f'{name}{suffix}:readonly:{size}:{geo["group_base"]}{suffix}']
        args += ['--partition', f'{name}{other}:readonly:0:{geo["group_base"]}{other}']
        if image:
            args += ['--image', f'{name}{suffix}={image}']
    if sparse:
        args.append('--sparse')
    return args + ['--output', str(output)]


LOCAL_LPMAKE = Path(__file__).resolve().parents[1] / 'tools/lptools/bin/lpmake'


def build(args_list, output, images, suffix):
    """Run lpmake (raw output), then verify it with the independent lpmeta reader:
    checksums of every metadata copy, extent bounds/overlap, and every partition's bytes."""
    lpmake = shutil.which('lpmake') or (str(LOCAL_LPMAKE) if LOCAL_LPMAKE.exists() else None)
    if not lpmake:
        raise ValueError('lpmake not found; run tools/build-lptools.sh')
    if Path(output).exists():
        raise ValueError(f'Output already exists: {output}')
    subprocess.run([lpmake, *args_list[1:]], check=True)
    lpmeta = importlib.import_module('lpmeta')
    result = lpmeta.read(output, fresh=True)
    parts = {p['name']: p for p in result['metadata']['partitions']}
    result['verified'] = {name: lpmeta.verify_payload(output, parts[name + suffix], path) for name, path in images.items()}
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('lpdump', type=Path, help='live "lpdump --all" output')
    parser.add_argument('donor_audit', type=Path, help='reports/cos17-userspace-audit.json')
    parser.add_argument('--alignment', type=int, default=MIB)
    parser.add_argument('--image-bytes', action='append', default=[], metavar='PARTITION=BYTES',
                        help='substitute a measured donor image size (e.g. a repacked my_product)')
    parser.add_argument('--image', action='append', default=[], metavar='PARTITION=PATH',
                        help='image file for --build (all donor and hardware partitions required)')
    parser.add_argument('--layout', choices=('separate', 'folded'), default='separate')
    parser.add_argument('--size-gib', type=int, choices=PROFILES[1:], default=10)
    parser.add_argument('--build', type=Path, metavar='SUPER_IMG', help='run lpmake for --size-gib/--layout')
    parser.add_argument('--output', type=Path, help='write the JSON report here')
    args = parser.parse_args(argv)
    try:
        geo = live_geometry(args.lpdump.read_text())
        overrides = {}
        for item in args.image_bytes:
            name, _, value = item.partition('=')
            overrides[name] = int(value)
        images = {}
        for item in args.image:
            name, _, value = item.partition('=')
            images[name] = value
        report = {'schema': 1, 'live_geometry': geo, 'alignment_bytes': args.alignment, 'layouts': {}}
        sets = donor_sets(json.loads(args.donor_audit.read_text()), overrides)
        for layout, donor in sets.items():
            contents = {**donor, **geo['hardware_bytes']}
            report['layouts'][layout] = {
                'partitions_bytes': contents,
                'profiles': [profile(geo, gib, contents, args.alignment) for gib in PROFILES],
                'lpmake': lpmake_args(geo, args.size_gib, contents, images, args.build or 'super.img')}
        selected = report['layouts'][args.layout]
        if args.build:
            missing = [name for name in selected['partitions_bytes'] if name not in images]
            if missing:
                raise ValueError('--build needs --image for: ' + ', '.join(missing))
            chosen = next(p for p in selected['profiles'] if p['profile_gib'] == args.size_gib)
            if not chosen['fits']:
                raise ValueError(f'{args.layout} layout does not fit {args.size_gib} GiB')
            raw = lpmake_args(geo, args.size_gib, selected['partitions_bytes'], images, args.build, sparse=False)
            report['build'] = build(raw, args.build, images, geo['active_slot'])
        if args.output:
            write_json(args.output, report)
        else:
            print(json.dumps(report, indent=2))
        return 0
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
