#!/usr/bin/env bash
# Real-time replay of NASA C-MAPSS: MQTT broker -> Rust service (model trained on C-MAPSS) -> dashboard.
#
#   make cmapss SRC=~/Downloads/CMAPSSData.zip     # once: convert, train, export (needs the real files)
#   bash scripts/demo_cmapss.sh                     # 1 reading per engine per second
#   CYCLE_SECONDS=0.2 SPLIT=val bash scripts/demo_cmapss.sh    # accelerated replay of run-to-failure engines
#
# SPLIT=val   held-out run-to-failure engines (you can watch an engine degrade to failure)  [default]
# SPLIT=test  official test engines (their histories are cut before failure)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="${CARGO_TARGET_DIR:-$ROOT/rust/target}/release"
RUN="$ROOT/runs/cmapss_fd001"
DATA="$ROOT/data/cmapss_fd001/${SPLIT:-val}.csv"
PORT="${PORT:-8080}"
CYCLE_SECONDS="${CYCLE_SECONDS:-1.0}"
[ -f "$RUN/models/export.json" ] && [ -f "$DATA" ] || { echo "Run 'make cmapss SRC=<CMAPSSData.zip>' first (see docs/DATASETS.md)."; exit 1; }
PIDS=(); cleanup() { kill "${PIDS[@]}" 2>/dev/null || true; }; trap cleanup EXIT INT TERM
"$BIN/rac-broker" --bind 127.0.0.1:1883 & PIDS+=($!); sleep 0.5
"$BIN/rac-server" --model "$RUN/models/export.json" --bind "127.0.0.1:$PORT" --workers 2 --demo \
  --mqtt 127.0.0.1:1883 --static-dir "$ROOT/dashboard/dist" --results-dir "$ROOT/results" & PIDS+=($!); sleep 1.5
# one asset per engine (named E<id>), one cycle every $CYCLE_SECONDS seconds, engines start at different points of their life
"$BIN/rac-loadgen" --transport mqtt --mqtt-addr 127.0.0.1:1883 --data "$DATA" --assets 0 --asset-from-engine \
  --cycle-seconds "$CYCLE_SECONDS" --stagger --duration 86400 --warmup 0 --out /dev/null & PIDS+=($!)
echo; echo "  Dashboard: http://127.0.0.1:$PORT/   (real C-MAPSS engines, $CYCLE_SECONDS s per cycle)"; echo "  Stop with Ctrl-C"
wait
