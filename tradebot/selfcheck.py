"""Offline self-check: no API keys needed.

Run:  python -m tradebot.selfcheck

Builds synthetic 5-minute bars, checks the indicator/strategy plumbing and runs
the backtester end to end. It proves the code runs; it proves nothing about
real-market returns.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .backtest import run_backtest
from .config import Config
from .risk import DailyGuard, size_position
from .strategy import prepare, signal_at


def synthetic_bars(seed: int = 7, days: int = 10, bars_per_day: int = 78) -> pd.DataFrame:
    """A gentle uptrend with a few violent breakout bars per day."""
    rng = np.random.default_rng(seed)
    index = pd.DatetimeIndex(
        [
            pd.Timestamp("2024-03-01 09:30", tz="America/New_York")
            + pd.Timedelta(days=d, minutes=5 * b)
            for d in range(days)
            for b in range(bars_per_day)
        ]
    )
    price = 100.0
    rows = []
    for i in range(len(index)):
        drift = 0.01
        shock = rng.normal(0, 0.08)
        if i % bars_per_day == 40:          # one forced breakout per session
            drift += 0.9
        price = max(price * (1 + drift / 100) + shock, 1.0)
        high = price + abs(rng.normal(0, 0.05))
        low = price - abs(rng.normal(0, 0.05))
        volume = 1_000_000 * (2.5 if i % bars_per_day == 40 else 1.0) + rng.integers(0, 50_000)
        rows.append((price, high, low, price, volume))
    return pd.DataFrame(rows, index=index, columns=["open", "high", "low", "close", "volume"])


def main() -> None:
    cfg = Config(api_key="test", api_secret="test")

    # --- sizing -----------------------------------------------------------
    qty = size_position(equity=100.0, entry=50.0, stop=49.5, cfg=cfg)
    assert qty > 0, "expected a tradable size"
    assert qty * 50.0 <= 100.0 * cfg.max_position_pct + 1e-6, "notional cap breached"
    assert qty * 0.5 <= 100.0 * cfg.risk_per_trade + 1e-6, "risk cap breached"
    assert size_position(equity=0, entry=50, stop=49, cfg=cfg) == 0.0

    # --- guard ------------------------------------------------------------
    guard = DailyGuard(cfg)
    guard.observe("2024-03-01", 100.0)
    assert not guard.halted(99.0)
    assert guard.halted(96.5), "3% loss should halt the day"

    # --- features + signals ----------------------------------------------
    df = synthetic_bars()
    features = prepare(df, cfg)
    assert features["vwap"].notna().any(), "vwap should produce values"
    assert features["ema_fast"].iloc[-1] > 0 and features["atr"].iloc[-1] > 0

    signals = [
        signal_at(features, i, "TEST", cfg)
        for i in range(len(features))
    ]
    fired = [s for s in signals if s is not None]
    assert fired, "synthetic breakout bars should fire at least one signal"
    for s in fired:
        assert s.stop_dist > 0 and s.target_dist > 0
        assert s.side in ("long", "short")
    print(f"signals fired: {len(fired)} (of {len(features)} bars)")

    # --- backtest ---------------------------------------------------------
    result = run_backtest({"TEST": df}, cfg, start_equity=100.0)
    print(result.summary())

    # sanity: equity curve length equals timeline, drawdown never positive
    assert len(result.equity_curve) == len(df)
    assert result.max_drawdown <= 0.0
    print("\nselfcheck OK")


if __name__ == "__main__":
    main()
