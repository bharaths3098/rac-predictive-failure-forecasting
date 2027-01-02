"""Second model family for the service benchmark: two small dense networks (87-128-64-1) instead of two
XGBoost ensembles, one for the failure probability and one for the remaining life.

The services load the weights from the same export.json schema (``layers``, ``mean``, ``std``) and evaluate the
forward pass themselves (Rust, Java) or with NumPy (Python). The networks are trained here in float32 with NumPy
and Adam (the recipe of ml_compare), on the synthetic fleet; the export stores the float32 weights as exact doubles
and the transposed weight matrices ([input][output]) so that the inner loop of the forward pass runs over outputs.

    python ml/train_mlp_serving.py --data data/synthetic --out .

Writes models_mlp/export.json and data/golden_mlp/{messages.jsonl,expected.json}, and prints test quality.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from features import WINDOW, engine_features, frame_features
from synth import OP_NAMES, RUL_CAP, SENSOR_NAMES

SIZES = [87, 128, 64, 1]
BATCH, LR, B1, B2, EPS = 256, 3e-4, 0.9, 0.999, 1e-8


def init(rng):
    params = []
    for i, o in zip(SIZES[:-1], SIZES[1:]):
        b = 1.0 / np.sqrt(i)
        params.append([rng.uniform(-b, b, (o, i)).astype(np.float32), rng.uniform(-b, b, o).astype(np.float32)])
    return params


def forward(P, x):
    a, cache = x, []
    for li, (w, b) in enumerate(P):
        z = a @ w.T + b
        cache.append((a, z))
        a = np.maximum(z, 0) if li < len(P) - 1 else z
    return a[:, 0], cache


def train(x, y, kind, epochs, seed):
    rng = np.random.default_rng(seed)
    P = init(rng)
    m = [[np.zeros_like(w), np.zeros_like(b)] for w, b in P]
    v = [[np.zeros_like(w), np.zeros_like(b)] for w, b in P]
    t = 0
    for _ in range(epochs):
        perm = rng.permutation(len(x))
        for s in range(0, len(perm), BATCH):
            idx = perm[s:s + BATCH]
            xb, yb = x[idx], y[idx]
            out, cache = forward(P, xb)
            if kind == "clf":
                d = ((1.0 / (1.0 + np.exp(-out))) - yb) / len(idx)
            else:
                d = 2.0 * (out - yb) / len(idx)
            d = d[:, None].astype(np.float32)
            grads = [None] * len(P)
            for li in range(len(P) - 1, -1, -1):
                a, z = cache[li]
                grads[li] = (d.T @ a, d.sum(0))
                if li > 0:
                    d = (d @ P[li][0]) * (cache[li - 1][1] > 0)
            t += 1
            c1, c2 = 1 - B1 ** t, 1 - B2 ** t
            for li in range(len(P)):
                for k in range(2):
                    g = grads[li][k]
                    m[li][k] = B1 * m[li][k] + (1 - B1) * g
                    v[li][k] = B2 * v[li][k] + (1 - B2) * g * g
                    P[li][k] = P[li][k] - LR * (m[li][k] / c1) / (np.sqrt(v[li][k] / c2) + EPS)
    return P


def export_net(P, mean, std, objective, out_scale):
    layers = []
    for w, b in P:
        layers.append({"n_in": int(w.shape[1]), "n_out": int(w.shape[0]),
                       "wt": [float(q) for q in w.T.ravel()],  # [input][output], exact float32 values
                       "b": [float(q) for q in b]})
    return {"kind": "mlp", "objective": objective, "base_margin": 0.0, "compare": "", "trees": [],
            "mean": [float(q) for q in mean], "std": [float(q) for q in std], "out_scale": out_scale, "layers": layers}


def ref_margin(net, F32):
    """Reference forward pass in float64 from the exported numbers (features rounded to float32 first, as in the services)."""
    a = (F32.astype(np.float64) - np.array(net["mean"])) / np.array(net["std"])
    for li, L in enumerate(net["layers"]):
        wt = np.array(L["wt"]).reshape(L["n_in"], L["n_out"])
        a = a @ wt + np.array(L["b"])
        if li < len(net["layers"]) - 1:
            a = np.maximum(a, 0)
    return a[:, 0] * net["out_scale"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/synthetic")
    ap.add_argument("--out", default=".")
    ap.add_argument("--seed", type=int, default=11)
    a = ap.parse_args()
    root, data = Path(a.out), Path(a.data)
    dfs = {s: pd.read_csv(data / f"{s}.csv") for s in ("train", "test")}
    feats = {}
    for s, df in dfs.items():
        X, y_rul, meta = frame_features(df)
        feats[s] = (X.astype(np.float32), np.clip(y_rul, 0, RUL_CAP).astype(np.float32), (meta["rul_raw"] <= 30).astype(np.float32))
    xtr = feats["train"][0]
    mean = xtr.astype(np.float64).mean(0)
    std = np.maximum(xtr.astype(np.float64).std(0), 1e-6)
    z = lambda x: ((x - mean.astype(np.float32)) / std.astype(np.float32)).astype(np.float32)
    ztr, zte = z(xtr), z(feats["test"][0])
    P_clf = train(ztr, feats["train"][2], "clf", 20, a.seed)
    P_rul = train(ztr, feats["train"][1] / RUL_CAP, "rul", 40, a.seed + 1)
    p = 1.0 / (1.0 + np.exp(-forward(P_clf, zte)[0]))
    r = np.clip(forward(P_rul, zte)[0] * RUL_CAP, 0, RUL_CAP)
    auc = roc_auc_score(feats["test"][2], p)
    mae = float(np.abs(r - feats["test"][1]).mean())
    print(f"test AUROC {auc:.4f}, RUL MAE over all windows {mae:.2f} cycles")

    base = json.loads((root / "models" / "export.json").read_text())
    clf = export_net(P_clf, mean, std, "binary:logistic", 1.0)
    rul = export_net(P_rul, mean, std, "reg:squarederror", float(RUL_CAP))
    base["classifier"], base["rul"] = clf, rul
    (root / "models_mlp").mkdir(exist_ok=True)
    (root / "models_mlp" / "export.json").write_text(json.dumps(base, separators=(",", ":")))
    (root / "models_mlp" / "metrics.json").write_text(json.dumps({"test_auroc": float(auc), "rul_mae_all_windows": mae,
                                                                   "params_per_net": 87 * 128 + 128 + 128 * 64 + 64 + 64 + 1}, indent=1))

    # golden trace: the same messages as the tree model, expectations from the float64 reference forward pass
    gold = root / "data" / "golden_mlp"
    gold.mkdir(parents=True, exist_ok=True)
    shutil.copy(root / "data" / "golden" / "messages.jsonl", gold / "messages.jsonl")
    msgs = [json.loads(l) for l in open(gold / "messages.jsonl") if l.strip()]
    by_asset, order = {}, []
    for i, m in enumerate(msgs):
        by_asset.setdefault(m["asset"], []).append(i)
    exp = [None] * len(msgs)
    for asset, ids in by_asset.items():
        s = np.array([msgs[i]["s"] for i in ids]); o = np.array([msgs[i]["op"] for i in ids])
        F = engine_features(s, o).astype(np.float32)
        risk = 1.0 / (1.0 + np.exp(-ref_margin(clf, F)))
        rl = np.clip(ref_margin(rul, F), 0, RUL_CAP)
        for k, i in enumerate(ids):
            j = k - (WINDOW - 1)
            exp[i] = {"ready": j >= 0, "risk": float(risk[j]) if j >= 0 else None, "rul": float(rl[j]) if j >= 0 else None}
    (gold / "expected.json").write_text(json.dumps(exp, separators=(",", ":")))
    print("golden:", len(msgs), "messages; export", (root / "models_mlp" / "export.json").stat().st_size // 1024, "KiB")


if __name__ == "__main__":
    main()
