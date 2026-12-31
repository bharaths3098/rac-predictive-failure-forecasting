"""Collect slide-ready material into presentation/ from the analysed results.

    python scripts/build_presentation.py

Copies the figures in presentation order (numbered, so they sort in the order of the talk) and writes the headline tables as
Markdown and CSV.  Everything is regenerated from results/, so the presentation folder never drifts from the data.
"""
import json
import shutil
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
FIG = ROOT / "results" / "figures"
OUT = ROOT / "presentation"

ORDER = [
    ("classification_curves.png", "04_models_roc_pr_calibration.png"),
    ("feature_importance.png", "05_xgboost_feature_importance.png"),
    ("rul_scatter.png", "06_rul_true_vs_predicted.png"),
    ("robustness_dropout.png", "07_robustness_sensor_dropout.png"),
    ("bench_capacity_c4.png", "08_capacity_4vcpu.png"),
    ("bench_capacity_c1.png", "08b_capacity_1vcpu.png"),
    ("bench_steady_latency_c4.png", "09_steady_latency_4vcpu.png"),
    ("bench_steady_resources_c4.png", "09b_steady_resources_4vcpu.png"),
    ("bench_burst_timeline_c4.png", "10_burst_timeline_4vcpu.png"),
    ("bench_burst_latency_c4.png", "10b_burst_latency_4vcpu.png"),
    ("bench_burst_timeline_c1.png", "10c_burst_timeline_1vcpu.png"),
    ("bench_fault_timeline.png", "11_fault_restart_timeline.png"),
    ("queue_model.png", "12_queueing_model.png"),
    ("mlcompare_overview.png", "13_ml_framework_comparison.png"),
]


def main():
    (OUT / "figures").mkdir(parents=True, exist_ok=True)
    (OUT / "tables").mkdir(parents=True, exist_ok=True)
    for src, dst in ORDER:
        if (FIG / src).exists():
            shutil.copy2(FIG / src, OUT / "figures" / dst)
    summ = pd.read_csv(ROOT / "results/summary/summary.csv")
    comps = pd.read_csv(ROOT / "results/summary/comparisons.csv")

    rows = []
    spec = [("capacity", "throughput_rps", "Saturation throughput (req/s)", 0), ("capacity", "rss_peak_mb", "Peak memory (MB)", 0),
            ("steady", "p99_ms", "Steady-load p99 (ms)", 2), ("steady", "cpu_cores", "Steady-load CPU (cores)", 2),
            ("burst", "p99_ms", "Burst p99 (ms)", 1), ("burst", "p999_ms", "Burst p99.9 (ms)", 1),
            ("fault", "max_gap_s", "Longest outage after SIGKILL (s)", 2)]
    for v in (4, 1):
        for st, m, label, d in spec:
            if st == "fault" and v == 1:
                continue
            r = {"vCPU": v, "Measure": label}
            for s in ("rust", "java", "python"):
                x = summ[(summ.stage == st) & (summ.vcpus == v) & (summ.metric == m) & (summ.service == s)]
                r[s.capitalize()] = round(float(x["median"].iloc[0]), d) if len(x) else None
            rows.append(r)
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "tables" / "headline.csv", index=False)
    md = ["# Headline results (medians of five runs; synthetic fleet)", "", t.to_markdown(index=False), "",
          "Source: `results/summary/summary.csv`. Intervals, ratios and p-values: `docs/RESULTS_TABLES.md`.", ""]
    (OUT / "tables" / "headline.md").write_text("\n".join(md))

    ml = json.loads((ROOT / "results/ml_metrics.json").read_text())
    cl = pd.DataFrame([{"Model": k, "AUROC": round(v["test"]["auroc"], 3), "AUPRC": round(v["test"]["auprc"], 3), "F1": round(v["test"]["f1"], 3),
                        "AUROC shifted": round(v["test_shift"]["auroc"], 3)} for k, v in ml["classification"].items()])
    cl.to_csv(OUT / "tables" / "models.csv", index=False)
    (OUT / "tables" / "models.md").write_text("# Forecasting models (synthetic fleet)\n\n" + cl.to_markdown(index=False) + "\n")
    rp = ROOT / "runs/cmapss_fd001/results/ml_metrics.json"
    if rp.exists():
        r = json.loads(rp.read_text())
        rc = pd.DataFrame([{"Model": k, "AUROC FD001": round(v["test"]["auroc"], 3), "AUPRC FD001": round(v["test"]["auprc"], 3), "AUROC FD003 (shift)": round(v["test_shift"]["auroc"], 3), "AUPRC FD003": round(v["test_shift"]["auprc"], 3)} for k, v in r["classification"].items()])
        rr = pd.DataFrame([{"RUL model": k, "RMSE last window": round(v["test"]["last_window"]["rmse"], 2), "NASA score": round(v["test"]["last_window"]["nasa_score"]), "RMSE FD003": round(v["test_shift"]["last_window"]["rmse"], 2)} for k, v in r["regression"].items()])
        (OUT / "tables" / "models_cmapss.md").write_text("# Real data: NASA C-MAPSS FD001 (test) and FD003 (shift)\n\n" + rc.to_markdown(index=False) + "\n\n" + rr.to_markdown(index=False) + "\n")
    print("presentation/ updated:", len(list((OUT / "figures").glob("*.png"))), "figures")


if __name__ == "__main__":
    main()
