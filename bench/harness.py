"""Benchmark harness: launches one service under a CPU budget, drives it with the
load generator and samples process resources.

All three services (Rust, Python, Java) are run under identical conditions:
  * same machine, same model export, same message trace, same loadgen binary;
  * the server is pinned to a fixed set of logical CPUs ("vCPU budget"), the load
    generator to a disjoint set;
  * every run starts a fresh service process (cold state, JIT warm-up inside the
    unmeasured warm-up period);
  * resources are sampled from /proc at 4 Hz for the whole process group.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "rust" / "target")) / "release"
LOADGEN = TARGET / "rac-loadgen"
RUST_SERVER = Path(os.environ.get("RAC_RUST_SERVER", TARGET / "rac-server"))
JAVA_JAR = ROOT / "java_service" / "target" / "rac-java.jar"
VENV_PY = os.environ.get("RAC_PYTHON", sys.executable)
CLK = os.sysconf("SC_CLK_TCK")
PAGE = os.sysconf("SC_PAGE_SIZE")

# vCPU budgets: logical CPUs of the server; the loadgen always runs on disjoint CPUs
SERVER_CPUS = {1: "0", 4: "0,4,1,5"}
LOADGEN_CPUS = "2,3,6,7"
BASE_PORT = 19100


MODEL_DIR = Path(os.environ.get("RAC_MODEL_DIR", ROOT / "models"))  # export.json, xgb_clf.json, xgb_rul.json
DATA_CSV = os.environ.get("RAC_DATA_CSV", str(ROOT / "data/synthetic/test.csv"))
JAVA_EXTRA = os.environ.get("RAC_JAVA_EXTRA", "").split()  # e.g. GC logging flags


def service_cmd(service: str, vcpus: int, port: int) -> tuple[list[str], list[str]]:
    """Return (command, target URLs)."""
    bind = f"127.0.0.1:{port}"
    exp = str(MODEL_DIR / "export.json")
    if service == "rust":
        cmd = [str(RUST_SERVER), "--model", exp, "--bind", bind, "--workers", str(vcpus)]
        return cmd, [f"http://{bind}"]
    if service == "python":
        cmd = [VENV_PY, str(ROOT / "python_service/server.py"), "--bind", bind, "--workers", str(vcpus), "--model", exp,
               "--clf", str(MODEL_DIR / "xgb_clf.json"), "--rul", str(MODEL_DIR / "xgb_rul.json")]
        return cmd, [f"http://127.0.0.1:{port + i}" for i in range(vcpus)]
    if service == "java":
        cmd = ["java", "-Xms256m", "-Xmx1g", "-XX:+UseG1GC", f"-XX:ActiveProcessorCount={vcpus}"] + JAVA_EXTRA + \
              ["-jar", str(JAVA_JAR), "--bind", bind, "--workers", str(vcpus), "--model", exp]
        return cmd, [f"http://{bind}"]
    raise ValueError(service)


def _proc_group(pgid: int) -> list[int]:
    pids = []
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open(f"/proc/{d}/stat") as fh:
                stat = fh.read()
            rest = stat[stat.rindex(")") + 2:].split()
            if int(rest[2]) == pgid:  # field 5: pgrp
                pids.append(int(d))
        except (OSError, ValueError):
            continue
    return pids


def _sample(pgid: int, single: bool = False) -> tuple[float, int, int]:
    """(cpu_seconds, rss_bytes, threads) summed over the process group (or one pid)."""
    cpu = rss = thr = 0
    for pid in ([pgid] if single else _proc_group(pgid)):
        try:
            with open(f"/proc/{pid}/stat") as fh:
                st = fh.read()
            f = st[st.rindex(")") + 2:].split()
            cpu += int(f[11]) + int(f[12])  # utime + stime
            thr += int(f[17])
            with open(f"/proc/{pid}/statm") as fh:
                rss += int(fh.read().split()[1]) * PAGE
        except (OSError, ValueError, IndexError):
            continue
    return cpu / CLK, rss, thr


class Sampler(threading.Thread):
    def __init__(self, pgid: int, hz: float = 4.0, single: bool = False):
        super().__init__(daemon=True)
        self.pgid, self.dt, self.samples, self._halt = pgid, 1.0 / hz, [], threading.Event()
        self.single = single

    def run(self):
        while not self._halt.is_set():
            cpu, rss, thr = _sample(self.pgid, self.single)
            self.samples.append((time.time(), cpu, rss, thr))
            time.sleep(self.dt)

    def stop(self):
        self._halt.set()
        self.join()


def wait_ready(urls: list[str], timeout: float = 40.0) -> float:
    t0 = time.time()
    for u in urls:
        while True:
            try:
                urllib.request.urlopen(u + "/health", timeout=1).read()
                break
            except Exception:
                if time.time() - t0 > timeout:
                    raise RuntimeError(f"service {u} did not become ready")
                time.sleep(0.05)
    return time.time() - t0


def start_service(service: str, vcpus: int, port: int, log: Path):
    cmd, urls = service_cmd(service, vcpus, port)
    full = ["taskset", "-c", SERVER_CPUS[vcpus]] + cmd
    fh = open(log, "wb")
    t0 = time.time()
    p = subprocess.Popen(full, stdout=fh, stderr=subprocess.STDOUT, start_new_session=True, cwd=ROOT)
    return p, urls, t0


def kill_group(p: subprocess.Popen, sig=signal.SIGTERM):
    try:
        os.killpg(p.pid, sig)
    except ProcessLookupError:
        return
    if sig != signal.SIGKILL:
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
    try:
        p.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def run_loadgen(urls, profile, rate, duration, warmup, out: Path, label, extra=None, seed=1, assets=400, connections=64):
    cmd = ["taskset", "-c", LOADGEN_CPUS, str(LOADGEN), "--targets", ",".join(urls), "--profile", profile,
           "--rate", str(rate), "--duration", str(duration), "--warmup", str(warmup), "--out", str(out),
           "--label", label, "--seed", str(seed), "--assets", str(assets), "--connections", str(connections),
           "--data", DATA_CSV] + (extra or [])
    return subprocess.Popen(cmd, stderr=subprocess.PIPE, text=True)


def summarize_resources(samples, t0, t1):
    win = [s for s in samples if t0 <= s[0] <= t1]
    if len(win) < 2:
        return {}
    cpu_s = win[-1][1] - win[0][1]
    dt = win[-1][0] - win[0][0]
    rss = [s[2] for s in win]
    return {"avg_cpu_cores": cpu_s / dt if dt > 0 else 0.0, "cpu_seconds": cpu_s,
            "rss_mb_peak": max(rss) / 2**20, "rss_mb_mean": sum(rss) / len(rss) / 2**20,
            "rss_mb_end": rss[-1] / 2**20, "threads_max": max(s[3] for s in win), "samples": len(win)}


MAX_BUSY = float(os.environ.get("RAC_MAX_BUSY", "0"))  # >0: wait (up to 5 min) until total CPU use over 3 s is below this fraction before each run


def _busy_fraction(window: float = 3.0) -> float:
    def read():
        v = list(map(int, open("/proc/stat").readline().split()[1:]))
        return sum(v), v[3] + v[4]  # total, idle + iowait
    t0, i0 = read(); time.sleep(window); t1, i1 = read()
    return 1.0 - (i1 - i0) / max(t1 - t0, 1)


def wait_quiet() -> float:
    t0 = time.time()
    busy = _busy_fraction()
    while MAX_BUSY > 0 and busy > MAX_BUSY and time.time() - t0 < 300:
        busy = _busy_fraction()
    return busy


def one_run(service: str, vcpus: int, profile: str, rate: float, duration: float, warmup: float,
            out: Path, rep: int, port: int, extra=None, restart_at: float | None = None, label: str = "", connections: int = 64) -> dict:
    out.parent.mkdir(parents=True, exist_ok=True)
    load_before = wait_quiet()
    log = out.with_suffix(".server.log")
    proc, urls, t_launch = start_service(service, vcpus, port, log)
    try:
        ready_s = wait_ready(urls)
        time.sleep(0.3)
        idle_cpu, idle_rss, idle_thr = _sample(proc.pid)
        sampler = Sampler(proc.pid)
        sampler.start()
        lg = run_loadgen(urls, profile, rate, duration, warmup, out, label or f"{service}-c{vcpus}-{profile}-r{rep}",
                         extra=extra, seed=1000 + rep, connections=connections)
        lg_sampler = Sampler(lg.pid, single=True)
        lg_sampler.start()
        start_unix = None
        restart_info = None
        # read loadgen stderr for the START marker
        for line in lg.stderr:
            if line.startswith("LOADGEN_START"):
                start_unix = float(line.split()[1])
                break
        if restart_at is not None:
            time.sleep(max(0.0, start_unix + warmup + restart_at - time.time()))
            t_kill = time.time()
            kill_group(proc, signal.SIGKILL)
            p2, urls2, t_relaunch = start_service(service, vcpus, port, log.with_suffix(".restart.log"))
            try:
                ready2 = wait_ready(urls2)
            except RuntimeError:
                ready2 = float("nan")
            restart_info = {"kill_at_s": restart_at, "service_ready_after_s": ready2, "t_kill": t_kill}
            sampler.pgid = p2.pid
            proc = p2
        lg.wait(timeout=duration + warmup + 60)
        sampler.stop()
        lg_sampler.stop()
        res = json.loads(out.read_text())
        t0, t1 = start_unix + warmup, start_unix + warmup + duration
        res["resources"] = summarize_resources(sampler.samples, t0, t1)
        lgr = summarize_resources(lg_sampler.samples, t0, t1)
        res["resources"]["loadgen_avg_cpu_cores"] = lgr.get("avg_cpu_cores")
        res["resources"]["idle_rss_mb"] = idle_rss / 2**20
        res["resources"]["idle_threads"] = idle_thr
        res["startup_ready_s"] = ready_s
        res["service"], res["vcpus"], res["rep"] = service, vcpus, rep
        res["cpu_busy_before"] = load_before
        if restart_info:
            res["restart"] = restart_info
        out.write_text(json.dumps(res, indent=1))
        return res
    finally:
        kill_group(proc, signal.SIGKILL)


def environment() -> dict:
    def sh(c):
        try:
            return subprocess.run(c, shell=True, capture_output=True, text=True, timeout=10).stdout.strip()
        except Exception:
            return ""
    return {
        "cpu": sh("lscpu | grep 'Model name' | cut -d: -f2").strip(),
        "logical_cpus": os.cpu_count(),
        "governor": sh("cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"),
        "kernel": sh("uname -sr"),
        "mem_total_gb": round(int(sh("grep MemTotal /proc/meminfo | awk '{print $2}'") or 0) / 1e6, 1),
        "rustc": sh("rustc --version"),
        "java": sh("java -version 2>&1 | head -1"),
        "python": sh(f"{VENV_PY} --version"),
        "xgboost": sh(f"{VENV_PY} -c 'import xgboost;print(xgboost.__version__)'"),
        "aiohttp": sh(f"{VENV_PY} -c 'import aiohttp;print(aiohttp.__version__)'"),
        "server_cpu_sets": SERVER_CPUS, "loadgen_cpus": LOADGEN_CPUS,
        "loadavg_start": os.getloadavg(), "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
