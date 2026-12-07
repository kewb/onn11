#!/usr/bin/env python3
"""Add ColorOS EROFS and my_* first-stage mounts to an onn. fstab.

* After each ext4 line for system, system_ext and product, insert an equivalent EROFS
  line (fs_mgr tries same-mount-point entries in order and keeps the one that mounts).
  The onn. flags are kept unchanged.
* After the product lines, add one EROFS line per ColorOS my_* partition, modelled on
  the donor's first-stage fstab: logical, first_stage_mount, slotselect, nofail.  The
  donor's avb_keys=/vendor/etc/oplus_avb.pubkey is dropped: that key is not on the onn.
  vendor, and vbmeta_b already disables verification (flags=3).

Idempotent: refuses input that already contains EROFS or my_* entries.
"""

import argparse
from pathlib import Path
import sys


EROFS_FOR = ('system', 'system_ext', 'product')
MY_PARTITIONS = ('my_product', 'my_engineering', 'my_carrier', 'my_region', 'my_heytap',
                 'my_stock', 'my_bigball', 'my_manifest')
MY_FLAGS = 'wait,slotselect,logical,first_stage_mount,nofail'


def patch(text):
    lines = text.splitlines()
    if any(' erofs ' in f' {line} ' for line in lines) or any(line.split()[:1] and line.split()[0].startswith('my_') for line in lines):
        raise ValueError('fstab already has EROFS or my_* entries')
    out, done = [], set()
    for line in lines:
        out.append(line)
        fields = line.split()
        if len(fields) >= 5 and not line.lstrip().startswith('#') and fields[0] in EROFS_FOR and fields[2] == 'ext4':
            out.append(f'{fields[0]:<55} {fields[1]:<25} erofs   {"ro":<52} {fields[4]}')
            done.add(fields[0])
            if fields[0] == 'product':
                out.append('# ColorOS 17 my_* partitions (EROFS, first stage)')
                out += [f'{name:<55} {"/" + name:<25} erofs   {"ro":<52} {MY_FLAGS}' for name in MY_PARTITIONS]
    if done != set(EROFS_FOR):
        raise ValueError(f'fstab lacks ext4 lines for: {sorted(set(EROFS_FOR) - done)}')
    return '\n'.join(out) + '\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args(argv)
    try:
        args.output.write_text(patch(args.source.read_text()))
        return 0
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
