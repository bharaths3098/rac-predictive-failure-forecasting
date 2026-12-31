"""Generate the LaTeX tables and copy the figures of the manuscript from the analysed results.

Every number in paper/tables/*.tex is read from results/ (summary.csv, ml_metrics.json, stacks/summary.json, ml_compare.json), so the
manuscript cannot drift from the data.   python paper/make_paper_assets.py
"""
import csv
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
T = ROOT / "paper" / "tables"
F = ROOT / "paper" / "figures"
T.mkdir(parents=True, exist_ok=True)
F.mkdir(parents=True, exist_ok=True)

SUM = list(csv.DictReader(open(ROOT / "results/summary/summary.csv")))
COMP = list(csv.DictReader(open(ROOT / "results/summary/comparisons.csv")))


def sv(stage, v, metric, svc):
    r = [x for x in SUM if x["stage"] == stage and x["vcpus"] == str(v) and x["metric"] == metric and x["service"] == svc]
    return (float(r[0]["median"]), float(r[0]["ci95_lo"]), float(r[0]["ci95_hi"])) if r else None


def fmt(t, d=2, thousands=False):
    f = (lambda x: f"{x:,.{d}f}".replace(",", "\\,")) if thousands else (lambda x: f"{x:.{d}f}")
    return f"{f(t[0])} [{f(t[1])}, {f(t[2])}]"


def write(name, body):
    (T / f"{name}.tex").write_text(body)


# ---- Table: services, 4 vCPU -------------------------------------------------------------------------------------------
rows = [("capacity", "throughput_rps", "Saturation throughput (requests/s)", 0, True), ("capacity", "rss_peak_mb", "Peak resident memory (MB)", 0, False),
        ("steady", "p50_ms", "Steady load, p50 latency (ms)", 2, False), ("steady", "p99_ms", "Steady load, p99 latency (ms)", 2, False),
        ("steady", "cpu_cores", "Steady load, CPU (cores)", 2, False), ("burst", "p99_ms", "Burst load, p99 latency (ms)", 1, False),
        ("burst", "p999_ms", "Burst load, p99.9 latency (ms)", 1, False), ("fault", "max_gap_s", "Longest interval without a response after SIGKILL (s)", 2, False)]
b = ["\\begin{tabular}{lrrr}", "\\toprule", "Measure & Rust & Java & Python \\\\", "\\midrule"]
for st, m, lab, d, th in rows:
    cells = []
    for s in ("rust", "java", "python"):
        t = sv(st, 4, m, s)
        cells.append(fmt(t, d, th) if t else "--")
    b.append(f"{lab} & " + " & ".join(cells) + " \\\\")
b += ["\\bottomrule", "\\end{tabular}"]
write("services", "\n".join(b))

# ---- Table: services 1 vCPU (capacity only) -------------------------------------------------------------------------
b = ["\\begin{tabular}{lrrr}", "\\toprule", "Measure (1 vCPU) & Rust & Java & Python \\\\", "\\midrule"]
for st, m, lab, d, th in rows[:6]:
    cells = [fmt(sv(st, 1, m, s), d, th) for s in ("rust", "java", "python")]
    b.append(f"{lab} & " + " & ".join(cells) + " \\\\")
b += ["\\bottomrule", "\\end{tabular}"]
write("services1", "\n".join(b))

# ---- Table: forecasting -----------------------------------------------------------------------------------------------
syn = json.loads((ROOT / "results/ml_metrics.json").read_text())
real = json.loads((ROOT / "runs/cmapss_fd001/results/ml_metrics.json").read_text())
NAME = {"logreg": "Logistic regression", "random_forest": "Random forest", "xgboost": "XGBoost", "svm_rbf": "SVM (RBF)"}
b = ["\\begin{tabular}{lrrrrr}", "\\toprule", "Model & AUROC [95\\% CI] & AUPRC & F1 & AUROC, shifted & AUPRC, shifted \\\\", "\\midrule", "\\multicolumn{6}{l}{\\emph{Synthetic fleet}} \\\\"]
for ds, label in ((syn, None), (real, "\\midrule\n\\multicolumn{6}{l}{\\emph{NASA C-MAPSS FD001 (shift: FD003)}}")):
    if label:
        b.append(label + " \\\\")
    for k, v in ds["classification"].items():
        t, c = v["test"], v["test"]["ci95"]["auroc"]
        b.append(f"{NAME[k]} & {t['auroc']:.3f} [{c[0]:.3f}, {c[1]:.3f}] & {t['auprc']:.3f} & {t['f1']:.3f} & {v['test_shift']['auroc']:.3f} & {v['test_shift']['auprc']:.3f} \\\\")
