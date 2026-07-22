"""Pure window math. No I/O, no Kafka, no DuckDB — so it is trivially testable.

State is a plain dict: {symbol: deque[(timestamp, mid, spread)]}.
"""

import math
from collections import deque
from typing import NamedTuple

Sample = tuple[float, float, float]  # (epoch_seconds, mid, spread)
Window = deque[Sample]


class Stats(NamedTuple):
    n: int
    avg_mid: float
    min_mid: float
    max_mid: float
    stddev_mid: float
    avg_spread: float
    last_mid: float


def push(window: Window, sample: Sample, now: float, width_seconds: float) -> Window:
    """Append a sample and evict everything older than the window width."""
    window.append(sample)
    cutoff = now - width_seconds
    while window and window[0][0] < cutoff:
        window.popleft()
    return window


def summarize(window: Window) -> Stats | None:
    """Population stats over the window. None when the window is empty."""
    if not window:
        return None
    mids = [s[1] for s in window]
    spreads = [s[2] for s in window]
    n = len(mids)
    mean = sum(mids) / n
    variance = sum((m - mean) ** 2 for m in mids) / n
    return Stats(
        n=n,
        avg_mid=mean,
        min_mid=min(mids),
        max_mid=max(mids),
        stddev_mid=math.sqrt(variance),
        avg_spread=sum(spreads) / n,
        last_mid=mids[-1],
    )


def z_score(stats: Stats) -> float:
    """How many standard deviations the latest tick sits from the window mean.

    A flat market gives stddev ~= 0; we return 0.0 rather than dividing by it,
    because "no movement at all" is not an anomaly in this model.
    """
    if stats.stddev_mid <= 0:
        return 0.0
    return (stats.last_mid - stats.avg_mid) / stats.stddev_mid


def peak_z(window: Window, stats: Stats) -> float:
    """The largest signed deviation anywhere in the window, in sigmas.

    Scoring only the newest tick misses transient spikes: by the time the window
    is flushed, several normal ticks have usually arrived behind the spike and
    `last_mid` looks fine again. Anomaly detection therefore runs on this, and
    `z_score` is kept only as a "where is it right now" reading.

    Note the outlier inflates the stddev it is measured against, which caps the
    achievable score at roughly (n-1)/sqrt(n). With n>=20 that ceiling is ~4.2,
    comfortably above the default threshold of 3.
    """
    if not window or stats.stddev_mid <= 0:
        return 0.0
    worst = max(window, key=lambda s: abs(s[1] - stats.avg_mid))
    return (worst[1] - stats.avg_mid) / stats.stddev_mid


def classify(stats: Stats, z: float, min_samples: int, threshold: float) -> str | None:
    """Return an anomaly reason, or None if the window looks normal.

    `z` is expected to be the window's peak deviation (see `peak_z`).
    """
    if stats.n < min_samples:
        return None
    if abs(z) >= threshold:
        direction = "spike" if z > 0 else "drop"
        return f"price_{direction}_z{z:+.2f}"
    # Spread blowout: the bid/ask gap is a decent liquidity-stress proxy.
    if stats.avg_mid > 0 and stats.avg_spread / stats.avg_mid > 0.001:
        return "wide_spread"
    return None
