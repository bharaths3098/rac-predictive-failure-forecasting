"""Figure of the controlled stack comparison (results/figures/stacks_overview.png) from results/stacks/summary.json."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
d = json.loads((ROOT / "results/stacks/summary.json").read_text())
S = {(x["load"], x["stack"], x["metric"]): x for x in d["summary"]}
ORDER = ["rust-svelte", "python-react", "python-angular", "java-react", "java-angular"]
LAB = ["Rust\nSvelte", "Python\nReact", "Python\nAngular", "Java\nReact", "Java\nAngular"]
COL = ["#d9480f", "#2563eb", "#7c3aed", "#15803d", "#b45309"]
panels = [("e2e_ms", "Telemetry to screen (ms)", False), ("render_ms", "Frontend render (ms)", False), ("handler_p99_ms", "Backend handler p99 (ms)", True),
          ("backend_cpu", "Backend CPU (cores)", False), ("backend_rss", "Backend memory (MB)", True)]
fig, ax = plt.subplots(1, 5, figsize=(16, 3.6))
for a, (m, title, log) in zip(ax, panels):
    for i, s in enumerate(ORDER):
        x = S[("high", s, m)]
        a.bar(i, x["median"], color=COL[i], alpha=0.9)
        a.scatter([i] * len(x["values"]), x["values"], color="k", s=9, zorder=3)
    a.set_xticks(range(5), LAB, fontsize=8); a.set_title(title, fontsize=10)
    if log:
        a.set_yscale("log")
    a.grid(axis="y", alpha=0.3)
fig.tight_layout(); fig.savefig(ROOT / "results/figures/stacks_overview.png", dpi=160); plt.close(fig)
print("wrote results/figures/stacks_overview.png")
