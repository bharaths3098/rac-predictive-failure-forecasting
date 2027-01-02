"""Machine-drift experiment: why does the capacity of the same service differ between sessions?

Every run is preceded by a fixed-work CPU probe on the server's CPUs and records the clock, package
temperature and throttle counters. Two schedules are run with the Rust service (4 vCPU, capacity test):
  cool      one run after 150 s of idleness (repeated, interleaved with the other schedule)
  sustained a series of back-to-back runs without a pause
The relation between the probe and the capacity shows whether the machine's speed, and not the
software, explains the differences between sessions.
"""
from __future__ import annotations

import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["RAC_CALIBRATE"] = "1"
import harness as H  # noqa: E402

OUT = Path(os.environ.get("RAC_RESULTS_DIR", H.ROOT / "results" / "drift"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cool-runs", type=int, default=4)
    ap.add_argument("--sustained-runs", type=int, default=12)
    ap.add_argument("--cool-s", type=float, default=150)
    ap.add_argument("--service", default="rust")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "env.json").write_text(json.dumps(H.environment(), indent=2))
    n = 0
    plan = []
    per = max(1, a.sustained_runs // max(1, a.cool_runs))
    for b in range(a.cool_runs):  # a cool run, then a series of back-to-back runs, repeated
        plan.append(("cool", b))
        for j in range(per):
            plan.append(("sustained", b * per + j))
    for kind, i in plan:
        if kind == "cool":
            print(f"[cool] idle {a.cool_s:.0f}s", flush=True)
            time.sleep(a.cool_s)
        f = OUT / f"{kind}_{i:02d}.json"
        if f.exists():
            continue
        n += 1
        r = H.one_run(a.service, 4, "saturate", 0, 10.0, 4.0, f, i, H.BASE_PORT + (n % 40) * 10, label=f"drift-{kind}-{i}")
        p = r.get("probe") or {}
        print(f"[{kind} {i}] {r['summary']['throughput_rps']:.0f} req/s probe={p.get('mops')} "
              f"temp={r['machine_start'].get('pkg_temp_c')}->{r['machine_end'].get('pkg_temp_c')} "
              f"khz={r['machine_start'].get('mean_khz')}", flush=True)


if __name__ == "__main__":
    main()
