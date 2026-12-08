#!/usr/bin/env python3
"""Parse and compare onn11 benchmark runs (output of bm-device.sh).

  bm-summary.py summarize RUNDIR       -> RUNDIR/summary.json
  bm-summary.py aggregate LABELDIR     -> LABELDIR/aggregate.json + table
  bm-summary.py compare BASE CAND      -> table of CAND vs BASE (label dirs)

Every metric is flattened to "section.item.stat" -> number. Lower is better
unless the name is listed in HIGHER_BETTER. A difference is only called real
when it exceeds the spread seen across the baseline's own runs.
"""
from __future__ import annotations

import csv
import json
import math
import re
import statistics as st
import sys
from pathlib import Path

HIGHER_BETTER = re.compile(r"(retention\.hot|retention\.warm|\.memavail)")


def pct(values: list[float], p: float) -> float:
    v = sorted(values)
    if not v:
        return math.nan
    k = (len(v) - 1) * p / 100
    lo, hi = math.floor(k), math.ceil(k)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def num(x: str) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- parsers

def parse_launch(path: Path, m: dict, prefix: str) -> None:
    rows = list(csv.DictReader(path.open()))
    apps: dict[str, list[dict]] = {}
    for r in rows:
        apps.setdefault(r["app"], []).append(r)
    medians = []
    for app, rs in apps.items():
        rs = [r for r in rs if int(r["iter"]) > 1]  # first iteration is warm-up
        tot = [v for r in rs if (v := num(r["total_ms"])) is not None]
        notcold = sum(1 for r in rs if r["state"] != "COLD")
        short = app.split(".")[-1]
        if tot:
            m[f"{prefix}.{short}.median_ms"] = st.median(tot)
            m[f"{prefix}.{short}.p90_ms"] = pct(tot, 90)
            medians.append(st.median(tot))
        if notcold:
            m[f"{prefix}.{short}.not_cold_n"] = notcold
    if medians:
        m[f"{prefix}.all.geomean_median_ms"] = math.exp(st.mean(math.log(x) for x in medians))


GFX = {
    "total": re.compile(r"Total frames rendered:\s*(\d+)"),
    "janky": re.compile(r"Janky frames:\s*(\d+)"),
    "p50": re.compile(r"50th percentile:\s*(\d+)ms"),
    "p90": re.compile(r"90th percentile:\s*(\d+)ms"),
    "p95": re.compile(r"95th percentile:\s*(\d+)ms"),
    "p99": re.compile(r"99th percentile:\s*(\d+)ms"),
    "missed_vsync": re.compile(r"Number Missed Vsync:\s*(\d+)"),
    "slow_ui": re.compile(r"Number Slow UI thread:\s*(\d+)"),
    "slow_draw": re.compile(r"Number Slow issue draw commands:\s*(\d+)"),
}


def parse_frames(run: Path, m: dict) -> None:
    for surface in ("settings", "launcher", "systemui"):
        files = sorted(run.glob(f"frames_{surface}_*.txt"))
        if not files:
            continue
        acc: dict[str, list[float]] = {}
        for f in files:
            text = f.read_text(errors="replace")
            for k, rx in GFX.items():
                mm = rx.search(text)  # first block = whole-process totals
                if mm:
                    acc.setdefault(k, []).append(float(mm.group(1)))
        tot, jank = sum(acc.get("total", [])), sum(acc.get("janky", []))
        if tot:
            m[f"frames.{surface}.frames_n"] = tot
            m[f"frames.{surface}.janky_pct"] = 100 * jank / tot
        for k in ("p50", "p90", "p95", "p99"):
            if acc.get(k):
                m[f"frames.{surface}.{k}_ms"] = st.median(acc[k])
        for k in ("missed_vsync", "slow_ui", "slow_draw"):
            if acc.get(k):
                m[f"frames.{surface}.{k}_n"] = sum(acc[k])


