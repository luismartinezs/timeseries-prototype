"""Redpanda -> rolling windows -> DuckDB.

Consumes the tick stream, keeps a per-symbol rolling window in memory, and every
EMIT_SECONDS writes one aggregate row per symbol plus any anomaly rows.

Offsets are committed only after the DuckDB write succeeds, so a crash replays
the un-persisted ticks instead of silently losing them (at-least-once).
"""

import json
import signal
import sys
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any

from kafka import KafkaConsumer

import config
import store
import windows

sys.stdout.reconfigure(line_buffering=True)  # keep logs live when piped to a file

_running = True


def _stop(*_: Any) -> None:
    global _running
    _running = False


def _ts(epoch: float) -> datetime:
    return datetime.fromtimestamp(epoch, tz=timezone.utc)


def build_rows(
    state: dict[str, windows.Window], now: float
) -> tuple[list[tuple], list[tuple], list[str]]:
    """Turn current window state into (metric rows, anomaly rows, log lines)."""
    metrics: list[tuple] = []
    anomalies: list[tuple] = []
    logs: list[str] = []
    window_end = _ts(now)

    for symbol in sorted(state):
        # Evict stale samples even if nothing new arrived for this symbol.
        window = state[symbol]
        cutoff = now - config.WINDOW_SECONDS
        while window and window[0][0] < cutoff:
            window.popleft()

        stats = windows.summarize(window)
        if stats is None:
            continue

        z = windows.z_score(stats)
        peak = windows.peak_z(window, stats)
        metrics.append(
            (
                window_end, symbol, stats.n, stats.avg_mid, stats.min_mid, stats.max_mid,
                stats.stddev_mid, stats.avg_spread, stats.last_mid, z, peak,
            )
        )

        reason = windows.classify(stats, peak, config.MIN_SAMPLES, config.Z_THRESHOLD)
        if reason:
            anomalies.append(
                (window_end, symbol, stats.last_mid, stats.avg_mid, stats.stddev_mid, peak, reason)
            )
            logs.append(
                f"  !! ANOMALY {symbol:<9} {reason} "
                f"avg={stats.avg_mid:,.2f} range=[{stats.min_mid:,.2f}, {stats.max_mid:,.2f}]"
            )
        else:
            logs.append(
                f"  {symbol:<9} n={stats.n:<4} avg={stats.avg_mid:>12,.2f} "
                f"z={z:>+6.2f} peak_z={peak:>+6.2f} spread={stats.avg_spread:.4f}"
            )
    return metrics, anomalies, logs


def main() -> int:
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    consumer = KafkaConsumer(
        config.TOPIC,
        bootstrap_servers=config.BROKERS,
        group_id=config.CONSUMER_GROUP,
        auto_offset_reset="latest",
        enable_auto_commit=False,   # we commit after the DB write, not before
    )
    con = store.connect(config.DB_PATH)
    print(f"[aggregator] {config.BROKERS}/{config.TOPIC} -> {config.DB_PATH}")
    print(f"[aggregator] window={config.WINDOW_SECONDS}s emit={config.EMIT_SECONDS}s "
          f"z_threshold={config.Z_THRESHOLD}")

    state: dict[str, windows.Window] = defaultdict(deque)
    next_emit = time.time() + config.EMIT_SECONDS
    consumed = 0

    try:
        while _running:
            # poll() returns {TopicPartition: [records]} and blocks at most
            # timeout_ms, so the emit clock keeps ticking in a quiet stream.
            batches = consumer.poll(timeout_ms=500)
            now = time.time()
            for records in batches.values():
                for msg in records:
                    tick = json.loads(msg.value.decode())
                    windows.push(
                        state[tick["symbol"]],
                        (float(tick["ingested_at"]), float(tick["mid"]), float(tick["spread"])),
                        now,
                        config.WINDOW_SECONDS,
                    )
                    consumed += 1

            if now < next_emit:
                continue

            metrics, anomalies, logs = build_rows(state, now)
            store.write(con, metrics, anomalies)
            consumer.commit()

            if logs:
                print(f"[{_ts(now):%H:%M:%S}] consumed={consumed} rows={len(metrics)}")
                print("\n".join(logs))

            next_emit = now + config.EMIT_SECONDS
    finally:
        print("[aggregator] closing")
        consumer.close()
        con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
