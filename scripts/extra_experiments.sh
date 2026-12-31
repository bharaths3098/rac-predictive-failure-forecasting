#!/usr/bin/env bash
# Additional experiments for the manuscript, run back to back on an idle machine (about 70 minutes):
#   1. cost of exact float parsing in the Rust service
#   2. the three services with the model trained on NASA C-MAPSS and the C-MAPSS message trace (4 vCPU)
#   3. Rust and Java near saturation with garbage-collector logging
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$HOME/.cache/rac-target}" RAC_PYTHON="${RAC_PYTHON:-$HOME/.cache/rac-venv/bin/python}"
PY="$RAC_PYTHON"; cd "$ROOT"
export RAC_MAX_BUSY="${RAC_MAX_BUSY:-0.12}"   # wait for a quiet machine before every run; the CPU use before the run is recorded in every result
echo "== parse cost"; $PY bench/run_parse_cost.py --reps 5
echo "== C-MAPSS model, services"
export RAC_MODEL_DIR="$ROOT/runs/cmapss_fd001/models" RAC_DATA_CSV="$ROOT/data/cmapss_fd001/test.csv" RAC_VCPUS=4 RAC_RESULTS_DIR="$ROOT/results/cmapss_service"
for st in capacity steady burst; do $PY bench/run_experiments.py --stage $st --reps 5; done
unset RAC_MODEL_DIR RAC_DATA_CSV RAC_VCPUS RAC_RESULTS_DIR
echo "== overload ramp"; RAC_RESULTS_DIR="$ROOT/results/overload" $PY bench/run_overload.py --reps 5
echo "== ALL DONE"
