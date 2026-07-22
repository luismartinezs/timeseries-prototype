#!/usr/bin/env bash
# Run the whole stack locally: producer, aggregator, API, Astro dev server.
# Ctrl-C stops all four.
#
#   ./dev.sh
set -euo pipefail
cd "$(dirname "$0")"

PY=.venv/bin/python
LOGS=${LOGS:-.logs}
mkdir -p "$LOGS"

if [[ ! -x "$PY" ]]; then
  echo "No virtualenv. Run: make setup" >&2
  exit 1
fi

if ! docker compose ps --status running --quiet redpanda >/dev/null 2>&1 \
   || [[ -z "$(docker compose ps --status running --quiet redpanda)" ]]; then
  echo "Redpanda is not running. Starting it..."
  docker compose up -d
fi

# Astro 7 writes a lock file naming the running dev server. A hard kill leaves
# it behind, and the next start then refuses with "already running".
( cd web && bun run astro dev stop ) >/dev/null 2>&1 || true

pids=()
cleanup() {
  echo
  echo "stopping..."
  for pid in "${pids[@]:-}"; do kill "$pid" 2>/dev/null || true; done
  ( cd web && bun run astro dev stop ) >/dev/null 2>&1 || true
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

start() { # name, command...
  local name=$1; shift
  "$@" > "$LOGS/$name.log" 2>&1 &
  pids+=($!)
  echo "  $name  -> $LOGS/$name.log"
}

echo "starting:"
start producer   $PY src/producer.py
start aggregator $PY src/aggregator.py
start api        $PY api/server.py
# bun has no --cwd flag, so the subshell does the moving.
start web        bash -c "cd web && exec bun run dev"

echo
echo "  UI   http://localhost:4321"
echo "  API  http://127.0.0.1:8787/api/pipeline/health"
echo "  Redpanda Console  http://localhost:8080"
echo
echo "Ctrl-C to stop everything."
wait
