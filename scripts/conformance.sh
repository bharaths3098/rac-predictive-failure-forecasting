#!/usr/bin/env bash
# Start every service with every model, replay the golden trace and compare with the reference computation.
#   models: XGBoost on the synthetic fleet, XGBoost on C-MAPSS FD001, dense networks on the synthetic fleet
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="${CARGO_TARGET_DIR:-$ROOT/rust/target}/release"
PY="${RAC_PYTHON:-python3}"
fail=0
run() {  # label name port modeldir golden command...
  local label=$1 name=$2 port=$3 mdir=$4 gold=$5; shift 5
  "$@" >/dev/null 2>&1 & local pid=$!
  for _ in $(seq 1 150); do curl -sf "http://127.0.0.1:$port/health" >/dev/null && break; sleep 0.1; done
  printf '%-14s %-14s ' "$label" "$name"
  "$PY" "$ROOT/bench/conformance.py" --url "http://127.0.0.1:$port" --golden "$gold" || fail=1
  kill $pid 2>/dev/null; wait $pid 2>/dev/null
}
check() {  # label modeldir golden
  local label=$1 mdir=$2 gold=$3 exp="$2/export.json" c="$2/xgb_clf.json" r="$2/xgb_rul.json"
  run "$label" rust         18080 "$mdir" "$gold" "$BIN/rac-server" --model "$exp" --bind 127.0.0.1:18080 --workers 2
  run "$label" python       18081 "$mdir" "$gold" "$PY" "$ROOT/python_service/server.py" --bind 127.0.0.1:18081 --model "$exp" --clf "$c" --rul "$r"
  run "$label" python-tuned 18083 "$mdir" "$gold" "$PY" "$ROOT/python_service/server_tuned.py" --bind 127.0.0.1:18083 --model "$exp" --clf "$c" --rul "$r"
  run "$label" java         18082 "$mdir" "$gold" java -jar "$ROOT/java_service/target/rac-java.jar" --bind 127.0.0.1:18082 --workers 2 --model "$exp"
}
check "xgb-synthetic" "$ROOT/models" "$ROOT/data/golden"
[ -d "$ROOT/runs/cmapss_fd001/models" ] && [ -d "$ROOT/runs/cmapss_fd001/data/golden" ] && check "xgb-cmapss" "$ROOT/runs/cmapss_fd001/models" "$ROOT/runs/cmapss_fd001/data/golden"
[ -d "$ROOT/models_mlp" ] && [ -d "$ROOT/data/golden_mlp" ] && check "mlp-synthetic" "$ROOT/models_mlp" "$ROOT/data/golden_mlp"
exit $fail
