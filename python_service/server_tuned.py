"""Tuned Python service for the RAC benchmark ("python-tuned" in the manuscript).

The reference Python service (server.py) is a conventional aiohttp application: it is what most teams would
write first. This variant removes the overhead that a Python engineer would remove before giving up on the
language, using only the packages the reference service already depends on (numpy, XGBoost, the standard library):

  * the HTTP layer is a minimal asyncio protocol instead of aiohttp's request/response objects and router;
  * the response is assembled from a template instead of json.dumps of a dict;
  * each asset keeps a ring buffer that is written twice, so the window is a contiguous view and is never shifted;
  * the feature vector and the temporaries of the feature computation are preallocated (one request is processed
    at a time per process, so they can be shared);
  * both tree ensembles are evaluated in one vectorised NumPy traversal of the exported trees (leaves point to
    themselves, so no branching is needed), which removes the per-call overhead of two XGBoost predictor calls;
  * everything else is unchanged: the same JSON parsing, the same features in the same order and floating-point
    operations, and one process per CPU on consecutive ports.

The model output is identical to that of the reference service (checked with bench/conformance.py).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_v] = "1"

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
N_STATS = 6


class VecTrees:
    """Two tree ensembles (classifier, regressor) evaluated together on one feature vector with XGBoost semantics
    (float32 inputs, a sample goes left when x < threshold), as in the exported-tree evaluators of the Rust and Java services."""

    def __init__(self, clf: dict, rul: dict):
        feat, thr, child, val, roots, self.bases, self.counts = [], [], [], [], [], [], []
        off = 0
        for ens in (clf, rul):
            roots_e = []
            for t in ens["trees"]:
                n = len(t["f"])
                f = np.array(t["f"], dtype=np.int64)
                l = np.array(t["l"], dtype=np.int64)
                r = np.array(t["r"], dtype=np.int64)
                leaf = f < 0
                idx = np.arange(n, dtype=np.int64)
                l = np.where(leaf, idx, l) + off  # a leaf points to itself, so further levels leave the node unchanged
                r = np.where(leaf, idx, r) + off
                feat.append(np.where(leaf, 0, f))
                thr.append(np.where(leaf, np.inf, np.array(t["t"], dtype=np.float64)))
                ch = np.empty(2 * n, dtype=np.int64)
                ch[0::2], ch[1::2] = r, l  # index 2*node + (x < t): 0 -> right, 1 -> left
                child.append(ch)
                val.append(np.array(t["v"], dtype=np.float64))
                roots_e.append(off)
                off += n
            roots.append(np.array(roots_e, dtype=np.int64))
            self.counts.append(len(roots_e))
            self.bases.append(float(ens["base_margin"]))
        # global layout: child[2*node + lt], nodes numbered over both ensembles
        self.feat = np.concatenate(feat)
        self.thr = np.concatenate(thr)
        self.val = np.concatenate(val)
        ch_all = np.empty(2 * len(self.feat), dtype=np.int64)
        pos = 0
        for ch in child:
            ch_all[2 * pos:2 * pos + len(ch)] = ch
            pos += len(ch) // 2
        self.child = ch_all
        self.roots = np.concatenate(roots)
        self.depth = max(_depth(t) for ens in (clf, rul) for t in ens["trees"])
        self.nc = self.counts[0]
        self.logistic = clf["objective"] == "binary:logistic"

    def __call__(self, x32: np.ndarray) -> tuple[float, float]:
        x = x32.astype(np.float64).ravel()
        node = self.roots
        feat, thr, child = self.feat, self.thr, self.child
        for _ in range(self.depth):
            node = child[2 * node + (x[feat[node]] < thr[node])]
        v = self.val[node]
        nc = self.nc
        mc = self.bases[0] + float(v[:nc].sum())
        mr = self.bases[1] + float(v[nc:].sum())
        return (1.0 / (1.0 + math.exp(-mc)) if self.logistic else mc), mr


def _depth(t: dict) -> int:
    f, l, r = t["f"], t["l"], t["r"]
    best, stack = 0, [(0, 0)]
    while stack:
        n, d = stack.pop()
        if f[n] < 0:
            best = max(best, d)
        else:
            stack.append((l[n], d + 1))
            stack.append((r[n], d + 1))
    return best


class FastService:
    def __init__(self, export_path: Path, clf_path: Path, rul_path: Path):
        meta = json.loads(export_path.read_text())
        self.meta = {k: meta.get(k) for k in ("synthetic", "dataset", "window", "horizon_cycles", "warn_threshold", "critical_threshold", "rul_cap")}
        self.n_trees = (len(meta["classifier"]["trees"]), len(meta["rul"]["trees"]))
        self.w = meta["window"]
        self.ns = meta["n_sensors"]
        self.nop = meta["n_ops"]
        self.warn = meta["warn_threshold"]
        self.crit = meta["critical_threshold"]
        self.rul_cap = meta["rul_cap"]
        if meta["classifier"].get("layers"):
            from mlp import MlpNet
            self.pred_risk, self.pred_rul = MlpNet(meta["classifier"]), MlpNet(meta["rul"])
            self.both = None
        else:
            self.both = VecTrees(meta["classifier"], meta["rul"])
        t = np.arange(self.w, dtype=np.float64)
        self.tc = t - t.mean()
        self.stt = float((self.tc ** 2).sum())
        self.state: dict[str, list] = {}
        self.ok = 0
        self.bad = 0
        nf = self.ns * N_STATS + self.nop
        self.feats = np.empty(nf, dtype=np.float32)
        self.f = self.feats[: self.ns * N_STATS].reshape(self.ns, N_STATS)
        self.x = self.feats.reshape(1, -1)
        self.dev = np.empty((self.w, self.ns))

    def ingest(self, raw: bytes) -> tuple[int, bytes]:
        try:
            m = json.loads(raw)
            asset, cycle, op, s = m["asset"], int(m["cycle"]), m["op"], m["s"]
            if len(s) != self.ns or len(op) != self.nop:
                raise ValueError("bad shape")
        except Exception as e:
            self.bad += 1
            return 400, json.dumps({"error": str(e)[:80]}).encode()
        w = self.w
        st = self.state.get(asset)
        if st is None:
            # [ring buffer (2w rows), write position, rows seen, last cycle]
            st = self.state[asset] = [np.zeros((2 * w, self.ns)), 0, 0, 0]
        if cycle <= st[3]:
            st[2] = 0
        st[3] = cycle
        buf, pos = st[0], st[1]
        buf[pos] = s
        buf[pos + w] = s
        pos += 1
        if pos == w:
            pos = 0
        st[1] = pos
        n = st[2] + 1
        if n > w:
            n = w
        st[2] = n
        self.ok += 1
        a = json.dumps(asset)
        if n < w:
            return 200, ('{"asset":%s,"cycle":%d,"ready":false,"risk":0.0,"rul":0.0,"alert":"none"}' % (a, cycle)).encode()
        win = buf[pos:pos + w]  # oldest row first, as the reference service's shifted buffer
        mean = win.mean(axis=0)
        dev = self.dev
        np.subtract(win, mean, out=dev)
        f = self.f
        f[:, 0] = win[-1]
        f[:, 1] = mean
        f[:, 2] = np.sqrt((dev * dev).mean(axis=0))
        f[:, 3] = win.min(axis=0)
        f[:, 4] = win.max(axis=0)
        f[:, 5] = (self.tc @ dev) / self.stt
        self.feats[self.ns * N_STATS:] = op
        x = self.x
        if self.both is not None:
            risk, rv = self.both(x)
        else:
            risk, rv = self.pred_risk(x), self.pred_rul(x)
        rul = float(min(max(rv, 0.0), self.rul_cap))
        alert = "critical" if risk >= self.crit else ("warn" if risk >= self.warn else "none")
        return 200, ('{"asset":%s,"cycle":%d,"ready":true,"risk":%r,"rul":%r,"alert":"%s"}' % (a, cycle, risk, rul, alert)).encode()


def _rss_mb() -> float:
    try:
        for line in open("/proc/self/status"):
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
    except OSError:
        pass
    return 0.0


_STATUS = {200: b"200 OK", 400: b"400 Bad Request", 404: b"404 Not Found"}


def _response(status: int, body: bytes, ctype: bytes = b"application/json") -> bytes:
    return b"HTTP/1.1 " + _STATUS[status] + b"\r\nContent-Type: " + ctype + b"\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body


class Http(asyncio.Protocol):
    """Minimal HTTP/1.1 server: keep-alive, Content-Length bodies, pipelined requests."""

    svc: FastService

    def connection_made(self, transport):
        self.tr = transport
        self.buf = b""

    def data_received(self, data: bytes):
        self.buf = self.buf + data if self.buf else data
        while True:
            end = self.buf.find(b"\r\n\r\n")
            if end < 0:
                return
            head = self.buf[:end]
            lines = head.split(b"\r\n")
            try:
                method, path, _ = lines[0].split(b" ", 2)
            except ValueError:
                self.tr.close()
                return
            n = 0
            for h in lines[1:]:
                if h[:15].lower() == b"content-length:":
                    n = int(h[15:])
                    break
            total = end + 4 + n
            if len(self.buf) < total:
                return
            body = self.buf[end + 4:total]
            self.buf = self.buf[total:]
            self.tr.write(self.handle(method, path, body))

    def handle(self, method: bytes, path: bytes, body: bytes) -> bytes:
        svc = self.svc
        if path == b"/v1/ingest" and method == b"POST":
            status, out = svc.ingest(body)
            return _response(status, out)
        if path == b"/health":
            return _response(200, json.dumps({"status": "ok", "assets": len(svc.state), "demo": False}).encode())
        if path == b"/metrics":
            txt = (f'rac_ingest_total{{status="ok"}} {svc.ok}\nrac_ingest_total{{status="bad_request"}} {svc.bad}\n'
                   f"rac_assets {len(svc.state)}\nrac_process_resident_memory_mb {_rss_mb():.2f}\n")
            return _response(200, txt.encode(), b"text/plain")
        if path == b"/v1/model":
            m = dict(svc.meta)
            m.update({"runtime": "python-tuned", "n_features": svc.ns * N_STATS + svc.nop, "classifier": {"trees": svc.n_trees[0]}, "rul": {"trees": svc.n_trees[1]}})
            return _response(200, json.dumps(m).encode())
        if path == b"/v1/reset" and method == b"POST":
            svc.state.clear()
            return _response(200, b'{"status":"reset"}')
        return _response(404, b'{"error":"not found"}')


def serve(args) -> None:
    svc = FastService(Path(args.model), Path(args.clf), Path(args.rul))
    Http.svc = svc
    host, port = args.bind.rsplit(":", 1)
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    server = loop.run_until_complete(loop.create_server(Http, host, int(port), backlog=2048, reuse_address=True))
    try:
        loop.run_forever()
    finally:
        server.close()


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
        cmd = [sys.executable, __file__, "--child", "--bind", f"{host}:{int(port) + i}", "--model", args.model, "--clf", args.clf, "--rul", args.rul]
        procs.append(subprocess.Popen(cmd))
    print(f"python-tuned workers on ports {port}..{int(port) + args.workers - 1}", file=sys.stderr, flush=True)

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
