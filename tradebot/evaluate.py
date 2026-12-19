"""Run the backtester on real Alpaca history before you trust the bot.

    python -m tradebot.evaluate --days 60 --equity 100

Reads the last N calendar days of bars for SYMBOLS and prints the stats, plus
a per-week return so you can compare with your goal.
"""
from __future__ import annotations

import argparse

from .backtest import run_backtest
from .broker import Broker
from .config import Config


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=60, help="calendar days of history")
    parser.add_argument("--equity", type=float, default=100.0, help="starting equity")
    parser.add_argument("--slippage-bps", type=float, default=5.0)
    args = parser.parse_args()

    cfg = Config.from_env()
    broker = Broker(cfg)
    data = broker.bars(cfg.symbols, cfg.bar_minutes, lookback_days=args.days)
    print(f"symbols with data: {sorted(data)}")

    result = run_backtest(
        data,
        cfg,
        start_equity=args.equity,
        slippage_bps=args.slippage_bps,
    )
    print(result.summary())

    by_reason: dict[str, int] = {}
    for t in result.trades:
        by_reason[t.reason] = by_reason.get(t.reason, 0) + 1
    print(f"exits by reason   : {by_reason}")

    weeks_needed = 4.0  # 30 days is ~4.3 weeks
    target_per_week = 5.99  # 100 -> 599 is +499%, i.e. x5.99
    print(
        f"\ngoal check: $100 -> $599 in ~{weeks_needed} weeks needs "
        f"{(target_per_week ** (1 / weeks_needed) - 1) * 100:,.1f}% per week compounded; "
        f"the backtest did {result.return_per_week * 100:,.2f}% per week."
    )


if __name__ == "__main__":
    main()
