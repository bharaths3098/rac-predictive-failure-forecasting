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

# headline campaign: four services, exact number parsing; the first campaign (results/summary) is reported as a separate session
HEAD = ROOT / "results/campaign_v2/summary" if (ROOT / "results/campaign_v2/summary/summary.csv").exists() else ROOT / "results/summary"
SUM = list(csv.DictReader(open(HEAD / "summary.csv")))
COMP = list(csv.DictReader(open(HEAD / "comparisons.csv")))
SERV = ["rust", "java", "python", "python-tuned"]


def sv(stage, v, metric, svc):
    r = [x for x in SUM if x["stage"] == stage and x["vcpus"] == str(v) and x["metric"] == metric and x["service"] == svc]
    return (float(r[0]["median"]), float(r[0]["ci95_lo"]), float(r[0]["ci95_hi"])) if r else None


def fmt(t, d=2, thousands=False):
    f = (lambda x: f"{x:,.{d}f}".replace(",", "\\,")) if thousands else (lambda x: f"{x:.{d}f}")
    return f"{f(t[0])} [{f(t[1])}, {f(t[2])}]"


def write(name, body):
    (T / f"{name}.tex").write_text(body)


# ---- Table: services, 4 vCPU -------------------------------------------------------------------------------------------
rows = [("capacity", "throughput_rps", "Saturation throughput (requests/s)", 0, True), ("capacity", "kcycles_per_req", "CPU cost per request (thousand cycles)", 0, True),
        ("capacity", "rss_peak_mb", "Peak resident memory (MB)", 0, False),
        ("steady", "p50_ms", "Steady load, p50 latency (ms)", 2, False), ("steady", "p99_ms", "Steady load, p99 latency (ms)", 2, False),
        ("steady", "cpu_cores", "Steady load, CPU (cores)", 2, False), ("burst", "p99_ms", "Burst load, p99 latency (ms)", 1, False),
        ("burst", "p999_ms", "Burst load, p99.9 latency (ms)", 1, False), ("fault", "max_gap_s", "Longest interval without a response after SIGKILL (s)", 2, False)]
b = ["\\begin{tabular}{lrrrr}", "\\toprule", "Measure & Rust & Java & Python & Python, tuned \\\\", "\\midrule"]
for st, m, lab, d, th in rows:
    cells = []
    for s in SERV:
        t = sv(st, 4, m, s)
        cells.append(fmt(t, d, th) if t else "--")
    b.append(f"{lab} & " + " & ".join(cells) + " \\\\")
b += ["\\bottomrule", "\\end{tabular}"]
write("services", "\n".join(b))

# ---- Table: services 1 vCPU (capacity only) -------------------------------------------------------------------------
b = ["\\begin{tabular}{lrrrr}", "\\toprule", "Measure (1 vCPU) & Rust & Java & Python & Python, tuned \\\\", "\\midrule"]
for st, m, lab, d, th in rows[:6]:
    cells = [fmt(sv(st, 1, m, s), d, th) if sv(st, 1, m, s) else "--" for s in SERV]
    b.append(f"{lab} & " + " & ".join(cells) + " \\\\")
b += ["\\bottomrule", "\\end{tabular}"]
write("services1", "\n".join(b))

# ---- Table: capacity against CPU budget -------------------------------------------------------------------------------
def med(stage, v, m, svc):
    t = sv(stage, v, m, svc)
    return t[0] if t else None


b = ["\\begin{tabular}{lrrrrrrr}", "\\toprule", " & \\multicolumn{3}{c}{Requests per second} & \\multicolumn{2}{c}{Speed-up} & \\multicolumn{2}{c}{Speed-up per GHz} \\\\",
     "\\cmidrule(lr){2-4}\\cmidrule(lr){5-6}\\cmidrule(lr){7-8}", "Service & 1 vCPU & 2 vCPU & 4 vCPU & 2 & 4 & 2 & 4 \\\\", "\\midrule"]
