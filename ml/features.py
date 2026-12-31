"""Window feature extraction (reference implementation).

The Rust, Java and Python serving pipelines re-implement exactly this function
over a per-asset ring buffer.  Conformance tests in ``bench/conformance`` check
that all four agree to 1e-9 on golden traces.

For a window of the last ``W`` cycles of ``S`` sensors the features are, per
sensor: last, mean, population std, min, max, least-squares slope per cycle.
The three operating settings of the last cycle are appended.

Feature order: [s1_last, s1_mean, s1_std, s1_min, s1_max, s1_slope, s2_last, ...,
               op1, op2, op3].
"""
from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from synth import N_OPS, N_SENSORS, OP_NAMES, SENSOR_NAMES

WINDOW = 30
STATS = ["last", "mean", "std", "min", "max", "slope"]
N_STATS = len(STATS)
N_FEATURES = N_SENSORS * N_STATS + N_OPS
FEATURE_NAMES = [f"{s}_{st}" for s in SENSOR_NAMES for st in STATS] + OP_NAMES


def window_features(win: np.ndarray, ops_last: np.ndarray) -> np.ndarray:
    """Features of a single window. ``win`` has shape (W, S)."""
    w = win.shape[0]
    t = np.arange(w, dtype=np.float64)
    tm = t.mean()
    stt = ((t - tm) ** 2).sum()
    mean = win.mean(axis=0)
    slope = ((t - tm)[:, None] * (win - mean)).sum(axis=0) / stt
    f = np.stack(
        [win[-1], mean, win.std(axis=0), win.min(axis=0), win.max(axis=0), slope], axis=1
    )  # (S, 6)
    return np.concatenate([f.reshape(-1), ops_last])


def engine_features(sensors: np.ndarray, ops: np.ndarray, window: int = WINDOW) -> np.ndarray:
    """Vectorised features for every full window of one engine.

    Returns an array of shape (T - window + 1, N_FEATURES); row ``i`` describes
    the window ending at cycle index ``i + window - 1``.
    """
    sw = sliding_window_view(sensors, window, axis=0)  # (n, S, W)
    n = sw.shape[0]
    t = np.arange(window, dtype=np.float64)
    tm = t.mean()
    stt = ((t - tm) ** 2).sum()
    mean = sw.mean(axis=2)
    slope = ((sw - mean[:, :, None]) * (t - tm)[None, None, :]).sum(axis=2) / stt
    f = np.stack(
        [sw[:, :, -1], mean, sw.std(axis=2), sw.min(axis=2), sw.max(axis=2), slope], axis=2
    )  # (n, S, 6)
    return np.concatenate([f.reshape(n, -1), ops[window - 1 :]], axis=1)


def frame_features(df, window: int = WINDOW, rul_cap: int | None = 125):
    """Build (X, y_fail, y_rul, meta) for every full window of every engine."""
    xs, rul, eng, cyc = [], [], [], []
    for eid, g in df.groupby("engine", sort=True):
        g = g.sort_values("cycle")
        s = g[SENSOR_NAMES].to_numpy(np.float64)
        o = g[OP_NAMES].to_numpy(np.float64)
        if len(g) < window:
            continue
        xs.append(engine_features(s, o, window))
        r = g["rul"].to_numpy()[window - 1 :]
        rul.append(r)
        eng.append(np.full(len(r), eid))
        cyc.append(g["cycle"].to_numpy()[window - 1 :])
    X = np.concatenate(xs)
    rul = np.concatenate(rul).astype(np.float64)
    meta = {"engine": np.concatenate(eng), "cycle": np.concatenate(cyc), "rul_raw": rul}
    y_rul = np.minimum(rul, rul_cap) if rul_cap else rul
    return X, y_rul, meta
