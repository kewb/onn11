#!/usr/bin/env python3
"""Extract the touch firmware images embedded in the stock focaltech_fts.ko
(fw_file, fw_file2, fw_file3) into fw_onn_{1,2,3}.i include files for the
rebuilt driver. The images are FocalTech/onn binaries: they are generated at
build time from the stock module and never committed.

usage: fts_fw_extract.py <stock focaltech_fts.ko> <out dir>
"""
import os, struct, sys

ko, out = sys.argv[1], sys.argv[2]
b = open(ko, "rb").read()
assert b[:4] == b"\x7fELF" and b[4] == 2, "not ELF64"
shoff, = struct.unpack_from("<Q", b, 0x28)
shentsize, shnum, shstrndx = struct.unpack_from("<HHH", b, 0x3a)
secs = []
for i in range(shnum):
    name, typ, flags, addr, off, size, link, info, align, entsize = \
        struct.unpack_from("<IIQQQQIIQQ", b, shoff + i * shentsize)
    secs.append((name, typ, off, size, link, entsize))
shstr = secs[shstrndx]


def sname(i):
    o = shstr[2] + secs[i][0]
    return b[o:b.index(b"\0", o)].decode()


symtab = next(i for i, s in enumerate(secs) if s[1] == 2)
_, _, soff, ssize, slink, sent = secs[symtab]
stroff = secs[slink][2]
want = {"fw_file": "fw_onn_1.i", "fw_file2": "fw_onn_2.i", "fw_file3": "fw_onn_3.i"}
found = {}
for k in range(ssize // sent):
    st_name, st_info, st_other, st_shndx, st_value, st_size = \
        struct.unpack_from("<IBBHQQ", b, soff + k * sent)
    n = b[stroff + st_name:b.index(b"\0", stroff + st_name)].decode()
    if n in want:
        if sname(st_shndx) != ".data":
            raise SystemExit("%s not in .data" % n)
        sec_off = secs[st_shndx][2]
        found[n] = b[sec_off + st_value:sec_off + st_value + st_size]
os.makedirs(out, exist_ok=True)
for n, fn in want.items():
    data = found[n]
    with open(os.path.join(out, fn), "w") as f:
        for i in range(0, len(data), 16):
            f.write(", ".join("0x%02x" % c for c in data[i:i + 16]) + ",\n")
    print("%s: %d bytes -> %s" % (n, len(data), fn))