b += ["\\bottomrule", "\\end{tabular}"]
write("forecast", "\n".join(b))

# ---- Table: RUL on C-MAPSS -------------------------------------------------------------------------------------------
b = ["\\begin{tabular}{lrrrr}", "\\toprule", "Model & RMSE & MAE & NASA score & RMSE on FD003 \\\\", "\\midrule"]
for k, v in real["regression"].items():
    lw, ls = v["test"]["last_window"], v["test_shift"]["last_window"]
    name = {"ridge": "Ridge regression", "random_forest": "Random forest", "xgboost": "XGBoost"}[k]
    b.append(f"{name} & {lw['rmse']:.2f} & {lw['mae']:.2f} & {lw['nasa_score']:.0f} & {ls['rmse']:.2f} \\\\")
b += ["\\bottomrule", "\\end{tabular}"]
write("rul", "\n".join(b))

# ---- Table: stacks ---------------------------------------------------------------------------------------------------
st = json.loads((ROOT / "results/stacks/summary.json").read_text())
ORDER = ["rust-svelte", "python-react", "python-angular", "java-react", "java-angular"]
LAB = ["Rust + Svelte", "Python + React", "Python + Angular", "Java + React", "Java + Angular"]
S = {(x["load"], x["stack"], x["metric"]): x for x in st["summary"]}
rows = [("e2e_ms", "Telemetry to screen (ms)", 1), ("render_ms", "Frontend render (ms)", 2), ("browser_cpu", "Browser CPU (cores)", 2),
        ("handler_p99_ms", "Backend handler p99 (ms)", 3), ("backend_cpu", "Backend CPU (cores)", 2), ("backend_rss", "Backend memory (MB)", 0)]
for load, name in (("high", "stacks_high"), ("low", "stacks_low")):
    b = ["\\begin{tabular}{l" + "r" * 5 + "}", "\\toprule", "Measure & " + " & ".join(LAB) + " \\\\", "\\midrule"]
    for m, lab, d in rows:
        b.append(f"{lab} & " + " & ".join(f"{S[(load, s, m)]['median']:.{d}f}" for s in ORDER) + " \\\\")
    b += ["\\bottomrule", "\\end{tabular}"]
    write(name, "\n".join(b))
fe = st["static"]["frontends"]
b = ["\\begin{tabular}{lrrrr}", "\\toprule", "Frontend & JavaScript (kB, gzip) & Build (s) & Dependencies (MB) & Source (lines) \\\\", "\\midrule"]
for k, n in (("svelte", "Svelte 5"), ("react", "React 19"), ("angular", "Angular 22")):
    v = fe[k]
    b.append(f"{n} & {v['js_gzip_kb']:.1f} & {v['build_s']:.1f} & {v['node_modules_mb']:.0f} & {v['loc']} \\\\")
b += ["\\bottomrule", "\\end{tabular}"]
write("frontends", "\n".join(b))

# ---- Table: ML frameworks ---------------------------------------------------------------------------------------------
ml = json.loads((ROOT / "results/ml_compare/ml_compare.json").read_text())
IM = [("burn", "Burn 0.22.1"), ("pytorch", "PyTorch 2.16"), ("tensorflow", "TensorFlow 2.22"), ("numpy", "NumPy (own)"), ("java", "Java (own)")]
b = ["\\begin{tabular}{lrrrrrr}", "\\toprule", "Framework & AUROC & Training (s) & Memory (MB) & One row (\\textmu s) & Batch (rows/s) & Installed (MB) \\\\", "\\midrule"]
for k, n in IM:
    s = ml["datasets"]["synthetic"]["implementations"][k]
    b.append(f"{n} & {s['test_auroc']['mean']:.4f} & {s['train_seconds']['median']:.2f} & {s['peak_rss_mb']['median']:.0f} & {s['infer_single_us_p50']['median']:.1f} & "
             f"{s['infer_batch_rows_per_s']['median']:,.0f} & {ml['footprint_mb'][k]:,.0f} \\\\".replace(",", "\\,"))
b += ["\\bottomrule", "\\end{tabular}"]
write("mlcompare", "\n".join(b))

for src, dst in (("bench_capacity_c4.png", "capacity.png"), ("bench_burst_timeline_c4.png", "burst.png"), ("bench_fault_timeline.png", "fault.png"),
                 ("mlcompare_overview.png", "mlcompare.png"), ("stacks_overview.png", "stacks.png")):
    if (ROOT / "results/figures" / src).exists():
        shutil.copy2(ROOT / "results/figures" / src, F / dst)
print("tables:", sorted(p.name for p in T.glob("*.tex")))
