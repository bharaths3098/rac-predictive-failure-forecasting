"""Controlled measurement of the five stacks (backend + frontend), one stack at a time.

    python stacks/measure.py --reps 5 --loads low high

For every (stack, load, repetition): start a fresh backend (pinned CPUs, --demo, serving its frontend), start the load generator
(same message trace and seed for every stack), open the frontend in one headless Firefox session, discard a warm-up, observe a window,
and collect the in-page metrics (telemetry -> pixels, render time, fps), the browser's CPU use, the page-load timing and the backend's
own per-second statistics.  Results: results/stacks/raw/<stack>_<load>_r<rep>.json
"""
import argparse
import json
import os
import random
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "results" / "stacks" / "raw"
TARGET = Path(os.environ.get("CARGO_TARGET_DIR", Path.home() / ".cache/rac-target")) / "release"
PY = os.environ.get("RAC_PYTHON", sys.executable)
SERVER_CPUS, BROWSER_CPUS, LOADGEN_CPUS = "0,4", "1,5,2,6", "3,7"
FRONT = {"svelte": ROOT / "stacks/svelte/dist", "react": ROOT / "stacks/react/dist", "angular": ROOT / "stacks/angular/dist/browser"}
STACKS = {"rust-svelte": ("rust", "svelte"), "python-react": ("python", "react"), "python-angular": ("python", "angular"),
          "java-react": ("java", "react"), "java-angular": ("java", "angular")}
LOADS = {"low": {"assets": 100, "cycle": 1.0}, "high": {"assets": 400, "cycle": 0.2}}  # 100 and 2000 messages/s
PORT = 9301
CLK = os.sysconf("SC_CLK_TCK")


def backend_cmd(kind, port, static):
    m = str(ROOT / "models/export.json")
    if kind == "rust":
        return [str(TARGET / "rac-server"), "--model", m, "--bind", f"127.0.0.1:{port}", "--workers", "2", "--demo", "--static-dir", str(static)]
    if kind == "python":
        return [PY, str(ROOT / "python_service/server.py"), "--bind", f"127.0.0.1:{port}", "--demo", "--static-dir", str(static)]
    return ["java", "-Xms256m", "-Xmx1g", "-XX:+UseG1GC", "-XX:ActiveProcessorCount=2", "-jar", str(ROOT / "java_service/target/rac-java.jar"),
            "--bind", f"127.0.0.1:{port}", "--workers", "2", "--model", m, "--demo", "--static-dir", str(static)]


def wait_health(port, timeout=40):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1).read()
            return time.time() - t0
        except Exception:
            time.sleep(0.1)
    raise RuntimeError("backend did not start")


def descendants(root_pid):
    kids = {}
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                st = open(f"/proc/{d}/stat").read()
                kids.setdefault(int(st[st.rindex(")") + 2:].split()[1]), []).append(int(d))
            except OSError:
                pass
    out, todo = [], [root_pid]
    while todo:
        p = todo.pop()
        out.append(p)
        todo += kids.get(p, [])
    return out


def cpu_of(pids):
    tot = 0.0
    for p in pids:
        try:
            st = open(f"/proc/{p}/stat").read()
            f = st[st.rindex(")") + 2:].split()
            tot += (int(f[11]) + int(f[12])) / CLK
        except OSError:
            pass
    return tot


