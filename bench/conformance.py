"""Cross-language conformance check.

Replays the golden telemetry trace (data/golden/messages.jsonl) against a running
service and compares risk / RUL with the reference values computed in Python
(data/golden/expected.json).  Used for the Rust, Python and Java services: the
benchmark is only meaningful if all of them compute the same function.

    python bench/conformance.py --url http://127.0.0.1:8080
"""
import argparse
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def post(url, body):
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8080")
    ap.add_argument("--tol-risk", type=float, default=2e-5)
    ap.add_argument("--tol-rul", type=float, default=2e-3)
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--golden", default=str(ROOT / "data/golden"), help="directory with messages.jsonl and expected.json")
    a = ap.parse_args()
    msgs = [l.strip() for l in open(Path(a.golden) / "messages.jsonl") if l.strip()]
    exp = json.loads((Path(a.golden) / "expected.json").read_text())
    assert len(msgs) == len(exp)
    worst_risk = worst_rul = 0.0
    bad = 0
    n_ready = 0
    for line, e in zip(msgs, exp):
        r = post(a.url + "/v1/ingest", line.encode())
        if r["ready"] != e["ready"]:
            bad += 1
            print("ready mismatch", r, e)
            continue
        if e["ready"]:
            n_ready += 1
            dr, du = abs(r["risk"] - e["risk"]), abs(r["rul"] - e["rul"])
            worst_risk, worst_rul = max(worst_risk, dr), max(worst_rul, du)
            if dr > a.tol_risk or du > a.tol_rul:
                bad += 1
                if bad < 5:
                    print("mismatch", r, e)
    # malformed payloads must be rejected with 400, not crash the service
    for payload in (b"{not json", b'{"asset":"x","cycle":1,"op":[1],"s":[1]}'):
        try:
            post(a.url + "/v1/ingest", payload)
            print("expected HTTP 400 for", payload)
            bad += 1
        except urllib.error.HTTPError as ex:
            if ex.code != 400:
                print("expected 400, got", ex.code)
                bad += 1
    status = "PASS" if bad == 0 else "FAIL"
    if not a.quiet or bad:
        print(f"{status}: {len(msgs)} messages ({n_ready} predictions) | max|d risk|={worst_risk:.2e} max|d rul|={worst_rul:.2e} | violations={bad}")
    sys.exit(0 if bad == 0 else 1)


if __name__ == "__main__":
    main()
