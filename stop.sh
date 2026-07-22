#!/usr/bin/env bash
# Stop everything dev.sh started. Safe to run when nothing is up.
cd "$(dirname "$0")"
( cd web && bun run astro dev stop ) >/dev/null 2>&1 || true
for pat in 'src/producer.py' 'src/aggregator.py' 'api/server.py'; do
  pkill -f "$pat" 2>/dev/null || true
done
echo "stopped local processes (containers left running; use 'make down' for those)"