names = {"rust": "Rust", "java": "Java", "python": "Python", "python-tuned": "Python, tuned"}
num = lambda x: f"{x:,.0f}".replace(",", "\\,")
for s_ in SERV:
    m = [med("capacity", v, "throughput_rps", s_) for v in (1, 2, 4)]
    c = [med("capacity", v, "clock_ghz", s_) for v in (1, 2, 4)]
    if None in m or None in c:
        continue
    g = [m[i] / c[i] for i in range(3)]
    b.append(f"{names[s_]} & {num(m[0])} & {num(m[1])} & {num(m[2])} & {m[1] / m[0]:.2f} & {m[2] / m[0]:.2f} & {g[1] / g[0]:.2f} & {g[2] / g[0]:.2f} \\\\")
b += ["\\bottomrule", "\\end{tabular}"]
write("scaling", "\n".join(b))

# ---- Table: second model family ---------------------------------------------------------------------------------------
MLP = ROOT / "results/mlp_service/summary/summary.csv"
if MLP.exists():
    msum = list(csv.DictReader(open(MLP)))

    def mv(stage, m, svc):
        r = [x for x in msum if x["stage"] == stage and x["vcpus"] == "4" and x["metric"] == m and x["service"] == svc]
        return float(r[0]["median"]) if r else None

    mrows = [("capacity", "throughput_rps", "Saturation throughput (requests/s)", 0, True), ("capacity", "kcycles_per_req", "CPU cost per request (thousand cycles)", 0, True),
             ("capacity", "rss_peak_mb", "Peak resident memory (MB)", 0, False), ("steady", "p99_ms", "Steady load, p99 latency (ms)", 2, False),
             ("burst", "p99_ms", "Burst load, p99 latency (ms)", 1, False)]
    b = ["\\begin{tabular}{lrrrr}", "\\toprule", "Measure (dense networks, 4 vCPU) & Rust & Java & Python & Python, tuned \\\\", "\\midrule"]
    for st, m, lab, d, th in mrows:
        cells = []
        for s_ in SERV:
            v = mv(st, m, s_)
            cells.append("--" if v is None else (f"{v:,.{d}f}".replace(",", "\\,") if th else f"{v:.{d}f}"))
        b.append(f"{lab} & " + " & ".join(cells) + " \\\\")
    b += ["\\bottomrule", "\\end{tabular}"]
    write("mlp_service", "\n".join(b))

# ---- Table: three measurement sessions --------------------------------------------------------------------------------
def load_sum(path):
    f = ROOT / path
    return list(csv.DictReader(open(f))) if f.exists() else None


SESS = [("First campaign (fast number parser)", "results/summary/summary.csv"), ("Repeat (exact parser)", "results/campaign_exact/summary/summary.csv"),
        ("Headline campaign (exact parser)", "results/campaign_v2/summary/summary.csv")]


def cap(rows_, stage, v, m, svc):
    r = [x for x in rows_ if x["stage"] == stage and x["vcpus"] == str(v) and x["metric"] == m and x["service"] == svc]
    return float(r[0]["median"]) if r else None


b = ["\\begin{tabular}{lrrrrrrr}", "\\toprule", "Session & Rust & Java & Python & Rust$\\div$Java & Rust$\\div$Python & Clock (GHz) & Rust cost \\\\",
     " & \\multicolumn{3}{c}{requests/s} & & & & (kcycles/req.) \\\\", "\\midrule"]
for name, path in SESS:
    rows_ = load_sum(path)
    if not rows_:
        continue
    r_, j_, p_ = (cap(rows_, "capacity", 4, "throughput_rps", s_) for s_ in ("rust", "java", "python"))
    ck = cap(rows_, "capacity", 4, "clock_ghz", "rust")
    kc = cap(rows_, "capacity", 4, "kcycles_per_req", "rust")
    b.append(f"{name} & {r_:,.0f} & {j_:,.0f} & {p_:,.0f} & {r_ / j_:.2f} & {r_ / p_:.1f} & {('%.2f' % ck) if ck else '--'} & {('%.0f' % kc) if kc else '--'} \\\\".replace(",", "\\,"))
b += ["\\bottomrule", "\\end{tabular}"]
write("sessions", "\n".join(b))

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
    for base in (ROOT / "results/campaign_v2/figures", ROOT / "results/figures"):  # service figures come from the headline campaign
        if src.startswith("bench_") and not base.parent.name == "campaign_v2":
            continue
        if (base / src).exists():
            shutil.copy2(base / src, F / dst)
            break
print("tables:", sorted(p.name for p in T.glob("*.tex")))
