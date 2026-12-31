"""Analysis of the three supplementary service experiments.

  1. parse cost   : default build against the correctly rounded float-parsing build of the Rust service (capacity, 4 vCPU)
  2. C-MAPSS model: the three services serving the XGBoost model trained on NASA C-MAPSS FD001 (4 vCPU)
  3. overload ramp: Rust and Java at offered loads of 20 000 to 65 000 messages/s (4 vCPU), with Java GC pauses

Writes results/summary/extra.json, results/summary/extra_*.csv and results/figures/overload.png.
Run after the experiments:  python bench/analyze_extra.py [--only parse|cmapss|overload]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze as A  # noqa: E402

ROOT = A.ROOT
OUT = ROOT / "results" / "summary"
FIG = ROOT / "results" / "figures"


def ratio_ci(a, b, n=4000, seed=1):
    """Median(a)/median(b) with a bootstrap interval from independent resampling."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    rng = np.random.default_rng(seed)
    ba = np.median(rng.choice(a, (n, len(a))), axis=1)
    bb = np.median(rng.choice(b, (n, len(b))), axis=1)
    r = ba / bb
    return float(np.median(a) / np.median(b)), float(np.percentile(r, 2.5)), float(np.percentile(r, 97.5))


def parse_cost() -> dict:
    raw = ROOT / "results" / "parse_cost" / "raw"
    rows = []
    for f in sorted(raw.glob("*_r*.json")):
        r = json.loads(f.read_text())
        s, res = r["summary"], r["resources"]
        rows.append({"build": r["build"], "rep": r["rep"], "rps": s["throughput_rps"], "cpu": res["avg_cpu_cores"],
                     "p50_ms": s["latency_from_intended_send"]["p50_us"] / 1e3, "busy_before": r.get("cpu_busy_before"),
                     "us_per_req": res["avg_cpu_cores"] / s["throughput_rps"] * 1e6})
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "extra_parse_cost.csv", index=False)
    d, e = df[df.build == "default"], df[df.build == "exact"]
    out = {"n_default": len(d), "n_exact": len(e)}
    for name, g in (("default", d), ("exact", e)):
        out[name] = {"median_rps": float(g.rps.median()), "ci_rps": A.boot_ci(g.rps), "min_rps": float(g.rps.min()),
                     "max_rps": float(g.rps.max()), "median_us_per_req": float(g.us_per_req.median()), "median_p50_ms": float(g.p50_ms.median())}
    out["ratio_exact_over_default"] = ratio_ci(e.rps, d.rps)
    out["mwu_p"] = float(stats.mannwhitneyu(e.rps, d.rps, alternative="two-sided").pvalue)
    # sensitivity: drop the first exact run, which ran in the first minute of the session (rep 0)
    e2 = e[e.rep > 0]
    out["ratio_exact_over_default_without_rep0"] = ratio_ci(e2.rps, d[d.rep > 0].rps)
    # paired by replicate (the two builds alternate within a replicate)
    m = d.merge(e, on="rep", suffixes=("_d", "_e"))
    out["paired_ratio_by_rep"] = [float(x) for x in (m.rps_e / m.rps_d)]
    return out


def cmapss_service() -> dict:
    root = ROOT / "results" / "cmapss_service"
    if not (root / "raw").exists():
        return {}
    A.RAW = root / "raw"
    c = A.load_runs()
    A.RAW = ROOT / "results" / "raw"
    s = A.load_runs()
    c, s = c[c.vcpus == 4], s[s.vcpus == 4]
    c.to_csv(OUT / "extra_cmapss_service_runs.csv", index=False)
    out = {}
    for stage, metrics in (("capacity", ["throughput_rps", "cpu_cores", "rss_peak_mb"]), ("steady", ["p50_ms", "p99_ms", "cpu_cores"]),
                           ("burst", ["p99_ms", "p999_ms"])):
        for svc in A.SERVICES:
            for m in metrics:
                x = c[(c.stage == stage) & (c.service == svc)][m].dropna()
                y = s[(s.stage == stage) & (s.service == svc)][m].dropna()
                if len(x) == 0:
                    continue
                out[f"{stage}/{svc}/{m}"] = {"cmapss_median": float(x.median()), "cmapss_ci": A.boot_ci(x), "n": int(len(x)),
                                              "synthetic_median": float(y.median()) if len(y) else None}
    # between-service ratios inside the C-MAPSS session
    for stage, m in (("capacity", "throughput_rps"), ("capacity", "rss_peak_mb"), ("steady", "p99_ms"), ("burst", "p99_ms")):
        g = c[c.stage == stage]
        for base in ("python", "java"):
            a, b = g[g.service == "rust"][m], g[g.service == base][m]
            if len(a) and len(b):
                out[f"ratio/{stage}/{m}/rust_over_{base}"] = ratio_ci(a, b)
                out[f"p/{stage}/{m}/rust_vs_{base}"] = float(stats.mannwhitneyu(a, b, alternative="two-sided").pvalue)
    return out


