#!/usr/bin/env python3
"""Measure offline EROFS size from extracted trees and discard the trial images."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from firmware import write_json


def measure(tool, dump, temporary, root, name, exclude, label):
    source = root / name
    if not source.is_dir() or source.is_symlink():
        raise ValueError(f'Missing extracted source tree: {name}')
    if any(not (source / entry).is_dir() for entry in exclude):
        raise ValueError(f'Missing exclusion directory in {name}')
    target = Path(temporary) / f'{label}-{name}.erofs'
    args = ['--quiet', '-b4096', '-zlz4hc', '-C65536', '-T0', *[f'--exclude-path={entry}' for entry in exclude]]
    result = subprocess.run([tool, *args, target, source], capture_output=True, text=True, check=False)
    if result.returncode:
        raise ValueError(result.stderr.strip() or f'mkfs.erofs failed for {name}')
    for entry in exclude:
        check = subprocess.run([dump, f'--path=/{entry}', target], capture_output=True, text=True, check=False)
        if check.returncode == 0 and f'Path : /{entry}' in check.stdout:
            raise ValueError(f'Exclusion remained in the measurement image: {name}/{entry}')
    size = target.stat().st_size
    return {'partition': name, 'label': label, 'excluded_directories': exclude, 'image_bytes': size}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--partition', required=True, action='append', metavar='NAME[:EXCLUDE,EXCLUDE]')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    tool = shutil.which('mkfs.erofs')
    dump = shutil.which('dump.erofs')
    if not tool or not dump:
        raise SystemExit('mkfs.erofs and dump.erofs are required')
    try:
        selections = {}
        for value in args.partition:
            name, _, paths = value.partition(':')
            if name in selections or not name or not name.replace('_', '').isalnum():
                raise ValueError(f'Invalid partition name: {name}')
            entries = paths.split(',') if paths else []
            for entry in entries:
                parsed = PurePosixPath(entry)
                if parsed.is_absolute() or '..' in parsed.parts or not parsed.parts:
                    raise ValueError(f'Invalid excluded path: {entry}')
            selections[name] = entries
        with TemporaryDirectory(prefix='.erofs-measure-', dir=args.output.parent) as temp, ThreadPoolExecutor(max_workers=2) as pool:
            tasks = []
            for name, entries in selections.items():
                tasks.append(pool.submit(measure, tool, dump, temp, args.root, name, [], 'baseline'))
                if entries:
                    tasks.append(pool.submit(measure, tool, dump, temp, args.root, name, entries, 'without_selected_preloads'))
            measurements = []
            for task in tasks:
                item = task.result()
                print(f"{item['partition']} {item['label']} {item['image_bytes']:,} bytes", flush=True)
                measurements.append(item)
        version = subprocess.run([tool, '-V'], capture_output=True, text=True, check=False)
        write_json(args.output, {'tool_version': (version.stdout or version.stderr).strip(), 'measurements': measurements,
                   'assumptions': 'Unprivileged exports, LZ4HC, 4 KiB blocks, 64 KiB physical clusters. Trial images discarded. Sizes exclude AVB overhead and validated production filesystem metadata.'})
        return 0
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
