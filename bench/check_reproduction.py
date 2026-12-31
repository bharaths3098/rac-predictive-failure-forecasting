"""Statistical reproduction check for a new benchmark campaign.

Absolute timings depend on the machine, so the check compares what should transfer: the *ratios* between services and
the ordering of services, on the metrics that carry the study's conclusions.

    RAC_RESULTS_DIR=/tmp/repro python bench/run_experiments.py --stage all
    RAC_RESULTS_DIR=/tmp/repro python bench/analyze.py
    python bench/check_reproduction.py --candidate /tmp/repro/summary/comparisons.csv

A metric reproduces when the candidate ratio (baseline median / Rust median) lies on the same side of 1 as the reference
and within a factor ``--tolerance`` (default 1.5) of it, or inside the reference bootstrap interval of the ratio.
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
KEY = [("capacity", "throughput_rps"), ("capacity", "rss_peak_mb"), ("capacity", "efficiency_rps_per_core"),
       ("steady", "p99_ms"), ("steady", "rss_peak_mb"), ("burst", "p99_ms"), ("burst", "rss_peak_mb"), ("fault", "max_gap_s")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reference", default=str(ROOT / "results/summary/comparisons.csv"))
    ap.add_argument("--candidate", required=True)
    ap.add_argument("--tolerance", type=float, default=1.5)
    a = ap.parse_args()
    ref, cand = pd.read_csv(a.reference), pd.read_csv(a.candidate)
    key = ["stage", "vcpus", "metric", "other"]
    m = ref.merge(cand, on=key, suffixes=("_ref", "_new"))
    rows, fails = [], 0
    for _, r in m.iterrows():
        if (r.stage, r.metric) not in KEY:
            continue
        a_, b_ = r.ratio_other_over_rust_ref, r.ratio_other_over_rust_new
        same_side = (a_ - 1) * (b_ - 1) > 0 or abs(a_ - 1) < 0.05
        within = max(a_ / b_, b_ / a_) <= a.tolerance or r.ratio_ci95_lo_ref <= b_ <= r.ratio_ci95_hi_ref
        ok = bool(same_side and within)
        fails += not ok
        rows.append((r.stage, r.vcpus, r.metric, r.other, round(a_, 2), round(b_, 2), "PASS" if ok else "FAIL"))
    print(f"{'stage':9s}{'vCPU':>5s} {'metric':26s}{'baseline':>9s}{'ref ratio':>10s}{'new ratio':>10s}  result")
    for r in rows:
        print(f"{r[0]:9s}{r[1]:>5} {r[2]:26s}{r[3]:>9s}{r[4]:>10}{r[5]:>10}  {r[6]}")
    print(f"\n{len(rows) - fails}/{len(rows)} comparisons reproduced")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
