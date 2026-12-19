"""Live (paper) trading loop.

Run:  python -m tradebot.run

What it does each poll:
  1. flattens everything at FLATTEN_AT (15:52 New York) and stops trading,
  2. halts new entries after a -MAX_DAILY_LOSS day,
  3. fetches recent 5-minute bars, drops the still-forming bar,
  4. asks the strategy for a signal on the last closed bar,
  5. sends a bracket order (market entry + stop + target), sized by risk.py.

Exits are handled by Alpaca's bracket legs, so a crash of this process does
not leave a position unprotected (and orders are DAY orders, so they are
cancelled at the close).
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

import pandas as pd

from .broker import Broker
from .config import Config
from .news import NewsFilter
from .risk import DailyGuard, size_position
from .strategy import in_entry_window, prepare, should_flatten, signal_at

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("tradebot")


def drop_forming_bar(df: pd.DataFrame, minutes: int) -> pd.DataFrame:
    """Remove the newest bar if its period has not closed yet."""
    if df.empty:
        return df
    last = df.index[-1]
    now = pd.Timestamp(datetime.now(timezone.utc))
    if now - last < pd.Timedelta(minutes=minutes):
        return df.iloc[:-1]
    return df


def tick(broker: Broker, cfg: Config, guard: DailyGuard, news: NewsFilter) -> None:
    clock = broker.clock()
    now = pd.Timestamp(datetime.now(timezone.utc))
    if not clock.is_open:
        log.info("market closed (next open %s)", getattr(clock, "next_open", "?"))
        return

    equity = broker.equity()
    guard.observe(str(now.tz_convert("America/New_York").date()), equity)
    log.info("equity %.2f | day pnl %+.2f%%", equity, guard.pnl_pct(equity) * 100)

    if should_flatten(now, cfg):
        held = broker.positions()
        if held:
            log.info("flattening: %s", held)
            broker.flatten_all()
        return

    if guard.halted(equity):
        log.warning("daily loss limit hit (%.2f%%), no new entries", guard.pnl_pct(equity) * 100)
        return

    held = broker.positions()
    if len(held) >= cfg.max_positions:
        log.info("max positions open: %s", held)
        return
    if not in_entry_window(now, cfg):
        return

    frames = broker.bars(cfg.symbols, cfg.bar_minutes)
    for symbol in cfg.symbols:
        if symbol in held:
            continue
        df = frames.get(symbol)
        if df is None or len(df) < cfg.warmup_bars:
            continue
        df = drop_forming_bar(df, cfg.bar_minutes)
        if len(df) < cfg.warmup_bars:
            continue
        features = prepare(df, cfg)
        sig = signal_at(features, len(features) - 1, symbol, cfg)
        if sig is None:
            continue
        blocked, why = news.blackout(symbol)
        if blocked:
            log.info("%s signal skipped, news blackout: %s", symbol, why)
            continue
        direction = 1 if sig.side == "long" else -1
        entry = sig.ref_price
        stop = entry - direction * sig.stop_dist
        target = entry + direction * sig.target_dist
        qty = size_position(equity, entry, stop, cfg)
        if qty <= 0:
            log.info("%s skipped: account too small for one share of %.2f", symbol, entry)
            continue
        log.info("ENTRY %s %s qty=%.2f stop=%.2f target=%.2f | %s",
                 sig.side.upper(), symbol, qty, stop, target, sig.reason)
        try:
            broker.bracket_order(symbol, sig.side, qty, stop, target)
        except Exception as exc:  # noqa: BLE001 - keep the loop alive
            log.error("order failed for %s: %s", symbol, exc)
        break  # one entry per poll keeps this simple and auditable


def main() -> None:
    cfg = Config.from_env()
    broker = Broker(cfg)
    guard = DailyGuard(cfg)
    news = NewsFilter(cfg)
    log.info("tradebot starting (paper=%s, symbols=%s, risk %.1f%%/trade)",
             cfg.paper, ",".join(cfg.symbols), cfg.risk_per_trade * 100)
    while True:
        try:
            tick(broker, cfg, guard, news)
        except Exception as exc:  # noqa: BLE001
            log.exception("tick failed: %s", exc)
        time.sleep(cfg.poll_seconds)


if __name__ == "__main__":
    main()
