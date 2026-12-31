"""Train and evaluate the four baseline forecasting models (RQ3), then export
the served XGBoost models for the Rust, Java and Python pipelines.

Outputs (under ``--out``):
  results/ml_metrics.json     all metrics with engine-level bootstrap CIs
  results/figures/*.png       ROC/PR, calibration, importance, RUL scatter
  models/xgb_clf.json         native XGBoost classifier (Python service)
  models/xgb_rul.json         native XGBoost RUL regressor (Python service)
  models/export.json          tree-array export consumed by Rust and Java
  data/golden/*               golden traces for cross-language conformance
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

from features import FEATURE_NAMES, N_FEATURES, WINDOW, engine_features, frame_features
from synth import N_SENSORS, OP_NAMES, RUL_CAP, SENSOR_NAMES

HORIZON = 30  # failure label: RUL <= HORIZON cycles
CRITICAL = 0.8  # risk level for a critical alert
SEED = 7


# ----------------------------------------------------------------------------
# metrics
# ----------------------------------------------------------------------------
def ece(y, p, bins=10):
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    out = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            out += m.mean() * abs(y[m].mean() - p[m].mean())
    return float(out)


def nasa_score(err):
    """C-MAPSS asymmetric score; err = predicted - true (late predictions cost more)."""
    return float(np.sum(np.where(err < 0, np.exp(-err / 13.0) - 1.0, np.exp(err / 10.0) - 1.0)))


def clf_metrics(y, p, thr):
    pred = p >= thr
    return {
        "auroc": float(roc_auc_score(y, p)),
        "auprc": float(average_precision_score(y, p)),
        "f1": float(f1_score(y, pred)),
        "precision": float(precision_score(y, pred, zero_division=0)),
        "recall": float(recall_score(y, pred)),
        "brier": float(brier_score_loss(y, p)),
        "ece": ece(y, p),
    }


def cluster_bootstrap(y, p, thr, engines, n_boot=500, seed=0):
    """Engine-level (cluster) bootstrap so that correlated windows are resampled together."""
    rng = np.random.default_rng(seed)
    ids = np.unique(engines)
    groups = {e: np.where(engines == e)[0] for e in ids}
    vals = {k: [] for k in ("auroc", "auprc", "f1")}
    for _ in range(n_boot):
        pick = rng.choice(ids, len(ids), replace=True)
        idx = np.concatenate([groups[e] for e in pick])
        yy, pp = y[idx], p[idx]
        if yy.min() == yy.max():
            continue
        vals["auroc"].append(roc_auc_score(yy, pp))
        vals["auprc"].append(average_precision_score(yy, pp))
        vals["f1"].append(f1_score(yy, pp >= thr))
    return {k: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] for k, v in vals.items()}


def best_threshold(y, p):
    grid = np.linspace(0.02, 0.98, 97)
    f = [f1_score(y, p >= t) for t in grid]
    return float(grid[int(np.argmax(f))])


# ----------------------------------------------------------------------------
# fault injection (offline robustness)
# ----------------------------------------------------------------------------
def inject_dropout(df: pd.DataFrame, p: float, seed: int) -> pd.DataFrame:
    """Drop readings with probability p and forward-fill (what an ingestion service does)."""
    rng = np.random.default_rng(seed)
    out = df.copy()
    s = out[SENSOR_NAMES].to_numpy().copy()
    mask = rng.random(s.shape) < p
    s[mask] = np.nan
    s = pd.DataFrame(s, index=out.index).groupby(out["engine"]).ffill().bfill()
    out[SENSOR_NAMES] = s.to_numpy()
    return out


# ----------------------------------------------------------------------------
# export
# ----------------------------------------------------------------------------
def _base_score(booster: xgb.Booster) -> float:
    cfg = json.loads(booster.save_config())
    raw = cfg["learner"]["learner_model_param"]["base_score"]
    return float(str(raw).strip("[]"))


def export_trees(booster: xgb.Booster, objective: str) -> dict:
    df = booster.trees_to_dataframe()
    trees = []
    for _, t in df.groupby("Tree", sort=True):
        t = t.sort_values("Node")
        ids = {row.ID: int(row.Node) for row in t.itertuples()}
        n = len(t)
        feat, thr, left, right, val = [-1] * n, [0.0] * n, [-1] * n, [-1] * n, [0.0] * n
        for row in t.itertuples():
            i = int(row.Node)
            if row.Feature == "Leaf":
                val[i] = float(np.float32(row.Gain))
            else:
                feat[i] = int(str(row.Feature).lstrip("f"))
                thr[i] = float(np.float32(row.Split))
                left[i] = ids[row.Yes]
                right[i] = ids[row.No]
        trees.append({"f": feat, "t": thr, "l": left, "r": right, "v": val})
    base = _base_score(booster)
    if objective == "binary:logistic":
        base_margin = float(np.log(base / (1.0 - base)))
    else:
        base_margin = base
    return {"objective": objective, "base_margin": base_margin, "compare": "lt", "trees": trees}


def eval_export(model: dict, X: np.ndarray) -> np.ndarray:
    """Reference evaluator of the exported format (float32 inputs, `x < thr` goes left)."""
    X32 = X.astype(np.float32).astype(np.float64)
    out = np.full(len(X), model["base_margin"])
    for tr in model["trees"]:
        f, t, l, r, v = (np.array(tr[k]) for k in ("f", "t", "l", "r", "v"))
        node = np.zeros(len(X), dtype=int)
        while True:
            internal = f[node] >= 0
            if not internal.any():
                break
            fi = np.where(internal, f[node], 0)
            go_left = X32[np.arange(len(X)), fi] < t[node]
            node = np.where(internal, np.where(go_left, l[node], r[node]), node)
        out += v[node]
    return out


def sigmoid(z):
    return 1.0 / (1.0 + np.exp(-z))


# ----------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="../data/synthetic")
    ap.add_argument("--out", default="..")
    ap.add_argument("--no-svm", action="store_true")
    args = ap.parse_args()

    root = Path(args.out)
    (root / "models").mkdir(parents=True, exist_ok=True)
    (root / "results" / "figures").mkdir(parents=True, exist_ok=True)
    (root / "data" / "golden").mkdir(parents=True, exist_ok=True)
    data = Path(args.data)
    dmeta = json.loads((data / "meta.json").read_text()) if (data / "meta.json").exists() else {}
    synthetic = bool(dmeta.get("synthetic", True))
    dataset = dmeta.get("source", "synthetic fleet (ml/synth.py)")
    dfs = {s: pd.read_csv(data / f"{s}.csv") for s in ("train", "val", "test", "test_shift")}

    feats = {}
    for s, df in dfs.items():
        X, y_rul, meta = frame_features(df)
        feats[s] = dict(X=X, y_rul=y_rul, y=(meta["rul_raw"] <= HORIZON).astype(int), **meta)
        print(f"{s}: {X.shape}, failure prevalence {feats[s]['y'].mean():.3f}")

    Xtr, ytr = feats["train"]["X"], feats["train"]["y"]
    Xva, yva = feats["val"]["X"], feats["val"]["y"]
    rng = np.random.default_rng(SEED)

    # ---------------- classification (RQ3 baseline comparison) ----------------
    models, fit_time = {}, {}
    t0 = time.perf_counter()
    models["logreg"] = make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, C=0.5)).fit(Xtr, ytr)
    fit_time["logreg"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    models["random_forest"] = RandomForestClassifier(
        n_estimators=150, max_depth=14, min_samples_leaf=5, n_jobs=-1, random_state=SEED
    ).fit(Xtr, ytr)
    fit_time["random_forest"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    spw = float((ytr == 0).sum() / max((ytr == 1).sum(), 1))
    xgb_clf = xgb.XGBClassifier(
        n_estimators=600, max_depth=4, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8,
        min_child_weight=3, reg_lambda=2.0, scale_pos_weight=1.0, eval_metric="aucpr",
        early_stopping_rounds=40, random_state=SEED, n_jobs=4, tree_method="hist",
    )
    xgb_clf.fit(Xtr, ytr, eval_set=[(Xva, yva)], verbose=False)
    models["xgboost"] = xgb_clf
    fit_time["xgboost"] = time.perf_counter() - t0
    print(f"xgboost best iteration: {xgb_clf.best_iteration}")

    if not args.no_svm:
        t0 = time.perf_counter()
        sub = rng.choice(len(Xtr), size=min(9000, len(Xtr)), replace=False)
        models["svm_rbf"] = make_pipeline(
            StandardScaler(), SVC(kernel="rbf", C=3.0, gamma="scale", probability=True, random_state=SEED)
        ).fit(Xtr[sub], ytr[sub])
        fit_time["svm_rbf"] = time.perf_counter() - t0

    results = {"horizon_cycles": HORIZON, "window": WINDOW, "n_features": N_FEATURES,
               "synthetic": synthetic, "classification": {}, "regression": {}, "robustness": {}}
    probs = {}
    for name, m in models.items():
        pva = m.predict_proba(Xva)[:, 1]
        thr = best_threshold(yva, pva)
        entry = {"threshold": thr, "fit_seconds": fit_time[name]}
        for split in ("test", "test_shift"):
            f = feats[split]
            p = m.predict_proba(f["X"])[:, 1]
            probs[(name, split)] = p
            met = clf_metrics(f["y"], p, thr)
            met["ci95"] = cluster_bootstrap(f["y"], p, thr, f["engine"])
            entry[split] = met
        x1 = feats["test"]["X"][:1]
        lat = []
        for _ in range(200):
            t0 = time.perf_counter()
            m.predict_proba(x1)
            lat.append(time.perf_counter() - t0)
        entry["python_single_inference_us_p50"] = float(np.percentile(lat, 50) * 1e6)
        results["classification"][name] = entry
        print(f"{name:14s} test AUROC {entry['test']['auroc']:.4f} AUPRC {entry['test']['auprc']:.4f} "
              f"F1 {entry['test']['f1']:.4f} | shift AUROC {entry['test_shift']['auroc']:.4f}")

    # ---------------- RUL regression ----------------
    Xtr_r, ytr_r = feats["train"]["X"], feats["train"]["y_rul"]
    regs = {}
    regs["ridge"] = make_pipeline(StandardScaler(), Ridge(alpha=10.0)).fit(Xtr_r, ytr_r)
    regs["random_forest"] = RandomForestRegressor(
        n_estimators=150, max_depth=14, min_samples_leaf=5, n_jobs=-1, random_state=SEED
    ).fit(Xtr_r, ytr_r)
    xgb_reg = xgb.XGBRegressor(
        n_estimators=800, max_depth=4, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8,
        min_child_weight=3, reg_lambda=2.0, early_stopping_rounds=40, random_state=SEED,
        n_jobs=4, tree_method="hist",
    )
    xgb_reg.fit(Xtr_r, ytr_r, eval_set=[(Xva, feats["val"]["y_rul"])], verbose=False)
    regs["xgboost"] = xgb_reg
    for name, m in regs.items():
        e = {}
        for split in ("test", "test_shift"):
            f = feats[split]
            pr = np.clip(m.predict(f["X"]), 0, RUL_CAP)
            err = pr - f["y_rul"]
            # standard C-MAPSS protocol: one prediction per test engine, at its last observed cycle,
            # against the true (uncapped) remaining life
            ends = np.array([np.where(f["engine"] == g)[0][np.argmax(f["cycle"][f["engine"] == g])] for g in np.unique(f["engine"])])
            err_last = pr[ends] - f["rul_raw"][ends]
            e[split] = {"rmse": float(np.sqrt(np.mean(err**2))), "mae": float(np.mean(np.abs(err))),
                        "nasa_score_mean": nasa_score(err) / len(err),
                        "last_window": {"n_engines": int(len(ends)), "rmse": float(np.sqrt(np.mean(err_last**2))),
                                        "mae": float(np.mean(np.abs(err_last))), "nasa_score": nasa_score(err_last)}}
            probs[("rul_" + name, split)] = pr
        results["regression"][name] = e
        print(f"RUL {name:14s} test RMSE {e['test']['rmse']:.2f} MAE {e['test']['mae']:.2f}")

    # ---------------- robustness: sensor dropout with forward fill ----------------
    xm = models["xgboost"]
    thr = results["classification"]["xgboost"]["threshold"]
    for p_drop in (0.0, 0.05, 0.10, 0.20, 0.40):
        d = inject_dropout(dfs["test"], p_drop, seed=11) if p_drop else dfs["test"]
        X, _, meta = frame_features(d)
        y = (meta["rul_raw"] <= HORIZON).astype(int)
        p = xm.predict_proba(X)[:, 1]
        results["robustness"][f"dropout_{p_drop:.2f}"] = clf_metrics(y, p, thr)

    # ---------------- export served models ----------------
    xgb_clf.get_booster().save_model(str(root / "models" / "xgb_clf.json"))
    xgb_reg.get_booster().save_model(str(root / "models" / "xgb_rul.json"))
    clf_exp = export_trees(xgb_clf.get_booster(), "binary:logistic")
    reg_exp = export_trees(xgb_reg.get_booster(), "reg:squarederror")
    # note: best_iteration trees only
    best_c, best_r = int(xgb_clf.best_iteration) + 1, int(xgb_reg.best_iteration) + 1
    clf_exp["trees"] = clf_exp["trees"][:best_c]
    reg_exp["trees"] = reg_exp["trees"][:best_r]

    Xt = feats["test"]["X"]
    ref_c = sigmoid(eval_export(clf_exp, Xt))
    nat_c = xgb_clf.predict_proba(Xt, iteration_range=(0, best_c))[:, 1]
    ref_r = np.clip(eval_export(reg_exp, Xt), 0, RUL_CAP)
    nat_r = np.clip(xgb_reg.predict(Xt, iteration_range=(0, best_r)), 0, RUL_CAP)
    dc, dr = float(np.abs(ref_c - nat_c).max()), float(np.abs(ref_r - nat_r).max())
    print(f"export parity vs native xgboost: clf max|d|={dc:.2e}, rul max|d|={dr:.2e}")
    assert dc < 1e-5 and dr < 1e-3, "tree export does not reproduce native predictions"
    results["export_parity"] = {"clf_max_abs_diff": dc, "rul_max_abs_diff": dr,
                                "n_trees_clf": best_c, "n_trees_rul": best_r}

    # also trim the native models so the Python service serves the same trees
    xgb_clf.get_booster()[:best_c].save_model(str(root / "models" / "xgb_clf.json"))
    xgb_reg.get_booster()[:best_r].save_model(str(root / "models" / "xgb_rul.json"))

    if not synthetic:
        results["dataset"] = dataset
    export = {
        "version": 1,
        "synthetic": synthetic,
        "window": WINDOW,
        "n_sensors": N_SENSORS,
        "n_ops": len(OP_NAMES),
        "feature_names": FEATURE_NAMES,
        "horizon_cycles": HORIZON,
        "rul_cap": RUL_CAP,
        "warn_threshold": thr,
        "critical_threshold": CRITICAL,
        "classifier": clf_exp,
        "rul": reg_exp,
    }
    if not synthetic:
        export["dataset"] = dataset
    (root / "models" / "export.json").write_text(json.dumps(export, separators=(",", ":")))
    (root / "models" / "export_pretty_meta.json").write_text(json.dumps(
        {k: v for k, v in export.items() if k not in ("classifier", "rul")}, indent=2))
    print("model export size:", (root / "models" / "export.json").stat().st_size // 1024, "KiB")

    # ---------------- golden traces for conformance ----------------
    gold_msgs, gold_exp = [], []
    for eid in sorted(dfs["test"]["engine"].unique())[:3]:
        g = dfs["test"][dfs["test"]["engine"] == eid].sort_values("cycle")
        s = g[SENSOR_NAMES].to_numpy(np.float64)
        o = g[OP_NAMES].to_numpy(np.float64)
        F = engine_features(s, o)
        risk = sigmoid(eval_export(clf_exp, F))
        rul = np.clip(eval_export(reg_exp, F), 0, RUL_CAP)
        for i, row in enumerate(g.itertuples()):
            msg = {"asset": f"G{int(eid):04d}", "cycle": int(row.cycle),
                   "op": [round(float(v), 6) for v in o[i]], "s": [round(float(v), 6) for v in s[i]]}
            gold_msgs.append(msg)
            j = i - (WINDOW - 1)
            gold_exp.append({"ready": j >= 0, "risk": float(risk[j]) if j >= 0 else None,
                             "rul": float(rul[j]) if j >= 0 else None})
    # golden messages carry 6-decimal rounded values (as on the wire); recompute
    # expectation from the *rounded* values so the references are exact.
    rounded = {}
    for m in gold_msgs:
        rounded.setdefault(m["asset"], []).append(m)
    gold_exp = []
    for asset, ms in rounded.items():
        s = np.array([m["s"] for m in ms]); o = np.array([m["op"] for m in ms])
        F = engine_features(s, o)
        risk = sigmoid(eval_export(clf_exp, F)); rul = np.clip(eval_export(reg_exp, F), 0, RUL_CAP)
        for i in range(len(ms)):
            j = i - (WINDOW - 1)
            gold_exp.append({"ready": j >= 0, "risk": float(risk[j]) if j >= 0 else None,
                             "rul": float(rul[j]) if j >= 0 else None})
    with open(root / "data" / "golden" / "messages.jsonl", "w") as fh:
        for m in gold_msgs:
            fh.write(json.dumps(m, separators=(",", ":")) + "\n")
    (root / "data" / "golden" / "expected.json").write_text(json.dumps(gold_exp, separators=(",", ":")))
    print(f"golden: {len(gold_msgs)} messages")

    # ---------------- importance and figures ----------------
    imp = xgb_clf.get_booster().get_score(importance_type="gain")
    top = sorted(((FEATURE_NAMES[int(k[1:])], v) for k, v in imp.items()), key=lambda kv: -kv[1])[:15]
    results["top_features_xgboost_gain"] = [{"feature": k, "gain": float(v)} for k, v in top]

    # save per-window test predictions for the dashboard
    pred = pd.DataFrame({
        "engine": feats["test"]["engine"], "cycle": feats["test"]["cycle"],
        "rul_true": feats["test"]["y_rul"], "rul_pred": probs[("rul_xgboost", "test")],
        "risk": probs[("xgboost", "test")],
    })
    pred.to_csv(root / "results" / "test_predictions.csv", index=False, float_format="%.5f")

    (root / "results" / "ml_metrics.json").write_text(json.dumps(results, indent=2))
    make_figures(root, results, feats, probs, top)
    print("done")


def make_figures(root, results, feats, probs, top):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.calibration import calibration_curve
    from sklearn.metrics import precision_recall_curve, roc_curve

    figs = root / "results" / "figures"
    names = list(results["classification"])
    y = feats["test"]["y"]
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.3))
    for n in names:
        p = probs[(n, "test")]
        fpr, tpr, _ = roc_curve(y, p); ax[0].plot(fpr, tpr, label=f"{n} ({results['classification'][n]['test']['auroc']:.3f})")
        pr, rc, _ = precision_recall_curve(y, p); ax[1].plot(rc, pr, label=n)
        fp, mp = calibration_curve(y, p, n_bins=10, strategy="quantile"); ax[2].plot(mp, fp, marker="o", ms=3, label=n)
    ax[0].plot([0, 1], [0, 1], "k:", lw=0.8); ax[0].set(xlabel="False positive rate", ylabel="True positive rate", title="ROC (test)")
    ax[1].set(xlabel="Recall", ylabel="Precision", title="Precision-recall (test)")
    ax[2].plot([0, 1], [0, 1], "k:", lw=0.8); ax[2].set(xlabel="Mean predicted risk", ylabel="Observed frequency", title="Calibration (test)")
    for a in ax: a.legend(fontsize=8); a.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(figs / "classification_curves.png", dpi=150); plt.close(fig)

    fig, ax = plt.subplots(figsize=(6.5, 4.5))
    ax.barh([t[0] for t in top][::-1], [t[1] for t in top][::-1], color="#2563eb")
    ax.set(xlabel="XGBoost gain", title="Top-15 features (synthetic fleet)"); fig.tight_layout()
    fig.savefig(figs / "feature_importance.png", dpi=150); plt.close(fig)

    fig, ax = plt.subplots(1, 2, figsize=(10, 4.3))
    for a, split in zip(ax, ("test", "test_shift")):
        a.scatter(feats[split]["y_rul"], probs[("rul_xgboost", split)], s=2, alpha=0.25)
        a.plot([0, RUL_CAP], [0, RUL_CAP], "r--", lw=1)
        a.set(xlabel="True RUL (cycles, capped)", ylabel="Predicted RUL", title=f"XGBoost RUL ({split})"); a.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(figs / "rul_scatter.png", dpi=150); plt.close(fig)

    rob = results["robustness"]
    xs = [float(k.split("_")[1]) for k in rob]
    fig, ax = plt.subplots(figsize=(5.5, 4))
    ax.plot(xs, [rob[k]["auroc"] for k in rob], marker="o", label="AUROC")
    ax.plot(xs, [rob[k]["auprc"] for k in rob], marker="s", label="AUPRC")
    ax.set(xlabel="Sensor dropout probability", ylabel="Score", title="Robustness to dropout (forward-fill)"); ax.legend(); ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(figs / "robustness_dropout.png", dpi=150); plt.close(fig)


if __name__ == "__main__":
    main()
