"""Slice: window metrics.

Everything the UI needs to draw the per-symbol charts. Route, query, shaping and
the response contract all live in this file.

Reads the `metrics` table, written by src/aggregator.py.
"""

from typing import Any

import shared


@shared.route("/api/metrics")
def list_metrics(params: dict[str, list[str]]) -> dict[str, Any]:
    """Per-symbol series, newest `limit` windows, oldest first for plotting."""
    limit = shared.as_int(params, "limit", 240, 10, 2000)
    symbol = shared.one(params, "symbol")

    where, args = "", []
    if symbol:
        where, args = "WHERE symbol = ?", [symbol]

    con = shared.db()
    try:
        rows = con.execute(
            f"""
            SELECT symbol, window_end, n_ticks, avg_mid, min_mid, max_mid,
                   stddev_mid, avg_spread, last_mid, z_score, peak_z
            FROM ( SELECT *, row_number() OVER
                     (PARTITION BY symbol ORDER BY window_end DESC) AS rn
                   FROM metrics {where} )
            WHERE rn <= {limit}
            ORDER BY symbol, window_end
            """,
            args,
        ).fetchall()
        flagged = con.execute(
            "SELECT symbol, detected_at FROM anomalies ORDER BY detected_at"
        ).fetchall()
        span = con.execute(
            "SELECT min(window_end), max(window_end), count(*) FROM metrics"
        ).fetchone()
    finally:
        con.close()

    marks: dict[str, list[str]] = {}
    for sym, at in flagged:
        marks.setdefault(sym, []).append(at.isoformat())

    series: dict[str, dict[str, Any]] = {}
    for r in rows:
        sym = r[0]
        s = series.setdefault(sym, {"symbol": sym, "points": [], "flaggedAt": marks.get(sym, [])})
        s["points"].append({
            "windowEnd": r[1].isoformat(),
            "nTicks": r[2],
            "avgMid": r[3],
            "minMid": r[4],
            "maxMid": r[5],
            "stddevMid": r[6],
            "avgSpread": r[7],
            "lastMid": r[8],
            "zScore": r[9],
            "peakZ": r[10],
        })

    return {
        "series": [series[k] for k in sorted(series)],
        "totalWindows": span[2] or 0,
        "firstWindow": span[0].isoformat() if span[0] else None,
        "lastWindow": span[1].isoformat() if span[1] else None,
        "config": {
            "windowSeconds": shared.config.WINDOW_SECONDS,
            "emitSeconds": shared.config.EMIT_SECONDS,
            "zThreshold": shared.config.Z_THRESHOLD,
            "minSamples": shared.config.MIN_SAMPLES,
            "pollSeconds": shared.config.POLL_SECONDS,
        },
    }


@shared.route("/api/metrics/minutely")
def minutely(params: dict[str, list[str]]) -> dict[str, Any]:
    """The downsample that justifies a columnar store: 5s rows into 1m buckets."""
    limit = shared.as_int(params, "limit", 60, 1, 500)
    con = shared.db()
    try:
        rows = con.execute(
            """
            SELECT time_bucket(INTERVAL '1 minute', window_end) AS minute, symbol,
                   sum(n_ticks) AS ticks, min(min_mid) AS low, max(max_mid) AS high,
                   avg(avg_mid) AS avg, max(abs(peak_z)) AS peakAbsZ
            FROM metrics GROUP BY 1, 2 ORDER BY minute DESC, symbol
            LIMIT ?
            """,
            [limit],
        ).fetchall()
    finally:
        con.close()
    return {
        "buckets": [
            {"minute": r[0].isoformat(), "symbol": r[1], "ticks": int(r[2]),
             "low": r[3], "high": r[4], "avg": r[5], "peakAbsZ": r[6]}
            for r in rows
        ]
    }