def parse_mem(path: Path) -> dict[str, dict[str, dict[str, float]]]:
    """mem.txt -> {label: {block: {key: value}}}"""
    out: dict = {}
    label = block = None
    for line in path.read_text(errors="replace").splitlines():
        if line.startswith("== "):
            label = line.split()[1]
            out[label] = {}
        elif line.startswith("-- "):
            block = line[3:].strip()
            out[label][block] = {}
        elif label and block:
            d = out[label][block]
            if block == "zram_mm_stat":
                f = line.split()
                for i, k in enumerate(("orig", "compr", "mem_used", "mem_limit",
                                       "max_used", "same_pages", "pages_compacted",
                                       "huge_pages", "huge_pages_since")):
                    if i < len(f):
                        d[k] = float(f[i])
            elif block.startswith("psi_"):
                kind, *kv = line.split()
                for x in kv:
                    k, v = x.split("=")
                    d[f"{kind}_{k}"] = float(v)
            else:
                f = line.replace(":", " ").split()
                if len(f) >= 2 and (v := num(f[1])) is not None:
                    d[f[0]] = v
    return out


VMSTAT_KEYS = ("workingset_refault_anon", "workingset_refault_file", "pswpin", "pswpout",
               "pgscan_kswapd", "pgscan_direct", "pgsteal_kswapd", "pgsteal_direct",
               "allocstall_normal", "allocstall_movable", "pgmajfault", "compact_stall",
               "oom_kill")


def parse_retention(run: Path, m: dict) -> None:
    f = run / "retention.csv"
    if f.exists():
        rows = [r for r in csv.DictReader(f.open()) if int(r["round"]) > 1]
        n = len(rows)
        if n:
            for state in ("HOT", "WARM", "COLD"):
                m[f"retention.{state.lower()}_pct"] = 100 * sum(r["state"] == state for r in rows) / n
            tot = [v for r in rows if (v := num(r["total_ms"])) is not None]
            if tot:
                m["retention.relaunch.median_ms"] = st.median(tot)
                m["retention.relaunch.p90_ms"] = pct(tot, 90)
            ma = [v for r in rows if (v := num(r["memavail_kb"])) is not None]
            if ma:
                m["retention.memavail_min_mb"] = min(ma) / 1024
    k = run / "retention_kills.txt"
    if k.exists():
        lines = k.read_text(errors="replace").splitlines()
        m["retention.am_kill_n"] = sum("am_kill" in x for x in lines)
    l = run / "retention_lmkd.txt"
    if l.exists():
        m["retention.lmkd_kill_n"] = sum(bool(re.search(r"\bkill", x, re.I)) for x in
                                         l.read_text(errors="replace").splitlines())
    mf = run / "mem.txt"
    if mf.exists():
        mem = parse_mem(mf)
        a, b = mem.get("retention_before"), mem.get("retention_after")
        if a and b:
            va, vb = a.get("vmstat", {}), b.get("vmstat", {})
            for key in VMSTAT_KEYS:
                if key in va and key in vb:
                    m[f"retention.vm.{key}"] = vb[key] - va[key]
            za, zb = a.get("zram_mm_stat", {}), b.get("zram_mm_stat", {})
            if zb:
                m["retention.zram.orig_mb_after"] = zb["orig"] / 2**20
                m["retention.zram.mem_used_mb_after"] = zb["mem_used"] / 2**20
                if zb.get("compr"):
                    m["retention.zram.ratio_after"] = zb["orig"] / zb["compr"]
            pa, pb = a.get("psi_memory", {}), b.get("psi_memory", {})
            for kind in ("some", "full"):
                key = f"{kind}_total"
                if key in pa and key in pb:
                    m[f"retention.psi_mem_{kind}_ms"] = (pb[key] - pa[key]) / 1000
        s = mem.get("start", {}).get("zram_mm_stat")
        if s:
            m["idle.zram.orig_mb_at_start"] = s["orig"] / 2**20


def parse_boot(run: Path, m: dict) -> None:
    f = run / "boot.txt"
    if not f.exists():
        return
    for line in f.read_text(errors="replace").splitlines():
        mm = re.match(r"\[ro\.boottime\.(\S+)\]: \[(\d+)\]", line)
        if mm and mm.group(1) == "init":
            m["boot.init_start_ms"] = int(mm.group(2)) / 1e6
        mm = re.search(r"(boot_progress_\w+): (\d+)", line)
        if mm and mm.group(1) in ("boot_progress_start", "boot_progress_system_run",
                                  "boot_progress_ams_ready", "boot_progress_enable_screen"):
            m[f"boot.{mm.group(1)[14:]}_ms"] = int(mm.group(2))


