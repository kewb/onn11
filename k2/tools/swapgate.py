#!/usr/bin/env python3
"""Single-swap gate: can this rebuilt .ko replace its stock binary on its own?

Each rebuilt module is checked against the full STOCK module set plus the
K1 kernel, never against other rebuilt modules. A module passes when:

  identity  name equal; vermagic after the first space equal; aliases and
            parm names a superset of stock
  exports   every symbol a stock module imports from this module's stock
            binary is exported with the CRC that consumer expects
  imports   every import resolves with an equal CRC, either to K1 vmlinux
            (and the symbol is in K1's abi_symbollist, so an unsigned module
            may use it) or to a stock module's export
fidelity (shared defined function names / stock ones) is reported only.

usage: swapgate.py --spec <stock spec dir> --k1 <k1 dist dir> [--json out] ko...
"""
import argparse, glob, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modspec import spec as make_spec  # noqa: E402


def load_symvers(path):
    d = {}
    for line in open(path):
        p = line.rstrip("\n").split("\t")
        if len(p) >= 3:
            d[p[1]] = "0x%08x" % int(p[0], 16)
    return d


def load_symbollist(path):
    s = set()
    for line in open(path):
        line = line.strip()
        if line and not line.startswith(("[", "#")):
            s.add(line)
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--k1", required=True)
    ap.add_argument("--json")
    ap.add_argument("ko", nargs="+")
    a = ap.parse_args()

    stock = {}
    for f in glob.glob(os.path.join(a.spec, "*.json")):
        s = json.load(open(f))
        stock[s["file"]] = s
    vmlinux = load_symvers(os.path.join(a.k1, "vmlinux.symvers"))
    allowed = load_symbollist(os.path.join(a.k1, "abi_symbollist"))
    # who exports what in stock; consumers of each stock export
    provider = {}
    consumers = {}
    for s in stock.values():
        for sym, crc in s["exports"].items():
            provider[sym] = (s["file"], crc)
        for sym, crc in s["imports"].items():
            consumers.setdefault(sym, []).append((s["file"], crc))

    results = []
    for ko in a.ko:
        r = make_spec(ko)
        st = stock.get(r["file"])
        res = {"file": r["file"], "fail": [], "warn": []}
        if st is None:
            res["fail"].append("no stock module of this name")
            results.append(res)
            continue
        f, w = res["fail"], res["warn"]
        if r["name"] != st["name"]:
            f.append("name %s != %s" % (r["name"], st["name"]))
        if r["vermagic_tail"] != st["vermagic_tail"]:
            f.append("vermagic tail '%s' != '%s'" % (r["vermagic_tail"], st["vermagic_tail"]))
        miss = sorted(set(st["aliases"]) - set(r["aliases"]))
        if miss:
            f.append("missing aliases: %s" % " ".join(miss[:8]))
        miss = sorted(set(st["parms"]) - set(r["parms"]))
        if miss:
            f.append("missing parms: %s" % " ".join(miss))
        # exports needed by stock consumers
        for sym in st["exports"]:
            for cons, crc in consumers.get(sym, []):
                if cons == st["file"]:
                    continue
                got = r["exports"].get(sym, "MISSING") if sym in r["exports"] else "MISSING"
                if got != crc:
                    f.append("export %s %s (consumer %s wants %s)" % (sym, got, cons, crc))
        unused = sorted(set(st["exports"]) - set(r["exports"]))
        if unused:
            w.append("stock exports not rebuilt (no stock consumer): %d" % len(unused))
        # imports
        for sym, crc in r["imports"].items():
            if sym in vmlinux:
                if vmlinux[sym] != crc:
                    f.append("import %s crc %s != K1 %s" % (sym, crc, vmlinux[sym]))
                elif sym not in allowed:
                    f.append("import %s not in K1 abi_symbollist" % sym)
            elif sym in provider:
                pf, pcrc = provider[sym]
                if pf == r["file"]:
                    continue
                if pcrc != crc:
                    f.append("import %s crc %s != stock %s %s" % (sym, crc, pf, pcrc))
            else:
                f.append("import %s unresolved" % sym)
        sd, rd = set(st["defined"]), set(r["defined"])
        res["fidelity"] = round(len(sd & rd) / len(sd), 3) if sd else 1.0
        res["pass"] = not f
        results.append(res)

    for res in results:
        state = "PASS" if res.get("pass") else "FAIL"
        print("%s\t%s\tfid=%s\t%s" % (state, res["file"], res.get("fidelity", "-"),
                                     "; ".join(res["fail"][:4])))
    if a.json:
        json.dump(results, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
