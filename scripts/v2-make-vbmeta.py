#!/usr/bin/env python3
"""Re-sign a vbmeta with the owner key, optionally swapping some partitions' descriptors.

Host-only; writes one file and flashes nothing. Built for the V2 device test:

  Stage 0  --base <current vbmeta_b>                      same descriptors, new key
  Stage 1  --base <current vbmeta_b> --replace vendor=...  V2 vendor-side descriptors

Everything not replaced is kept byte-for-byte as a descriptor, in the base's order:
hash/hashtree descriptors, the vbmeta_system chain descriptor (its key is the device's own
vbmeta_system key, untouched), and the property descriptors KeyMint reads
(com.android.build.<partition>.security_patch). --replace NAME=IMAGE drops the base's hash
or hashtree descriptor for NAME and its com.android.build.NAME.* properties, and inserts
the descriptors from IMAGE's AVB footer in their place.

Flags, rollback index and rollback index location come from the base unless given. Every
--expect KEY=VALUE must match exactly one value in the result (duplicates of the same value
are fine; a differing duplicate fails), so the SPLs KeyMint sees are pinned, not hoped for.

Uses avbtool from the Lineage tree (--avbtool) as a library.
"""
import argparse
import hashlib
import importlib.util
import sys
from pathlib import Path

DEFAULT_AVBTOOL = Path.home() / 'android/lineage/external/avb/avbtool.py'


def load_avbtool(path):
    spec = importlib.util.spec_from_file_location('avbtool', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def prop_partition(key):
    """'com.android.build.vendor.security_patch' -> 'vendor'; other keys -> None."""
    parts = key.split('.')
    if key.startswith('com.android.build.') and len(parts) == 5:
        return parts[3]
    return None


def plan(base, replacements, keep_props=False):
    """base: [descriptor]; replacements: {partition: [descriptor]} -> new list.

    A descriptor is anything with .partition_name (hash/hashtree/chain) or .key (property).
    The replacement descriptors are inserted where the base's first descriptor for that
    partition was; a replacement with no base descriptor is appended. keep_props: replace
    only hash/hashtree descriptors; every base property stays and image properties are
    dropped.
    """
    if keep_props:
        replacements = {n: [d for d in ds if not hasattr(d, 'key')] for n, ds in replacements.items()}
        out, placed = [], set()
        for d in base:
            name = getattr(d, 'partition_name', None)
            if name in replacements and not hasattr(d, 'public_key'):
                if name not in placed:
                    out.extend(replacements[name])
                    placed.add(name)
                continue
            out.append(d)
        return out + [d for n, ds in replacements.items() if n not in placed for d in ds]
    chains = {d.partition_name for d in base if hasattr(d, 'public_key') and hasattr(d, 'rollback_index_location')}
    if chains & set(replacements):
        raise ValueError(f'chained partitions cannot be replaced: {sorted(chains & set(replacements))}')
    out, placed = [], set()
    for d in base:
        name = getattr(d, 'partition_name', None)
        if name is None and hasattr(d, 'key'):
            name = prop_partition(d.key)
        if name in replacements:
            if name not in placed:
                out.extend(replacements[name])
                placed.add(name)
            continue
        out.append(d)
    for name, descs in replacements.items():
        if name not in placed:
            out.extend(descs)
    return out


def check_expect(descriptors, expects):
    """expects: {key: value}. Returns a list of failure strings."""
    fails = []
    for key, want in expects.items():
        values = {d.value.decode(errors='replace') for d in descriptors if getattr(d, 'key', None) == key}
        if values != {want}:
            fails.append(f'{key}: expected exactly {want!r}, found {sorted(values) or "none"}')
    return fails


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--base', required=True, help='vbmeta image to start from (the device\'s current vbmeta_b)')
    ap.add_argument('--replace', action='append', default=[], metavar='NAME=IMAGE')
    ap.add_argument('--key', required=True, help='owner AVB key (RSA4096 .pem), outside the tree')
    ap.add_argument('--algorithm', default='SHA256_RSA4096')
    ap.add_argument('--flags', type=int, help='default: the base\'s flags')
    ap.add_argument('--rollback-index', type=int, help='default: the base\'s')
    ap.add_argument('--keep-base-props', action='store_true',
                    help='replace only hash/hashtree descriptors; keep every base property')
    ap.add_argument('--expect', action='append', default=[], metavar='KEY=VALUE')
    ap.add_argument('--padding', type=int, default=4096)
    ap.add_argument('--avbtool', type=Path, default=DEFAULT_AVBTOOL)
    ap.add_argument('--output', required=True, type=Path)
    args = ap.parse_args(argv)

    key = Path(args.key).resolve()
    if 'external/avb/test' in str(key) or 'testkey' in key.name:
        raise SystemExit(f'refusing a test key: {key}')
    avb_mod = load_avbtool(args.avbtool)
    avb = avb_mod.Avb()

    def parse(path):
        _, header, descs, _ = avb._parse_image(avb_mod.ImageHandler(str(path), read_only=True))
        return header, descs

    base_header, base_descs = parse(args.base)
    replacements = {}
    for item in args.replace:
        name, _, path = item.partition('=')
        if not path:
            raise SystemExit(f'--replace {item}: expected NAME=IMAGE')
        _, descs = parse(path)
        names = {getattr(d, 'partition_name', None) for d in descs} - {None}
        if names != {name}:
            raise SystemExit(f'--replace {item}: image footer describes {sorted(names)}, not {name!r}')
        replacements[name] = descs
    chains = {d.partition_name for d in base_descs if hasattr(d, 'public_key')}
    if chains & set(replacements):
        raise SystemExit(f'chained partitions cannot be replaced: {sorted(chains & set(replacements))}')
    descriptors = plan(base_descs, replacements, keep_props=args.keep_base_props)

    expects = dict(e.split('=', 1) for e in args.expect)
    fails = check_expect(descriptors, expects)
    if fails:
        raise SystemExit('expectation failed:\n  ' + '\n  '.join(fails))

    flags = base_header.flags if args.flags is None else args.flags
    rollback = base_header.rollback_index if args.rollback_index is None else args.rollback_index
    blob = avb._generate_vbmeta_blob(
        args.algorithm, str(key), None, descriptors, None, None, rollback, flags,
        base_header.rollback_index_location, None, None, None, None, None, None, None, None,
        None, None, base_header.required_libavb_version_minor)
    if args.padding:
        blob += b'\0' * (-len(blob) % args.padding)
    args.output.write_bytes(blob)
    print(f'{args.output}: {len(blob)} bytes, sha256 {hashlib.sha256(blob).hexdigest()}')
    print(f'  flags {flags}, rollback index {rollback} (location {base_header.rollback_index_location}), '
          f'{len(descriptors)} descriptors ({len(base_descs)} in base), replaced: {sorted(replacements) or "none"}')
    for k, v in expects.items():
        print(f'  pinned {k} = {v}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