def parse_thermal(run: Path, m: dict) -> None:
    f = run / "thermal.txt"
    if not f.exists():
        return
    mx = 0
    for line in f.read_text(errors="replace").splitlines():
        p = line.split()
        if len(p) == 2 and p[0].startswith("cpu") and (v := num(p[1])):
            mx = max(mx, v)
    m["thermal.cpu_max_c"] = mx / 1000
    c = run / "cooldown.txt"
    if c.exists():
        m["thermal.cooldown_wait_s"] = sum(int(x) for x in re.findall(r"waited=(\d+)s", c.read_text()))


def conditions(run: Path) -> dict[str, str]:
    f = run / "conditions.txt"
    out = {}
    if f.exists():
        for line in f.read_text(errors="replace").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                out[k] = v
    return out


def summarize(run: Path) -> dict:
    m: dict[str, float] = {}
    for name in ("launch", "launch_dc"):
        if (run / f"{name}.csv").exists():
            parse_launch(run / f"{name}.csv", m, name)
    parse_frames(run, m)
    parse_retention(run, m)
    parse_boot(run, m)
    parse_thermal(run, m)
    s = {"run": run.name, "conditions": conditions(run), "metrics": dict(sorted(m.items()))}
    (run / "summary.json").write_text(json.dumps(s, indent=1))
    return s


# ------------------------------------------------------ aggregate/compare

def load_runs(label_dir: Path) -> list[dict]:
    runs = []
    for d in sorted(p for p in label_dir.iterdir() if p.is_dir()):
        sj = d / "summary.json"
        runs.append(json.loads(sj.read_text()) if sj.exists() else summarize(d))
    return runs


def aggregate(label_dir: Path) -> dict:
    runs = load_runs(label_dir)
    keys = sorted({k for r in runs for k in r["metrics"]})
    agg = {}
    for k in keys:
        v = [r["metrics"][k] for r in runs if k in r["metrics"]]
        agg[k] = {"n": len(v), "mean": st.mean(v), "min": min(v), "max": max(v),
                  "sd": st.stdev(v) if len(v) > 1 else 0.0}
    out = {"label": label_dir.name, "runs": [r["run"] for r in runs],
           "kernel": sorted({r["conditions"].get("kernel", "?") for r in runs}),
           "metrics": agg}
    (label_dir / "aggregate.json").write_text(json.dumps(out, indent=1))
    print(f"{label_dir.name}: {len(runs)} run(s), kernel {', '.join(out['kernel'])}")
    print(f"{'metric':52} {'mean':>10} {'min':>10} {'max':>10} {'cv%':>6}")
    for k, a in agg.items():
        cv = 100 * a["sd"] / a["mean"] if a["mean"] else 0
        print(f"{k:52} {a['mean']:10.1f} {a['min']:10.1f} {a['max']:10.1f} {cv:6.1f}")
    return out


def compare(base_dir: Path, cand_dir: Path) -> None:
    b, c = aggregate_quiet(base_dir), aggregate_quiet(cand_dir)
    print(f"base {b['label']} ({len(b['runs'])} runs)  vs  cand {c['label']} ({len(c['runs'])} runs)")
    print(f"{'metric':52} {'base':>10} {'cand':>10} {'delta%':>8}  verdict")
    for k in sorted(set(b["metrics"]) & set(c["metrics"])):
        bm, cm = b["metrics"][k], c["metrics"][k]
        if not bm["mean"]:
            continue
        d = 100 * (cm["mean"] - bm["mean"]) / bm["mean"]
        # real only if the ranges do not overlap
        sep = cm["max"] < bm["min"] or cm["min"] > bm["max"]
        better = (d > 0) if HIGHER_BETTER.search(k) else (d < 0)
        verdict = ("better" if better else "worse") if sep else "noise"
        if min(bm["n"], cm["n"]) < 2:
            verdict += " (n<2)"
        print(f"{k:52} {bm['mean']:10.1f} {cm['mean']:10.1f} {d:+8.1f}  {verdict}")


def aggregate_quiet(d: Path) -> dict:
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        return aggregate(d)


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    cmd, args = sys.argv[1], [Path(a) for a in sys.argv[2:]]
    if cmd == "summarize":
        for a in args:
            s = summarize(a)
            print(f"{a.name}: {len(s['metrics'])} metrics")
    elif cmd == "aggregate":
        aggregate(args[0])
    elif cmd == "compare" and len(args) == 2:
        compare(*args)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
