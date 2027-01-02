"""SHA-256 manifest of every input and output that the results depend on.

    python scripts/make_manifest.py            # write results/MANIFEST.sha256
    python scripts/make_manifest.py --check    # verify the working tree against the manifest

Covered: synthetic data, golden traces, exported models, model metrics, every raw benchmark run (JSON, not logs),
the experiment plan and environment record, and the derived summaries.  A reviewer who clones the repository can
therefore check that the numbers in the documents come from exactly these files.
"""
import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATTERNS = [
    "data/synthetic/*.csv", "data/synthetic/meta.json", "data/golden/*", "models/*.json",
    "results/ml_metrics.json", "results/burn_metrics.json", "runs/cmapss_fd001/models/*.json", "runs/cmapss_fd001/results/ml_metrics.json", "results/test_predictions.csv",
    "results/raw/plan.json", "results/raw/plan.initial.json", "results/raw/env.json",
    "results/raw/*/*[0-9].json", "results/summary/*.csv", "results/ml_compare/ml_compare.json", "results/stacks/summary.json", "results/stacks/static.json", "results/stacks/raw/*_r[0-9].json", "results/summary/queue_model.json", "results/parse_cost/raw/*_r[0-9].json", "results/campaign_exact/raw/*/*[0-9].json", "results/campaign_exact/summary/*.csv", "results/cmapss_service/raw/*/*[0-9].json", "results/overload/raw/*_r[0-9].json", "results/summary/extra*.csv", "results/summary/extra.json",
    "models_mlp/*.json", "data/golden_mlp/*", "results/campaign_v2/raw/plan.json", "results/campaign_v2/raw/env.json", "results/campaign_v2/raw/*/*[0-9].json", "results/campaign_v2/summary/*.csv",
    "results/mlp_service/raw/plan.json", "results/mlp_service/raw/env.json", "results/mlp_service/raw/*/*[0-9].json", "results/mlp_service/summary/*.csv",
    "results/drift/*_[0-9][0-9].json", "results/drift/analysis.json", "results/drift_profile/*_[0-9][0-9].json", "results/drift_profile/analysis.json", "results/python_breakdown.json",
]
MANIFEST = ROOT / "results" / "MANIFEST.sha256"


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def files():
    seen = set()
    for pat in PATTERNS:
        for p in sorted(ROOT.glob(pat)):
            if p.is_file() and p not in seen:
                seen.add(p)
                yield p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if not a.check:
        lines = [f"{sha(p)}  {p.relative_to(ROOT)}" for p in files()]
        MANIFEST.write_text("\n".join(lines) + "\n")
        print(f"wrote {MANIFEST.relative_to(ROOT)} ({len(lines)} files)")
        return
    bad = 0
    for line in MANIFEST.read_text().splitlines():
        digest, name = line.split("  ", 1)
        p = ROOT / name
        if not p.exists():
            print("MISSING ", name); bad += 1
        elif sha(p) != digest:
            print("CHANGED ", name); bad += 1
    print("manifest OK" if not bad else f"{bad} file(s) differ")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
