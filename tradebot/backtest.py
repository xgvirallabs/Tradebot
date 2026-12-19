"""Bar-by-bar backtester. No look-ahead:

* signals are read from the *previous closed* bar,
* entries fill at the next bar's open plus slippage,
* stops/targets are checked against the bar's high/low, and when both are
  touched in one bar the stop is assumed first (the pessimistic case),
* costs: slippage in basis points per side plus optional fee per order.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .config import Config
from .risk import DailyGuard, size_position
from .strategy import in_entry_window, prepare, should_flatten, signal_at


@dataclass
class Trade:
    symbol: str
    side: str
    qty: float
    entry_time: pd.Timestamp
    entry: float
    exit_time: pd.Timestamp
    exit: float
    reason: str

    @property
    def pnl(self) -> float:
        direction = 1 if self.side == "long" else -1
        return (self.exit - self.entry) * self.qty * direction

    @property
    def r_multiple(self) -> float:
        direction = 1 if self.side == "long" else -1
        risk = abs(self.entry) * 0 + abs(getattr(self, "_risk", 0.0) or 0.0)
        return self.pnl / risk if risk else 0.0


@dataclass
class _Open:
    symbol: str
    side: str
    qty: float
    entry: float
    stop: float
    target: float
    entry_time: pd.Timestamp
    risk_dollars: float


@dataclass
class Result:
    equity_curve: pd.Series
    trades: list[Trade] = field(default_factory=list)
    start_equity: float = 0.0

    # -- statistics --------------------------------------------------------
    @property
    def total_return(self) -> float:
        return float(self.equity_curve.iloc[-1] / self.start_equity - 1.0)

    @property
    def trading_days(self) -> int:
        return len(pd.Index(self.equity_curve.index.date).unique())

    @property
    def return_per_week(self) -> float:
        weeks = max(self.trading_days / 5.0, 1e-9)
        # compounded weekly rate implied by the total return
        return float((1.0 + self.total_return) ** (1.0 / weeks) - 1.0)

    @property
    def max_drawdown(self) -> float:
        curve = self.equity_curve
        return float((curve / curve.cummax() - 1.0).min())

    @property
    def win_rate(self) -> float:
        if not self.trades:
            return 0.0
        return sum(t.pnl > 0 for t in self.trades) / len(self.trades)

    @property
    def profit_factor(self) -> float:
        wins = sum(t.pnl for t in self.trades if t.pnl > 0)
        losses = -sum(t.pnl for t in self.trades if t.pnl <= 0)
        if losses == 0:
            return float("inf") if wins > 0 else 0.0
        return float(wins / losses)

    @property
    def avg_r(self) -> float:
        rs = [t.pnl / t._risk for t in self.trades if getattr(t, "_risk", 0) > 0]
        return float(sum(rs) / len(rs)) if rs else 0.0

    def summary(self) -> str:
        lines = [
            f"bars traded        : {len(self.equity_curve)}",
            f"trading days       : {self.trading_days}",
            f"trades             : {len(self.trades)}",
            f"start / end equity : {self.start_equity:,.2f} -> {self.equity_curve.iloc[-1]:,.2f}",
            f"total return       : {self.total_return * 100:,.2f}%",
            f"return per week    : {self.return_per_week * 100:,.2f}%",
            f"max drawdown       : {self.max_drawdown * 100:,.2f}%",
            f"win rate           : {self.win_rate * 100:,.1f}%",
            f"avg R per trade    : {self.avg_r:,.2f}",
            f"profit factor      : {self.profit_factor:,.2f}",
        ]
        return "\n".join(lines)


def run_backtest(
    data: dict[str, pd.DataFrame],
    cfg: Config,
    start_equity: float = 100.0,
    slippage_bps: float = 5.0,
    fee_per_order: float = 0.0,
) -> Result:
    if not data:
        raise ValueError("No bars to backtest.")

    prepared = {s: prepare(df, cfg) for s, df in data.items()}
    symbols = sorted(prepared)

    # one pass over the union of all timestamps
    timeline = sorted({ts for df in prepared.values() for ts in df.index})
    pointers = {s: 0 for s in symbols}
    index_of = {s: {ts: i for i, ts in enumerate(prepared[s].index)} for s in symbols}

    cash = start_equity
    open_pos: dict[str, _Open] = {}
    trades: list[Trade] = []
    curve: list[tuple[pd.Timestamp, float]] = []
    guard = DailyGuard(cfg)
    slip = slippage_bps / 10_000.0

    for ts in timeline:
        # 1. manage / exit on this bar
        for symbol, pos in list(open_pos.items()):
            i = index_of[symbol].get(ts)
            if i is None:
                continue
            bar = prepared[symbol].iloc[i]
            hi, lo, op, cl = float(bar["high"]), float(bar["low"]), float(bar["open"]), float(bar["close"])
            exit_price: float | None = None
            reason = ""
            if pos.side == "long":
                if lo <= pos.stop:                       # stop first (pessimistic)
                    exit_price, reason = min(op, pos.stop), "stop"
                elif hi >= pos.target:
                    exit_price, reason = max(op, pos.target), "target"
            else:
                if hi >= pos.stop:
                    exit_price, reason = max(op, pos.stop), "stop"
                elif lo <= pos.target:
                    exit_price, reason = min(op, pos.target), "target"
            if exit_price is None and should_flatten(ts, cfg):
                exit_price, reason = cl, "eod"
            if exit_price is not None:
                fill = exit_price * (1 - slip if pos.side == "long" else 1 + slip)
                direction = 1 if pos.side == "long" else -1
                cash += direction * (fill - pos.entry) * pos.qty - fee_per_order
                t = Trade(symbol, pos.side, pos.qty, pos.entry_time, pos.entry, ts, fill, reason)
                t._risk = pos.risk_dollars
                trades.append(t)
                del open_pos[symbol]

        # 2. mark to market for equity + daily guard
        equity = cash
        for symbol, pos in open_pos.items():
            i = index_of[symbol].get(ts)
            if i is not None:
                mark = float(prepared[symbol].iloc[i]["close"])
                direction = 1 if pos.side == "long" else -1
                equity += direction * (mark - pos.entry) * pos.qty
        guard.observe(str(pd.Timestamp(ts).date()), equity)
        curve.append((ts, equity))

        # 3. look for new entries on this bar's open, using the previous closed bar
        if not in_entry_window(ts, cfg) or not guard.can_open(equity, len(open_pos)):
            continue
        for symbol in symbols:
            if symbol in open_pos or len(open_pos) >= cfg.max_positions:
                continue
            i = index_of[symbol].get(ts)
            if i is None or i < 1:
                continue
            prev = i - 1
            sig = signal_at(prepared[symbol], prev, symbol, cfg)
            if sig is None:
                continue
            bar = prepared[symbol].iloc[i]
            direction = 1 if sig.side == "long" else -1
            entry = float(bar["open"]) * (1 + slip * direction)
            stop = entry - direction * sig.stop_dist
            target = entry + direction * sig.target_dist
            qty = size_position(equity, entry, stop, cfg)
            if qty <= 0:
                continue
            risk_dollars = abs(entry - stop) * qty
            open_pos[symbol] = _Open(symbol, sig.side, qty, entry, stop, target, ts, risk_dollars)
            cash -= fee_per_order

    return Result(pd.Series(dict(curve), name="equity"), trades, start_equity)
