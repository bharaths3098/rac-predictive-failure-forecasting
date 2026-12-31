"""Shared helpers of the ML framework comparison (data, init, batch order, output format)."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "ml_compare" / "work"
OUT = ROOT / "ml_compare" / "out"
DATASETS = {"synthetic": ROOT / "data" / "features", "cmapss": ROOT / "data" / "features_cmapss"}
SPLITS = ("train", "val", "test", "test_shift")
NF, H1, H2 = 87, 128, 64
EPOCHS, BATCH = 20, 256
LR, B1, B2, EPS = 3e-4, 0.9, 0.999, 1e-8
LAYERS = [(H1, NF), (H2, H1), (1, H2)]  # (out, in)


def load_split(dataset: str, split: str):
    d = DATASETS[dataset]
    x = np.fromfile(d / f"{split}_X.f32", dtype="<f4").reshape(-1, NF)
    y = np.fromfile(d / f"{split}_y.u8", dtype="u1")
    assert len(x) == len(y)
    return x, y


def standardise(dataset: str):
    """Standardised float32 matrices of all splits (training mean, population std, floor 1e-6)."""
    xtr, _ = load_split(dataset, "train")
    mean = xtr.astype(np.float64).mean(axis=0)
    std = np.maximum(xtr.astype(np.float64).std(axis=0), 1e-6)
    out = {}
    for s in SPLITS:
        x, y = load_split(dataset, s)
        out[s] = (((x - mean.astype(np.float32)) / std.astype(np.float32)).astype(np.float32), y)
    return out


def work_dir(dataset: str, seed: int) -> Path:
    return WORK / dataset / f"seed{seed}"


def prepare(dataset: str, seed: int) -> Path:
    """Write the shared initial weights and the batch order for (dataset, seed)."""
    wd = work_dir(dataset, seed)
    wd.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(1000 + seed)
    parts = []
    for out_f, in_f in LAYERS:
        b = 1.0 / np.sqrt(in_f)
        parts.append(rng.uniform(-b, b, (out_f, in_f)).astype(np.float32).ravel())  # weight, [out, in] row-major
        parts.append(rng.uniform(-b, b, out_f).astype(np.float32))
    np.concatenate(parts).astype("<f4").tofile(wd / "init.f32")
    n = len(load_split(dataset, "train")[1])
    perms = np.stack([rng.permutation(n) for _ in range(EPOCHS)]).astype("<i4")
    perms.tofile(wd / "perm.i32")
    meta = {"n_train": int(n), "epochs": EPOCHS, "batch": BATCH}
    (wd / "meta.json").write_text(json.dumps(meta))
    return wd


def load_init(wd: Path):
    flat = np.fromfile(wd / "init.f32", dtype="<f4")
    layers, i = [], 0
    for out_f, in_f in LAYERS:
        w = flat[i : i + out_f * in_f].reshape(out_f, in_f).copy(); i += out_f * in_f
        b = flat[i : i + out_f].copy(); i += out_f
        layers.append((w, b))
    assert i == len(flat)
    return layers


def load_perms(wd: Path):
    meta = json.loads((wd / "meta.json").read_text())
    return np.fromfile(wd / "perm.i32", dtype="<i4").reshape(meta["epochs"], meta["n_train"])


def eval_matrix(data):
    """Rows scored after every epoch: validation | test | shifted test."""
    xs = [data[s][0] for s in ("val", "test", "test_shift")]
    return np.concatenate(xs), [len(x) for x in xs]


def peak_rss_mb() -> float:
    for line in open("/proc/self/status"):
        if line.startswith("VmHWM:"):
            return int(line.split()[1]) / 1024
    return float("nan")


def rss_mb() -> float:
    for line in open("/proc/self/status"):
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) / 1024
    return float("nan")


def percentile(v, q):
    return float(np.percentile(np.asarray(v), q))


def finish(out: Path, probs: np.ndarray, timing: dict):
    out.mkdir(parents=True, exist_ok=True)
    np.asarray(probs, dtype="<f4").tofile(out / "probs.f32")
    (out / "timing.json").write_text(json.dumps(timing, indent=1))


def threads_env():
    for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[k] = "1"


class Clock:
    """Accumulates wall time of the training steps only."""
    def __init__(self):
        self.total = 0.0
        self.epochs = []
        self._t = 0.0
        self._e = 0.0

    def start(self):
        self._t = time.perf_counter()

    def stop(self):
        d = time.perf_counter() - self._t
        self.total += d
        self._e += d

    def end_epoch(self):
        self.epochs.append(self._e)
        self._e = 0.0
