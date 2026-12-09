#!/usr/bin/env python3
"""Condense a module's disassembly into per-function call flow for reconstruction.

Prints, per function: instructions that carry meaning (calls with resolved string
arguments, immediates moved into argument registers, field loads/stores with
offsets, compares and branches with targets). Strings come from the .ko's own
string sections, resolved through the relocations objdump prints.
usage: dis2flow.py <module.ko> [function...]
env: LLVM_BIN (directory with llvm-objdump / llvm-readelf)
"""
import os, re, subprocess, sys

B = os.environ.get("LLVM_BIN", os.path.expanduser(
    "~/android/kernel/k1-16965219/src/prebuilts/clang/host/linux-x86/clang-r450784e/bin"))
ko = sys.argv[1]
want = set(sys.argv[2:])


def section_bytes(name):
    import tempfile
    with tempfile.NamedTemporaryFile() as t:
        subprocess.run([B + "/llvm-objcopy", "-O", "binary", "--only-section=" + name, ko, t.name],
                       capture_output=True)
        return open(t.name, "rb").read()


secs = {}
for n in (".rodata", ".rodata.str1.1", ".rodata.str1.8", ".data", ".rodata.cst16"):
    try:
        secs[n] = section_bytes(n)
    except Exception:
        pass


def cstr(sec, off):
    b = secs.get(sec)
    if not b or off >= len(b):
        return None
    e = b.find(b"\0", off)
    s = b[off:e if e >= 0 else len(b)]
    if s[:1] == b"\x01":  # KERN_<level> prefix
        s = b"<" + s[1:2] + b">" + s[2:]
    if len(s) < 2 or any(c < 9 or (13 < c < 32) or c > 126 for c in s):
        return None
    return s.decode()


dis = subprocess.run([B + "/llvm-objdump", "-dr", "--no-show-raw-insn", ko], capture_output=True, text=True).stdout
func = None
keep = False
pending = []
for line in dis.splitlines():
    m = re.match(r"^[0-9a-f]+ <([^>]+)>:", line)
    if m:
        func = m.group(1)
        keep = (not want or func in want) and not func.startswith(("$", "__cfi", ".")) and not func.endswith(".cfi_jt")
        if keep:
            print("\n== %s" % func)
        continue
    if not keep:
        continue
    r = re.match(r"^\s+([0-9a-f]+):\s+R_AARCH64_(\w+)\s+(\S+)", line)
    if r:
        addr, typ, sym = r.groups()
        if typ == "CALL26" or typ == "JUMP26":
            print("   %s  CALL %s" % (addr, sym))
        elif typ.startswith("ADD_ABS") or typ.startswith("LDST"):
            sm = re.match(r"(\.[\w.]+)\+0x([0-9a-f]+)", sym)
            s = cstr(sm.group(1), int(sm.group(2), 16)) if sm else None
            if s is not None:
                print("   %s  str %r" % (addr, s))
            elif not sym.startswith((".text",)):
                print("   %s  ref %s" % (addr, sym))
            else:
                print("   %s  fn %s" % (addr, sym))
        continue
    i = re.match(r"^\s+([0-9a-f]+):\s+(\S+)\s*(.*)$", line)
    if not i:
        continue
    addr, op, args = i.groups()
    if op in ("hint", "paciasp", "autiasp", "nop", "ret", "adrp", "mrs") or op.startswith("stp") or op.startswith("ldp"):
        if op == "ret":
            print("   %s  ret" % addr)
        continue
    if op in ("mov", "movk", "movz", "movn", "orr") and "#" in args:
        print("   %s  %s %s" % (addr, op, args))
    elif op.startswith(("ldr", "str", "ldrb", "strb", "ldrh", "strh", "ldrsw", "ldar", "stlr")) and "x18" not in args and "sp" not in args:
        print("   %s  %s %s" % (addr, op, args))
    elif op.startswith(("cmp", "cmn", "tst", "b.", "cb", "tb", "b", "csel", "cset", "csinc", "csneg", "and", "lsl", "lsr", "ubfx", "sbfx", "bfi", "add", "sub")) and op not in ("bl", "blr", "br"):
        if op == "b" or op.startswith(("b.", "cb", "tb")):
            args = re.sub(r"0x[0-9a-f]+ <[^+>]+\+0x([0-9a-f]+)>", lambda mm: "@" + mm.group(1), args)
        if op in ("add", "sub") and "sp" in args:
            continue
        print("   %s  %s %s" % (addr, op, args))
    elif op in ("blr", "br"):
        print("   %s  %s %s" % (addr, op, args))
