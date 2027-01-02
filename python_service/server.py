"""Python reference service (aiohttp + numpy + XGBoost) for the RAC benchmark.

Without --demo it does exactly the benchmarked work; with --demo it also serves the dashboard API of stacks/CONTRACT.md.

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
import asyncio
import collections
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
sys.path.insert(0, str(Path(__file__).resolve().parent))
N_STATS = 6


class Service:
    def __init__(self, export_path: Path, clf_path: Path, rul_path: Path):
        meta = json.loads(export_path.read_text())
        self.meta = {k: meta.get(k) for k in ("synthetic", "dataset", "window", "horizon_cycles", "warn_threshold", "critical_threshold", "rul_cap")}
        self.n_trees = (len(meta["classifier"]["trees"]), len(meta["rul"]["trees"]))
        self.on_update = None
        self.window = meta["window"]
        self.ns = meta["n_sensors"]
        self.nop = meta["n_ops"]
        self.warn = meta["warn_threshold"]
        self.crit = meta["critical_threshold"]
        self.rul_cap = meta["rul_cap"]
        if meta["classifier"].get("layers"):  # second model family: dense networks stored in the export itself
            from mlp import MlpNet
            self.pred_risk, self.pred_rul = MlpNet(meta["classifier"]), MlpNet(meta["rul"])
        else:
            self.clf = xgb.Booster(model_file=str(clf_path))
            self.rul = xgb.Booster(model_file=str(rul_path))
            for b in (self.clf, self.rul):
                b.set_param({"nthread": 1})
            self.pred_risk = lambda x: float(self.clf.inplace_predict(x)[0])
            self.pred_rul = lambda x: float(self.rul.inplace_predict(x)[0])
        t = np.arange(self.window, dtype=np.float64)
        self.tc = t - t.mean()
        self.stt = float((self.tc**2).sum())
        self.state: dict[str, dict] = {}
        self.ok = 0
        self.bad = 0

    def ingest(self, raw: bytes, t_in_ms: float = 0.0) -> tuple[int, bytes]:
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
            risk = self.pred_risk(x)
            rul = float(min(max(self.pred_rul(x), 0.0), self.rul_cap))
            alert = "critical" if risk >= self.crit else ("warn" if risk >= self.warn else "none")
            out = {"asset": asset, "cycle": cycle, "ready": True, "risk": risk, "rul": rul, "alert": alert}
        self.ok += 1
        if self.on_update is not None:
            self.on_update(out, t_in_ms)
        return 200, json.dumps(out, separators=(",", ":")).encode()


def _cpu_seconds() -> float:
    try:
        f = open("/proc/self/stat").read()
        rest = f[f.rindex(")") + 2:].split()
        return (int(rest[11]) + int(rest[12])) / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError):
        return 0.0


def _rss_mb() -> float:
    try:
        for line in open("/proc/self/status"):
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
    except OSError:
        pass
    return 0.0


class Demo:
    """Dashboard state of the contract in stacks/CONTRACT.md: fleet, history, per-second stats, SSE streams."""

    def __init__(self, svc: Service):
        self.svc = svc
        self.fleet: dict[str, dict] = {}
        self.history: dict[str, collections.deque] = {}
        self.stats: collections.deque = collections.deque(maxlen=600)
        self.pending: list[dict] = []
        self.lat_us: list[float] = []
        self.stream_clients: set[asyncio.Queue] = set()
        self.event_clients: set[asyncio.Queue] = set()
        self._ok0 = self._bad0 = 0
        svc.on_update = self.record

    def record(self, out: dict, t_in_ms: float) -> None:
        a = out["asset"]
        self.fleet[a] = out
        upd = dict(out)
        upd["ingest_ms"] = t_in_ms
        if self.stream_clients:
            self.pending.append(upd)
        if out["ready"]:
            h = self.history.setdefault(a, collections.deque(maxlen=600))
            if h and out["cycle"] <= h[-1]["cycle"]:
                h.clear()  # new run of the asset
            prev = h[-1]["risk"] >= self.svc.warn if h else False
            h.append({"cycle": out["cycle"], "risk": out["risk"], "rul": out["rul"]})
            now = out["alert"] != "none"
            if now != prev and self.event_clients:
                ev = json.dumps({"type": "alert" if now else "clear", "asset": a, "cycle": out["cycle"], "risk": out["risk"], "rul": out["rul"], "level": out["alert"]})
                for q in list(self.event_clients):
                    q.put_nowait(f"data: {ev}\n\n".encode()) if not q.full() else None

    async def flush_loop(self):
        while True:
            await asyncio.sleep(0.1)
            if not self.pending or not self.stream_clients:
                self.pending.clear()
                continue
            batch, self.pending = self.pending, []
            body = f'data: {{"t":{time.time() * 1000:.3f},"updates":{json.dumps(batch, separators=(",", ":"))}}}\n\n'.encode()
            for q in list(self.stream_clients):
                if not q.full():
                    q.put_nowait(body)

    async def stats_loop(self):
        while True:
            await asyncio.sleep(1.0)
            lat = sorted(self.lat_us)
            self.lat_us = []
            ok, bad = self.svc.ok, self.svc.bad
            self.stats.append({"t": int(time.time()), "rps": float(ok - self._ok0), "errors": bad - self._bad0,
                               "p50_us": lat[len(lat) // 2] if lat else 0.0, "p99_us": lat[min(len(lat) - 1, int(len(lat) * 0.99))] if lat else 0.0,
                               "rss_mb": _rss_mb(), "cpu_s": _cpu_seconds(), "assets": len(self.svc.state)})
            self._ok0, self._bad0 = ok, bad


@web.middleware
async def cors(request, handler):
    resp = await handler(request)
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp


def make_app(svc: Service, demo: "Demo | None" = None, static_dir: str | None = None) -> web.Application:
    async def ingest(request: web.Request) -> web.Response:
        raw = await request.read()
        t_in = time.time() * 1000
        if demo is not None:
            t0 = time.perf_counter()
            status, body = svc.ingest(raw, t_in)
            demo.lat_us.append((time.perf_counter() - t0) * 1e6)
        else:
            status, body = svc.ingest(raw)
        return web.Response(status=status, body=body, content_type="application/json")

    async def health(_):
        return web.json_response({"status": "ok", "assets": len(svc.state), "demo": demo is not None})

    async def metrics(_):
        rss = _rss_mb()
        txt = (f'rac_ingest_total{{status="ok"}} {svc.ok}\nrac_ingest_total{{status="bad_request"}} {svc.bad}\n'
               f"rac_assets {len(svc.state)}\nrac_process_resident_memory_mb {rss:.2f}\n")
        return web.Response(text=txt, content_type="text/plain")

    async def model(_):
        m = dict(svc.meta)
        m.update({"runtime": "python", "n_features": svc.ns * N_STATS + svc.nop, "classifier": {"trees": svc.n_trees[0]}, "rul": {"trees": svc.n_trees[1]}})
        return web.json_response(m)

    async def fleet(_):
        return web.json_response(sorted(demo.fleet.values(), key=lambda p: p["asset"]))

    async def history(request):
        h = demo.history.get(request.match_info["id"])
        return web.json_response(list(h)) if h is not None else web.json_response({"error": "unknown asset"}, status=404)

    async def stats(_):
        return web.json_response(list(demo.stats))

    async def sse(request, clients):
        resp = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache", "Access-Control-Allow-Origin": "*"})
        await resp.prepare(request)
        q: asyncio.Queue = asyncio.Queue(maxsize=256)
        clients.add(q)
        try:
            while True:
                await resp.write(await q.get())
        except (ConnectionResetError, asyncio.CancelledError):
            pass
        finally:
            clients.discard(q)
        return resp

    async def reset(_):
        svc.state.clear()
        if demo:
            demo.fleet.clear(); demo.history.clear()
        return web.json_response({"status": "reset"})

    async def index(_):
        return web.FileResponse(Path(static_dir) / "index.html")

    async def start_tasks(app):
        tasks = [asyncio.create_task(demo.stats_loop()), asyncio.create_task(demo.flush_loop())] if demo else []
        yield
        for t in tasks:
            t.cancel()

    app = web.Application(client_max_size=1 << 20, middlewares=[cors])
    app.add_routes([web.post("/v1/ingest", ingest), web.get("/health", health), web.get("/metrics", metrics), web.get("/v1/model", model),
                    web.post("/v1/reset", reset)])
    if demo is not None:
        async def stream_h(r):
            return await sse(r, demo.stream_clients)

        async def events_h(r):
            return await sse(r, demo.event_clients)

        app.add_routes([web.get("/v1/fleet", fleet), web.get("/v1/assets/{id}/history", history), web.get("/v1/stats", stats),
                        web.get("/v1/stream", stream_h), web.get("/v1/events", events_h)])
        app.cleanup_ctx.append(start_tasks)
    if static_dir:
        app.router.add_get("/", index)
        app.router.add_static("/", static_dir, follow_symlinks=False)
    return app


def serve(args) -> None:
    svc = Service(Path(args.model), Path(args.clf), Path(args.rul))
    host, port = args.bind.rsplit(":", 1)
    demo = Demo(svc) if args.demo else None
    web.run_app(make_app(svc, demo, args.static_dir), host=host, port=int(port), print=None, access_log=None, backlog=2048)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bind", default="127.0.0.1:8081")
    ap.add_argument("--workers", type=int, default=1, help="processes on consecutive ports")
    ap.add_argument("--model", default=str(ROOT / "models/export.json"))
    ap.add_argument("--clf", default=str(ROOT / "models/xgb_clf.json"))
    ap.add_argument("--rul", default=str(ROOT / "models/xgb_rul.json"))
    ap.add_argument("--child", action="store_true")
    ap.add_argument("--demo", action="store_true", help="keep fleet, history, stats and SSE streams for the dashboard (single process)")
    ap.add_argument("--static-dir", default=None, help="serve a built frontend from this directory")
    args = ap.parse_args()
    if args.workers == 1 or args.child:
        serve(args)
        return
    if args.demo:
        raise SystemExit("--demo needs a single process (--workers 1)")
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
