"""Statistical analysis of the benchmark campaign.

Reads results/raw/<stage>/*.json and writes
  results/summary/runs.csv            one row per run
  results/summary/summary.csv         medians + bootstrap 95% CIs per cell
  results/summary/comparisons.csv     Rust vs Python / Java: ratio, Mann-Whitney U,
                                      Cliff's delta, Holm-adjusted p
  results/summary/dashboard_data.json compact data for the dashboard
  results/figures/bench_*.png         publication figures

Latency is measured from the *intended* send time (open loop, coordinated-omission
safe).  Replicates are independent service starts; the unit of analysis is the run.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
import os

RES = Path(os.environ.get("RAC_RESULTS_DIR", ROOT / "results"))
RAW = RES / "raw"
OUT = RES / "summary"
FIG = RES / "figures"
SERVICES = ["rust", "python", "python-tuned", "java"]
BASELINES = ("python", "python-tuned", "java")
COLORS = {"rust": "#d9480f", "python": "#2563eb", "python-tuned": "#7aa6f8", "java": "#15803d"}
LABEL = {"rust": "Rust (Actix)", "python": "Python (aiohttp+XGBoost)", "python-tuned": "Python tuned", "java": "Java (Vert.x)"}
SHORT = {"rust": "Rust", "python": "Python", "python-tuned": "Python\ntuned", "java": "Java"}


def burst_metrics(r: dict) -> dict:
    """Per-run burst indicators from the per-second series (completion-time bins).

    peak_p99: largest per-second p99 within a burst or the second after it.
    drain_s : seconds after the end of a burst until the per-second p99 is back within 2x of the
              quiet level of that cycle (last four seconds before the next burst); 6 means "not drained".
    """
    cfg = r["config"]
    warm, dur = int(cfg["warmup_s"]), int(cfg["duration_s"])
    every, blen = int(cfg["burst_every_s"]), int(cfg["burst_len_s"])
    p99 = {b["t"]: b["p99_us"] / 1e3 for b in r["series"] if b["ok"] > 0}
    peaks, drains = [], []
    for k in range(dur // every):
        t0 = warm + k * every
        burst = [p99[t] for t in range(t0, t0 + blen + 1) if t in p99]
        quiet = [p99[t] for t in range(t0 + every - 4, t0 + every) if t in p99]
        if not burst or not quiet:
            continue
        base = float(np.median(quiet))
        peaks.append(max(burst))
        d = every - blen
        for j in range(every - blen):
            if p99.get(t0 + blen + j, np.inf) <= 2 * base:
                d = j
                break
        drains.append(d)
    return {"burst_peak_p99_ms": float(np.mean(peaks)) if peaks else np.nan,
            "burst_drain_s": float(np.mean(drains)) if drains else np.nan}


def load_runs() -> pd.DataFrame:
    rows = []
    for stage_dir in sorted(p for p in RAW.iterdir() if p.is_dir()):
        for f in sorted(stage_dir.glob("*.json")):
            r = json.loads(f.read_text())
            s, res = r["summary"], r.get("resources", {})
            li, ls = s["latency_from_intended_send"], s["latency_service"]
            extra = burst_metrics(r) if stage_dir.name == "burst" else {}
            rows.append({**extra,
                "stage": stage_dir.name, "service": r["service"], "vcpus": r["vcpus"], "rep": r["rep"],
                "offered_rps": s.get("offered_rps"), "throughput_rps": s["throughput_rps"], "ok": s["ok"], "sent": s["sent"],
                "p50_ms": li.get("p50_us", np.nan) / 1e3, "p90_ms": li.get("p90_us", np.nan) / 1e3,
                "p99_ms": li.get("p99_us", np.nan) / 1e3, "p999_ms": li.get("p999_us", np.nan) / 1e3,
                "max_ms": li.get("max_us", np.nan) / 1e3, "mean_ms": li.get("mean_us", np.nan) / 1e3,
                "svc_p50_ms": ls.get("p50_us", np.nan) / 1e3, "svc_p99_ms": ls.get("p99_us", np.nan) / 1e3,
                "conn_errors": s["connection_errors"], "timeouts": s["timeouts"],
                "unexpected_status": s["unexpected_status"], "expected_rejects": s["expected_rejects"],
                "max_gap_s": s["max_success_gap_s"],
                "cpu_cores": res.get("avg_cpu_cores", np.nan), "rss_peak_mb": res.get("rss_mb_peak", np.nan),
                "rss_idle_mb": res.get("idle_rss_mb", np.nan), "threads": res.get("threads_max", np.nan),
                "loadgen_cpu": res.get("loadgen_avg_cpu_cores"), "startup_s": r.get("startup_ready_s", np.nan),
                "restart_ready_s": (r.get("restart") or {}).get("service_ready_after_s", np.nan),
                "clock_ghz": (r.get("clock_khz") or {}).get("mean", np.nan) / 1e6,
                "probe_mops": (r.get("probe") or {}).get("mops", np.nan), "busy_before": r.get("cpu_busy_before", np.nan),
                "file": str(f.relative_to(RAW)),
            })
    df = pd.DataFrame(rows)
    df["efficiency_rps_per_core"] = df["throughput_rps"] / df["cpu_cores"]
    df["efficiency_rps_per_gb"] = df["throughput_rps"] / (df["rss_peak_mb"] / 1024)
    # CPU cycles per request (thousands): CPU time per request times the measured clock of the server's CPUs; independent of the host's clock drift
    df["kcycles_per_req"] = df["cpu_cores"] / df["throughput_rps"] * df["clock_ghz"] * 1e6
    return df


def boot_ci(x, n=4000, seed=0, fn=np.median):
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    if len(x) < 2:
        return (np.nan, np.nan)
    rng = np.random.default_rng(seed)
    b = fn(rng.choice(x, (n, len(x))), axis=1)
    return (float(np.percentile(b, 2.5)), float(np.percentile(b, 97.5)))


def cliffs_delta(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    gt = sum((x > y) for x in a for y in b)
    lt = sum((x < y) for x in a for y in b)
    return (gt - lt) / (len(a) * len(b))


def holm(pvals):
    idx = np.argsort(pvals)
    m = len(pvals)
    adj = np.empty(m)
    run = 0.0
    for rank, i in enumerate(idx):
        run = max(run, (m - rank) * pvals[i])
        adj[i] = min(1.0, run)
    return adj


METRICS = {
    "capacity": ["throughput_rps", "cpu_cores", "rss_peak_mb", "efficiency_rps_per_core", "efficiency_rps_per_gb", "svc_p50_ms", "kcycles_per_req", "clock_ghz", "probe_mops"],
    "steady": ["p50_ms", "p99_ms", "p999_ms", "max_ms", "cpu_cores", "rss_peak_mb", "throughput_rps", "timeouts"],
    "burst": ["p50_ms", "p99_ms", "p999_ms", "max_ms", "burst_peak_p99_ms", "burst_drain_s", "cpu_cores", "rss_peak_mb", "throughput_rps", "timeouts"],
    "fault": ["max_gap_s", "restart_ready_s", "p99_ms", "conn_errors", "timeouts", "throughput_rps", "rss_peak_mb"],
}


def summarize(df: pd.DataFrame):
    rows, comps = [], []
    for (stage, v), g in df.groupby(["stage", "vcpus"]):
        for m in METRICS.get(stage, []):
            for s in SERVICES:
                x = g[g.service == s][m].dropna().to_numpy()
                if len(x) == 0:
                    continue
                lo, hi = boot_ci(x)
                rows.append({"stage": stage, "vcpus": v, "metric": m, "service": s, "n": len(x),
                             "median": float(np.median(x)), "mean": float(np.mean(x)), "sd": float(np.std(x, ddof=1)) if len(x) > 1 else np.nan,
                             "ci95_lo": lo, "ci95_hi": hi, "min": float(np.min(x)), "max": float(np.max(x))})
            for other in BASELINES:
                a = g[g.service == "rust"][m].dropna().to_numpy()
                b = g[g.service == other][m].dropna().to_numpy()
                if len(a) < 2 or len(b) < 2:
                    continue
                try:
                    u = stats.mannwhitneyu(a, b, alternative="two-sided", method="auto")
                    p = float(u.pvalue)
                except ValueError:
                    p = 1.0
                ma, mb = float(np.median(a)), float(np.median(b))
                rng = np.random.default_rng(1)
                ra = np.median(rng.choice(a, (4000, len(a))), axis=1)
                rb = np.median(rng.choice(b, (4000, len(b))), axis=1)
                with np.errstate(divide="ignore", invalid="ignore"):
                    rat = rb / ra
                rat = rat[np.isfinite(rat)]
                comps.append({"ratio_ci95_lo": float(np.percentile(rat, 2.5)) if len(rat) else np.nan,
                              "ratio_ci95_hi": float(np.percentile(rat, 97.5)) if len(rat) else np.nan,"stage": stage, "vcpus": v, "metric": m, "rust_median": ma, "other": other, "other_median": mb,
                              "ratio_other_over_rust": (mb / ma) if ma else np.nan, "mannwhitney_p": p,
                              "cliffs_delta_rust_minus_other": cliffs_delta(a, b), "n_rust": len(a), "n_other": len(b)})
    cdf = pd.DataFrame(comps)
    if len(cdf):
        # Holm correction within the family of the baseline comparisons of one metric at one budget
        cdf["p_holm"] = np.nan
        for _, idx in cdf.groupby(["stage", "vcpus", "metric"]).groups.items():
            cdf.loc[idx, "p_holm"] = holm(cdf.loc[idx, "mannwhitney_p"].to_numpy())
    return pd.DataFrame(rows), cdf


def series_median(stage: str, vcpus: int):
    """Median over replicates of per-second p99 / throughput for each service."""
    out = {}
    for s in SERVICES:
        arrs = {"p99": [], "p50": [], "ok": []}
        for f in sorted((RAW / stage).glob(f"{s}_c{vcpus}_r*.json")):
            r = json.loads(f.read_text())
            warm = int(r["config"]["warmup_s"])
            ser = [b for b in r["series"] if warm <= b["t"] < warm + int(r["config"]["duration_s"])]
            arrs["p99"].append([b["p99_us"] / 1e3 for b in ser])
            arrs["p50"].append([b["p50_us"] / 1e3 for b in ser])
            arrs["ok"].append([b["ok"] for b in ser])
        if not arrs["p99"]:
            continue
        n = min(len(a) for a in arrs["p99"])
        out[s] = {k: np.median(np.array([a[:n] for a in v]), axis=0).tolist() for k, v in arrs.items()}
    return out


VC = [1, 2, 4]


def figures(df: pd.DataFrame, summ: pd.DataFrame):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    FIG.mkdir(parents=True, exist_ok=True)

    def bars(ax, stage, metric, v, ylabel, log=False):
        sub = df[(df.stage == stage) & (df.vcpus == v)]
        present = [s for s in SERVICES if s in set(sub.service)]
        for i, s in enumerate(present):
            x = sub[sub.service == s][metric].dropna()
            if x.empty:
                continue
            lo, hi = boot_ci(x)
            med = float(np.median(x))
            ax.bar(i, med, color=COLORS[s], alpha=0.85, yerr=[[max(med - lo, 0)], [max(hi - med, 0)]], capsize=4)
            ax.scatter([i] * len(x), x, color="k", s=10, zorder=3)
        ax.set_xticks(range(len(present)), [SHORT[s] for s in present])
        ax.set_ylabel(ylabel)
        if log:
            ax.set_yscale("log")
        ax.grid(axis="y", alpha=0.3)

    for v in VC:
        if not len(df[(df.stage == "capacity") & (df.vcpus == v)]):
            continue
        fig, ax = plt.subplots(1, 4, figsize=(15, 3.6))
        bars(ax[0], "capacity", "throughput_rps", v, "requests / s"); ax[0].set_title("Saturation throughput")
        bars(ax[1], "capacity", "efficiency_rps_per_core", v, "requests / s / CPU core"); ax[1].set_title("CPU efficiency")
        bars(ax[2], "capacity", "rss_peak_mb", v, "MB"); ax[2].set_title("Peak resident memory")
        bars(ax[3], "capacity", "efficiency_rps_per_gb", v, "requests / s / GB"); ax[3].set_title("Memory efficiency")
        fig.suptitle(f"Capacity test, {v} vCPU (synthetic fleet; medians, 95% bootstrap CI, dots = runs)", y=1.02)
        fig.tight_layout(); fig.savefig(FIG / f"bench_capacity_c{v}.png", dpi=150, bbox_inches="tight"); plt.close(fig)

    for stage in ("steady", "burst"):
        for v in VC:
            sub = df[(df.stage == stage) & (df.vcpus == v)]
            if sub.empty:
                continue
            fig, ax = plt.subplots(1, 4, figsize=(15, 3.6))
            for a, (m, t) in zip(ax, [("p50_ms", "p50 latency"), ("p99_ms", "p99 latency"), ("p999_ms", "p99.9 latency"), ("max_ms", "max latency")]):
                bars(a, stage, m, v, "ms (from intended send)", log=True); a.set_title(t)
            fig.suptitle(f"{stage.capitalize()} workload, {v} vCPU", y=1.02)
            fig.tight_layout(); fig.savefig(FIG / f"bench_{stage}_latency_c{v}.png", dpi=150, bbox_inches="tight"); plt.close(fig)
            fig, ax = plt.subplots(1, 3, figsize=(11, 3.4))
            bars(ax[0], stage, "cpu_cores", v, "CPU cores used"); ax[0].set_title("CPU")
            bars(ax[1], stage, "rss_peak_mb", v, "MB"); ax[1].set_title("Peak RSS")
            bars(ax[2], stage, "timeouts", v, "count"); ax[2].set_title("Timeouts")
            fig.tight_layout(); fig.savefig(FIG / f"bench_{stage}_resources_c{v}.png", dpi=150, bbox_inches="tight"); plt.close(fig)

    for v in VC:
        ser = series_median("burst", v)
        if ser:
            fig, ax = plt.subplots(figsize=(10, 3.8))
            for s, d in ser.items():
                ax.plot(d["p99"], color=COLORS[s], label=LABEL[s], lw=1.6)
            ax.set_yscale("log"); ax.set_xlabel("seconds into measured window (bursts at 0-2, 8-10, 16-18, 24-26 s)")
            ax.set_ylabel("p99 latency per second (ms)"); ax.grid(alpha=0.3); ax.legend()
            ax.set_title(f"Burst workload ({v} vCPU): per-second p99, median over replicates")
            fig.tight_layout(); fig.savefig(FIG / f"bench_burst_timeline_c{v}.png", dpi=150); plt.close(fig)

    ser = series_median("fault", 4)
    if ser:
        fig, ax = plt.subplots(figsize=(10, 3.8))
        for s, d in ser.items():
            ax.plot(d["ok"], color=COLORS[s], label=LABEL[s], lw=1.6)
        ax.set_xlabel("seconds into measured window (service killed with SIGKILL at ~12 s)"); ax.set_ylabel("successful responses / s")
        ax.grid(alpha=0.3); ax.legend(); ax.set_title("Fault workload (4 vCPU): throughput through a hard restart")
        fig.tight_layout(); fig.savefig(FIG / "bench_fault_timeline.png", dpi=150); plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    df = load_runs()
    if df.empty:
        raise SystemExit("no runs found")
    df.to_csv(OUT / "runs.csv", index=False)
    summ, comps = summarize(df)
    summ.to_csv(OUT / "summary.csv", index=False)
    comps.to_csv(OUT / "comparisons.csv", index=False)
    figures(df, summ)

    plan = json.loads((RAW / "plan.json").read_text()) if (RAW / "plan.json").exists() else {}
    env = json.loads((RAW / "env.json").read_text()) if (RAW / "env.json").exists() else {}
    ml = json.loads((ROOT / "results" / "ml_metrics.json").read_text()) if (ROOT / "results" / "ml_metrics.json").exists() else {}
    real_p = ROOT / "runs" / "cmapss_fd001" / "results" / "ml_metrics.json"
    ml_real = json.loads(real_p.read_text()) if real_p.exists() else None
    mlc_p, stk_p = ROOT / "results" / "ml_compare" / "ml_compare.json", ROOT / "results" / "stacks" / "summary.json"
    ml_compare = json.loads(mlc_p.read_text()) if mlc_p.exists() else None
    stack_results = json.loads(stk_p.read_text()) if stk_p.exists() else None
    burn = json.loads((ROOT / "results" / "burn_metrics.json").read_text()) if (ROOT / "results" / "burn_metrics.json").exists() else None
    qm = json.loads((OUT / "queue_model.json").read_text()) if (OUT / "queue_model.json").exists() else None
    data = {
        "env": env, "plan": plan, "ml": ml, "ml_real": ml_real, "ml_compare": ml_compare, "stack_results": stack_results, "burn": burn, "queue_model": qm,
        "summary": json.loads(summ.to_json(orient="records")),
        "comparisons": json.loads(comps.to_json(orient="records")) if len(comps) else [],
        "runs": json.loads(df.drop(columns=["file"]).to_json(orient="records")),
        "series": {f"{st}_c{v}": series_median(st, v) for st in ("burst", "fault") for v in (1, 2, 4)},
        "synthetic_fleet": True,
    }
    data["series"] = {k: v for k, v in data["series"].items() if v}
    text = json.dumps(data, allow_nan=False, default=lambda o: None) if False else json.dumps(json.loads(json.dumps(data).replace("NaN", "null")))
    (OUT / "dashboard_data.json").write_text(text)
    if RES == ROOT / "results":
        pub = ROOT / "dashboard" / "public" / "data"
        pub.mkdir(parents=True, exist_ok=True)
        (pub / "dashboard_data.json").write_text(text)
    print(summ[summ.metric.isin(["throughput_rps", "p99_ms", "rss_peak_mb"])].to_string(index=False))
    if len(comps):
        print(comps[comps.metric.isin(["throughput_rps", "p99_ms"])][["stage", "vcpus", "metric", "other", "ratio_other_over_rust", "p_holm", "cliffs_delta_rust_minus_other"]].to_string(index=False))


if __name__ == "__main__":
    main()
