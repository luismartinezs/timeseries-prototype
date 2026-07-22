"""Publish a synthetic outlier tick so you can watch the anomaly path fire.

    python src/inject_spike.py            # BTCUSDT, 5% above the last real price
    python src/inject_spike.py ETHUSDT 20 # ETHUSDT, 20% above

Real markets rarely move 3 sigma while you are watching a demo. This proves the
detector works without waiting for a flash crash.
"""

import json
import sys
import time
import urllib.parse
import urllib.request

from kafka import KafkaProducer

import config


def last_price(symbol: str) -> float:
    query = urllib.parse.urlencode({"symbols": json.dumps([symbol], separators=(",", ":"))})
    req = urllib.request.Request(
        f"{config.API_URL}?{query}", headers={"User-Agent": "ts-prototype/0.1"}
    )
    with urllib.request.urlopen(req, timeout=config.HTTP_TIMEOUT) as resp:
        row = json.loads(resp.read())[0]
    return (float(row["bidPrice"]) + float(row["askPrice"])) / 2


def main(argv: list[str]) -> int:
    symbol = argv[1] if len(argv) > 1 else config.SYMBOLS[0]
    pct = float(argv[2]) if len(argv) > 2 else 5.0

    mid = last_price(symbol) * (1 + pct / 100)
    tick = {
        "symbol": symbol,
        "bid": mid - 0.5,
        "ask": mid + 0.5,
        "mid": mid,
        "spread": 1.0,
        "bid_qty": 0.0,
        "ask_qty": 0.0,
        "ingested_at": time.time(),
        "synthetic": True,
    }

    producer = KafkaProducer(bootstrap_servers=config.BROKERS, acks=1)
    producer.send(config.TOPIC, key=symbol.encode(), value=json.dumps(tick).encode())
    producer.flush(timeout=10)
    producer.close()
    print(f"injected {symbol} @ {mid:,.2f} ({pct:+.1f}%) — watch the aggregator log")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
