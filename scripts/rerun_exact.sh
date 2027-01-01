#!/usr/bin/env bash
# Repeat the complete service campaign with the Rust service built with correctly rounded float parsing
# (same offered loads as the first campaign, taken from its plan.json). About 1.5 hours; keep the machine idle.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$HOME/.cache/rac-target}" RAC_PYTHON="${RAC_PYTHON:-$HOME/.cache/rac-venv/bin/python}"
cd "$ROOT"
export RAC_RUST_SERVER="${RAC_EXACT_SERVER:-$HOME/.cache/rac-target-exact/release/rac-server}" RAC_RESULTS_DIR="$ROOT/results/campaign_exact" RAC_MAX_BUSY="${RAC_MAX_BUSY:-0.12}"
mkdir -p "$RAC_RESULTS_DIR/raw"; [ -f "$RAC_RESULTS_DIR/raw/plan.json" ] || cp results/raw/plan.json "$RAC_RESULTS_DIR/raw/plan.json"
$RAC_PYTHON bench/run_experiments.py --stage all --reps 5 --keep-plan
echo "== ALL DONE"
