#!/usr/bin/env python3
"""Rebuild an EROFS image with extra files, keeping every existing entry's metadata.

    erofs-add-files.py SOURCE.img OUTPUT.img --add DEST=FILE[:MODE[:LABEL]] [...]

No root needed:
1. SOURCE is mounted read-only with erofsfuse (tools/erofsfuse-deb, Ubuntu's package
   unpacked locally) which exposes uid, gid, mode, mtime and security.* xattrs.
2. A PAX tar is written from the mount: numeric owners, modes, mtimes, symlinks and
   every xattr as SCHILY.xattr.*.  Extra files are appended as root:root with MODE
   (default 0644) and LABEL (default: the parent directory's security.selinux).
3. mkfs.erofs --tar=f builds OUTPUT (LZ4HC, the source UUID).
4. OUTPUT is mounted and compared entry by entry with SOURCE plus the additions:
   type, uid, gid, mode, size, mtime, link target, xattrs and SHA-256 of contents.
Hardlinks and security.capability are refused (not handled).
"""

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
FUSE = ROOT / 'tools/erofsfuse-deb/root'


class Mount:
    def __init__(self, image):
        self.image, self.path = image, Path(tempfile.mkdtemp(prefix='erofs-'))

    def __enter__(self):
        env = dict(os.environ, LD_LIBRARY_PATH=str(FUSE / 'lib/x86_64-linux-gnu'))
        subprocess.run([str(FUSE / 'usr/bin/erofsfuse'), str(self.image), str(self.path)],
                       check=True, env=env, stdout=subprocess.DEVNULL)
        for _ in range(50):
            if os.path.ismount(self.path):
                return self.path
            time.sleep(0.1)
        raise RuntimeError(f'erofsfuse did not mount {self.image}')

    def __exit__(self, *exc):
        subprocess.run(['fusermount', '-u', str(self.path)], check=False)
        self.path.rmdir()


def xattrs(path):
    return {n: os.getxattr(path, n, follow_symlinks=False) for n in os.listxattr(path, follow_symlinks=False)}


def walk(top):
    """Yield (relative path, absolute path) in tar order: parents before children."""
    yield '', str(top)
    for root, dirs, files in os.walk(top):
        dirs.sort()
        for name in sorted(dirs) + sorted(files):
            full = os.path.join(root, name)
            yield os.path.relpath(full, top), full


def entry(rel, full, digest=True):
    st = os.lstat(full)
    kind = stat.S_IFMT(st.st_mode)
    data = None
    if stat.S_ISLNK(st.st_mode):
        data = os.readlink(full)
    elif stat.S_ISREG(st.st_mode) and digest:
        h = hashlib.sha256()
        with open(full, 'rb') as f:
            for chunk in iter(lambda: f.read(1 << 20), b''):
                h.update(chunk)
        data = h.hexdigest()
    return (rel, kind, st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode),
            st.st_size if stat.S_ISREG(st.st_mode) else 0, int(st.st_mtime), data,
            tuple(sorted(xattrs(full).items())))


def manifest(top):
    out = {}
    for rel, full in walk(top):
        if not stat.S_ISDIR(os.lstat(full).st_mode) and os.lstat(full).st_nlink > 1:
            raise ValueError(f'hardlink not supported: {rel}')
        e = entry(rel, full)
        if any(k == 'security.capability' for k, _ in e[8]):
            raise ValueError(f'file capability not supported: {rel}')
        out[rel] = e
    return out


def pax(info, attrs):
    info.pax_headers = {f'SCHILY.xattr.{k}': v.decode('utf-8', 'surrogateescape') for k, v in attrs.items()}


def write_tar(top, tar_path, additions):
    with tarfile.open(tar_path, 'w', format=tarfile.PAX_FORMAT) as tar:
        for rel, full in walk(top):
            st = os.lstat(full)
            info = tarfile.TarInfo('.' if not rel else rel)
            info.uid, info.gid, info.mode, info.mtime = st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode), int(st.st_mtime)
            info.uname = info.gname = ''
            pax(info, xattrs(full))
            if stat.S_ISDIR(st.st_mode):
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
            elif stat.S_ISLNK(st.st_mode):
                info.type, info.linkname = tarfile.SYMTYPE, os.readlink(full)
                tar.addfile(info)
            elif stat.S_ISREG(st.st_mode):
                info.size = st.st_size
                with open(full, 'rb') as f:
                    tar.addfile(info, f)
            else:
                raise ValueError(f'unsupported file type: {rel}')
        for dest, src, mode, label in additions:
            info = tarfile.TarInfo(dest)
            info.uid = info.gid = 0
            info.mode, info.size, info.mtime = mode, src.stat().st_size, int(src.stat().st_mtime)
            info.uname = info.gname = ''
            pax(info, {'security.selinux': label})
            with open(src, 'rb') as f:
                tar.addfile(info, f)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--add', action='append', default=[], metavar='DEST=FILE[:MODE[:LABEL]]')
    parser.add_argument('--compress', default='lz4hc,12')
    parser.add_argument('--pcluster', default='262144')
    parser.add_argument('--work', type=Path, default=Path(tempfile.gettempdir()))
    args = parser.parse_args(argv)

    uuid = next(line.split(':', 1)[1].strip() for line in subprocess.run(
        ['dump.erofs', '-s', str(args.source)], capture_output=True, text=True, check=True).stdout.splitlines()
        if line.startswith('Filesystem UUID'))

    with Mount(args.source) as top:
        before = manifest(top)
        additions, expected = [], dict(before)
        for spec in args.add:
            dest, _, rest = spec.partition('=')
            parts = rest.split(':')
            src = Path(parts[0])
            dest = dest.strip('/')
            parent = os.path.dirname(dest)
            if dest in before:
                raise SystemExit(f'Already present: {dest}')
            if parent not in before or before[parent][1] != stat.S_IFDIR:
                raise SystemExit(f'Parent directory missing: {parent}')
            mode = int(parts[1], 8) if len(parts) > 1 and parts[1] else 0o644
            label = (parts[2].encode() if len(parts) > 2 else dict(before[parent][8])['security.selinux'])
            additions.append((dest, src, mode, label))
            h = hashlib.sha256(src.read_bytes()).hexdigest()
            expected[dest] = (dest, stat.S_IFREG, 0, 0, mode, src.stat().st_size, int(src.stat().st_mtime), h,
                              (('security.selinux', label),))
        tar_path = args.work / (args.output.name + '.tar')
        write_tar(top, tar_path, additions)
    print(f'source entries {len(before)}, added {len(additions)}, tar {tar_path.stat().st_size} B')

    args.output.unlink(missing_ok=True)
    subprocess.run(['mkfs.erofs', '--quiet', f'-z{args.compress}', f'-C{args.pcluster}', f'-U{uuid}',
                    '--tar=f', str(args.output), str(tar_path)], check=True)
    tar_path.unlink()

    with Mount(args.output) as top:
        after = manifest(top)
    diff = sorted(k for k in set(expected) | set(after) if expected.get(k) != after.get(k))
    for k in diff[:20]:
        print('MISMATCH', k, '\n  want', expected.get(k), '\n  got ', after.get(k))
    if diff:
        print(f'{len(diff)} mismatching entries', file=sys.stderr)
        return 1
    print(f'verified {len(after)} entries; output {args.output} {args.output.stat().st_size} B')
    return 0


if __name__ == '__main__':
    sys.exit(main())