def overload() -> dict:
    raw = ROOT / "results" / "overload" / "raw"
    if not raw.exists():
        return {}
    rows = []
    for f in sorted(raw.glob("*_r*.json")):
        r = json.loads(f.read_text())
        s, res, gc = r["summary"], r["resources"], r.get("gc") or {}
        li = s["latency_from_intended_send"]
        rows.append({"service": r["service"], "offered": r["offered_rps"], "rep": r["rep"], "achieved": s["throughput_rps"],
                     "p50_ms": li.get("p50_us", np.nan) / 1e3, "p99_ms": li.get("p99_us", np.nan) / 1e3,
                     "p999_ms": li.get("p999_us", np.nan) / 1e3, "max_ms": li.get("max_us", np.nan) / 1e3,
                     "timeouts": s["timeouts"], "errors": s["connection_errors"], "cpu": res["avg_cpu_cores"],
                     "rss_mb": res["rss_mb_peak"], "gc_pauses": gc.get("pauses"), "gc_max_ms": gc.get("max_ms"),
                     "gc_p99_ms": gc.get("p99_ms"), "gc_total_ms": gc.get("total_ms"), "gc_over5": gc.get("over_5ms"),
                     "busy_before": r.get("cpu_busy_before")})
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "extra_overload_runs.csv", index=False)
    out = {"cells": {}}
    for (svc, lv), g in df.groupby(["service", "offered"]):
        out["cells"][f"{svc}/{lv}"] = {
            "n": int(len(g)), "achieved_over_offered": float(g.achieved.median() / lv),
            **{k: float(g[k].median()) for k in ("achieved", "p50_ms", "p99_ms", "p999_ms", "max_ms", "cpu", "rss_mb")},
            "p99_ci": A.boot_ci(g.p99_ms), "p999_ci": A.boot_ci(g.p999_ms), "timeouts_total": int(g.timeouts.sum()),
            **({k: float(g[k].median()) for k in ("gc_pauses", "gc_max_ms", "gc_p99_ms", "gc_total_ms", "gc_over5")} if svc == "java" else {})}
    # per-level comparison Rust vs Java on p99 and p99.9
    comp = []
    for lv in sorted(df.offered.unique()):
        a = df[(df.service == "rust") & (df.offered == lv)]
        b = df[(df.service == "java") & (df.offered == lv)]
        if len(a) < 2 or len(b) < 2:
            continue
        for m in ("p99_ms", "p999_ms", "achieved"):
            comp.append({"offered": int(lv), "metric": m, "rust": float(a[m].median()), "java": float(b[m].median()),
                         "ratio_java_over_rust": float(b[m].median() / a[m].median()),
                         "p_raw": float(stats.mannwhitneyu(a[m], b[m], alternative="two-sided").pvalue),
                         "cliffs_delta_java_minus_rust": A.cliffs_delta(b[m], a[m])})
    cdf = pd.DataFrame(comp)
    if len(cdf):
        for m, g in cdf.groupby("metric"):  # Holm across the levels within a metric
            cdf.loc[g.index, "p_holm"] = A.holm(g.p_raw.values)
    cdf.to_csv(OUT / "extra_overload_comparisons.csv", index=False)
    out["comparisons"] = cdf.to_dict("records")
    figure_overload(df)
    return out


def figure_overload(df: pd.DataFrame):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    col = A.COLORS
    fig, ax = plt.subplots(1, 3, figsize=(13, 3.8))
    for svc in ("rust", "java"):
        g = df[df.service == svc].groupby("offered")
        lv = np.array(sorted(df.offered.unique()))
        med = g.p99_ms.median().reindex(lv)
        q = g.p99_ms.quantile([0.0, 1.0]).unstack().reindex(lv)
        ax[0].plot(lv / 1e3, med, "o-", color=col[svc], label=A.LABEL[svc])
        ax[0].fill_between(lv / 1e3, q[0.0], q[1.0], color=col[svc], alpha=0.15)
        med9 = g.p999_ms.median().reindex(lv)
        ax[1].plot(lv / 1e3, med9, "o-", color=col[svc], label=A.LABEL[svc])
        med50 = g.p50_ms.median().reindex(lv)
        ax[2].plot(lv / 1e3, med50, "o-", color=col[svc], label=A.LABEL[svc])
    ax[0].set_yscale("log"); ax[1].set_yscale("log")
    ax[0].set_ylabel("p99 latency (ms)"); ax[1].set_ylabel("p99.9 latency (ms)"); ax[2].set_ylabel("median latency (ms)")
    ax[2].set_yscale("log")
    for a_ in ax:
        a_.set_xlabel("offered load (thousand messages/s)"); a_.grid(alpha=0.3)
    ax[0].legend(frameon=False, fontsize=8)
    ax[0].set_title("Tail latency (median, range of runs)", fontsize=9)
    ax[1].set_title("Extreme tail", fontsize=9)
    ax[2].set_title("Median latency (sustained queueing)", fontsize=9)
    fig.tight_layout()
    FIG.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG / "overload.png", dpi=170)
    plt.close(fig)


