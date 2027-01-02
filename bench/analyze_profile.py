"""Analysis of the power-profile test (results/drift_profile)."""
import json
from pathlib import Path

import numpy as np
from scipy import stats

D = Path(__file__).resolve().parent.parent / "results" / "drift_profile"
rows = []
for f in sorted(D.glob("*_r*_*.json")):
    r = json.loads(f.read_text())
    rows.append({"profile": r["power_profile"], "run": f.stem, "rps": r["summary"]["throughput_rps"],
                 "clock_ghz": (r.get("clock_khz") or {}).get("mean", np.nan) / 1e6,
                 "probe": (r.get("probe") or {}).get("mops", np.nan), "cpu": r["resources"]["avg_cpu_cores"]})
out = {}
for p in ("balanced", "performance"):
    x = np.array([r["rps"] for r in rows if r["profile"] == p])
    c = np.array([r["clock_ghz"] for r in rows if r["profile"] == p])
    pr = np.array([r["probe"] for r in rows if r["profile"] == p])
    out[p] = {"n": len(x), "median_rps": float(np.median(x)), "min": float(x.min()), "max": float(x.max()), "cv": float(x.std(ddof=1) / x.mean()),
              "median_clock_ghz": float(np.nanmedian(c)), "median_probe": float(np.nanmedian(pr))}
a = [r["rps"] for r in rows if r["profile"] == "balanced"]; b = [r["rps"] for r in rows if r["profile"] == "performance"]
out["mannwhitney_p"] = float(stats.mannwhitneyu(a, b, alternative="two-sided").pvalue)
rps = np.array([r["rps"] for r in rows]); ck = np.array([r["clock_ghz"] for r in rows])
out["spearman_rps_clock"] = [float(v) for v in stats.spearmanr(rps, ck)]
out["rows"] = rows
(D / "analysis.json").write_text(json.dumps(out, indent=1))
print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))
