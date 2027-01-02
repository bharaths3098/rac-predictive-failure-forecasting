"""Where does the time of the Python services go? In-process timing of the request path without the network:
the processing of one message (JSON parsing, window update, features, both model evaluations) in the reference and in
the tuned service, and the model evaluation alone. One process, one thread, median of repeated passes over the messages
of a synthetic engine; run on a quiet machine (the result is in microseconds of one logical CPU, not cycles).

    python bench/python_breakdown.py > results/python_breakdown.json
"""
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python_service"))
import numpy as np  # noqa: E402
import server as ref  # noqa: E402
import server_tuned as tuned  # noqa: E402

msgs = [l.strip().encode() for l in open(ROOT / "data/golden/messages.jsonl") if l.strip()]
# one asset only, cycles increasing, so that the window is full for most messages
first = [m for m in msgs if json.loads(m)["asset"] == json.loads(msgs[0])["asset"]]
export, clf, rul = ROOT / "models/export.json", ROOT / "models/xgb_clf.json", ROOT / "models/xgb_rul.json"


def per_message(svc, ingest):
    times = []
    for rep in range(30):
        svc.state.clear()
        t0 = time.perf_counter()
        for m in first:
            ingest(m)
        times.append((time.perf_counter() - t0) / len(first) * 1e6)
    return statistics.median(times[5:])


r = ref.Service(export, clf, rul)
t = tuned.FastService(export, clf, rul)
out = {"messages_per_pass": len(first),
       "reference_us_per_message": per_message(r, r.ingest), "tuned_us_per_message": per_message(t, t.ingest)}
x = np.random.default_rng(0).random((1, 87)).astype(np.float32)


def timeit(f, n=3000):
    f()
    t0 = time.perf_counter()
    for _ in range(n):
        f()
    return (time.perf_counter() - t0) / n * 1e6


out["models_reference_us"] = timeit(lambda: (r.clf.inplace_predict(x), r.rul.inplace_predict(x)))
out["models_tuned_us"] = timeit(lambda: t.both(x))
m = first[40]
out["json_loads_us"] = timeit(lambda: json.loads(m))
w = np.random.default_rng(1).random((30, 14))
out["window_statistics_us"] = timeit(lambda: (w.mean(0), np.sqrt(((w - w.mean(0)) ** 2).mean(0)), w.min(0), w.max(0)))
print(json.dumps(out, indent=1))
