"""Run every implementation of the ML framework comparison under the shared protocol.

    python ml_compare/run_all.py [--datasets synthetic cmapss] [--seeds 0 1 2 3 4] [--impls ...]

Each run is a fresh process pinned to one logical CPU; the order of implementations is shuffled per seed (fixed seeds)."""
import argparse
import os
import random
import subprocess
import sys
import time
from pathlib import Path

import common as C

ROOT = C.ROOT
VENV = Path(os.environ.get("RAC_VENV", Path.home() / ".cache/rac-venv"))
VENV_TF = Path(os.environ.get("RAC_VENV_TF", Path.home() / ".cache/rac-venv-tf"))
BURN = Path(os.environ.get("CARGO_TARGET_DIR_BURN", Path.home() / ".cache/rac-target-burn")) / "release" / "protocol"
JAVA_JAR = ROOT / "ml_compare/java_mlp/target/rac-java-mlp.jar"
CPU = os.environ.get("RAC_ML_CPU", "0")
IMPLS = ["numpy", "pytorch", "tensorflow", "java", "burn"]


def cmd(impl, dataset, seed, out):
    wd, feat = C.work_dir(dataset, seed), C.DATASETS[dataset]
    py = [str(VENV / "bin/python")]
    if impl == "numpy":
        return py + [str(ROOT / "ml_compare/numpy_mlp.py"), "--dataset", dataset, "--seed", str(seed), "--out", str(out)], {}
    if impl == "pytorch":
        return py + [str(ROOT / "ml_compare/torch_mlp.py"), "--dataset", dataset, "--seed", str(seed), "--out", str(out)], {}
    if impl == "tensorflow":
        return [str(VENV_TF / "bin/python"), str(ROOT / "ml_compare/tf_mlp.py"), "--dataset", dataset, "--seed", str(seed), "--out", str(out)], {}
    if impl == "java":
        return ["java", "-Xmx1g", "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC", "-jar", str(JAVA_JAR), "--features", str(feat), "--work", str(wd), "--out", str(out)], {}
    if impl == "burn":
        return [str(BURN), "--features", str(feat), "--work", str(wd), "--out", str(out)], {"RAYON_NUM_THREADS": "1"}
    raise ValueError(impl)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--datasets", nargs="+", default=list(C.DATASETS))
    ap.add_argument("--seeds", nargs="+", type=int, default=list(range(5)))
    ap.add_argument("--impls", nargs="+", default=IMPLS)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    for ds in a.datasets:
        for seed in a.seeds:
            C.prepare(ds, seed)
            order = list(a.impls)
            random.Random(seed * 7 + len(ds)).shuffle(order)
            for impl in order:
                out = C.OUT / ds / f"{impl}_s{seed}"
                if (out / "timing.json").exists() and not a.force:
                    continue
                c, env = cmd(impl, ds, seed, out)
                t0 = time.perf_counter()
                r = subprocess.run(["taskset", "-c", CPU] + c, capture_output=True, text=True, env={**os.environ, **env, "TF_CPP_MIN_LOG_LEVEL": "3"})
                wall = time.perf_counter() - t0
                if r.returncode != 0:
                    print(f"FAILED {ds} {impl} seed {seed}:\n{r.stderr[-600:]}", flush=True)
                    continue
                import json
                tj = json.loads((out / "timing.json").read_text())
                tj["process_wall_seconds"] = wall
                (out / "timing.json").write_text(json.dumps(tj, indent=1))
                print(f"{ds:9s} seed {seed} {impl:11s} train {tj['train_seconds']:7.2f}s  wall {wall:6.1f}s  rss {tj['peak_rss_mb']:6.0f} MB", flush=True)


if __name__ == "__main__":
    main()
