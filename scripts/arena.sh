#!/usr/bin/env bash
# Launch the five stacks of the Stack Arena with the same live telemetry, and serve the dashboard that compares them.
#
#   make arena                 # light load (100 messages/s per stack)
#   LOAD=high make arena       # heavy load (2 000 messages/s per stack)
#   REAL=1 make arena          # replay real NASA C-MAPSS engines (after `make cmapss`)
#
# Stacks: rust-svelte :9101, python-react :9102, python-angular :9103, java-react :9104, java-angular :9105. Dashboard: http://127.0.0.1:8780/#arena
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="${CARGO_TARGET_DIR:-$ROOT/rust/target}/release"
PY="${RAC_PYTHON:-python3}"
LOAD="${LOAD:-low}"
if [ "${REAL:-0}" = "1" ]; then MODEL="$ROOT/runs/cmapss_fd001/models"; DATA="$ROOT/data/cmapss_fd001/val.csv"; ASSETS=0; EXTRA="--asset-from-engine"
else MODEL="$ROOT/models"; DATA="$ROOT/data/synthetic/test.csv"; EXTRA=""; fi
if [ "$LOAD" = "high" ]; then CYCLE=0.2; ASSETS_N=400; else CYCLE=1.0; ASSETS_N=100; fi
[ "${REAL:-0}" = "1" ] && ASSETS_N=0
PIDS=(); cleanup() { kill "${PIDS[@]}" 2>/dev/null || true; }; trap cleanup EXIT INT TERM
FR="$ROOT/stacks"; EXP="$MODEL/export.json"; JAR="$ROOT/java_service/target/rac-java.jar"
"$BIN/rac-server" --model "$EXP" --bind 127.0.0.1:9101 --workers 2 --demo --static-dir "$FR/svelte/dist" & PIDS+=($!)
"$PY" "$ROOT/python_service/server.py" --bind 127.0.0.1:9102 --model "$EXP" --clf "$MODEL/xgb_clf.json" --rul "$MODEL/xgb_rul.json" --demo --static-dir "$FR/react/dist" & PIDS+=($!)
"$PY" "$ROOT/python_service/server.py" --bind 127.0.0.1:9103 --model "$EXP" --clf "$MODEL/xgb_clf.json" --rul "$MODEL/xgb_rul.json" --demo --static-dir "$FR/angular/dist/browser" & PIDS+=($!)
java -Xms256m -Xmx1g -jar "$JAR" --bind 127.0.0.1:9104 --workers 2 --model "$EXP" --demo --static-dir "$FR/react/dist" & PIDS+=($!)
java -Xms256m -Xmx1g -jar "$JAR" --bind 127.0.0.1:9105 --workers 2 --model "$EXP" --demo --static-dir "$FR/angular/dist/browser" & PIDS+=($!)
# the dashboard itself
"$BIN/rac-server" --model "$EXP" --bind 127.0.0.1:${DASH_PORT:-8780} --workers 1 --demo --static-dir "$ROOT/dashboard/dist" --results-dir "$ROOT/results" & PIDS+=($!)
for p in 9101 9102 9103 9104 9105 ${DASH_PORT:-8780}; do for _ in $(seq 1 100); do curl -sf "http://127.0.0.1:$p/health" >/dev/null && break; sleep 0.2; done; done
START=$(python3 -c "import time; print(time.time()+3)")
for p in 9101 9102 9103 9104 9105 ${DASH_PORT:-8780}; do  # the last one also feeds the dashboard's own Live fleet tab
  "$BIN/rac-loadgen" --targets "http://127.0.0.1:$p" --data "$DATA" --assets "$ASSETS_N" $EXTRA --cycle-seconds "$CYCLE" --stagger --seed 7 --start-at "$START" \
    --duration 86400 --warmup 0 --out /dev/null 2>/dev/null & PIDS+=($!)
done
echo; echo "  Arena:  http://127.0.0.1:${DASH_PORT:-8780}/#arena   ($LOAD load, all five stacks receive the same telemetry)"; echo "  Stop with Ctrl-C"
wait
