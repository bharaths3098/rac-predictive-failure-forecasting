"""Cost of correctly rounded JSON float parsing in the Rust service (capacity at 4 vCPU, default build against exact-floats build).

    RAC_EXACT_SERVER=~/.cache/rac-target-exact/release/rac-server python bench/run_parse_cost.py --reps 5
"""
import argparse
import json
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness as H  # noqa: E402

RAW = H.ROOT / "results" / "parse_cost" / "raw"
DEFAULT = H.RUST_SERVER
EXACT = Path(os.environ.get("RAC_EXACT_SERVER", Path.home() / ".cache/rac-target-exact/release/rac-server"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=5)
    a = ap.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    n = 0
    for rep in range(a.reps):
        cells = [("default", DEFAULT), ("exact", EXACT)]
        random.Random(700 + rep).shuffle(cells)
        for name, binary in cells:
            f = RAW / f"{name}_r{rep}.json"
            if f.exists():
                continue
            n += 1
            H.RUST_SERVER = binary
            r = H.one_run("rust", 4, "saturate", 0, 15.0, 6.0, f, rep, H.BASE_PORT + 500 + n * 10, label=f"parse-{name}-r{rep}")
            r["build"] = name
            f.write_text(json.dumps(r, indent=1))
            print(f"{name:8s} rep {rep}: {r['summary']['throughput_rps']:8.0f} req/s  cpu {r['resources'].get('avg_cpu_cores', 0):.2f}", flush=True)


if __name__ == "__main__":
    main()
