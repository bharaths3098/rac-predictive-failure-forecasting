"""Rust and Java near saturation (4 vCPU): open-loop offered load ramp with garbage-collector logging.

The main campaign sets its loads relative to the slowest service, so Rust and Java run far below their limits there.  This experiment
offers 20 000 to 65 000 messages per second (Java saturates near 57 000, Rust near 68 000) and records latency from the intended send
time, achieved throughput, CPU, and, for Java, the garbage-collection pauses of every run.

    RAC_RESULTS_DIR=results/overload python bench/run_overload.py --reps 5
"""
import argparse
import json
import os
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness as H  # noqa: E402

RES = Path(os.environ.get("RAC_RESULTS_DIR", H.ROOT / "results" / "overload"))
RAW = RES / "raw"
LEVELS = [20000, 30000, 40000, 50000, 55000, 60000, 65000]
SERVICES = ["rust", "java"]
PAUSE = re.compile(r"Pause .*?(\d+(?:\.\d+)?)ms")


def gc_stats(path: Path) -> dict:
    if not path.exists():
        return {}
    ms = [float(m.group(1)) for line in path.read_text(errors="ignore").splitlines() if (m := PAUSE.search(line))]
    ms.sort()
    return {"pauses": len(ms), "total_ms": sum(ms), "max_ms": ms[-1] if ms else 0.0,
            "p99_ms": ms[min(len(ms) - 1, int(len(ms) * 0.99))] if ms else 0.0, "over_5ms": sum(1 for x in ms if x > 5.0)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--duration", type=float, default=20.0)
    ap.add_argument("--warmup", type=float, default=6.0)
    ap.add_argument("--levels", type=int, nargs="+", default=LEVELS)
    a = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    (RES / "env.json").write_text(json.dumps(H.environment(), indent=2))
    n = 0
    for rep in range(a.reps):
        cells = [(s, l) for s in SERVICES for l in a.levels]
        random.Random(500 + rep).shuffle(cells)
        for svc, level in cells:
            f = RAW / f"{svc}_{level}_r{rep}.json"
            if f.exists():
                continue
            n += 1
            gc = RAW / f"{svc}_{level}_r{rep}.gc.log"
            H.JAVA_EXTRA = [f"-Xlog:gc:file={gc}:uptime"] if svc == "java" else []
            r = H.one_run(svc, 4, "steady", level, a.duration, a.warmup, f, rep, H.BASE_PORT + (n % 40) * 10, connections=256,
                          label=f"{svc}-{level}-r{rep}")
            r["gc"] = gc_stats(gc) if svc == "java" else None
            r["offered_rps"] = level
            f.write_text(json.dumps(r, indent=1))
            li = r["summary"]["latency_from_intended_send"]
            print(f"{svc:5s} offered {level:6d} rep {rep}: achieved {r['summary']['throughput_rps']:8.0f}  p50 {li.get('p50_us', 0)/1e3:7.2f} p99 {li.get('p99_us', 0)/1e3:8.2f} "
                  f"p99.9 {li.get('p999_us', 0)/1e3:8.2f} ms  timeouts {r['summary']['timeouts']} errors {r['summary']['connection_errors']} "
                  f"cpu {r['resources'].get('avg_cpu_cores', 0):.2f}" + (f"  gc pauses {r['gc'].get('pauses')} max {r['gc'].get('max_ms', 0):.1f} ms" if r["gc"] else ""), flush=True)


if __name__ == "__main__":
    main()
