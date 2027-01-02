#!/usr/bin/env bash
# Headline service campaign (about 2.5 hours; keep the machine idle and close the browser):
#   four services (Rust with correctly rounded number parsing, Python, Python tuned, Java);
#   capacity at 1, 2 and 4 vCPU, steady and burst at 1 and 4 vCPU and the fault test at 4 vCPU, five runs per cell,
#   a fixed-work CPU probe and the thermal state recorded before every run.
# Then the same three workloads at 4 vCPU with the second model family (dense networks).
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$HOME/.cache/rac-target}" RAC_PYTHON="${RAC_PYTHON:-$HOME/.cache/rac-venv/bin/python}"
cd "$ROOT"
export RAC_CALIBRATE=1 RAC_PROBE_GATE="${RAC_PROBE_GATE:-0.8}" RAC_WAIT_IDLE_S="${RAC_WAIT_IDLE_S:-90}" RAC_MAX_BUSY="${RAC_MAX_BUSY:-0.12}" RAC_QUIET_TIMEOUT_S="${RAC_QUIET_TIMEOUT_S:-14400}" RAC_SERVICES=rust,python,python-tuned,java
PY="$RAC_PYTHON"
[ -x "$HOME/.cache/rac-calib" ] || rustc -O -C target-cpu=native -o "$HOME/.cache/rac-calib" bench/tools/calib.rs
echo "== campaign v2 (capacity at 1, 2, 4 vCPU; open-loop stages at 1 and 4 vCPU)"
RAC_VCPUS=1,2,4 RAC_VCPUS_OPEN=1,4 RAC_RESULTS_DIR="$ROOT/results/campaign_v2" $PY bench/run_experiments.py --stage all --reps 5
echo "== second model family (dense networks), 4 vCPU"
RAC_VCPUS=4 RAC_MODEL_DIR="$ROOT/models_mlp" RAC_RESULTS_DIR="$ROOT/results/mlp_service" bash -c '
  for st in capacity steady burst; do '"$PY"' bench/run_experiments.py --stage $st --reps 5; done'
echo "== ALL DONE"
