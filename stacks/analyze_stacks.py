"""Summary statistics of the controlled stack measurements (results/stacks/raw) -> results/stacks/summary.json.

Medians with 95 % bootstrap intervals over repetitions, Rust+Svelte compared with every other stack (Mann-Whitney U, Cliff's delta, Holm
within the four comparisons of each metric and load), and data-driven sentences for the dashboard.
"""
import json
from pathlib import Path

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "results" / "stacks" / "raw"
STACKS = ["rust-svelte", "python-react", "python-angular", "java-react", "java-angular"]
LABEL = {"rust-svelte": "Rust + Svelte", "python-react": "Python + React", "python-angular": "Python + Angular", "java-react": "Java + React", "java-angular": "Java + Angular"}
METRICS = ["e2e_ms", "render_ms", "fps", "browser_cpu", "fcp_ms", "handler_p50_ms", "handler_p99_ms", "backend_cpu", "backend_rss"]


def boot(x, n=4000, seed=0):
    x = np.asarray(x, float)
    b = np.median(np.random.default_rng(seed).choice(x, (n, len(x))), axis=1)
    return float(np.percentile(b, 2.5)), float(np.percentile(b, 97.5))


def cliffs(a, b):
    return float((sum(x > y for x in a for y in b) - sum(x < y for x in a for y in b)) / (len(a) * len(b)))


def holm(p):
    idx = np.argsort(p); out = np.empty(len(p)); run = 0.0
    for r, i in enumerate(idx):
        run = max(run, (len(p) - r) * p[i]); out[i] = min(1.0, run)
    return out


def main():
    runs = [json.loads(f.read_text()) for f in sorted(RAW.glob("*_r[0-9].json"))]
    loads = sorted({r["load"] for r in runs}, key={"low": 0, "high": 1}.get)
    summary, comps = [], []
    for load in loads:
        vals = {(s, m): [r[m] for r in runs if r["stack"] == s and r["load"] == load and r.get(m) is not None] for s in STACKS for m in METRICS}
        for (s, m), v in vals.items():
            if len(v) >= 2:
                lo, hi = boot(v)
                summary.append({"load": load, "stack": s, "metric": m, "n": len(v), "median": float(np.median(v)), "ci_lo": lo, "ci_hi": hi, "values": v})
        for m in METRICS:
            fam = []
            for o in STACKS[1:]:
                a, b = vals[("rust-svelte", m)], vals[(o, m)]
                if len(a) >= 2 and len(b) >= 2:
                    p = float(stats.mannwhitneyu(a, b, alternative="two-sided").pvalue)
                    fam.append({"load": load, "metric": m, "other": o, "rust_svelte_median": float(np.median(a)), "other_median": float(np.median(b)),
                                "ratio_other_over_rust": float(np.median(b) / np.median(a)) if np.median(a) else None, "p": p, "cliffs_delta": cliffs(a, b)})
            if fam:
                adj = holm([c["p"] for c in fam])
                for c, q in zip(fam, adj):
                    c["p_holm"] = float(q)
                comps += fam

    def med(load, s, m):
        r = [x for x in summary if x["load"] == load and x["stack"] == s and x["metric"] == m]
        return r[0]["median"] if r else None

    notes = []
    for load in loads:
        name = {"low": "light load (100 messages/s)", "high": "heavy load (2 000 messages/s)"}.get(load, load)
        e = {s: med(load, s, "e2e_ms") for s in STACKS}
        if all(v is not None for v in e.values()):
            lo_s, hi_s = min(e, key=e.get), max(e, key=e.get)
            notes.append(f"At {name} the median time from telemetry reaching the service to the updated screen ranged from {e[lo_s]:.0f} ms ({LABEL[lo_s]}) to {e[hi_s]:.0f} ms ({LABEL[hi_s]}). "
                         f"About 50 ms of every value is the 100 ms batching window of the push stream, which all stacks share.")
        # backend effect: same frontend, different backend
        bp = [med(load, s, "handler_p99_ms") for s in ("rust-svelte", "python-react", "java-react")]
        if all(v is not None for v in bp):
            notes.append(f"At {name} the backend handler p99 was {bp[0]:.2f} ms for Rust, {bp[1]:.2f} ms for Python and {bp[2]:.2f} ms for Java; backend memory was "
                         f"{med(load, 'rust-svelte', 'backend_rss'):.0f}, {med(load, 'python-react', 'backend_rss'):.0f} and {med(load, 'java-react', 'backend_rss'):.0f} MB.")
        # frontend effect: same backend (python), different frontend
        fe = {f: med(load, f"python-{f}", "render_ms") for f in ("react", "angular")}
        fe["svelte"] = med(load, "rust-svelte", "render_ms")
        if all(v is not None for v in fe.values()):
            notes.append(f"At {name} the median render time to apply one batch was {fe['svelte']:.2f} ms in Svelte, {fe['react']:.2f} ms in React and {fe['angular']:.2f} ms in Angular; "
                         f"the browser used {med(load, 'rust-svelte', 'browser_cpu'):.2f}, {med(load, 'python-react', 'browser_cpu'):.2f} and {med(load, 'python-angular', 'browser_cpu'):.2f} CPU cores respectively.")
    notes += [
        "The framework effect is read from stacks that share a backend (Python + React against Python + Angular) and the backend effect from stacks that share a frontend (Python + React against Java + React); Rust + Svelte differs from both in each pair.",
        "Browser: headless Firefox with sub-millisecond timers, one session for the whole campaign, caches off. The JavaScript heap and long-task counters exist only in Chromium-based browsers and are shown in the live Arena, not here.",
        "The frontends are idiomatic and unoptimised: React without memoisation, Angular zoneless with signals and OnPush, Svelte 5 runes. A tuned variant of each could narrow or widen the gaps.",
        "Backend, browser and load generator share one laptop CPU package on separate pinned CPUs; absolute values are not cloud numbers.",
    ]
    env = json.loads((ROOT / "results/stacks/env.json").read_text()) if (ROOT / "results/stacks/env.json").exists() else {}
    static = json.loads((ROOT / "results/stacks/static.json").read_text()) if (ROOT / "results/stacks/static.json").exists() else {}
    out = {"env": env, "protocol": env.get("protocol", {}), "synthetic": True, "summary": summary, "comparisons": comps, "static": static, "notes": notes, "n_runs": len(runs)}
    (ROOT / "results/stacks").mkdir(parents=True, exist_ok=True)
    (ROOT / "results/stacks/summary.json").write_text(json.dumps(out, indent=1))
    print(f"{len(runs)} runs; wrote results/stacks/summary.json")
    for n in notes[:6]:
        print("-", n)


if __name__ == "__main__":
    main()
