import io
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ml"))

import features as F  # noqa: E402
import real_data  # noqa: E402
import synth  # noqa: E402


def test_generator_is_deterministic_and_labels_are_consistent():
    spec = synth.make_fleet_spec(5)
    a = synth.make_split(spec, 1, 3, 1)
    b = synth.make_split(spec, 1, 3, 1)
    pd.testing.assert_frame_equal(a, b)
    for _, g in a.groupby("engine"):
        assert g["rul"].iloc[-1] == 0 and g["rul"].is_monotonic_decreasing
        assert g["health"].iloc[-1] == pytest.approx(1.0)


def test_vectorised_features_match_single_window():
    spec = synth.make_fleet_spec(3)
    df = synth.make_split(spec, 2, 1, 1)
    s = df[synth.SENSOR_NAMES].to_numpy()
    o = df[synth.OP_NAMES].to_numpy()
    vec = F.engine_features(s, o)
    for i in (0, 10, len(vec) - 1):
        one = F.window_features(s[i : i + F.WINDOW], o[i + F.WINDOW - 1])
        np.testing.assert_allclose(vec[i], one, rtol=1e-10, atol=1e-10)
    assert vec.shape[1] == F.N_FEATURES == len(F.FEATURE_NAMES)


def test_slope_of_a_ramp_is_the_ramp_rate():
    t = np.arange(F.WINDOW, dtype=float)
    win = np.stack([0.5 * t] * synth.N_SENSORS, axis=1)
    f = F.window_features(win, np.zeros(3)).reshape(-1)[: synth.N_SENSORS * F.N_STATS].reshape(synth.N_SENSORS, F.N_STATS)
    np.testing.assert_allclose(f[:, 5], 0.5)
    np.testing.assert_allclose(f[:, 0], win[-1])


def test_golden_files_are_consistent():
    msgs = (ROOT / "data/golden/messages.jsonl").read_text().strip().splitlines()
    exp = json.loads((ROOT / "data/golden/expected.json").read_text())
    assert len(msgs) == len(exp)
    first = json.loads(msgs[0])
    assert len(first["s"]) == synth.N_SENSORS and len(first["op"]) == synth.N_OPS
    assert exp[0]["ready"] is False and exp[F.WINDOW - 1]["ready"] is True


def test_exported_trees_match_native_xgboost():
    import xgboost as xgb
    sys.path.insert(0, str(ROOT / "ml"))
    import train as T

    rng = np.random.default_rng(0)
    X = rng.normal(size=(400, 6))
    y = (X[:, 0] + 0.5 * X[:, 1] > 0).astype(int)
    m = xgb.XGBClassifier(n_estimators=20, max_depth=3, random_state=0).fit(X, y)
    exp = T.export_trees(m.get_booster(), "binary:logistic")
    ref = T.sigmoid(T.eval_export(exp, X))
    np.testing.assert_allclose(ref, m.predict_proba(X)[:, 1], atol=1e-5)


def test_cmapss_parser_roundtrip():
    # two tiny engines in the official whitespace-separated layout (26 columns)
    def line(u, c, v):
        return " ".join([str(u), str(c)] + ["0.5", "0.6", "100.0"] + [f"{v + k * 0.01:.3f}" for k in range(21)])

    train = "\n".join(line(u, c, 10 + c) for u in (1, 2) for c in range(1, 6 + u))
    test = "\n".join(line(1, c, 20) for c in range(1, 5))
    tr, te = real_data.parse_cmapss_text(train, test, "7\n")
    assert list(tr.columns[:5]) == ["engine", "cycle", "op1", "op2", "op3"] and tr.shape[1] == 5 + 14 + 1
    assert tr[tr.engine == 1]["rul"].iloc[-1] == 0
    # test RUL reconstructed from the final-RUL file: RUL(t) = 7 + (4 - t)
    assert te["rul"].tolist() == [10, 9, 8, 7]


def test_cmapss_reader_finds_files_in_nested_zip(tmp_path):
    import zipfile

    inner = tmp_path / "CMAPSSData.zip"
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("train_FD001.txt", "1 1 0 0 100 " + " ".join(["1.0"] * 21) + "\n")
    outer = tmp_path / "bundle.zip"
    with zipfile.ZipFile(outer, "w") as z:
        z.write(inner, "6. Turbofan/CMAPSSData.zip")
    assert real_data._read(outer, "train_FD001.txt").startswith("1 1 0 0 100")
    assert real_data._read(tmp_path, "train_FD001.txt").startswith("1 1 0 0 100")  # folder containing zips
    with pytest.raises(FileNotFoundError):
        real_data._read(outer, "missing.txt")
