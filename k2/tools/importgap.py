#!/usr/bin/env python3
"""Functional-gap sweep: symbols a stock module imports that its rebuilt copy
does not. The swap gate checks linkage only; a rebuilt module that no longer
calls a vendor hook (say msm_drm dropping bias_set_power) still links, but
behaves differently. This lists, per module, the stock imports the rebuilt
module lacks, split into:

  vendor  - exported by another stock module (a cross-module hook), or not in
            K1 vmlinux.symvers at all
  kernel  - plain kernel symbols (usually inlining or API drift; informational)

usage: importgap.py --spec <dir> --k1 <dist> [--json out] ko...
       (later files win for equal module names)
"""
import argparse, glob, json, os, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from swapgate import load_symvers  # noqa: E402

NM = os.environ.get("LLVM_NM", "llvm-nm")


def undefined(ko):
    out = subprocess.run([NM, "-u", ko], capture_output=True, text=True, check=True).stdout
    return {l.split()[-1] for l in out.splitlines() if l.strip()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--k1", required=True)
    ap.add_argument("--json")
    ap.add_argument("ko", nargs="+")
    a = ap.parse_args()

    stock = {}
    exporter = {}
    for f in glob.glob(os.path.join(a.spec, "*.json")):
        s = json.load(open(f))
        stock[s["name"]] = s
        for sym in s["exports"]:
            exporter[sym] = s["name"]
    vmlinux = load_symvers(os.path.join(a.k1, "vmlinux.symvers"))

    pool = {}
    for ko in a.ko:
        pool[os.path.basename(ko)[:-3]] = ko

    res = {}
    for name, ko in sorted(pool.items()):
        if name not in stock:
            continue
        missing = set(stock[name]["imports"]) - undefined(ko)
        vendor = sorted(s for s in missing if s in exporter or s not in vmlinux)
        kernel = sorted(s for s in missing if s not in vendor)
        res[name] = {"vendor": {s: exporter.get(s, "?") for s in vendor}, "kernel": kernel}
        if vendor:
            print("GAP\t%s\t%s" % (name, ", ".join("%s(%s)" % (s, exporter.get(s, "?"))
                                                   for s in vendor)))
    if a.json:
        json.dump(res, open(a.json, "w"), indent=1, sort_keys=True)


if __name__ == "__main__":
    main()
