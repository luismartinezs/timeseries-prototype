"""DuckDB sink.

DuckDB is an embedded columnar engine: no server, no ports, one file. The
aggregator is the only writer, which is exactly the access pattern DuckDB wants
(one writer process, file-level lock).

We CHECKPOINT after every flush so the write-ahead log stays empty and the .duckdb
file on disk is always a consistent, readable snapshot. That is what lets
`query.py` read it from a second process.
"""

from pathlib import Path
from typing import Any, Sequence

import duckdb

SCHEMA = """
CREATE TABLE IF NOT EXISTS metrics (
    window_end   TIMESTAMP,
    symbol       VARCHAR,
    n_ticks      INTEGER,
    avg_mid      DOUBLE,
    min_mid      DOUBLE,
    max_mid      DOUBLE,
    stddev_mid   DOUBLE,
    avg_spread   DOUBLE,
    last_mid     DOUBLE,
    z_score      DOUBLE,
    peak_z       DOUBLE
);

CREATE TABLE IF NOT EXISTS anomalies (
    detected_at  TIMESTAMP,
    symbol       VARCHAR,
    last_mid     DOUBLE,
    avg_mid      DOUBLE,
    stddev_mid   DOUBLE,
    peak_z       DOUBLE,
    reason       VARCHAR
);
"""

METRIC_COLS = (
    "window_end, symbol, n_ticks, avg_mid, min_mid, max_mid, "
    "stddev_mid, avg_spread, last_mid, z_score, peak_z"
)
ANOMALY_COLS = "detected_at, symbol, last_mid, avg_mid, stddev_mid, peak_z, reason"


def connect(db_path: Path) -> duckdb.DuckDBPyConnection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    con.execute(SCHEMA)
    return con


def write(
    con: duckdb.DuckDBPyConnection,
    metrics: Sequence[tuple[Any, ...]],
    anomalies: Sequence[tuple[Any, ...]],
) -> None:
    """Append a batch and force it to disk. No-op when both batches are empty."""
    if not metrics and not anomalies:
        return
    con.begin()
    try:
        if metrics:
            con.executemany(
                f"INSERT INTO metrics ({METRIC_COLS}) VALUES (?,?,?,?,?,?,?,?,?,?,?)", metrics
            )
        if anomalies:
            con.executemany(
                f"INSERT INTO anomalies ({ANOMALY_COLS}) VALUES (?,?,?,?,?,?,?)", anomalies
            )
        con.commit()
    except Exception:
        con.rollback()
        raise
    con.execute("CHECKPOINT")
