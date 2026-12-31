"""Build dashboard/public/data/replay.json from the model's recorded test predictions.

The replay lets the dashboard run without a live service (e.g. for a talk without
network): it plays back real model outputs (results/test_predictions.csv) on the
synthetic held-out test fleet.
"""
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
meta = json.loads((ROOT / "models/export_pretty_meta.json").read_text())
df = pd.read_csv(ROOT / "results/test_predictions.csv")
engines = []
ids = sorted(df.engine.unique())[:12]
for k, eid in enumerate(ids):
    g = df[df.engine == eid].sort_values("cycle")
    engines.append({
        "id": f"E{int(eid):03d}", "offset": int(k * 17),
        "cycle": g.cycle.astype(int).tolist(), "risk": [round(v, 4) for v in g.risk],
        "rul": [round(v, 1) for v in g.rul_pred],
    })
out = {"synthetic": True, "warn": meta["warn_threshold"], "critical": meta["critical_threshold"], "engines": engines}
dst = ROOT / "dashboard/public/data/replay.json"
dst.parent.mkdir(parents=True, exist_ok=True)
dst.write_text(json.dumps(out, separators=(",", ":")))
print("wrote", dst, dst.stat().st_size // 1024, "KiB")
