"""Risk management: how big each trade is, and when to stop for the day."""
from __future__ import annotations

import math

from .config import Config


def size_position(equity: float, entry: float, stop: float, cfg: Config) -> float:
    """Fractional shares to trade.

    Sizes the trade so a stop-out costs `risk_per_trade` of equity, then caps
    the notional at `max_position_pct` of equity. Returns 0 when the trade is
    too big for the account (dust).
    """
    if equity <= 0 or entry <= 0:
        return 0.0
    per_share_risk = abs(entry - stop)
    if per_share_risk <= 0:
        return 0.0

    by_risk = (equity * cfg.risk_per_trade) / per_share_risk
    by_notional = (equity * cfg.max_position_pct) / entry
    qty = min(by_risk, by_notional)

    if qty * entry < 1.0:            # under $1 of stock is not worth an order
        return 0.0
    # Alpaca accepts 2-4 decimal fractional shares; floor so we never overspend
    return math.floor(qty * 100) / 100


class DailyGuard:
    """Tracks the day's starting equity and halts new entries after a loss cap."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.day: str | None = None
        self.start_equity: float | None = None

    def observe(self, day: str, equity: float) -> None:
        if day != self.day:
            self.day = day
            self.start_equity = equity

    @property
    def day_pnl_pct(self) -> float:
        if not self.start_equity:
            return 0.0
        return 0.0  # filled by caller, kept for clarity

    def pnl_pct(self, equity: float) -> float:
        if not self.start_equity:
            return 0.0
        return equity / self.start_equity - 1.0

    def halted(self, equity: float) -> bool:
        return self.pnl_pct(equity) <= -self.cfg.max_daily_loss

    def can_open(self, equity: float, open_positions: int) -> bool:
        return open_positions < self.cfg.max_positions and not self.halted(equity)
