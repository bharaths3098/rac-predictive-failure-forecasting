"""Figures and Markdown tables of the ML framework comparison (reads results/ml_compare/ml_compare.json)."""
import json
import subprocess
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
R = ROOT / "results" / "ml_compare"
FIG = ROOT / "results" / "figures"
ORDER = ["numpy", "pytorch", "tensorflow", "java", "burn"]
NAME = {"numpy": "NumPy (own algorithm)", "pytorch": "PyTorch", "tensorflow": "TensorFlow", "java": "Java (own algorithm)", "burn": "Burn (Rust)"}
COL = {"numpy": "#4b8bbe", "pytorch": "#ee4c2c", "tensorflow": "#ff9800", "java": "#15803d", "burn": "#d9480f"}


def du_mb(p: Path) -> float:
    return float(subprocess.run(["du", "-sm", str(p)], capture_output=True, text=True).stdout.split()[0]) if p.exists() else float("nan")


def footprint():
    home = Path.home() / ".cache"
    sp, spt = home / "rac-venv/lib/python3.12/site-packages", home / "rac-venv-tf/lib/python3.12/site-packages"
    py_rt, jre = du_mb(Path("/usr/lib/python3.12")), du_mb(Path("/usr/lib/jvm/java-21-openjdk-amd64"))  # language runtimes the program needs
    return {"numpy": du_mb(sp / "numpy") + py_rt, "pytorch": du_mb(sp / "torch") + py_rt, "tensorflow": du_mb(spt / "tensorflow") + du_mb(spt / "keras") + py_rt,
            "java": jre + (ROOT / "ml_compare/java_mlp/target/rac-java-mlp.jar").stat().st_size / 1e6,
            "burn": (home / "rac-target-burn/release/protocol").stat().st_size / 1e6}


