#!/usr/bin/env bash
# Start each service, replay the golden trace and compare with the Python reference.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="${CARGO_TARGET_DIR:-$ROOT/rust/target}/release"
PY="${RAC_PYTHON:-python3}"
fail=0
run() {  # name port command...
  local name=$1 port=$2; shift 2
  "$@" >/dev/null 2>&1 & local pid=$!
  for _ in $(seq 1 100); do curl -sf "http://127.0.0.1:$port/health" >/dev/null && break; sleep 0.1; done
  printf '%-8s ' "$name"
  "$PY" "$ROOT/bench/conformance.py" --url "http://127.0.0.1:$port" || fail=1
  kill $pid 2>/dev/null; wait $pid 2>/dev/null
}
run rust   18080 "$BIN/rac-server" --model "$ROOT/models/export.json" --bind 127.0.0.1:18080 --workers 2
run python 18081 "$PY" "$ROOT/python_service/server.py" --bind 127.0.0.1:18081
run java   18082 java -jar "$ROOT/java_service/target/rac-java.jar" --bind 127.0.0.1:18082 --workers 2 --model "$ROOT/models/export.json"
exit $fail
