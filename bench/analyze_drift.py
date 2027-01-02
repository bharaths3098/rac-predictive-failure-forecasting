"""Analysis of the machine-drift experiment (results/drift): does the speed of the host, measured by a
fixed-work probe before every run, explain the differences in service capacity between runs and sessions?"""
import json
import sys
from pathlib import Path

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
D = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "results" / "drift"


def load():
    rows = []
    for f in sorted(D.glob("*_*.json")):
        if f.name == "env.json":
            continue
        r = json.loads(f.read_text())
        if "probe" not in r or not r.get("probe"):
            continue
        p, a, b = r["probe"], r["machine_start"], r["machine_end"]
        rows.append({
            "run": f.stem, "kind": f.stem.split("_")[0],
            "rps": r["summary"]["throughput_rps"], "probe": p["mops"],
            "khz_probe": np.mean([(p["before"]["mean_khz"] or 0), (p["after"]["mean_khz"] or 0)]) / 1e6,
            "temp_before": p["before"]["pkg_temp_c"], "temp_end": b["pkg_temp_c"],
            "busy": r.get("cpu_busy_before"),
            "throttle_delta": (b.get("throttle_pkg") or 0) - (p["before"].get("throttle_pkg") or 0),
            "watts": ((b["rapl_uj"] - p["after"]["rapl_uj"]) / 1e6 / (b["t"] - p["after"]["t"])) if b.get("rapl_uj") and p["after"].get("rapl_uj") and b["rapl_uj"] > p["after"]["rapl_uj"] else None,
        })
    return rows


def main():
    rows = load()
    if len(rows) < 4:
        sys.exit("too few runs")
    rps = np.array([r["rps"] for r in rows]); pr = np.array([r["probe"] for r in rows])
    temp = np.array([r["temp_before"] for r in rows]); khz = np.array([r["khz_probe"] for r in rows])
    rho, p_rho = stats.spearmanr(pr, rps)
    rho_t, p_t = stats.spearmanr(temp, rps)
    rho_f, p_f = stats.spearmanr(khz, rps)
    ratio = rps / pr
    cv = lambda x: float(np.std(x, ddof=1) / np.mean(x))
    slope = float(np.polyfit(pr, rps, 1)[0])
    out = {
        "n_runs": len(rows),
        "capacity_rps": {"min": float(rps.min()), "median": float(np.median(rps)), "max": float(rps.max()), "cv": cv(rps)},
        "probe_mops": {"min": float(pr.min()), "median": float(np.median(pr)), "max": float(pr.max()), "cv": cv(pr)},
        "capacity_over_probe": {"median": float(np.median(ratio)), "cv": cv(ratio)},
        "spearman_capacity_probe": [float(rho), float(p_rho)],
        "spearman_capacity_temp_before": [float(rho_t), float(p_t)],
        "spearman_capacity_clock": [float(rho_f), float(p_f)],
        "max_over_min_capacity": float(rps.max() / rps.min()), "max_over_min_probe": float(pr.max() / pr.min()),
        "by_kind": {k: {"n": int(sum(r["kind"] == k for r in rows)),
                        "median_rps": float(np.median([r["rps"] for r in rows if r["kind"] == k])),
                        "median_probe": float(np.median([r["probe"] for r in rows if r["kind"] == k]))} for k in sorted({r["kind"] for r in rows})},
        "rows": rows,
    }
    (D / "analysis.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))
    try:
        import matplotlib; matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        prof = []
        for f in sorted((ROOT / "results" / "drift_profile").glob("*_r*_*.json")):
            r = json.loads(f.read_text())
            if r.get("clock_khz") and r.get("cpu_busy_before", 1) < 0.3:
                prof.append((r["power_profile"], r["clock_khz"]["mean"] / 1e6, r["summary"]["throughput_rps"], r["resources"]["avg_cpu_cores"]))
        fig, ax = plt.subplots(1, 3, figsize=(12, 3.5))
        col = {"balanced": "#1b6ca8", "performance": "#c0504d"}
        for k in col:
            xs = [q for q in prof if q[0] == k]
            ax[0].scatter([q[1] for q in xs], [q[2] / 1000 for q in xs], c=col[k], label=k, s=28)
        cl = np.array([q[1] for q in prof]); cp = np.array([q[2] for q in prof])
        rho_c, _ = stats.spearmanr(cl, cp)
        ax[0].set_xlabel("mean clock of the server CPUs during the run (GHz)"); ax[0].set_ylabel("Rust capacity (1000 req/s)")
        ax[0].set_title(f"Spearman ρ = {rho_c:.2f} (n = {len(prof)})"); ax[0].legend(frameon=False, title="power profile")
        kc = np.array([q[3] / q[2] * q[1] * 1e6 for q in prof])
        ax[1].scatter(cl, kc, c=[col[q[0]] for q in prof], s=28); ax[1].set_ylim(0, max(kc) * 1.4)
        ax[1].set_xlabel("mean clock (GHz)"); ax[1].set_ylabel("CPU cost per request (thousand cycles)")
        ax[1].set_title(f"median {np.median(kc):.0f}, range {kc.min():.0f} to {kc.max():.0f}")
        for k in ("cool", "sustained"):
            xs = [r for r in rows if r["kind"] == k]
            ax[2].scatter([r["probe"] for r in xs], [r["rps"] / 1000 for r in xs], c={"cool": "#1b6ca8", "sustained": "#c0504d"}[k], label=k, s=28)
        ax[2].set_xlabel("fixed-work probe before the run (Mop/s)"); ax[2].set_ylabel("Rust capacity (1000 req/s)")
        ax[2].set_title(f"second series: ρ = {rho:.2f} (n = {len(rows)})"); ax[2].legend(frameon=False)
        for a in ax:
            a.spines[["top", "right"]].set_visible(False)
        fig.tight_layout(); fig.savefig(ROOT / "paper" / "figures" / "drift.png", dpi=160)
        out["pilot"] = {"n": len(prof), "spearman_capacity_clock": float(rho_c), "kcycles_per_req": {"median": float(np.median(kc)), "min": float(kc.min()), "max": float(kc.max()),
                        "cv": float(np.std(kc, ddof=1) / np.mean(kc))}, "capacity_cv": float(np.std(cp, ddof=1) / np.mean(cp)),
                        "capacity_range": [float(cp.min()), float(cp.max())], "clock_range": [float(cl.min()), float(cl.max())]}
        (D / "analysis.json").write_text(json.dumps(out, indent=1))
        print(json.dumps(out["pilot"], indent=1))
    except Exception as e:
        print("figure skipped:", e)


if __name__ == "__main__":
    main()
