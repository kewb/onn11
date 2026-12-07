#!/usr/bin/env python3
"""Plan onn11 physical super expansion and generate offline GPT and pre-change restore bundles.

Nothing here talks to a device.  Inputs are local files:

* the GPT, as either one complete LUN0 image (--disk-image) or the pair of
  head/tail dumps (--primary/--backup) plus the LUN capacity (--disk-bytes);
* optionally, raw dumps of individual partitions (--partition-image NAME=PATH).

Commands
  inspect   decode and validate both GPT copies
  plan      build the expanded GPT for one profile (8, 9, 10 or 12 GiB) and, when
            partition dumps are given, stage the payloads that must be rewritten at
            their new offsets
  restore   stage the exact current GPT and partition contents (a pre-change state
            restore, not stock firmware) needed to return
            LUN0 to its current layout

`metadata` and `userdata` are never copied.  Shrinking userdata already forces a
userdata format, and metadata only holds that userdata's encryption state, so both are
listed as format steps in every procedure.
"""

import argparse
from contextlib import contextmanager
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from uuid import UUID

from firmware import write_json
from onn11_gpt import AFFECTED, GIB, GPT, PROFILES, RELOCATE, check_observed, hash_bytes, regular, stream_partition


COPIED = ('vbmeta_system_a', 'vbmeta_system_b')          # contents must survive a move
FORMATTED = ('metadata', 'userdata')                      # recreated, never copied
RESTORE_REQUIRED = ('super', *COPIED)
TRANSPORT = ('No GPT write path is verified for this tablet. Candidates: (1) Qualcomm ABL '
             '"fastboot flash partition:0" with a layout taken from pinned CLO abl source, (2) EDL Firehose '
             'with a signed programmer for this OEM, (3) root dd from a booted recovery. Each must first be '
             'proven by rewriting the unchanged original GPT and reading it back.')


@contextmanager
def staged_output(destination, required=0):
    if destination.exists() or destination.is_symlink():
        raise ValueError(f'Output already exists: {destination}')
    if required > shutil.disk_usage(destination.parent).free:
        raise ValueError(f'Not enough space for {required:,} bytes of offline artifacts')
    with TemporaryDirectory(prefix='.onn11-gpt-', dir=destination.parent) as temp:
        stage = Path(temp) / 'result'
        stage.mkdir(mode=0o700)
        yield stage
        if destination.exists() or destination.is_symlink():
            raise ValueError(f'Output became occupied: {destination}')
        os.rename(stage, destination)


def regions(gpt):
    return [('gpt-primary.bin', 0, gpt.primary_bytes), ('gpt-backup.bin', gpt.backup_offset, gpt.backup_bytes)]


def hashes(gpt, output=None):
    result = []
    for name, offset, contents in regions(gpt):
        result.append({'file': name, 'offset_bytes': offset, 'size_bytes': len(contents), 'sha256': hash_bytes(contents)})
        if output:
            (output / name).write_bytes(contents)
    return result


def geometry(gpt):
    return {'native_sector_bytes': gpt.sector, 'disk_bytes': gpt.disk_bytes, 'disk_guid': str(UUID(bytes_le=gpt.primary.disk_guid)),
            'first_usable_lba': gpt.primary.first, 'last_usable_lba': gpt.primary.last,
            'partitions': [p.describe(gpt.sector) for p in sorted(gpt.partitions.values(), key=lambda part: part.first)]}


def source_identity(path):
    info = regular(path)
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def partition_sources(args, gpt):
    """Map partition name -> (file, partition view addressing that file) for each available source."""
    sources = {}
    for item in args.partition_image:
        name, _, filename = item.partition('=')
        if name not in AFFECTED or not filename:
            raise ValueError(f'--partition-image expects one of {", ".join(AFFECTED)}=PATH')
        if name in FORMATTED:
            raise ValueError(f'{name} is formatted, not restored; do not supply its contents')
        if name in sources:
            raise ValueError(f'Duplicate partition image: {name}')
        path, part = Path(filename), gpt.partitions[name]
        actual, expected = regular(path).st_size, part.size(gpt.sector)
        if actual != expected:
            raise ValueError(f'{name} dump is {actual:,} bytes; the GPT entry is {expected:,} bytes')
        sources[name] = (path, replace(part, first=0, last=part.last - part.first))
    if args.disk_image:
        for name in RESTORE_REQUIRED:
            sources.setdefault(name, (args.disk_image, gpt.partitions[name]))
    return sources


def procedure(kind, profile=None):
    if kind == 'expand':
        steps = [f'Write expanded primary and backup GPT (super = {profile} GiB); read both back and compare SHA-256',
                 'Write vbmeta_system_a.img and vbmeta_system_b.img at their new offsets',
                 'Flash a super image whose liblp metadata matches the new size (plan-lp-metadata.py)']
    else:
        steps = ['Write original primary and backup GPT; read both back and compare SHA-256',
                 'Write vbmeta_system_a.img, vbmeta_system_b.img and super.img to their original offsets']
    steps += ['Format metadata (erase; first boot recreates it)', 'Format userdata (factory reset; all user data lost)']
    return [{'step': index + 1, 'action': text, 'destructive': True} for index, text in enumerate(steps)]


