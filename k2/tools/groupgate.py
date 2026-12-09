#!/usr/bin/env python3
"""Group-swap gate: the smallest set of rebuilt modules that can replace their
stock binaries together, starting from a seed module.

A rebuilt module that fails the single-swap gate only on CRCs shared with other
modules can still be swappable as a set G. Members of G replace their stock
namesakes; everything else stays stock. G is closed when:

  every import of a member resolves with an equal CRC to K1 vmlinux (and is in
  K1's abi_symbollist), to another member's rebuilt export, or to a stock
  module outside G;
  every stock module outside G that imports from a member gets the CRC it
  expects;
  every member passes the identity checks (name, vermagic tail, aliases, parms).

Closure: a CRC conflict with a stock module X pulls X into G (its rebuilt copy
from the pool, or "needed, not built"). This status never counts as a
single-swap PASS.

usage: groupgate.py --spec <dir> --k1 <dist> [--json out] --seed name[,name] ko...
       (ko... is the pool of rebuilt modules; later files win for equal names)
"""
import argparse, glob, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modspec import spec as make_spec  # noqa: E402
from swapgate import load_symvers, load_symbollist  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--k1", required=True)
    ap.add_argument("--json")
    ap.add_argument("--seed", required=True)
    ap.add_argument("ko", nargs="+")
    a = ap.parse_args()

    stock = {}
    for f in glob.glob(os.path.join(a.spec, "*.json")):
        s = json.load(open(f))
        stock[s["file"][:-3]] = s
    vmlinux = load_symvers(os.path.join(a.k1, "vmlinux.symvers"))
    allowed = load_symbollist(os.path.join(a.k1, "abi_symbollist"))
    pool = {}
    for ko in a.ko:
        n = os.path.basename(ko)[:-3]
        if n in stock:
            pool[n] = ko
    reb = {}

    def rebuilt(n):
        if n not in reb:
            reb[n] = make_spec(pool[n]) if n in pool else None
        return reb[n]

    # stock providers per symbol
    sprov = {}
    for n, s in stock.items():
        for sym, crc in s["exports"].items():
            sprov[sym] = (n, crc)

    G = [x for x in a.seed.split(",") if x]
    problems = {}
    changed = True
    while changed:
        changed = False
        exp = {}  # symbol -> (member, crc) of rebuilt members
        for n in G:
            r = rebuilt(n)
            if r:
                for sym, crc in r["exports"].items():
                    exp[sym] = (n, crc)
        problems = {}
        for n in G:
            p = problems.setdefault(n, [])
            r, st = rebuilt(n), stock[n]
            if r is None:
                p.append("needed, not built")
                continue
            if r["name"] != st["name"]:
                p.append("name %s" % r["name"])
            if r["vermagic_tail"] != st["vermagic_tail"]:
                p.append("vermagic tail")
            m = sorted(set(st["aliases"]) - set(r["aliases"]))
            if m:
                p.append("missing aliases: " + " ".join(m[:6]))
            m = sorted(set(st["parms"]) - set(r["parms"]))
            if m:
                p.append("missing parms: " + " ".join(m))
            for sym, crc in r["imports"].items():
                if sym in exp:
                    if exp[sym][1] != crc:
                        p.append("import %s crc != member %s" % (sym, exp[sym][0]))
                elif sym in vmlinux:
                    if vmlinux[sym] != crc:
                        p.append("import %s crc != K1" % sym)
                    elif sym not in allowed:
                        p.append("import %s not in abi_symbollist" % sym)
                elif sym in sprov:
                    pn, pcrc = sprov[sym]
                    if pcrc != crc and pn not in G:
                        G.append(pn); changed = True
                    elif pcrc != crc:
                        p.append("import %s: member %s does not export it" % (sym, pn))
                else:
                    p.append("import %s unresolved" % sym)
        # stock consumers outside G
        for cn, cs in stock.items():
            if cn in G:
                continue
            for sym, crc in cs["imports"].items():
                if sym in exp and exp[sym][1] != crc:
                    G.append(cn); changed = True
                    break
                if sym not in exp and sym in sprov and sprov[sym][0] in G:
                    problems.setdefault(sprov[sym][0], []).append(
                        "export %s missing (stock %s needs it)" % (sym, cn))
        # rebuilt members must export what stock members' stock binaries did, if a member needs it
    ok = not any(problems.get(n) for n in G)
    res = {"seed": a.seed, "group": G, "pass": ok,
           "problems": {n: sorted(set(v)) for n, v in problems.items() if v}}
    print("%s\tgroup {%s}" % ("GROUP-PASS" if ok else "GROUP-FAIL", ", ".join(G)))
    for n, v in res["problems"].items():
        print("  %s: %s" % (n, "; ".join(v[:6])))
    if a.json:
        json.dump(res, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
