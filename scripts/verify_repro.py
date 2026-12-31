"""Verify that the deterministic parts of the pipeline reproduce the stored artefacts.

  1. regenerate the synthetic fleet from its seed and compare SHA-256 with data/synthetic/*.csv;
  2. retrain all models from scratch and compare the metrics with results/ml_metrics.json
     (exact model files are compared by hash and reported, metrics by tolerance);
  3. re-run the statistical analysis on results/raw and compare with results/summary;
  4. verify the manifest of stored files.

    python scripts/verify_repro.py [--skip-train]

Benchmark timings are not bit-reproducible (hardware, scheduler, frequency scaling); their reproduction is checked
statistically by bench/check_reproduction.py against a fresh campaign.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
ok_all = True


def report(name, ok, detail=""):
    global ok_all
    ok_all &= ok
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def close(a, b, tol, path=""):
    if isinstance(a, dict):
        return all(close(a[k], b[k], tol, f"{path}/{k}") for k in a if k in b and k not in ("fit_seconds", "python_single_inference_us_p50"))
    if isinstance(a, list):
        return all(close(x, y, tol) for x, y in zip(a, b))
    if isinstance(a, (int, float)):
        return abs(a - b) <= tol
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-train", action="store_true")
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="rac-repro-"))
    try:
        # 1 data
        subprocess.run([PY, "synth.py", "--out", str(tmp / "synthetic")], cwd=ROOT / "ml", check=True, capture_output=True)
        same = [sha(tmp / "synthetic" / f.name) == sha(f) for f in sorted((ROOT / "data/synthetic").glob("*.csv"))]
        report("synthetic data regenerates byte-for-byte", all(same), f"({sum(same)}/{len(same)} files)")

        # 2 training
        if not a.skip_train:
            (tmp / "run").mkdir()
            subprocess.run([PY, "-W", "ignore", "train.py", "--data", str(tmp / "synthetic"), "--out", str(tmp / "run")],
                           cwd=ROOT / "ml", check=True, capture_output=True)
            ref = json.loads((ROOT / "results/ml_metrics.json").read_text())
            new = json.loads((tmp / "run/results/ml_metrics.json").read_text())
            report("model metrics reproduce (|diff| <= 1e-6)", close(ref["classification"], new["classification"], 1e-6)
                   and close(ref["regression"], new["regression"], 1e-6) and close(ref["robustness"], new["robustness"], 1e-6))
            for name in ("export.json", "xgb_clf.json", "xgb_rul.json"):
                report(f"models/{name} identical", sha(tmp / "run/models" / name) == sha(ROOT / "models" / name))
            report("golden trace identical", sha(tmp / "run/data/golden/expected.json") == sha(ROOT / "data/golden/expected.json"))

        # 3 analysis
        before = {p.name: pd.read_csv(p) for p in (ROOT / "results/summary").glob("*.csv")}
        env = {"RAC_RESULTS_DIR": str(tmp / "analysis")}
        shutil.copytree(ROOT / "results/raw", tmp / "analysis/raw", ignore=shutil.ignore_patterns("*.log"))
        import os
        subprocess.run([PY, "bench/analyze.py"], cwd=ROOT, check=True, capture_output=True, env={**os.environ, **env})
        diffs = []
        for name in ("summary.csv", "comparisons.csv", "runs.csv"):
            new = pd.read_csv(tmp / "analysis/summary" / name)
            old = before[name].drop(columns=[c for c in ("file",) if c in before[name]])
            new = new.drop(columns=[c for c in ("file",) if c in new])
            try:
                pd.testing.assert_frame_equal(old, new, check_exact=False, rtol=1e-9, atol=1e-12)
            except AssertionError as e:
                diffs.append(f"{name}: {str(e).splitlines()[0]}")
        report("statistical analysis reproduces from raw runs", not diffs, "; ".join(diffs))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    r = subprocess.run([PY, "scripts/make_manifest.py", "--check"], cwd=ROOT, capture_output=True, text=True)
    report("manifest of stored files", r.returncode == 0, r.stdout.strip().splitlines()[-1] if r.stdout else "")
    print("\nALL CHECKS PASSED" if ok_all else "\nSOME CHECKS FAILED")
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