def expand_report(args, gpt, expanded):
    moves = [{'partition': name, 'from_offset_bytes': gpt.partitions[name].first * gpt.sector,
              'to_offset_bytes': expanded.partitions[name].first * gpt.sector,
              'size_bytes': gpt.partitions[name].size(gpt.sector),
              'contents': 'copied' if name in COPIED else 'formatted'} for name in RELOCATE]
    shrink = gpt.partitions['userdata'].size(gpt.sector) - expanded.partitions['userdata'].size(gpt.sector)
    return {'schema': 2, 'device_profile': 'onn11TabletPro / 100146660 (UFS LUN0)', 'profile_gib': args.size_gib,
            'target_super_bytes': args.size_gib * GIB, 'required_alignment_bytes': args.alignment,
            'userdata_shrink_bytes': shrink,
            'before': geometry(gpt), 'after': geometry(expanded), 'original_gpt': hashes(gpt), 'expanded_gpt': hashes(expanded),
            'moves': moves, 'procedure': procedure('expand', args.size_gib), 'transport_status': TRANSPORT}


def main(argv=None):
    root = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = root.add_subparsers(dest='command', required=True)
    for command in ('inspect', 'plan', 'restore'):
        parser = sub.add_parser(command)
        parser.add_argument('--sector-size', required=True, type=int, choices=(512, 4096))
        parser.add_argument('--disk-image', type=Path)
        parser.add_argument('--primary', type=Path)
        parser.add_argument('--backup', type=Path)
        parser.add_argument('--disk-bytes', type=int)
        parser.add_argument('--partition-image', action='append', default=[], metavar='NAME=PATH',
                            help='raw dump of super, vbmeta_system_a or vbmeta_system_b')
        parser.add_argument('--observed', type=Path, help='cross-check against audit-super-device.py storage.json')
        parser.add_argument('--output', type=Path)
        parser.add_argument('--dry-run', action='store_true')
        if command == 'plan':
            parser.add_argument('--size-gib', type=int, choices=PROFILES, default=10)
            parser.add_argument('--alignment', type=int, default=1024 * 1024)
    args = root.parse_args(argv)
    try:
        if args.disk_image and any((args.primary, args.backup, args.disk_bytes)):
            raise ValueError('Select one raw disk image or the pair of GPT dumps with disk capacity')
        if not args.disk_image and not all((args.primary, args.backup, args.disk_bytes)):
            raise ValueError('A raw disk image or both GPT dumps and disk capacity are required')
        gpt = GPT.read(args.sector_size, args.disk_image, args.primary, args.backup, args.disk_bytes)
        for name in AFFECTED:
            if name not in gpt.partitions:
                raise ValueError(f'Required original partition missing: {name}')
        sources = partition_sources(args, gpt)
        inputs = {p for p in (args.disk_image, args.primary, args.backup) if p} | {path for path, _ in sources.values()}
        identities = {path: source_identity(path) for path in inputs}
        observed = check_observed(gpt, json.loads(args.observed.read_text())) if args.observed else None
        copy = []
        if args.command == 'inspect':
            report = {'geometry': geometry(gpt), 'gpt_regions': hashes(gpt)}
        elif args.command == 'plan':
            expanded = gpt.expand(args.size_gib, args.alignment)
            report = expand_report(args, gpt, expanded)
            copy = [name for name in COPIED if name in sources]
            report['payloads_missing'] = [name for name in COPIED if name not in sources]
        else:
            missing = [name for name in RESTORE_REQUIRED if name not in sources]
            if missing and args.output and not args.dry_run:
                raise ValueError('Restore bundle needs dumps of: ' + ', '.join(missing))
            report = {'schema': 2, 'scope': 'Original LUN0 GPT plus every partition whose bytes the expansion overwrites',
                      'original': geometry(gpt), 'gpt_regions': hashes(gpt),
                      'partitions': {name: gpt.partitions[name].describe(gpt.sector) for name in AFFECTED},
                      'payloads_missing': missing, 'procedure': procedure('restore'), 'transport_status': TRANSPORT}
            copy = list(RESTORE_REQUIRED)
        if observed:
            report['observed_cross_check'] = observed
        if not args.output or args.dry_run:
            print(json.dumps(report, indent=2))
            return 0
        required = sum(gpt.partitions[name].size(gpt.sector) for name in copy)
        with staged_output(args.output, required) as stage:
            if args.command == 'plan':
                for folder, table in (('original', gpt), ('expanded', expanded)):
                    (stage / folder).mkdir()
                    hashes(table, stage / folder)
                target = stage / 'expanded'
            else:
                hashes(gpt, stage)
                target = stage
            report['artifacts'] = {name: stream_partition(sources[name][0], sources[name][1], gpt.sector, target / f'{name}.img')
                                   for name in copy}
            if any(source_identity(path) != identity for path, identity in identities.items()):
                raise ValueError('An input file changed during the operation')
            write_json(stage / 'manifest.json', report)
        print(args.output / 'manifest.json')
        return 0
    except (OSError, ValueError, KeyError, UnicodeError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
