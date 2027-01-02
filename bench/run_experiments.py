"""Experiment runner for the Rust / Python / Java comparison (RQ1, RQ2, RQ4).

Stages
  capacity  closed-loop saturation throughput (max sustainable rate)
  steady    open-loop constant rate, common to all services
  burst     open-loop base rate with periodic multiplicative bursts
  fault     steady rate + malformed payloads + connection resets + a hard
            kill/restart of the service (recovery behaviour)

Rates for the open-loop stages are derived from the *slowest* service's measured
capacity so that every service receives an identical offered load that all of
them can, in principle, sustain on average.

    python bench/run_experiments.py --stage capacity --reps 3
    python bench/run_experiments.py --stage all
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness as H  # noqa: E402

import os
RESULTS = Path(os.environ.get("RAC_RESULTS_DIR", H.ROOT / "results"))
RAW = RESULTS / "raw"
BASE_SERVICES = ["rust", "python", "java"]  # the offered loads are derived from the slowest of these
SERVICES = os.environ.get("RAC_SERVICES", ",".join(BASE_SERVICES)).split(",")
VCPUS = [int(v) for v in os.environ.get("RAC_VCPUS", "1,4").split(",")]
OPEN_VCPUS = [int(v) for v in os.environ.get("RAC_VCPUS_OPEN", ",".join(map(str, VCPUS))).split(",")]  # budgets of the open-loop stages


def plan_path():
    return RAW / "plan.json"


def load_plan() -> dict:
    return json.loads(plan_path().read_text()) if plan_path().exists() else {}


def capacity(a, counter):
    out = {}
    for rep in range(a.reps):
        cells = [(s, v) for s in SERVICES for v in VCPUS]
        random.Random(100 + rep).shuffle(cells)
        for s, v in cells:
            f = RAW / "capacity" / f"{s}_c{v}_r{rep}.json"
            if f.exists() and not a.force:
                continue
            counter[0] += 1
            print(f"[capacity] {s} vcpus={v} rep={rep}", flush=True)
            r = H.one_run(s, v, "saturate", 0, a.duration, a.warmup, f, rep, H.BASE_PORT + (counter[0] % 40) * 10)
            print(f"    -> {r['summary']['throughput_rps']:.0f} req/s p50={r['summary']['latency_service'].get('p50_us')}us "
                  f"cpu={r['resources'].get('avg_cpu_cores', 0):.2f} loadgen_cpu={r['resources'].get('loadgen_avg_cpu_cores') or 0:.2f}", flush=True)
    for v in VCPUS:
        caps = {}
        for s in SERVICES:
            xs = [json.loads(p.read_text())["summary"]["throughput_rps"] for p in (RAW / "capacity").glob(f"{s}_c{v}_r*.json")]
            if xs:
                caps[s] = statistics.median(xs)
        out[str(v)] = caps
    plan = load_plan()
    if a.keep_plan and "rates" in plan:
        # replicates added after the open-loop stages were planned: keep the offered loads that were actually used
        plan["capacity_median_rps_all_replicates"] = out
        plan_path().write_text(json.dumps(plan, indent=2))
        return
    plan["capacity_median_rps"] = out
    # offered loads: fractions of the slowest service at each budget
    plan["rates"] = {}
    for v in VCPUS:
        slow = min(out[str(v)][b] for b in BASE_SERVICES)
        plan["rates"][str(v)] = {
            "slowest_capacity": slow,
            "steady": round(0.60 * slow, -1),
            "burst_base": round(0.25 * slow, -1),
            "fault": round(0.40 * slow, -1),
        }
    plan_path().write_text(json.dumps(plan, indent=2))
    print(json.dumps(plan["rates"], indent=2))


def open_loop(stage, profile, a, counter):
    plan = load_plan()
    if "rates" not in plan:
        sys.exit("run the capacity stage first")
    vcpus = [4] if stage == "fault" else OPEN_VCPUS
    for rep in range(a.reps):
        cells = [(s, v) for s in SERVICES for v in vcpus]
        random.Random(200 + rep + len(stage)).shuffle(cells)
        for s, v in cells:
            f = RAW / stage / f"{s}_c{v}_r{rep}.json"
            if f.exists() and not a.force:
                continue
            counter[0] += 1
            r_cfg = plan["rates"][str(v)]
            extra, restart = [], None
            if stage == "steady":
                rate = r_cfg["steady"]
            elif stage == "burst":
                rate = r_cfg["burst_base"]
                extra = ["--burst-mult", "6", "--burst-every", "8", "--burst-len", "2"]
            else:
                rate = r_cfg["fault"]
                restart = a.duration / 3
            print(f"[{stage}] {s} vcpus={v} rate={rate:.0f} rep={rep}", flush=True)
            r = H.one_run(s, v, profile, rate, a.duration, a.warmup, f, rep, H.BASE_PORT + (counter[0] % 40) * 10,
                          extra=extra, restart_at=restart)
            lat = r["summary"]["latency_from_intended_send"]
            print(f"    -> ok={r['summary']['ok']} p50={lat.get('p50_us')} p99={lat.get('p99_us')} max={lat.get('max_us')}us "
                  f"err={r['summary']['connection_errors']}+{r['summary']['timeouts']} "
                  f"rss={r['resources'].get('rss_mb_peak', 0):.0f}MB cpu={r['resources'].get('avg_cpu_cores', 0):.2f}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["capacity", "steady", "burst", "fault", "all"], default="all")
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--keep-plan", action="store_true", help="do not recompute offered loads from the capacity results")
    ap.add_argument("--duration", type=float, default=None)
    ap.add_argument("--warmup", type=float, default=6.0)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--quick", action="store_true", help="smoke test: 1 rep, short runs")
    a = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / "env.json").write_text(json.dumps(H.environment(), indent=2))
    counter = [0]
    stages = ["capacity", "steady", "burst", "fault"] if a.stage == "all" else [a.stage]
    default_dur = {"capacity": 15.0, "steady": 20.0, "burst": 32.0, "fault": 36.0}
    base = argparse.Namespace(**vars(a))
    for st in stages:
        base.duration = a.duration or default_dur[st]
        base.reps = 1 if a.quick else a.reps
        if a.quick:
            base.duration, base.warmup = 6.0, 2.0
        t0 = time.time()
        if st == "capacity":
            base.keep_plan = a.keep_plan
            capacity(base, counter)
        else:
            open_loop(st, {"steady": "steady", "burst": "burst", "fault": "fault"}[st], base, counter)
        print(f"== stage {st} finished in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
