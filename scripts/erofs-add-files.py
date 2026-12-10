#!/usr/bin/env python3
"""Rebuild an EROFS image with extra or replaced files, keeping every other entry's metadata.

    erofs-add-files.py SOURCE.img OUTPUT.img [--add DEST=FILE[:MODE[:LABEL]]]...
                       [--add-tree DEST=DIR[:LABEL]]... [--replace DEST=FILE[:MODE[:LABEL]]]...

No root needed:
1. SOURCE is mounted read-only with erofsfuse (tools/erofsfuse-deb, Ubuntu's package
   unpacked locally) which exposes uid, gid, mode, mtime and security.* xattrs.
2. A PAX tar is written next to OUTPUT from the mount, then mkfs.erofs --tar=f builds OUTPUT
   (LZ4HC, the source UUID) and the tar is removed.  Numeric owners, modes, mtimes, symlinks and
   every xattr travel as SCHILY.xattr.*.
   --add       a new file, root:root, MODE (default 0644), LABEL (default: the parent
               directory's security.selinux).  The parent must exist (in SOURCE or added).
   --add-tree  a new directory tree from DIR: directories 0755, files 0644, root:root,
               LABEL (default: the parent's) on every entry.
   --replace   new contents for an existing regular file; uid, gid, mtime and every xattr
               are kept, MODE and LABEL only change when given.
3. OUTPUT is mounted and compared entry by entry with SOURCE plus the changes:
   type, uid, gid, mode, size, mtime, link target, xattrs and SHA-256 of contents.
Hardlinks and security.capability are refused (not handled).
"""

import argparse
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import sys
import tarfile
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
FUSE = ROOT / 'tools/erofsfuse-deb/root'
# Ubuntu's mkfs.erofs 1.7.1 wrote a corrupt my_product (fsck: unknown lcluster type); use the
# erofs-utils the Lineage tree builds (MKFS_EROFS/FSCK_EROFS override).
LINEAGE_BIN = Path.home() / 'android/lineage/out/host/linux-x86/bin'
MKFS = os.environ.get('MKFS_EROFS', str(LINEAGE_BIN / 'mkfs.erofs'))
FSCK = os.environ.get('FSCK_EROFS', str(LINEAGE_BIN / 'fsck.erofs'))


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


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def entry(rel, full, digest=True):
    st = os.lstat(full)
    kind = stat.S_IFMT(st.st_mode)
    data = None
    if stat.S_ISLNK(st.st_mode):
        data = os.readlink(full)
    elif stat.S_ISREG(st.st_mode) and digest:
        data = sha256(full)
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


def write_tar(tar, top, replacements, additions):
    for rel, full in walk(top):
        st = os.lstat(full)
        info = tarfile.TarInfo('.' if not rel else rel)
        info.uid, info.gid, info.mode, info.mtime = st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode), int(st.st_mtime)
        info.uname = info.gname = ''
        attrs = xattrs(full)
        if stat.S_ISDIR(st.st_mode):
            pax(info, attrs)
            info.type = tarfile.DIRTYPE
            tar.addfile(info)
        elif stat.S_ISLNK(st.st_mode):
            pax(info, attrs)
            info.type, info.linkname = tarfile.SYMTYPE, os.readlink(full)
            tar.addfile(info)
        elif stat.S_ISREG(st.st_mode):
            src = full
            if rel in replacements:
                src, mode, label = replacements[rel]
                if mode is not None:
                    info.mode = mode
                if label is not None:
                    attrs['security.selinux'] = label
            pax(info, attrs)
            info.size = os.stat(src).st_size
            with open(src, 'rb') as f:
                tar.addfile(info, f)
        else:
            raise ValueError(f'unsupported file type: {rel}')
    for dest, kind, src, mode, label, mtime in additions:
        info = tarfile.TarInfo(dest)
        info.uid = info.gid = 0
        info.mode, info.mtime = mode, mtime
        info.uname = info.gname = ''
        pax(info, {'security.selinux': label})
        if kind == stat.S_IFDIR:
            info.type = tarfile.DIRTYPE
            tar.addfile(info)
        else:
            info.size = src.stat().st_size
            with open(src, 'rb') as f:
                tar.addfile(info, f)


