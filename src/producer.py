"""Scraper -> Redpanda.

Polls Binance's public bookTicker endpoint once a second and publishes one JSON
event per symbol. Keyed by symbol so all ticks for a symbol land on the same
partition and therefore stay ordered.

HTTP is done with stdlib urllib: one less dependency, and we only ever issue a
single GET.
"""

import json
import signal
import sys
import time
import urllib.parse
import urllib.request
from typing import Any, Iterator

from kafka import KafkaProducer
from kafka.admin import KafkaAdminClient, NewTopic
from kafka.errors import TopicAlreadyExistsError

import config

sys.stdout.reconfigure(line_buffering=True)  # keep logs live when piped to a file

_running = True


def _stop(*_: Any) -> None:
    global _running
    _running = False


def ensure_topic(brokers: list[str], topic: str, partitions: int = 3) -> None:
    """Create the topic up front so partition count is deterministic.

    Redpanda auto-creates topics, but auto-created ones get 1 partition. We want
    a few so the symbol key actually spreads work.
    """
    admin = KafkaAdminClient(bootstrap_servers=brokers)
    try:
        admin.create_topics([NewTopic(topic, num_partitions=partitions, replication_factor=1)])
        print(f"[producer] created topic {topic} ({partitions} partitions)")
    except TopicAlreadyExistsError:
        pass
    finally:
        admin.close()


def fetch_ticks(url: str, symbols: list[str], timeout: float) -> Iterator[dict[str, Any]]:
    """One GET -> one event per symbol. Yields nothing on a malformed response."""
    query = urllib.parse.urlencode({"symbols": json.dumps(symbols, separators=(",", ":"))})
    req = urllib.request.Request(f"{url}?{query}", headers={"User-Agent": "ts-prototype/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read())

    ingested_at = time.time()
    for row in payload:
        try:
            bid = float(row["bidPrice"])
            ask = float(row["askPrice"])
        except (KeyError, TypeError, ValueError):
            continue
        if bid <= 0 or ask <= 0:
            continue
        yield {
            "symbol": row["symbol"],
            "bid": bid,
            "ask": ask,
            "mid": (bid + ask) / 2,
            "spread": ask - bid,
            "bid_qty": float(row.get("bidQty", 0) or 0),
            "ask_qty": float(row.get("askQty", 0) or 0),
            "ingested_at": ingested_at,  # epoch seconds, float
        }


def main() -> int:
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    ensure_topic(config.BROKERS, config.TOPIC)

    producer = KafkaProducer(
        bootstrap_servers=config.BROKERS,
        linger_ms=50,
        acks=1,
    )
    print(f"[producer] -> {config.BROKERS} topic={config.TOPIC} symbols={config.SYMBOLS}")

    sent = errors = 0
    while _running:
        started = time.monotonic()
        try:
            for tick in fetch_ticks(config.API_URL, config.SYMBOLS, config.HTTP_TIMEOUT):
                producer.send(
                    config.TOPIC,
                    key=tick["symbol"].encode(),
                    value=json.dumps(tick).encode(),
                )
                sent += 1
        except Exception as exc:  # network blips must not kill the loop
            errors += 1
            print(f"[producer] fetch failed ({errors}): {exc}", file=sys.stderr)

        if sent and sent % 30 == 0:
            print(f"[producer] sent={sent} errors={errors}")

        # Drift-free pacing: sleep the remainder of the interval, not a flat 1s.
        time.sleep(max(0.0, config.POLL_SECONDS - (time.monotonic() - started)))

    print(f"[producer] draining... sent={sent}")
    producer.flush(timeout=10)
    producer.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
