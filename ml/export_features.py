"""Write the window-feature matrices of every split as raw float32 / uint8 files so that the
Rust Burn crate (rust/burn) trains and evaluates on exactly the features the services compute.

    python ml/export_features.py --data data/synthetic --out data/features
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from features import FEATURE_NAMES, WINDOW, frame_features

HORIZON = 30


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="../data/synthetic")
    ap.add_argument("--out", default="../data/features")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    meta = {"window": WINDOW, "n_features": len(FEATURE_NAMES), "horizon": HORIZON, "splits": {}}
    for s in ("train", "val", "test", "test_shift"):
        df = pd.read_csv(Path(a.data) / f"{s}.csv")
        X, y_rul, m = frame_features(df)
        X.astype("<f4").tofile(out / f"{s}_X.f32")
        (m["rul_raw"] <= HORIZON).astype("u1").tofile(out / f"{s}_y.u8")
        meta["splits"][s] = {"rows": int(len(X))}
    (out / "meta.json").write_text(json.dumps(meta, indent=2))
    print("wrote", out, meta["splits"])


if __name__ == "__main__":
    main()
