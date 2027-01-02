"""Print the numbers quoted in the manuscript's service results from an analysed campaign directory.

    python bench/key_numbers.py results/campaign_v2
"""
import sys
from pathlib import Path

import pandas as pd

D = Path(sys.argv[1]) / "summary"
S = pd.read_csv(D / "summary.csv")
try:
    C = pd.read_csv(D / "comparisons.csv")
except pd.errors.EmptyDataError:
    C = pd.DataFrame(columns=["stage", "vcpus", "metric", "other"])
R = pd.read_csv(D / "runs.csv")


def med(stage, v, m, s):
    x = S[(S.stage == stage) & (S.vcpus == v) & (S.metric == m) & (S.service == s)]
    return (x.iloc[0]["median"], x.iloc[0]["ci95_lo"], x.iloc[0]["ci95_hi"]) if len(x) else None


def comp(stage, v, m, other):
    x = C[(C.stage == stage) & (C.vcpus == v) & (C.metric == m) & (C.other == other)]
    return x.iloc[0].to_dict() if len(x) else None


for v in sorted(S.vcpus.unique()):
    print(f"\n=== {v} vCPU ===")
    for stage, metrics in (("capacity", ["throughput_rps", "kcycles_per_req", "clock_ghz", "cpu_cores", "rss_peak_mb"]),
                           ("steady", ["p50_ms", "p99_ms", "p999_ms", "cpu_cores"]), ("burst", ["p99_ms", "p999_ms", "burst_peak_p99_ms", "burst_drain_s"]),
                           ("fault", ["max_gap_s", "restart_ready_s"])):
        for m in metrics:
            line = []
            for s in ("rust", "java", "python", "python-tuned"):
                t = med(stage, v, m, s)
                if t:
                    line.append(f"{s}: {t[0]:.4g} [{t[1]:.4g}, {t[2]:.4g}]")
            if line:
                print(f"{stage:9s}{m:20s}" + " | ".join(line))
            for o in ("java", "python", "python-tuned"):
                c = comp(stage, v, m, o)
                if c and m in ("throughput_rps", "p99_ms", "kcycles_per_req", "max_gap_s", "rss_peak_mb"):
                    print(f"{'':29s}{o} / rust = {c['ratio_other_over_rust']:.3g} [{c['ratio_ci95_lo']:.3g}, {c['ratio_ci95_hi']:.3g}]  p_holm={c['p_holm']:.3f}  delta={c['cliffs_delta_rust_minus_other']:.2f}")
if "user_touched" in R.columns:
    pass
print("\nbusy before run (max per stage/service):")
print(R.groupby(["stage", "service"])["busy_before"].max().unstack().round(3).to_string())
