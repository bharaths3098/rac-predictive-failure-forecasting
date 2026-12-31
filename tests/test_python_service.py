"""The Python reference service must reproduce the golden trace (same check as bench/conformance.py,
but in-process so that it runs in CI without opening sockets)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python_service"))

import pytest  # noqa: E402

pytest.importorskip("xgboost")
pytest.importorskip("aiohttp")
from server import Service  # noqa: E402


def test_python_service_matches_golden_trace():
    svc = Service(ROOT / "models/export.json", ROOT / "models/xgb_clf.json", ROOT / "models/xgb_rul.json")
    msgs = [l for l in (ROOT / "data/golden/messages.jsonl").read_text().splitlines() if l.strip()]
    exp = json.loads((ROOT / "data/golden/expected.json").read_text())
    worst = 0.0
    for line, e in zip(msgs, exp):
        status, body = svc.ingest(line.encode())
        assert status == 200
        r = json.loads(body)
        assert r["ready"] == e["ready"]
        if e["ready"]:
            worst = max(worst, abs(r["risk"] - e["risk"]))
            assert abs(r["rul"] - e["rul"]) < 2e-3
    assert worst < 2e-5


def test_python_service_rejects_malformed_payloads():
    svc = Service(ROOT / "models/export.json", ROOT / "models/xgb_clf.json", ROOT / "models/xgb_rul.json")
    assert svc.ingest(b"{oops")[0] == 400
    assert svc.ingest(b'{"asset":"x","cycle":1,"op":[1],"s":[1]}')[0] == 400