def split_spec(spec):
    dest, _, rest = spec.partition('=')
    return dest.strip('/'), rest.split(':')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--add', action='append', default=[], metavar='DEST=FILE[:MODE[:LABEL]]')
    parser.add_argument('--add-tree', action='append', default=[], metavar='DEST=DIR[:LABEL]')
    parser.add_argument('--replace', action='append', default=[], metavar='DEST=FILE[:MODE[:LABEL]]')
    parser.add_argument('--compress', default='lz4hc,12')
    parser.add_argument('--pcluster', default='262144')
    args = parser.parse_args(argv)

    uuid = next(line.split(':', 1)[1].strip() for line in subprocess.run(
        ['dump.erofs', '-s', str(args.source)], capture_output=True, text=True, check=True).stdout.splitlines()
        if line.startswith('Filesystem UUID'))

    with Mount(args.source) as top:
        before = manifest(top)
        expected = dict(before)
        additions, replacements = [], {}

        def parent_label(dest):
            parent = os.path.dirname(dest)
            if parent not in expected or expected[parent][1] != stat.S_IFDIR:
                raise SystemExit(f'Parent directory missing: {parent}')
            return dict(expected[parent][8])['security.selinux']

        def add_file(dest, src, mode, label):
            if dest in expected:
                raise SystemExit(f'Already present: {dest}')
            label = label if label is not None else parent_label(dest)
            parent_label(dest)
            mtime = int(src.stat().st_mtime)
            additions.append((dest, stat.S_IFREG, src, mode, label, mtime))
            expected[dest] = (dest, stat.S_IFREG, 0, 0, mode, src.stat().st_size, mtime, sha256(src),
                              (('security.selinux', label),))

        for spec in args.add:
            dest, parts = split_spec(spec)
            mode = int(parts[1], 8) if len(parts) > 1 and parts[1] else 0o644
            label = ':'.join(parts[2:]).encode() if len(parts) > 2 else None  # labels contain ':'
            add_file(dest, Path(parts[0]), mode, label)

        for spec in args.add_tree:
            dest, parts = split_spec(spec)
            src_root = Path(parts[0])
            label = ':'.join(parts[1:]).encode() if len(parts) > 1 else parent_label(dest)
            for rel, full in walk(src_root):
                d = dest if not rel else f'{dest}/{rel}'
                p = Path(full)
                if p.is_symlink() or not (p.is_dir() or p.is_file()):
                    raise SystemExit(f'only plain files and directories in --add-tree: {full}')
                if p.is_dir():
                    if d in expected:
                        raise SystemExit(f'Already present: {d}')
                    parent_label(d)
                    mtime = int(p.stat().st_mtime)
                    additions.append((d, stat.S_IFDIR, None, 0o755, label, mtime))
                    expected[d] = (d, stat.S_IFDIR, 0, 0, 0o755, 0, mtime, None, (('security.selinux', label),))
                else:
                    add_file(d, p, 0o644, label)

        for spec in args.replace:
            dest, parts = split_spec(spec)
            if dest not in before or before[dest][1] != stat.S_IFREG:
                raise SystemExit(f'--replace needs an existing regular file: {dest}')
            src = Path(parts[0])
            mode = int(parts[1], 8) if len(parts) > 1 and parts[1] else None
            label = ':'.join(parts[2:]).encode() if len(parts) > 2 else None  # labels contain ':'
            replacements[dest] = (str(src), mode, label)
            old = before[dest]
            attrs = dict(old[8])
            if label is not None:
                attrs['security.selinux'] = label
            expected[dest] = (dest, stat.S_IFREG, old[2], old[3], old[4] if mode is None else mode,
                              src.stat().st_size, old[6], sha256(src), tuple(sorted(attrs.items())))

        args.output.unlink(missing_ok=True)
        # The tar goes to a file first: mkfs.erofs 1.7.1 reading a large tar from stdin
        # produced an image that failed the read-back below (EUCLEAN), so stdin is not used.
        tar_path = args.output.with_suffix('.tar')
        with tarfile.open(tar_path, 'w', format=tarfile.PAX_FORMAT) as tar:
            write_tar(tar, top, replacements, additions)
    subprocess.run([MKFS, '--quiet', f'-z{args.compress}', f'-C{args.pcluster}', f'-U{uuid}',
                    '--tar=f', str(args.output), str(tar_path)], check=True)
    tar_path.unlink()
    print(f'source entries {len(before)}, added {len(additions)}, replaced {len(replacements)}')

    subprocess.run([FSCK, '--extract', str(args.output)], check=True, stdout=subprocess.DEVNULL)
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
