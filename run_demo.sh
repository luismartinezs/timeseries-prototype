#!/usr/bin/env bash
# End-to-end smoke test: start producer + aggregator, let a window fill,
# inject a synthetic spike, then show the anomaly landing in DuckDB.
#
#   ./run_demo.sh [seconds_before_spike]
set -euo pipefail
cd "$(dirname "$0")"

PY=.venv/bin/python
LOGS=${LOGS:-.logs}
WARMUP=${1:-30}
mkdir -p "$LOGS"

cleanup() {
  [[ -n "${AGG_PID:-}" ]] && kill "$AGG_PID" 2>/dev/null || true
  [[ -n "${PROD_PID:-}" ]] && kill "$PROD_PID" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT

echo "==> producer"
$PY src/producer.py > "$LOGS/producer.log" 2>&1 &
PROD_PID=$!
sleep 1

echo "==> aggregator"
MIN_SAMPLES=${MIN_SAMPLES:-10} EMIT_SECONDS=${EMIT_SECONDS:-5} \
  $PY src/aggregator.py > "$LOGS/aggregator.log" 2>&1 &
AGG_PID=$!

echo "==> filling the window for ${WARMUP}s"
sleep "$WARMUP"

echo "==> injecting spike"
$PY src/inject_spike.py "${SYMBOL:-BTCUSDT}" "${PCT:-8}"
sleep 12

echo
echo "==> aggregator log (tail)"
tail -12 "$LOGS/aggregator.log"
echo
$PY src/query.py counts anomalies