def write_tables(res: dict):
    T = ROOT / "paper" / "tables"
    T.mkdir(parents=True, exist_ok=True)
    pc = res.get("parse_cost")
    if pc:
        rows = [("Default parser", pc["default"]), ("Correctly rounded parser", pc["exact"])]
        t = ["\\begin{tabular}{lrrr}", "\\toprule", "Build & Median (req/s) & Range (req/s) & CPU per request (\\textmu s) \\\\", "\\midrule"]
        for name, v in rows:
            t.append(f"{name} & {v['median_rps']:,.0f} & {v['min_rps']:,.0f}--{v['max_rps']:,.0f} & {v['median_us_per_req']:.1f} \\\\".replace(",", "\\,"))
        t += ["\\bottomrule", "\\end{tabular}"]
        (T / "parse.tex").write_text("\n".join(t) + "\n")
    cs = res.get("cmapss_service")
    if cs:
        def g(stage, svc, m, fmt):
            v = cs.get(f"{stage}/{svc}/{m}")
            if not v:
                return "--"
            return (fmt % v["cmapss_median"]).replace(",", "\\,") + " (" + (fmt % v["synthetic_median"]).replace(",", "\\,") + ")"
        t = ["\\begin{tabular}{lrrr}", "\\toprule", "Metric & Rust & Java & Python \\\\", "\\midrule"]
        for lab, stage, m, fmt in (("Capacity (req/s)", "capacity", "throughput_rps", "%,.0f"), ("Peak memory (MB)", "capacity", "rss_peak_mb", "%.0f"),
                                   ("Steady p99 (ms)", "steady", "p99_ms", "%.2f"), ("Burst p99 (ms)", "burst", "p99_ms", "%.1f")):
            def cell(svc):
                v = cs.get(f"{stage}/{svc}/{m}")
                if not v:
                    return "--"
                f = (lambda x: f"{x:,.0f}".replace(",", "\\,")) if fmt == "%,.0f" else (lambda x: fmt % x)
                return f"{f(v['cmapss_median'])} ({f(v['synthetic_median'])})"
            t.append(f"{lab} & {cell('rust')} & {cell('java')} & {cell('python')} \\\\")
        t += ["\\bottomrule", "\\end{tabular}"]
        (T / "cmapss_service.tex").write_text("\n".join(t) + "\n")
    ov = res.get("overload")
    if ov and ov.get("cells"):
        c = ov["cells"]
        t = ["\\begin{tabular}{rrrrrrrrr}", "\\toprule",
             " & \\multicolumn{3}{c}{Rust (ms)} & \\multicolumn{3}{c}{Java (ms)} & \\multicolumn{2}{c}{Java GC} \\\\",
             "\\cmidrule(lr){2-4}\\cmidrule(lr){5-7}\\cmidrule(lr){8-9}",
             "Offered (k/s) & p50 & p99 & p99.9 & p50 & p99 & p99.9 & pauses $>5$~ms & total (ms) \\\\", "\\midrule"]
        for lv in LEVELS_PRESENT(c):
            r, j = c[f"rust/{lv}"], c[f"java/{lv}"]
            def f(x):
                return f"{x:.2f}" if x < 10 else (f"{x:.1f}" if x < 100 else f"{x:,.0f}".replace(",", "\\,"))
            t.append(f"{lv/1000:.0f} & {f(r['p50_ms'])} & {f(r['p99_ms'])} & {f(r['p999_ms'])} & {f(j['p50_ms'])} & {f(j['p99_ms'])} & {f(j['p999_ms'])} & {j['gc_over5']:.0f} & {j['gc_total_ms']:.0f} \\\\")
        t += ["\\bottomrule", "\\end{tabular}"]
        (T / "overload.tex").write_text("\n".join(t) + "\n")


def LEVELS_PRESENT(c):
    return sorted({int(k.split("/")[1]) for k in c})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["parse", "cmapss", "overload"])
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    res = {}
    if a.only in (None, "parse"):
        res["parse_cost"] = parse_cost()
    if a.only in (None, "cmapss"):
        res["cmapss_service"] = cmapss_service()
    if a.only in (None, "overload"):
        res["overload"] = overload()
    write_tables(res if a.only is None else {})
    f = OUT / "extra.json"
    old = json.loads(f.read_text()) if f.exists() and a.only else {}
    old.update(res)
    f.write_text(json.dumps(old, indent=1))
    print(json.dumps(res, indent=1)[:6000])


if __name__ == "__main__":
    main()
