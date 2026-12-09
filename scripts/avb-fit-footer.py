"""Repack an AVB hashtree image into an exact partition size: data + hash tree, then the
vbmeta struct, then the AVB footer in the last 64 bytes (vbmeta and footer share a block).

usage: packfooter.py <avbtool dynamic-size image> <out> <partition size>
"""
import struct, sys

src, out, psize = sys.argv[1], sys.argv[2], int(sys.argv[3])
d = open(src, "rb").read()
magic, vmaj, vmin, orig, vb_off, vb_size = struct.unpack(">4sLLQQQ", d[-64:][:36])
assert magic == b"AVBf", magic
body = d[:vb_off]                      # filesystem + hash tree, untouched
vbmeta = d[vb_off:vb_off + vb_size]
assert vbmeta[:4] == b"AVB0"
new_vb_off = len(body)
assert new_vb_off + vb_size <= psize - 64, "does not fit"
img = bytearray(psize)
img[:len(body)] = body
img[new_vb_off:new_vb_off + vb_size] = vbmeta
footer = struct.pack(">4sLLQQQ", b"AVBf", vmaj, vmin, orig, new_vb_off, vb_size) + b"\0" * 28
assert len(footer) == 64
img[-64:] = footer
open(out, "wb").write(img)
print("wrote %s: %d bytes, original %d, vbmeta at %d (%d bytes)" % (out, psize, orig, new_vb_off, vb_size))
