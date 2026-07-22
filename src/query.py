"""Read side. Run this any time; the aggregator can keep running.

DuckDB takes an exclusive file lock for the writing process, so a second process
cannot open the same file even read-only. Because the aggregator CHECKPOINTs
after every flush, the file on disk is always consistent, so we just copy it to
a scratch path and query the copy. For a prototype this is cheaper and clearer
than standing up a server-based store.
"""

import shutil
import sys
import tempfile
from pathlib import Path

import duckdb

import config

QUERIES: dict[str, str] = {
    "latest": """
        SELECT symbol, n_ticks, round(avg_mid, 2) AS avg_mid,
               round(last_mid, 2) AS last_mid, round(z_score, 2) AS z,
               round(peak_z, 2) AS peak_z, round(stddev_mid, 4) AS stddev, window_end
        FROM metrics
        QUALIFY row_number() OVER (PARTITION BY symbol ORDER BY window_end DESC) = 1
        ORDER BY symbol
    """,
    "anomalies": """
        SELECT detected_at, symbol, round(last_mid, 2) AS last_mid,
               round(avg_mid, 2) AS avg_mid, round(peak_z, 2) AS peak_z, reason
        FROM anomalies
        ORDER BY detected_at DESC
        LIMIT 25
    """,
    # Downsample the 5s rows into 1-minute OHLC-ish buckets. This is the thing
    # DuckDB is genuinely good at and a row store is not.
    "minutely": """
        SELECT time_bucket(INTERVAL '1 minute', window_end) AS minute,
               symbol,
               sum(n_ticks) AS ticks,
               round(min(min_mid), 2) AS low,
               round(max(max_mid), 2) AS high,
               round(avg(avg_mid), 2) AS avg,
               round(max(abs(peak_z)), 2) AS peak_abs_z
        FROM metrics
        GROUP BY 1, 2
        ORDER BY minute DESC, symbol
        LIMIT 40
    """,
    "counts": """
        SELECT 'metrics' AS table_name, count(*) AS rows, min(window_end) AS first,
               max(window_end) AS last FROM metrics
        UNION ALL
        SELECT 'anomalies', count(*), min(detected_at), max(detected_at) FROM anomalies
    """,
}


def open_snapshot(db_path: Path) -> duckdb.DuckDBPyConnection:
    try:
        return duckdb.connect(str(db_path), read_only=True)
    except duckdb.IOException:
        snapshot = Path(tempfile.gettempdir()) / f"{db_path.stem}.snapshot.duckdb"
        shutil.copy2(db_path, snapshot)
        print(f"(aggregator holds the write lock; querying snapshot {snapshot})\n")
        return duckdb.connect(str(snapshot), read_only=True)


def main(argv: list[str]) -> int:
    if not config.DB_PATH.exists():
        print(f"No database at {config.DB_PATH}. Run the aggregator first.", file=sys.stderr)
        return 1

    names = argv[1:] or ["counts", "latest", "anomalies"]
    unknown = [n for n in names if n not in QUERIES]
    if unknown:
        print(f"Unknown: {', '.join(unknown)}. Available: {', '.join(QUERIES)}", file=sys.stderr)
        return 1

    con = open_snapshot(config.DB_PATH)
    try:
        for name in names:
            print(f"=== {name} ===")
            con.sql(QUERIES[name]).show(max_rows=50)
            print()
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
