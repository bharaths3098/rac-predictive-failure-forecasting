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
SERVER_CPUS = {1: "0", 2: "0,1", 4: "0,4,1,5"}  # 2 vCPU = two physical cores (no SMT sibling); 4 vCPU = two physical cores with both threads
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
    if service == "python-tuned":
        cmd = [VENV_PY, str(ROOT / "python_service/server_tuned.py"), "--bind", bind, "--workers", str(vcpus), "--model", exp,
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


class ClockSampler(threading.Thread):
    """Clock of the server's logical CPUs (scaling_cur_freq, kHz) at 4 Hz: the host's speed during the run."""

    def __init__(self, cpus: str, hz: float = 4.0):
        super().__init__(daemon=True)
        self.paths = [f"/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq" for c in cpus.split(",")]
        self.dt, self.samples, self._halt = 1.0 / hz, [], threading.Event()

    def run(self):
        while not self._halt.is_set():
            vals = [_read(p) for p in self.paths]
            vals = [v for v in vals if v is not None]
            if vals:
                self.samples.append((time.time(), sum(vals) / len(vals)))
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


CALIB = Path(os.environ.get("RAC_CALIB", Path.home() / ".cache" / "rac-calib"))
PROBE = os.environ.get("RAC_CALIBRATE", "0") == "1"  # record a fixed-work CPU probe and the thermal state before every run


def _read(path: str) -> float | None:
    try:
        return float(open(path).read().strip())
    except (OSError, ValueError):
        return None


def machine_state(cpus: str) -> dict:
    """Clock of the given logical CPUs (kHz, mean), package temperature (deg C) and RAPL energy counter (uJ)."""
    ids = [int(c) for c in cpus.split(",")]
    f = [_read(f"/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq") for c in ids]
    f = [x for x in f if x is not None]
    t = _read("/sys/class/thermal/thermal_zone6/temp")
    return {"mean_khz": sum(f) / len(f) if f else None, "pkg_temp_c": t / 1000 if t is not None else None,
            "rapl_uj": _read("/sys/class/powercap/intel-rapl:0/energy_uj"), "t": time.time(),
            "throttle_core": sum(_read(f"/sys/devices/system/cpu/cpu{c}/thermal_throttle/core_throttle_count") or 0 for c in ids),
            "throttle_pkg": _read("/sys/devices/system/cpu/cpu0/thermal_throttle/package_throttle_count")}


def probe(cpus: str) -> dict:
    """About one second of fixed work on the server's CPUs; the result measures the speed of the machine, not of a service."""
    if not CALIB.exists():
        return {}
    before = machine_state(cpus)
    n = len(cpus.split(","))
    try:
        r = subprocess.run(["taskset", "-c", cpus, str(CALIB), str(n), "240000000"], capture_output=True, text=True, timeout=30)
        out = json.loads(r.stdout)
    except Exception:
        return {}
    after = machine_state(cpus)
    return {"mops": out["mops"], "seconds": out["seconds"], "before": before, "after": after}


QUIET_TIMEOUT_S = float(os.environ.get("RAC_QUIET_TIMEOUT_S", "300"))  # longest wait for a quiet machine before a run is started anyway
WAIT_IDLE_S = float(os.environ.get("RAC_WAIT_IDLE_S", "0"))  # >0: start a run only after the user has been away from the desktop this long


def user_idle_ms() -> float | None:
    """Time since the last keyboard or mouse input (GNOME Mutter idle monitor), None when unavailable."""
    try:
        r = subprocess.run(["gdbus", "call", "--session", "--dest", "org.gnome.Mutter.IdleMonitor", "--object-path",
                            "/org/gnome/Mutter/IdleMonitor/Core", "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime"],
                           capture_output=True, text=True, timeout=5)
        return float(r.stdout.split("uint64")[1].split(",")[0])
    except Exception:
        return None


def wait_user_away() -> float | None:
    if WAIT_IDLE_S <= 0:
        return None
    idle = user_idle_ms()
    while idle is not None and idle < WAIT_IDLE_S * 1000:
        time.sleep(5)
        idle = user_idle_ms()
    return idle


PROBE_GATE = float(os.environ.get("RAC_PROBE_GATE", "0"))  # >0: wait (up to 3 min) until the probe reaches this fraction of the recent best
_PROBE_HISTORY: dict[str, list[float]] = {}  # per CPU set: probes on different numbers of threads are not comparable


def gated_probe(cpus: str) -> tuple[dict, int]:
    """Probe the host; when it is slower than PROBE_GATE times the recent 90th percentile (hot or throttled), wait and probe again."""
    res, tries = probe(cpus), 0
    hist = _PROBE_HISTORY.setdefault(cpus, [])
    while PROBE_GATE > 0 and res and len(hist) >= 5 and tries < 12:
        ref = sorted(hist[-40:])[int(0.9 * (len(hist[-40:]) - 1))]
        if res["mops"] >= PROBE_GATE * ref:
            break
        time.sleep(15)
        res, tries = probe(cpus), tries + 1
    if res:
        hist.append(res["mops"])
    return res, tries


MAX_TEMP_C = float(os.environ.get("RAC_MAX_TEMP_C", "85"))  # protect the host: no run starts while the package is hotter than this (resumes below MAX_TEMP_C - 8)


def wait_cool() -> None:
    t = _read("/sys/class/thermal/thermal_zone6/temp")
    if t is None or t / 1000 <= MAX_TEMP_C:
        return
    t0 = time.time()
    while time.time() - t0 < 1800:
        time.sleep(10)
        t = _read("/sys/class/thermal/thermal_zone6/temp")
        if t is None or t / 1000 <= MAX_TEMP_C - 8:
            return


def wait_quiet() -> float:
    t0 = time.time()
    wait_cool()
    wait_user_away()
    busy = _busy_fraction()
    while MAX_BUSY > 0 and busy > MAX_BUSY and time.time() - t0 < QUIET_TIMEOUT_S:
        busy = _busy_fraction()
    return busy


def one_run(service: str, vcpus: int, profile: str, rate: float, duration: float, warmup: float,
            out: Path, rep: int, port: int, extra=None, restart_at: float | None = None, label: str = "", connections: int = 64) -> dict:
    """One run; when the user touched the machine during the run (RAC_WAIT_IDLE_S set) the run is repeated, up to three times."""
    for attempt in range(4):
        r = _one_run(service, vcpus, profile, rate, duration, warmup, out, rep, port, extra, restart_at, label, connections)
        if WAIT_IDLE_S <= 0:
            return r
        idle_after = user_idle_ms()
        touched = idle_after is not None and idle_after < (time.time() - r["t_run_start"]) * 1000  # keyboard or mouse input since the run started
        r["user_touched"], r["attempts"] = touched, attempt + 1
        out.write_text(json.dumps(r, indent=1))
        if not touched or attempt == 3:
            return r
        print(f"    (input during the run; repeating, attempt {attempt + 2})", flush=True)
    return r


def _one_run(service: str, vcpus: int, profile: str, rate: float, duration: float, warmup: float,
             out: Path, rep: int, port: int, extra=None, restart_at: float | None = None, label: str = "", connections: int = 64) -> dict:
    out.parent.mkdir(parents=True, exist_ok=True)
    load_before = wait_quiet()
    probe_res, probe_tries = gated_probe(SERVER_CPUS[vcpus]) if PROBE else (None, 0)
    state_start = machine_state(SERVER_CPUS[vcpus]) if PROBE else None
    t_run_start = time.time()
    log = out.with_suffix(".server.log")
    proc, urls, t_launch = start_service(service, vcpus, port, log)
    try:
        ready_s = wait_ready(urls)
        time.sleep(0.3)
        idle_cpu, idle_rss, idle_thr = _sample(proc.pid)
        sampler = Sampler(proc.pid)
        sampler.start()
        clock = ClockSampler(SERVER_CPUS[vcpus]) if PROBE else None
        if clock:
            clock.start()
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
        if clock:
            clock.stop()
        res = json.loads(out.read_text())
        t0, t1 = start_unix + warmup, start_unix + warmup + duration
        if clock:
            ck = [v for (t, v) in clock.samples if t0 <= t <= t1]
            if ck:
                res["clock_khz"] = {"mean": sum(ck) / len(ck), "min": min(ck), "max": max(ck), "n": len(ck)}
        res["resources"] = summarize_resources(sampler.samples, t0, t1)
        lgr = summarize_resources(lg_sampler.samples, t0, t1)
        res["resources"]["loadgen_avg_cpu_cores"] = lgr.get("avg_cpu_cores")
        res["resources"]["idle_rss_mb"] = idle_rss / 2**20
        res["resources"]["idle_threads"] = idle_thr
        res["startup_ready_s"] = ready_s
        res["service"], res["vcpus"], res["rep"] = service, vcpus, rep
        res["cpu_busy_before"] = load_before
        res["t_run_start"] = t_run_start
        if PROBE:
            res["probe"] = probe_res
            res["probe_waits"] = probe_tries
            res["machine_start"] = state_start
            res["machine_end"] = machine_state(SERVER_CPUS[vcpus])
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
