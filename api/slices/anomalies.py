"""Slice: anomalies.

The flagged-windows feed and its summary counts.

Reads the `anomalies` table, written by src/aggregator.py. Note the aggregator
writes one row per flush while an odd sample is still inside the rolling window,
so a single real event shows up as a run of rows. `grouped` collapses those runs
into incidents, which is what a person actually wants to look at.
"""

from typing import Any

import shared


@shared.route("/api/anomalies")
def list_anomalies(params: dict[str, list[str]]) -> dict[str, Any]:
    limit = shared.as_int(params, "limit", 50, 1, 500)
    symbol = shared.one(params, "symbol")

    where, args = "", []
    if symbol:
        where, args = "WHERE symbol = ?", [symbol]
    args.append(limit)

    con = shared.db()
    try:
        rows = con.execute(
            f"""SELECT detected_at, symbol, last_mid, avg_mid, stddev_mid, peak_z, reason
                FROM anomalies {where} ORDER BY detected_at DESC LIMIT ?""",
            args,
        ).fetchall()
        by_symbol = con.execute(
            """SELECT symbol, count(*), max(abs(peak_z)), max(detected_at)
               FROM anomalies GROUP BY symbol ORDER BY symbol"""
        ).fetchall()
        total = con.execute("SELECT count(*) FROM anomalies").fetchone()[0]
    finally:
        con.close()

    return {
        "total": total,
        "items": [
            {"detectedAt": r[0].isoformat(), "symbol": r[1], "lastMid": r[2],
             "avgMid": r[3], "stddevMid": r[4], "peakZ": r[5], "reason": r[6],
             "kind": r[6].split("_z")[0]}
            for r in rows
        ],
        "bySymbol": [
            {"symbol": r[0], "count": r[1], "worstZ": r[2],
             "lastAt": r[3].isoformat() if r[3] else None}
            for r in by_symbol
        ],
    }


@shared.route("/api/anomalies/incidents")
def incidents(params: dict[str, list[str]]) -> dict[str, Any]:
    """Collapse consecutive flags for the same (symbol, kind) into one incident.

    Two flags belong to the same incident when they are within one window width
    of each other, because that is exactly how long an odd sample lingers.
    """
    gap = shared.config.WINDOW_SECONDS
    con = shared.db()
    try:
        rows = con.execute(
            """SELECT detected_at, symbol, peak_z, reason
               FROM anomalies ORDER BY symbol, detected_at"""
        ).fetchall()
    finally:
        con.close()

    grouped: list[dict[str, Any]] = []
    for at, symbol, peak_z, reason in rows:
        kind = reason.split("_z")[0]
        prev = grouped[-1] if grouped else None
        same_run = (
            prev is not None
            and prev["symbol"] == symbol
            and prev["kind"] == kind
            and (at - prev["_last"]).total_seconds() <= gap
        )
        if same_run:
            prev["flags"] += 1
            prev["_last"] = at
            prev["endedAt"] = at.isoformat()
            if abs(peak_z) > abs(prev["worstZ"]):
                prev["worstZ"] = peak_z
        else:
            grouped.append({
                "symbol": symbol, "kind": kind, "flags": 1, "worstZ": peak_z,
                "startedAt": at.isoformat(), "endedAt": at.isoformat(), "_last": at,
            })

    for g in grouped:
        g.pop("_last", None)
    grouped.sort(key=lambda g: g["startedAt"], reverse=True)
    return {"incidents": grouped, "collapsedFrom": len(rows)}
