#!/usr/bin/env python3
"""Extract a swap spec from a kernel module (.ko).

A spec is what other code relies on when this module is swapped in:
identity (name, vermagic tail, aliases, parm names), exports with CRCs,
imports with CRCs, and defined function names (fidelity only).

usage: modspec.py <out.json|-> <module.ko>
       modspec.py --dir <outdir> <module.ko>...
Tools: LLVM_NM (default: llvm-nm on PATH), modinfo, modprobe.
"""
import json, os, shutil, subprocess, sys

NM = os.environ.get("LLVM_NM") or shutil.which("llvm-nm") or "nm"
MODPROBE = shutil.which("modprobe") or "/sbin/modprobe"
MODINFO = shutil.which("modinfo") or "/sbin/modinfo"


def run(*a):
    return subprocess.run(a, capture_output=True, text=True, check=False).stdout


def modinfo(ko, field):
    return [l for l in run(MODINFO, "-F", field, ko).splitlines() if l]


def spec(ko):
    exports, defined, crcs = {}, set(), {}
    for line in run(NM, ko).splitlines():
        parts = line.split()
        if len(parts) == 3:
            val, typ, sym = parts
        elif len(parts) == 2:
            val, (typ, sym) = None, parts
        else:
            continue
        if sym.startswith("__crc_"):
            crcs[sym[6:]] = "0x%08x" % (int(val, 16) & 0xFFFFFFFF)
        elif sym.startswith("__ksymtab_") and not sym.startswith("__ksymtab_strings"):
            exports.setdefault(sym[10:], None)
        elif typ in ("t", "T") and not sym.startswith(("$", ".L", "__cfi", "__typeid", "__pfx")):
            defined.add(sym.split(".")[0])
    for s in exports:
        exports[s] = crcs.get(s)
    imports = {}
    for line in run(MODPROBE, "--dump-modversions", ko).splitlines():
        p = line.split()
        if len(p) == 2:
            imports[p[1]] = "0x%08x" % int(p[0], 16)
    imports.pop("module_layout", None)
    vm = (modinfo(ko, "vermagic") or [""])[0]
    return {
        "name": (modinfo(ko, "name") or [os.path.basename(ko)[:-3].replace("-", "_")])[0],
        "file": os.path.basename(ko),
        "vermagic_tail": vm.split(" ", 1)[1].strip() if " " in vm else "",
        "vermagic": vm.strip(),
        "license": (modinfo(ko, "license") or [""])[0],
        "aliases": sorted(set(modinfo(ko, "alias"))),
        "parms": sorted({p.split(":", 1)[0] for p in modinfo(ko, "parm")}),
        "depends": sorted(x for x in ",".join(modinfo(ko, "depends")).split(",") if x),
        "softdeps": sorted(set(modinfo(ko, "softdep"))),
        "exports": dict(sorted(exports.items())),
        "imports": dict(sorted(imports.items())),
        "defined": sorted(defined),
    }


def main(argv):
    if argv[1] == "--dir":
        out = argv[2]
        os.makedirs(out, exist_ok=True)
        for ko in argv[3:]:
            s = spec(ko)
            with open(os.path.join(out, s["file"][:-3] + ".json"), "w") as f:
                json.dump(s, f, indent=1)
        return
    s = spec(argv[2])
    if argv[1] == "-":
        json.dump(s, sys.stdout, indent=1)
    else:
        with open(argv[1], "w") as f:
            json.dump(s, f, indent=1)


if __name__ == "__main__":
    main(sys.argv)
