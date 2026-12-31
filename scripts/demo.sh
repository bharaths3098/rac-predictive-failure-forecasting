#!/usr/bin/env bash
# Live demonstration: MQTT broker -> Rust service -> Svelte dashboard, fed by the fleet simulator.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="${CARGO_TARGET_DIR:-$ROOT/rust/target}/release"
PORT="${PORT:-8780}"
cleanup() { kill "${PIDS[@]}" 2>/dev/null || true; }
PIDS=()
trap cleanup EXIT INT TERM

"$BIN/rac-broker" --bind 127.0.0.1:1883 & PIDS+=($!)
sleep 0.5
"$BIN/rac-server" --model "$ROOT/models/export.json" --bind "127.0.0.1:$PORT" --workers 2 --demo \
  --mqtt 127.0.0.1:1883 --static-dir "$ROOT/dashboard/dist" --results-dir "$ROOT/results" & PIDS+=($!)
sleep 1.5
# 12 assets, ~5 cycles per second each, started at random points of their life
"$BIN/rac-loadgen" --transport mqtt --mqtt-addr 127.0.0.1:1883 --data "$ROOT/data/synthetic/test.csv" \
  --assets 12 --rate 60 --stagger --duration 86400 --warmup 0 --out /dev/null & PIDS+=($!)
echo
echo "  Dashboard:   http://127.0.0.1:$PORT/"
echo "  Metrics:     http://127.0.0.1:$PORT/metrics"
echo "  Stop with Ctrl-C"
wait
