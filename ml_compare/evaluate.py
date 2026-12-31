"""Framework-independent evaluation of the ML comparison.

Reads the probabilities every implementation wrote after every epoch, selects the epoch by validation AUROC (identically for all),
and computes test/shifted-set metrics with one set of metric code.  Also measures how closely the implementations agree with each
other (same initial weights and batch order => agreement up to floating-point noise).
"""
import json
import sys
from pathlib import Path

import numpy as np
from scipy import stats
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score

import common as C

IMPLS = ["numpy", "pytorch", "tensorflow", "java", "burn"]
SUMMARY = C.ROOT / "results" / "ml_compare"


def load_run(ds, impl, seed, labels):
    d = C.OUT / ds / f"{impl}_s{seed}"
    if not (d / "timing.json").exists():
        return None
    t = json.loads((d / "timing.json").read_text())
    n = sum(t["sizes"])
    probs = np.fromfile(d / "probs.f32", dtype="<f4").reshape(C.EPOCHS, n)
    return t, probs


def metrics(y, p, thr):
    return {"auroc": float(roc_auc_score(y, p)), "auprc": float(average_precision_score(y, p)), "f1": float(f1_score(y, p >= thr)),
            "brier": float(np.mean((p - y) ** 2))}


def split_rows(sizes):
    b = np.cumsum([0] + list(sizes))
    return {k: slice(b[i], b[i + 1]) for i, k in enumerate(("val", "test", "test_shift"))}


def main():
    SUMMARY.mkdir(parents=True, exist_ok=True)
    result = {"protocol": "ml_compare/PROTOCOL.md", "datasets": {}}
    rows = []
    for ds in C.DATASETS:
        labels = {s: C.load_split(ds, s)[1] for s in ("val", "test", "test_shift")}
        per_impl = {i: [] for i in IMPLS}
        ref = {}
        for seed in range(5):
            for impl in IMPLS:
                got = load_run(ds, impl, seed, labels)
                if got is None:
                    continue
                t, probs = got
                sl = split_rows(t["sizes"])
                val_auc = [roc_auc_score(labels["val"], probs[e][sl["val"]]) for e in range(C.EPOCHS)]
                best = int(np.argmax(val_auc))
                pv = probs[best][sl["val"]]
                grid = np.linspace(0.02, 0.98, 97)
                thr = float(grid[int(np.argmax([f1_score(labels["val"], pv >= g) for g in grid]))])
                rec = {"seed": seed, "impl": impl, "best_epoch": best + 1, "val_auroc": float(val_auc[best]), "threshold": thr,
                       "test": metrics(labels["test"], probs[best][sl["test"]], thr), "test_shift": metrics(labels["test_shift"], probs[best][sl["test_shift"]], thr),
                       "timing": {k: t[k] for k in ("train_seconds", "import_seconds", "peak_rss_mb", "baseline_rss_mb", "infer_single_us_p50", "infer_single_us_p99",
                                                     "infer_batch_rows_per_s", "version") if k in t},
                       "process_wall_seconds": t.get("process_wall_seconds"), "epoch_seconds": t["epoch_seconds"]}
                per_impl[impl].append(rec)
                ref[(impl, seed)] = probs
        # agreement between implementations: same init and batch order
        agree = {}
        for impl in IMPLS:
            if impl == "numpy":
                continue
            d1, dm = [], []
            for seed in range(5):
                if ("numpy", seed) in ref and (impl, seed) in ref:
                    a, b = ref[("numpy", seed)], ref[(impl, seed)]
                    d1.append(float(np.abs(a[0] - b[0]).max()))
                    dm.append(float(np.abs(a[-1] - b[-1]).mean()))
            if d1:
                agree[impl] = {"max_abs_prob_diff_epoch1_vs_numpy": max(d1), "mean_abs_prob_diff_epoch20_vs_numpy": float(np.mean(dm))}
        summ = {}
        for impl, recs in per_impl.items():
            if not recs:
                continue
            def col(f):
                return np.array([f(r) for r in recs], float)
            def ms(x):
                x = np.asarray(x, float)
                return {"mean": float(x.mean()), "sd": float(x.std(ddof=1)) if len(x) > 1 else 0.0, "median": float(np.median(x)), "min": float(x.min()), "max": float(x.max()), "values": x.tolist()}
            summ[impl] = {
                "n_seeds": len(recs), "version": recs[0]["timing"].get("version"),
                "test_auroc": ms(col(lambda r: r["test"]["auroc"])), "test_auprc": ms(col(lambda r: r["test"]["auprc"])), "test_f1": ms(col(lambda r: r["test"]["f1"])),
                "test_brier": ms(col(lambda r: r["test"]["brier"])),
                "shift_auroc": ms(col(lambda r: r["test_shift"]["auroc"])), "shift_auprc": ms(col(lambda r: r["test_shift"]["auprc"])),
                "best_epoch": ms(col(lambda r: r["best_epoch"])),
                "train_seconds": ms(col(lambda r: r["timing"]["train_seconds"])), "peak_rss_mb": ms(col(lambda r: r["timing"]["peak_rss_mb"])),
                "import_seconds": ms(col(lambda r: r["timing"]["import_seconds"])),
                "infer_single_us_p50": ms(col(lambda r: r["timing"]["infer_single_us_p50"])), "infer_single_us_p99": ms(col(lambda r: r["timing"]["infer_single_us_p99"])),
                "infer_batch_rows_per_s": ms(col(lambda r: r["timing"]["infer_batch_rows_per_s"])),
                "process_wall_seconds": ms(col(lambda r: r["process_wall_seconds"] or np.nan)),
                "epoch_seconds_median": float(np.median([np.median(r["epoch_seconds"]) for r in recs])),
            }
        # pairwise AUROC differences with Mann-Whitney (n=5 vs 5) against numpy
        tests = {}
        for impl in IMPLS:
            if impl in summ and "numpy" in summ and impl != "numpy":
                a, b = summ[impl]["test_auroc"]["values"], summ["numpy"]["test_auroc"]["values"]
                try:
                    p = float(stats.mannwhitneyu(a, b, alternative="two-sided").pvalue)
                except ValueError:
                    p = 1.0
                paired = np.array(a) - np.array(b)
                tests[impl] = {"mannwhitney_p_vs_numpy": p, "mean_paired_diff": float(paired.mean()), "max_abs_paired_diff": float(np.abs(paired).max())}
        result["datasets"][ds] = {"implementations": summ, "agreement": agree, "auroc_vs_numpy": tests}
    (SUMMARY / "ml_compare.json").write_text(json.dumps(result, indent=1))
    print("wrote", SUMMARY / "ml_compare.json")
    for ds, d in result["datasets"].items():
        print(f"\n[{ds}]")
        for impl, s in d["implementations"].items():
            print(f"  {impl:11s} n={s['n_seeds']} test AUROC {s['test_auroc']['mean']:.4f}±{s['test_auroc']['sd']:.4f} shift {s['shift_auroc']['mean']:.4f} | "
                  f"train {s['train_seconds']['median']:6.2f}s rss {s['peak_rss_mb']['median']:5.0f}MB infer1 {s['infer_single_us_p50']['median']:7.1f}us batch {s['infer_batch_rows_per_s']['median']:10.0f}/s")
        print("  agreement vs numpy:", {k: {a: float(f'{b:.2e}') for a, b in v.items()} for k, v in d["agreement"].items()})


if __name__ == "__main__":
    main()
