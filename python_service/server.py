"""Python reference service (aiohttp + numpy + XGBoost) for the RAC benchmark.

Functionally identical to the Rust and Java services: parse JSON -> update the
asset window -> features -> risk + RUL -> JSON response.  This is the
"established stack" baseline of the study (single-threaded asyncio per process).

Scaling across cores uses one process per core on consecutive ports
(``--workers N``); the load generator shards assets over the ports, which is
equivalent to consistent-hash routing in front of the workers (assets keep their
window state in the worker that owns them).
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

# One thread per process: the services are scaled by processes, and OpenMP/BLAS
# thread pools would otherwise spin and oversubscribe the CPU budget.
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_v] = "1"

import numpy as np
import xgboost as xgb
from aiohttp import web

ROOT = Path(__file__).resolve().parent.parent
N_STATS = 6


class Service:
    def __init__(self, export_path: Path, clf_path: Path, rul_path: Path):
        meta = json.loads(export_path.read_text())
        self.window = meta["window"]
        self.ns = meta["n_sensors"]
        self.nop = meta["n_ops"]
        self.warn = meta["warn_threshold"]
        self.crit = meta["critical_threshold"]
        self.rul_cap = meta["rul_cap"]
        self.clf = xgb.Booster(model_file=str(clf_path))
        self.rul = xgb.Booster(model_file=str(rul_path))
        for b in (self.clf, self.rul):
            b.set_param({"nthread": 1})
        t = np.arange(self.window, dtype=np.float64)
        self.tc = t - t.mean()
        self.stt = float((self.tc**2).sum())
        self.state: dict[str, dict] = {}
        self.ok = 0
        self.bad = 0

    def ingest(self, raw: bytes) -> tuple[int, bytes]:
        try:
            m = json.loads(raw)
            asset, cycle, op, s = m["asset"], int(m["cycle"]), m["op"], m["s"]
            if len(s) != self.ns or len(op) != self.nop:
                raise ValueError("bad shape")
        except Exception as e:  # malformed payload -> 400
            self.bad += 1
            return 400, json.dumps({"error": str(e)[:80]}).encode()
        st = self.state.get(asset)
        if st is None:
            st = self.state[asset] = {"buf": np.zeros((self.window, self.ns)), "n": 0, "cycle": 0, "op": None}
        if cycle <= st["cycle"]:
            st["n"] = 0
        st["cycle"] = cycle
        buf = st["buf"]
        buf[:-1] = buf[1:]
        buf[-1] = s
        st["op"] = op
        st["n"] = min(st["n"] + 1, self.window)
        if st["n"] < self.window:
            out = {"asset": asset, "cycle": cycle, "ready": False, "risk": 0.0, "rul": 0.0, "alert": "none"}
        else:
            mean = buf.mean(axis=0)
            dev = buf - mean
            feats = np.empty(self.ns * N_STATS + self.nop, dtype=np.float32)
            f = feats[: self.ns * N_STATS].reshape(self.ns, N_STATS)
            f[:, 0] = buf[-1]
            f[:, 1] = mean
            f[:, 2] = np.sqrt((dev * dev).mean(axis=0))
            f[:, 3] = buf.min(axis=0)
            f[:, 4] = buf.max(axis=0)
            f[:, 5] = (self.tc @ dev) / self.stt
            feats[self.ns * N_STATS :] = op
            x = feats.reshape(1, -1)
            risk = float(self.clf.inplace_predict(x)[0])
            rul = float(min(max(float(self.rul.inplace_predict(x)[0]), 0.0), self.rul_cap))
            alert = "critical" if risk >= self.crit else ("warn" if risk >= self.warn else "none")
            out = {"asset": asset, "cycle": cycle, "ready": True, "risk": risk, "rul": rul, "alert": alert}
        self.ok += 1
        return 200, json.dumps(out, separators=(",", ":")).encode()


def make_app(svc: Service) -> web.Application:
    async def ingest(request: web.Request) -> web.Response:
        status, body = svc.ingest(await request.read())
        return web.Response(status=status, body=body, content_type="application/json")

    async def health(_):
        return web.json_response({"status": "ok", "assets": len(svc.state)})

    async def metrics(_):
        rss = 0.0
        try:
            for line in open("/proc/self/status"):
                if line.startswith("VmRSS:"):
                    rss = int(line.split()[1]) / 1024
        except OSError:
            pass
        txt = (f'rac_ingest_total{{status="ok"}} {svc.ok}\nrac_ingest_total{{status="bad_request"}} {svc.bad}\n'
               f"rac_assets {len(svc.state)}\nrac_process_resident_memory_mb {rss:.2f}\n")
        return web.Response(text=txt, content_type="text/plain")

    app = web.Application(client_max_size=1 << 20)
    app.add_routes([web.post("/v1/ingest", ingest), web.get("/health", health), web.get("/metrics", metrics)])
    return app


def serve(args) -> None:
    svc = Service(Path(args.model), Path(args.clf), Path(args.rul))
    host, port = args.bind.rsplit(":", 1)
    web.run_app(make_app(svc), host=host, port=int(port), print=None, access_log=None, backlog=2048)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bind", default="127.0.0.1:8081")
    ap.add_argument("--workers", type=int, default=1, help="processes on consecutive ports")
    ap.add_argument("--model", default=str(ROOT / "models/export.json"))
    ap.add_argument("--clf", default=str(ROOT / "models/xgb_clf.json"))
    ap.add_argument("--rul", default=str(ROOT / "models/xgb_rul.json"))
    ap.add_argument("--child", action="store_true")
    args = ap.parse_args()
    if args.workers == 1 or args.child:
        serve(args)
        return
    host, port = args.bind.rsplit(":", 1)
    procs = []
    for i in range(args.workers):
        cmd = [sys.executable, __file__, "--child", "--bind", f"{host}:{int(port) + i}",
               "--model", args.model, "--clf", args.clf, "--rul", args.rul]
        procs.append(subprocess.Popen(cmd))
    print(f"python workers on ports {port}..{int(port) + args.workers - 1}", file=sys.stderr, flush=True)

    def stop(*_):
        for p in procs:
            p.terminate()
        sys.exit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while True:
        time.sleep(1)
        if any(p.poll() is not None for p in procs):
            stop()


if __name__ == "__main__":
    main()
