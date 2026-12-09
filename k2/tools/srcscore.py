#!/usr/bin/env python3
"""Score a candidate source tree against a stock module spec: the share of the
stock module's defined symbols that the tree defines as functions or objects.

usage: srcscore.py <spec json> <src dir or files>...
"""
import json, os, re, sys

spec = json.load(open(sys.argv[1]))
want = {s for s in spec["defined"]
        if not s.startswith(("__", "_note", "init_module", "cleanup_module"))}
pat = re.compile(r"^[A-Za-z_][\w \t\*]*?\b([A-Za-z_]\w*)\s*\(", re.M)
objpat = re.compile(r"^(?:static\s+)?(?:const\s+)?(?:struct\s+\w+|\w+)[\s\*]+([A-Za-z_]\w*)\s*(?:\[|=|;)", re.M)
have = set()
files = []
for a in sys.argv[2:]:
    if os.path.isdir(a):
        for r, _, fs in os.walk(a):
            files += [os.path.join(r, f) for f in fs if f.endswith((".c", ".h"))]
    else:
        files.append(a)
for f in files:
    t = open(f, errors="replace").read()
    have |= set(pat.findall(t)) | set(objpat.findall(t))
hit = want & have
print("%d/%d = %.3f" % (len(hit), len(want), len(hit) / max(1, len(want))))
miss = sorted(want - have)
print("missing:", " ".join(miss[:80]))
