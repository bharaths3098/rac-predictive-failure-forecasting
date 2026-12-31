"""Adapters that convert real run-to-failure benchmarks into the project's CSV schema
(engine, cycle, op1..op3, s1..s14, rul) so that ``train.py`` and every service work
unchanged.

NASA C-MAPSS (turbofan engine degradation simulation, Saxena et al. 2008)
------------------------------------------------------------------------
Download the "Turbofan Engine Degradation Simulation Data Set" yourself from the NASA Prognostics Data Repository
(https://www.nasa.gov/intelligent-systems-division/discovery-and-systems-health/pcoe/pcoe-data-set-repository/)
and pass the zip or the extracted folder::

    python ml/real_data.py cmapss --src ~/Downloads/CMAPSSData.zip --subset FD001 --shift-subset FD003 \
        --out data/cmapss_fd001
    python ml/train.py --data data/cmapss_fd001 --out runs/cmapss_fd001

The 14 sensor channels with non-trivial variance in FD001 are kept
(sensors 2, 3, 4, 7, 8, 9, 11, 12, 13, 14, 15, 17, 20, 21), the three operating
settings become op1..op3.  Engines of the official training file are split 80/20
into train/val by engine; the official test file becomes ``test`` and carries
window-level RUL labels reconstructed from the published final-RUL file
(RUL(t) = RUL_final + (last_cycle - t)).  ``--shift-subset`` provides a second
subset (another fault mode / operating condition) as the distribution-shift test.
"""
from __future__ import annotations

import argparse
import io
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

KEEP_SENSORS = [2, 3, 4, 7, 8, 9, 11, 12, 13, 14, 15, 17, 20, 21]
COLS = ["engine", "cycle"] + [f"set{i}" for i in (1, 2, 3)] + [f"m{i}" for i in range(1, 22)]


def _find_in_zip(z: zipfile.ZipFile, name: str, depth: int = 0) -> bytes | None:
    """Return the bytes of ``name`` from a zip, looking into nested zips (NASA wraps CMAPSSData.zip in a bundle)."""
    for n in z.namelist():
        if n == name or n.endswith("/" + name):
            return z.read(n)
    if depth < 2:
        for n in z.namelist():
            if n.lower().endswith(".zip"):
                with zipfile.ZipFile(io.BytesIO(z.read(n))) as inner:
                    hit = _find_in_zip(inner, name, depth + 1)
                if hit is not None:
                    return hit
    return None


def _read(src: Path, name: str) -> str:
    src = Path(src).expanduser()
    if src.is_file() and src.suffix == ".zip":
        with zipfile.ZipFile(src) as z:
            hit = _find_in_zip(z, name)
        if hit is None:
            raise FileNotFoundError(f"{name} not found in {src}")
        return hit.decode()
    if (src / name).exists():
        return (src / name).read_text()
    for z in sorted(src.glob("**/*.zip")):  # a folder that contains the downloaded zip
        with zipfile.ZipFile(z) as zf:
            hit = _find_in_zip(zf, name)
        if hit is not None:
            return hit.decode()
    raise FileNotFoundError(f"{name} not found under {src}")


def parse_cmapss_text(train_txt: str, test_txt: str, rul_txt: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    def table(txt):
        df = pd.read_csv(io.StringIO(txt), sep=r"\s+", header=None, names=COLS)
        df = df.rename(columns={"set1": "op1", "set2": "op2", "set3": "op3"})
        sens = {f"m{k}": f"s{j + 1}" for j, k in enumerate(KEEP_SENSORS)}
        return df[["engine", "cycle", "op1", "op2", "op3"] + list(sens)].rename(columns=sens)

    train, test = table(train_txt), table(test_txt)
    last = train.groupby("engine")["cycle"].transform("max")
    train["rul"] = last - train["cycle"]
    final = pd.read_csv(io.StringIO(rul_txt), header=None)[0].to_numpy()
    last_t = test.groupby("engine")["cycle"].transform("max")
    test["rul"] = test["engine"].map(dict(enumerate(final, start=1))) + (last_t - test["cycle"])
    return train, test


def convert_cmapss(src: Path, subset: str, shift_subset: str | None, out: Path, seed: int = 1) -> None:
    train, test = parse_cmapss_text(
        _read(src, f"train_{subset}.txt"), _read(src, f"test_{subset}.txt"), _read(src, f"RUL_{subset}.txt")
    )
    ids = np.array(sorted(train.engine.unique()))
    rng = np.random.default_rng(seed)
    val_ids = set(rng.choice(ids, size=max(1, int(0.2 * len(ids))), replace=False))
    offset = int(train.engine.max()) + 1000
    out.mkdir(parents=True, exist_ok=True)
    train[~train.engine.isin(val_ids)].to_csv(out / "train.csv", index=False)
    train[train.engine.isin(val_ids)].to_csv(out / "val.csv", index=False)
    test.assign(engine=test.engine + offset).to_csv(out / "test.csv", index=False)
    if shift_subset:
        _, shift = parse_cmapss_text(
            _read(src, f"train_{shift_subset}.txt"), _read(src, f"test_{shift_subset}.txt"), _read(src, f"RUL_{shift_subset}.txt")
        )
        shift.assign(engine=shift.engine + 2 * offset).to_csv(out / "test_shift.csv", index=False)
    else:
        test.assign(engine=test.engine + 2 * offset).to_csv(out / "test_shift.csv", index=False)
    (out / "meta.json").write_text(
        '{"synthetic": false, "source": "NASA C-MAPSS %s", "shift": "%s"}' % (subset, shift_subset or "none (copy of test)")
    )
    print(f"wrote {out}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("cmapss")
    c.add_argument("--src", required=True, type=Path)
    c.add_argument("--subset", default="FD001")
    c.add_argument("--shift-subset", default=None)
    c.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    if a.cmd == "cmapss":
        convert_cmapss(a.src, a.subset, a.shift_subset, a.out)


if __name__ == "__main__":
    main()
