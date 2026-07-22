"""Tests for the pure window math. No broker, no database, runs in milliseconds.

    python3 tests/test_windows.py
"""

import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import windows  # noqa: E402


def test_evicts_samples_outside_the_window() -> None:
    w: windows.Window = deque()
    for t in range(100):
        windows.push(w, (float(t), 10.0, 0.1), now=float(t), width_seconds=10.0)
    assert len(w) == 11, len(w)          # t=89..99 inclusive
    assert w[0][0] == 89.0


def test_summarize_computes_population_stats() -> None:
    w: windows.Window = deque([(1.0, 10.0, 0.1), (2.0, 20.0, 0.3), (3.0, 30.0, 0.2)])
    s = windows.summarize(w)
    assert s is not None
    assert s.n == 3
    assert s.avg_mid == 20.0
    assert (s.min_mid, s.max_mid) == (10.0, 30.0)
    assert s.last_mid == 30.0
    assert abs(s.stddev_mid - 8.16496580927726) < 1e-9
    assert abs(s.avg_spread - 0.2) < 1e-9


def test_summarize_empty_window_is_none() -> None:
    assert windows.summarize(deque()) is None


def test_flat_market_scores_zero_not_infinity() -> None:
    w: windows.Window = deque([(float(t), 100.0, 0.01) for t in range(30)])
    s = windows.summarize(w)
    assert s is not None
    assert windows.z_score(s) == 0.0
    assert windows.classify(s, 0.0, min_samples=20, threshold=3.0) is None


def test_spike_is_flagged_once_enough_samples() -> None:
    w = deque([(float(t), 100.0 + (t % 3), 0.01) for t in range(40)])
    w.append((40.0, 200.0, 0.01))  # violent outlier, arrives last
    s = windows.summarize(w)
    assert s is not None
    peak = windows.peak_z(w, s)
    assert peak > 3.0, peak
    assert windows.classify(s, peak, min_samples=20, threshold=3.0).startswith("price_spike")


def test_spike_still_flagged_after_normal_ticks_follow_it() -> None:
    """The regression that motivated peak_z: last_mid looks fine, window does not."""
    w = deque([(float(t), 100.0 + (t % 3), 0.01) for t in range(40)])
    w.append((40.0, 200.0, 0.01))                                  # spike
    w.extend((float(41 + i), 101.0, 0.01) for i in range(5))       # back to normal
    s = windows.summarize(w)
    assert s is not None
    assert abs(windows.z_score(s)) < 3.0                           # last tick: unremarkable
    peak = windows.peak_z(w, s)
    assert peak > 3.0, peak                                        # window: obviously wrong
    assert windows.classify(s, peak, min_samples=20, threshold=3.0).startswith("price_spike")


def test_peak_z_flags_a_drop_with_negative_sign() -> None:
    w = deque([(float(t), 100.0 + (t % 3), 0.01) for t in range(40)])
    w.append((40.0, 10.0, 0.01))
    s = windows.summarize(w)
    assert s is not None
    assert windows.peak_z(w, s) < -3.0
    assert windows.classify(s, windows.peak_z(w, s), 20, 3.0).startswith("price_drop")


def test_peak_z_is_zero_on_a_flat_window() -> None:
    w = deque([(float(t), 100.0, 0.01) for t in range(30)])
    s = windows.summarize(w)
    assert s is not None
    assert windows.peak_z(w, s) == 0.0


def test_no_anomaly_before_min_samples() -> None:
    w = deque([(float(t), 100.0, 0.01) for t in range(5)] + [(5.0, 500.0, 0.01)])
    s = windows.summarize(w)
    assert s is not None
    assert windows.classify(s, windows.peak_z(w, s), min_samples=20, threshold=3.0) is None


def test_wide_spread_is_flagged() -> None:
    w: windows.Window = deque([(float(t), 100.0 + (t % 2), 5.0) for t in range(30)])
    s = windows.summarize(w)
    assert s is not None
    assert windows.classify(s, windows.z_score(s), 20, 3.0) == "wide_spread"


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_"):
            continue
        try:
            fn()
            print(f"  ok   {name}")
        except AssertionError as exc:
            failures += 1
            print(f"  FAIL {name}: {exc}")
    print(f"\n{'FAILED' if failures else 'all passed'} ({failures} failures)")
    raise SystemExit(1 if failures else 0)
