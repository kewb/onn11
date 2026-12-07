#!/usr/bin/env python3
"""Check that 049 interface libraries replaced by source builds carry the same frozen
interface hashes as the source tree.

HIDL: each interface's hash from the source current.txt (hex, 32 bytes) must appear as raw
bytes in the 049 <package>@<ver>.so (the generated proxy embeds getHashChain()).
AIDL: the version's aidl_api/<pkg>/<N>/.hash (hex string) must appear as text in the 049
<pkg>-V<N>-ndk.so (the generated code embeds it for getInterfaceHash()).

Lists every library in --libs (file names, one per line, '#' comments) that is a HIDL or AIDL
interface library with its result; exit 1 if any hash differs or is absent.
Host-only: reads the source tree and the extracted 049 vendor tree.
"""
import argparse
import re
import sys
from pathlib import Path

HIDL_RE = re.compile(r'^((?:[a-z][\w]*\.)+[a-z][\w]*)@(\d+\.\d+)\.so$')
AIDL_RE = re.compile(r'^((?:[a-z][\w]*\.)+[a-z][\w]*)-V(\d+)-ndk\.so$')


def hidl_hashes(roots):
    """{'pkg@ver::Iface': {hexhash, ...}} from every current.txt under roots. An interface can
    have several lines (the released hash and later approved fixes). '::types' entries are
    skipped: only interfaces embed their hash."""
    out = {}
    for root in roots:
        for f in Path(root).rglob('current.txt'):
            for line in f.read_text(errors='replace').splitlines():
                m = re.match(r'^([0-9a-f]{64})\s+(\S+@\d+\.\d+::\S+)', line)
                if m and not m.group(2).endswith('::types'):
                    out.setdefault(m.group(2), set()).add(m.group(1))
    return out


def aidl_hashes(roots, pkg, ver):
    """Every hash in aidl_api/<pkg>/<ver>/.hash (a frozen version may list more than one)."""
    for root in roots:
        for f in Path(root).rglob(f'aidl_api/{pkg}/{ver}/.hash'):
            return f.read_text().split()
    return []


def check(libs, vendor_lib64, roots):
    hidl = hidl_hashes(roots)
    rows = []
    for lib in libs:
        if not (HIDL_RE.match(lib) or AIDL_RE.match(lib)):
            continue
        blob = Path(vendor_lib64) / lib
        if not blob.is_file():
            rows.append((lib, 'no-049-copy', ''))
            continue
        data = blob.read_bytes()
        m = HIDL_RE.match(lib)
        if m:
            fq = f'{m.group(1)}@{m.group(2)}::'
            ifaces = {k: v for k, v in hidl.items() if k.startswith(fq)}
            if not ifaces:
                rows.append((lib, 'types-only', 'no interface in any current.txt (types-only package, nothing to compare)'))
                continue
            bad = [k for k, hs in ifaces.items() if not any(bytes.fromhex(h) in data for h in hs)]
            rows.append((lib, 'differs' if bad else 'match', ','.join(sorted(bad)) or f'{len(ifaces)} interfaces'))
            continue
        m = AIDL_RE.match(lib)
        if m:
            hs = aidl_hashes(roots, m.group(1), m.group(2))
            ok = [h for h in hs if h.encode() in data]
            if not hs:
                rows.append((lib, 'no-source-hash', 'no aidl_api .hash'))
            else:
                rows.append((lib, 'match' if ok else 'differs', ok[0] if ok else ','.join(hs)))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--libs', required=True, help='library file names (e.g. source-built.txt)')
    ap.add_argument('--vendor', required=True, help='extracted 049 vendor root')
    ap.add_argument('--source', action='append', required=True, help='source tree root to search for hashes')
    args = ap.parse_args(argv)
    libs = [l.strip() for l in Path(args.libs).read_text().splitlines() if l.strip() and not l.startswith('#')]
    rows = check(libs, Path(args.vendor) / 'lib64', args.source)
    for lib, status, detail in rows:
        print(f'{status:15} {lib}  {detail}')
    bad = [r for r in rows if r[1] in ('differs', 'no-source-hash')]
    print(f'{len(rows)} interface libraries, {sum(r[1] == "match" for r in rows)} match, {len(bad)} need review')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
