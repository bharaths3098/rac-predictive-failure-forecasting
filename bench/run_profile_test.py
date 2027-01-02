"""Does the power profile of the host change the variability of the measurement?

Rust capacity runs (4 vCPU, 10 s) in alternating blocks of the 'balanced' and 'performance' power profiles, with the
probe and the clock recorded before and during every run. The original profile is restored at the end.
"""
from __future__ import annotations

import argparse, json, os, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["RAC_CALIBRATE"] = "1"
import harness as H  # noqa: E402

OUT = Path(os.environ.get("RAC_RESULTS_DIR", H.ROOT / "results" / "drift_profile"))


def profile(name=None):
    if name:
        subprocess.run(["powerprofilesctl", "set", name], check=True)
        time.sleep(5)  # let the governor settle
    return subprocess.run(["powerprofilesctl", "get"], capture_output=True, text=True).stdout.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per", type=int, default=6)
    ap.add_argument("--rounds", type=int, default=2)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "env.json").write_text(json.dumps(H.environment(), indent=2))
    original = profile()
    n = 0
    try:
        for rnd in range(a.rounds):
            for name in ("balanced", "performance"):
                profile(name)
                for i in range(a.per):
                    f = OUT / f"{name}_r{rnd}_{i:02d}.json"
                    if f.exists():
                        continue
                    n += 1
                    r = H.one_run("rust", 4, "saturate", 0, 10.0, 4.0, f, i, H.BASE_PORT + 800 + (n % 30) * 10, label=f"profile-{name}-{rnd}-{i}")
                    r["power_profile"] = name
                    f.write_text(json.dumps(r, indent=1))
                    print(f"[{name} r{rnd} {i}] {r['summary']['throughput_rps']:.0f} req/s clock={r.get('clock_khz', {}).get('mean', 0)/1e6:.2f} GHz "
                          f"probe={r['probe'].get('mops') if r.get('probe') else None}", flush=True)
    finally:
        profile(original)
        print("profile restored to", original, flush=True)


if __name__ == "__main__":
    main()