def med(a):
    a = sorted(x for x in a if x is not None)
    return a[len(a) // 2] if a else None


def one_run(driver, drv_pid, stack, load, rep, warmup, window):
    global PORT
    PORT += 1
    kind, fe = STACKS[stack]
    cfg = LOADS[load]
    log = RAW / f"{stack}_{load}_r{rep}.backend.log"
    bp = subprocess.Popen(["taskset", "-c", SERVER_CPUS] + backend_cmd(kind, PORT, FRONT[fe]), stdout=open(log, "wb"), stderr=subprocess.STDOUT, start_new_session=True, cwd=ROOT)
    lp = None
    try:
        ready = wait_health(PORT)
        start = time.time() + 2.0
        lp = subprocess.Popen(["taskset", "-c", LOADGEN_CPUS, str(TARGET / "rac-loadgen"), "--targets", f"http://127.0.0.1:{PORT}", "--data", str(ROOT / "data/synthetic/test.csv"),
                               "--assets", str(cfg["assets"]), "--cycle-seconds", str(cfg["cycle"]), "--stagger", "--duration", str(warmup + window + 12), "--warmup", "0",
                               "--seed", str(100 + rep), "--start-at", str(start), "--out", "/dev/null"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(max(0, start - time.time()) + 0.5)
        driver.get(f"http://127.0.0.1:{PORT}/?metrics=1&stack={stack}&nocache={time.time()}")
        nav = driver.execute_script("""const n=performance.getEntriesByType('navigation')[0]; const p=performance.getEntriesByType('paint').find(e=>e.name==='first-contentful-paint');
            return {dcl:n.domContentLoadedEventEnd, load:n.loadEventEnd, fcp:p?p.startTime:null, transfer:performance.getEntriesByType('resource').reduce((s,e)=>s+(e.encodedBodySize||0),0)}""")
        time.sleep(warmup)
        t_a = time.time()
        pids = descendants(drv_pid)
        cpu_a, bcpu_a = cpu_of(pids), None
        time.sleep(window)
        t_b = time.time()
        cpu_b = cpu_of(descendants(drv_pid))
        msgs = driver.execute_script("return window.__racMetrics || []")
        msgs = [m for m in msgs if t_a * 1000 <= m["t"] <= t_b * 1000]
        stats = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/v1/stats", timeout=5).read())
        stats = [s for s in stats if t_a <= s["t"] <= t_b]
        n_up = None
        fleet = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/v1/fleet", timeout=5).read())
        res = {"stack": stack, "backend": kind, "frontend": fe, "load": load, "rep": rep, "window_s": window, "backend_ready_s": ready, "nav": nav,
               "e2e_ms": med([m["e2e_ms"] for m in msgs]), "render_ms": med([m["render_ms"] for m in msgs]), "fps": med([m["fps"] for m in msgs]),
               "updates_per_s": med([m["updates"] for m in msgs]), "browser_cpu": (cpu_b - cpu_a) / (t_b - t_a), "fcp_ms": nav.get("fcp"), "load_ms": nav.get("load"),
               "transfer_kb": nav.get("transfer", 0) / 1024, "n_metric_msgs": len(msgs),
               "handler_p50_ms": med([s["p50_us"] for s in stats]) / 1000 if stats else None, "handler_p99_ms": med([s["p99_us"] for s in stats]) / 1000 if stats else None,
               "backend_cpu": (stats[-1]["cpu_s"] - stats[0]["cpu_s"]) / max(1, stats[-1]["t"] - stats[0]["t"]) if len(stats) > 1 else None,
               "backend_rss": max(s["rss_mb"] for s in stats) if stats else None, "rps": med([s["rps"] for s in stats]), "assets": len(fleet),
               "e2e_series": [m["e2e_ms"] for m in msgs]}
        (RAW / f"{stack}_{load}_r{rep}.json").write_text(json.dumps(res, indent=1))
        return res
    finally:
        driver.get("about:blank")
        for p in (lp, bp):
            if p is not None:
                try:
                    os.killpg(p.pid, signal.SIGKILL) if p is bp else p.kill()
                except ProcessLookupError:
                    pass
                p.wait()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--loads", nargs="+", default=["low", "high"])
    ap.add_argument("--stacks", nargs="+", default=list(STACKS))
    ap.add_argument("--warmup", type=float, default=10)
    ap.add_argument("--window", type=float, default=40)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    o = Options(); o.add_argument("-headless")
    o.set_preference("browser.cache.disk.enable", False); o.set_preference("browser.cache.memory.enable", False)
    o.set_preference("privacy.reduceTimerPrecision", False)  # sub-millisecond timers: render times are a few milliseconds
    svc = Service("/snap/bin/geckodriver")
    driver = webdriver.Firefox(options=o, service=svc)
    drv_pid = svc.process.pid
    env = {"browser": driver.capabilities.get("browserName", "firefox") + " " + driver.capabilities.get("browserVersion", ""), "server_cpus": SERVER_CPUS,
           "browser_cpus": BROWSER_CPUS, "loadgen_cpus": LOADGEN_CPUS, "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"), "loads": LOADS,
           "protocol": {"warmup_s": a.warmup, "window_s": a.window, "reps": a.reps}}
    (ROOT / "results/stacks/env.json").write_text(json.dumps(env, indent=1))
    try:
        for rep in range(a.reps):
            cells = [(s, l) for s in a.stacks for l in a.loads]
            random.Random(300 + rep).shuffle(cells)
            for stack, load in cells:
                f = RAW / f"{stack}_{load}_r{rep}.json"
                if f.exists() and not a.force:
                    continue
                r = one_run(driver, drv_pid, stack, load, rep, a.warmup, a.window)
                print(f"{stack:15s} {load:4s} r{rep}  e2e {r['e2e_ms'] or float('nan'):7.1f} ms  render {r['render_ms'] or float('nan'):6.2f} ms  fps {r['fps'] or 0:4.0f}  browser {r['browser_cpu']:.2f} cores  "
                      f"| backend p99 {r['handler_p99_ms'] or float('nan'):6.2f} ms cpu {r['backend_cpu'] or 0:.2f} rss {r['backend_rss'] or 0:.0f} MB | fcp {r['fcp_ms'] or 0:.0f} ms", flush=True)
    finally:
        driver.quit()


if __name__ == "__main__":
    main()