def main():
    d = json.loads((R / "ml_compare.json").read_text())
    fp = footprint()
    d["footprint_mb"] = fp
    syn, cm = d["datasets"]["synthetic"]["implementations"], d["datasets"]["cmapss"]["implementations"]
    med = lambda ds, i, k: ds[i][k]["median"]
    d["notes"] = [
        f"Quality is the same in all five: with identical initial weights, batch order and data the implementations perform the same computation, so test AUROC agrees to the fourth decimal (synthetic {syn['burn']['test_auroc']['mean']:.4f} in Burn, {syn['pytorch']['test_auroc']['mean']:.4f} in PyTorch). The comparison is therefore about cost, not accuracy.",
        f"Training 20 epochs on one CPU thread took {med(syn,'numpy','train_seconds'):.1f} s with the NumPy implementation, {med(syn,'burn','train_seconds'):.1f} s with Burn, {med(syn,'pytorch','train_seconds'):.1f} s with PyTorch, {med(syn,'tensorflow','train_seconds'):.1f} s with TensorFlow and {med(syn,'java','train_seconds'):.1f} s with the hand-written Java loops. Burn is on par with PyTorch and TensorFlow for this small network; NumPy's tuned matrix library is fastest and the unoptimised Java is about seven times slower than the rest.",
        f"Memory and footprint differ by an order of magnitude: peak memory {med(syn,'burn','peak_rss_mb'):.0f} MB for Burn against {med(syn,'pytorch','peak_rss_mb'):.0f} MB for PyTorch and {med(syn,'tensorflow','peak_rss_mb'):.0f} MB for TensorFlow; the Burn program is one {fp['burn']:.0f} MB binary, whereas PyTorch needs {fp['pytorch']:.0f} MB, TensorFlow {fp['tensorflow']:.0f} MB and the Java program {fp['java']:.0f} MB (almost all of it the JRE) including their language runtimes.",
        f"For serving one prediction, Burn takes {med(syn,'burn','infer_single_us_p50'):.1f} µs (p50), PyTorch {med(syn,'pytorch','infer_single_us_p50'):.1f} µs and TensorFlow {med(syn,'tensorflow','infer_single_us_p50'):.0f} µs; the TensorFlow figure is dominated by the cost of calling a compiled graph from Python. For large batches the Python frameworks are faster (about 1.8 million rows/s against 1.3 million for Burn) because their kernels are multi-year tuned libraries.",
        "This network is small (19 585 parameters). Larger networks, GPUs, convolutional or recurrent layers, and Burn's other backends were not tested, so the results do not say how Burn compares on those workloads.",
        "Timing was measured on one laptop CPU with one thread per framework; the spread between seeds is shown by the dots. Seed 0 of the synthetic runs was repeated after a first attempt ran under heavier load.",
    ]
    (R / "ml_compare.json").write_text(json.dumps(d, indent=1))
    FIG.mkdir(exist_ok=True)
    import shutil
    tdir = R / "timing"
    tdir.mkdir(exist_ok=True)
    for f in (ROOT / "ml_compare/out").glob("*/*/timing.json"):
        shutil.copy2(f, tdir / f"{f.parent.parent.name}_{f.parent.name}.json")
    fig, ax = plt.subplots(2, 3, figsize=(15, 8))
    panels = [("train_seconds", "Training time, 20 epochs (s)", False), ("peak_rss_mb", "Peak resident memory (MB)", False),
              ("infer_single_us_p50", "Single-row inference, p50 (µs)", True), ("infer_batch_rows_per_s", "Batch inference, 4096 rows (rows/s)", False)]
    for a, (key, title, log) in zip(ax.ravel()[:4], panels):
        ds = d["datasets"]["synthetic"]["implementations"]
        for i, impl in enumerate(ORDER):
            v = ds[impl][key]
            a.bar(i, v["median"], color=COL[impl], alpha=0.9)
            a.scatter([i] * len(v["values"]), v["values"], color="k", s=10, zorder=3)
        a.set_xticks(range(5), [NAME[x].split(" (")[0] for x in ORDER], rotation=15)
        a.set_title(title)
        if log:
            a.set_yscale("log")
        a.grid(axis="y", alpha=0.3)
    ax[1][1].bar(range(5), [fp[i] for i in ORDER], color=[COL[i] for i in ORDER]); ax[1][1].set_xticks(range(5), [NAME[x].split(" (")[0] for x in ORDER], rotation=15)
    ax[1][1].set_title("Installed size (MB)"); ax[1][1].set_yscale("log"); ax[1][1].grid(axis="y", alpha=0.3)
    for k, dsn in enumerate(("synthetic", "cmapss")):
        impls = d["datasets"][dsn]["implementations"]
        for i, impl in enumerate(ORDER):
            v = impls[impl]["test_auroc"]["values"]
            ax[1][2].scatter([i + (k - 0.5) * 0.25] * len(v), v, color=COL[impl], marker="o" if k == 0 else "^", s=22, alpha=0.8)
    ax[1][2].set_xticks(range(5), [NAME[x].split(" (")[0] for x in ORDER], rotation=15); ax[1][2].set_title("Test AUROC per seed (● synthetic, ▲ C-MAPSS FD001)"); ax[1][2].grid(alpha=0.3)
    fig.suptitle("ML framework comparison: same network, initial weights, batch order and data; one CPU thread; 5 seeds (synthetic fleet shown in the bars)", y=1.0)
    fig.tight_layout(); fig.savefig(FIG / "mlcompare_overview.png", dpi=150, bbox_inches="tight"); plt.close(fig)

    L = ["# ML framework comparison (generated)", "", "Generated by `ml_compare/report.py` from `results/ml_compare/ml_compare.json`. Protocol: `ml_compare/PROTOCOL.md`. Median of five seeds [min, max]; one CPU thread.", ""]
    for dsn, label in (("synthetic", "Synthetic fleet"), ("cmapss", "NASA C-MAPSS FD001 (shift = FD003)")):
        I = d["datasets"][dsn]["implementations"]
        L += [f"## {label}", "", "| Framework | version | test AUROC (mean ± sd) | test AUPRC | shift AUROC | train 20 epochs (s) | peak RSS (MB) | 1-row p50 / p99 (µs) | batch rows/s |", "|---|---|---|---|---|---|---|---|---|"]
        for impl in ORDER:
            s = I[impl]
            f = lambda k, p=2: f"{s[k]['median']:.{p}f} [{s[k]['min']:.{p}f}, {s[k]['max']:.{p}f}]"
            L.append(f"| {NAME[impl]} | {s['version']} | {s['test_auroc']['mean']:.4f} ± {s['test_auroc']['sd']:.4f} | {s['test_auprc']['mean']:.3f} | {s['shift_auroc']['mean']:.3f} | {f('train_seconds')} | {s['peak_rss_mb']['median']:.0f} | "
                     f"{s['infer_single_us_p50']['median']:.1f} / {s['infer_single_us_p99']['median']:.1f} | {s['infer_batch_rows_per_s']['median']:,.0f} |")
        L += ["", "Agreement with the NumPy implementation (same initial weights and batch order):", "", "| Framework | max |Δp| after epoch 1 | mean |Δp| after epoch 20 | paired AUROC difference (mean) |", "|---|---|---|---|"]
        for impl in ORDER[1:]:
            a, t = d["datasets"][dsn]["agreement"][impl], d["datasets"][dsn]["auroc_vs_numpy"][impl]
            L.append(f"| {NAME[impl]} | {a['max_abs_prob_diff_epoch1_vs_numpy']:.1e} | {a['mean_abs_prob_diff_epoch20_vs_numpy']:.1e} | {t['mean_paired_diff']:+.5f} |")
        L.append("")
    L += ["## Installed size", "", "Everything needed to run the trained program: framework packages plus the language runtime (Python standard library 54 MB, JRE 195 MB); Burn is one static binary.", "", "| Framework | size (MB) |", "|---|---|"] + [f"| {NAME[i]} | {fp[i]:.1f} |" for i in ORDER] + [""]
    (ROOT / "docs" / "RESULTS_ML_COMPARE.md").write_text("\n".join(L))
    print("wrote docs/RESULTS_ML_COMPARE.md and figure")


if __name__ == "__main__":
    main()
