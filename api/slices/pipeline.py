"""Slice: pipeline trace.

Captures one real sample of the data at each layer of the stack so the UI can
show what a price actually looks like as it moves through: raw API reply,
message on the topic, window held in memory with its score, row in DuckDB.

Everything returned here is captured live. Nothing is illustrative. Each stage
degrades independently: if the broker is down you still get the API and DuckDB
stages, with an `error` on the one that failed.
"""

import json
import urllib.parse
import urllib.request
from collections import deque
from typing import Any

from kafka import KafkaConsumer, TopicPartition

import shared
import store
import windows


def _api_stage(symbol: str) -> dict[str, Any]:
    q = urllib.parse.urlencode({"symbols": json.dumps([symbol], separators=(",", ":"))})
    url = f"{shared.config.API_URL}?{q}"
    req = urllib.request.Request(url, headers={"User-Agent": "ts-prototype/0.1"})
    with urllib.request.urlopen(req, timeout=shared.config.HTTP_TIMEOUT) as resp:
        body = json.loads(resp.read())
    return {
        "url": f'{shared.config.API_URL}?symbols=["{symbol}"]',
        "body": body,
        "shape": "one HTTP reply",
    }


def _read_tail(limit: int = 240) -> list[dict[str, Any]]:
    """Read the recent tail of the topic without joining the aggregator's group.

    The end offsets are snapshotted *before* consuming and used as the stop line.
    Reading a fixed count instead would drain the backlog and then sit waiting for
    new messages, which arrive about three a second, so asking for 400 blocked for
    the best part of a minute. Bounded by the backlog that already exists, this
    returns in well under a second.
    """
    consumer = KafkaConsumer(
        bootstrap_servers=shared.config.BROKERS,
        enable_auto_commit=False,
        consumer_timeout_ms=2000,
    )
    try:
        parts = consumer.partitions_for_topic(shared.config.TOPIC) or set()
        tps = [TopicPartition(shared.config.TOPIC, p) for p in parts]
        if not tps:
            return []
        consumer.assign(tps)

        ends, begins = consumer.end_offsets(tps), consumer.beginning_offsets(tps)
        per_part = max(1, limit // len(tps))
        starts = {tp: max(begins[tp], ends[tp] - per_part) for tp in tps}
        for tp in tps:
            consumer.seek(tp, starts[tp])

        # How many messages already exist between where we seeked and the tail.
        available = sum(max(0, ends[tp] - starts[tp]) for tp in tps)
        want = min(limit, available)
        if want <= 0:
            return []

        out: list[dict[str, Any]] = []
        for msg in consumer:
            out.append({
                "topic": msg.topic, "partition": msg.partition, "offset": msg.offset,
                "timestampMs": msg.timestamp,
                "key": msg.key.decode() if msg.key else None,
                "value": json.loads(msg.value.decode()),
                "valueBytes": len(msg.value),
            })
            if len(out) >= want:
                break
        return out
    finally:
        consumer.close()


def _window_stage(msgs: list[dict[str, Any]], symbol: str) -> dict[str, Any] | None:
    """Recompute the aggregator's in-memory state from those same messages."""
    picked = sorted(
        (m for m in msgs if m["key"] == symbol), key=lambda m: m["value"]["ingested_at"]
    )
    if len(picked) < 3:
        return None

    w: windows.Window = deque()
    now = picked[-1]["value"]["ingested_at"]
    for m in picked:
        v = m["value"]
        windows.push(w, (v["ingested_at"], v["mid"], v["spread"]),
                     now, shared.config.WINDOW_SECONDS)

    stats = windows.summarize(w)
    if stats is None:
        return None
    peak = windows.peak_z(w, stats)
    return {
        "heldCount": len(w),
        "heldSample": [{"t": round(t, 3), "mid": mid, "spread": round(sp, 6)}
                       for t, mid, sp in list(w)[-4:]],
        "stats": {
            "n": stats.n, "avgMid": stats.avg_mid, "minMid": stats.min_mid,
            "maxMid": stats.max_mid, "stddevMid": stats.stddev_mid,
            "avgSpread": stats.avg_spread, "lastMid": stats.last_mid,
        },
        "zScore": windows.z_score(stats),
        "peakZ": peak,
        "threshold": shared.config.Z_THRESHOLD,
        "verdict": windows.classify(
            stats, peak, shared.config.MIN_SAMPLES, shared.config.Z_THRESHOLD
        ) or "normal",
        "shape": f"{len(w)} events → 7 numbers",
    }


def _storage_stage() -> dict[str, Any]:
    con = shared.db()
    try:
        metric_cols = [c.strip() for c in store.METRIC_COLS.split(",")]
        anomaly_cols = [c.strip() for c in store.ANOMALY_COLS.split(",")]
        metric = con.execute(
            f"SELECT {store.METRIC_COLS} FROM metrics ORDER BY window_end DESC LIMIT 1"
        ).fetchall()
        anomaly = con.execute(
            f"SELECT {store.ANOMALY_COLS} FROM anomalies ORDER BY detected_at DESC LIMIT 1"
        ).fetchall()
        rollup_sql = (
            "SELECT symbol, count(*) AS windows,\n"
            "       round(avg(avg_mid), 2) AS avg_price,\n"
            "       round(max(abs(peak_z)), 2) AS worst_z\n"
            "FROM metrics GROUP BY symbol ORDER BY symbol"
        )
        rollup = con.execute(rollup_sql).fetchall()
    finally:
        con.close()
    return {
        "metricCols": metric_cols,
        "metricRow": [str(v) for v in metric[0]] if metric else [],
        "anomalyCols": anomaly_cols,
        "anomalyRow": [str(v) for v in anomaly[0]] if anomaly else [],
        "rollupSql": rollup_sql,
        "rollupCols": ["symbol", "windows", "avg_price", "worst_z"],
        "rollupRows": [[str(v) for v in r] for r in rollup],
        "shape": "one row every "
                 f"{shared.config.EMIT_SECONDS:g}s per coin",
    }


@shared.route("/api/pipeline/trace")
def trace(params: dict[str, list[str]]) -> dict[str, Any]:
    symbol = shared.one(params, "symbol", shared.config.SYMBOLS[0])
    out: dict[str, Any] = {"symbol": symbol, "stages": {}}

    for name, fn in (("api", lambda: _api_stage(symbol)),):
        try:
            out["stages"][name] = fn()
        except Exception as exc:
            out["stages"][name] = {"error": f"{type(exc).__name__}: {exc}"}

    try:
        msgs = _read_tail()
        picked = [m for m in msgs if m["key"] == symbol] or msgs
        if picked:
            latest = picked[-1]
            out["stages"]["event"] = {**latest,
                                      "shape": f"{latest['valueBytes']} bytes on the queue"}
        else:
            out["stages"]["event"] = {"error": "topic is empty; is the producer running?"}
        out["stages"]["window"] = _window_stage(msgs, symbol) or {
            "error": f"not enough recent {symbol} messages on the topic"
        }
    except Exception as exc:
        err = {"error": f"{type(exc).__name__}: {exc}"}
        out["stages"]["event"] = out["stages"]["window"] = err

    try:
        out["stages"]["storage"] = _storage_stage()
    except Exception as exc:
        out["stages"]["storage"] = {"error": f"{type(exc).__name__}: {exc}"}

    return out


@shared.route("/api/pipeline/health")
def health(_params: dict[str, list[str]]) -> dict[str, Any]:
    """Is each layer actually up? Drives the status strip in the UI."""
    status: dict[str, Any] = {}

    try:
        consumer = KafkaConsumer(bootstrap_servers=shared.config.BROKERS,
                                 consumer_timeout_ms=2000)
        try:
            parts = consumer.partitions_for_topic(shared.config.TOPIC) or set()
            status["broker"] = {"up": True, "topic": shared.config.TOPIC,
                                "partitions": len(parts)}
        finally:
            consumer.close()
    except Exception as exc:
        status["broker"] = {"up": False, "error": str(exc)}

    try:
        con = shared.db()
        try:
            rows, last = con.execute(
                "SELECT count(*), max(window_end) FROM metrics"
            ).fetchone()
            status["storage"] = {"up": True, "rows": rows,
                                 "lastWindow": last.isoformat() if last else None}
        finally:
            con.close()
    except Exception as exc:
        status["storage"] = {"up": False, "error": str(exc)}

    return status
