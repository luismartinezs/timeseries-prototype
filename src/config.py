"""Single source of truth for every tunable in the pipeline.

Everything is overridable by environment variable so you can run two producers,
point at a remote broker, or tighten the anomaly threshold without touching code.
"""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

# --- Redpanda -----------------------------------------------------------
BROKERS = os.getenv("BROKERS", "localhost:19092").split(",")
TOPIC = os.getenv("TOPIC", "market.ticks")
CONSUMER_GROUP = os.getenv("CONSUMER_GROUP", "aggregator-v1")

# --- Source API ---------------------------------------------------------
# Binance bookTicker: public, keyless, no signup, ~1200 req/min allowance.
SYMBOLS = os.getenv("SYMBOLS", "BTCUSDT,ETHUSDT,SOLUSDT").split(",")
POLL_SECONDS = float(os.getenv("POLL_SECONDS", "1.0"))
API_URL = os.getenv("API_URL", "https://api.binance.com/api/v3/ticker/bookTicker")
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "5.0"))

# --- Aggregation --------------------------------------------------------
WINDOW_SECONDS = float(os.getenv("WINDOW_SECONDS", "60"))   # rolling window width
EMIT_SECONDS = float(os.getenv("EMIT_SECONDS", "5"))        # how often we flush a row
MIN_SAMPLES = int(os.getenv("MIN_SAMPLES", "20"))           # before anomaly scoring starts
Z_THRESHOLD = float(os.getenv("Z_THRESHOLD", "3.0"))        # |z| above this = anomaly

# --- Storage ------------------------------------------------------------
DB_PATH = Path(os.getenv("DB_PATH", str(DATA_DIR / "metrics.duckdb")))
