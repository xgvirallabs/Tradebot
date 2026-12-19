"""Thin Alpaca wrapper. Paper account by default.

Bracket orders do the exits: entry market order + stop-loss + take-profit are
sent together and Alpaca manages them server side, so the bot does not need to
be running to be protected.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd

from .config import Config

try:  # imported lazily so the backtest/tests work without credentials
    from alpaca.data.enums import DataFeed
    from alpaca.data.historical import StockHistoricalDataClient
    from alpaca.data.requests import StockBarsRequest
    from alpaca.data.timeframe import TimeFrame, TimeFrameUnit
    from alpaca.trading.client import TradingClient
    from alpaca.trading.enums import OrderClass, OrderSide, TimeInForce
    from alpaca.trading.requests import (
        MarketOrderRequest,
        StopLossRequest,
        TakeProfitRequest,
    )
except ImportError:  # pragma: no cover
    TradingClient = None  # type: ignore


class Broker:
    def __init__(self, cfg: Config):
        if TradingClient is None:
            raise SystemExit("alpaca-py is not installed: pip install -r requirements.txt")
        cfg.validate()
        self.cfg = cfg
        self.trading = TradingClient(cfg.api_key, cfg.api_secret, paper=cfg.paper)
        self.data = StockHistoricalDataClient(cfg.api_key, cfg.api_secret)
        self.feed = DataFeed.IEX  # free plan: IEX real-time + delayed SIP

    # --- account ----------------------------------------------------------
    def clock(self):
        return self.trading.get_clock()

    def equity(self) -> float:
        return float(self.trading.get_account().equity)

    def positions(self) -> dict[str, float]:
        return {p.symbol: float(p.qty) for p in self.trading.get_all_positions()}

    # --- market data ------------------------------------------------------
    def bars(self, symbols, minutes: int, lookback_days: int = 3) -> dict[str, pd.DataFrame]:
        """5-minute bars (or `minutes`) for the last few days, ascending, UTC."""
        end = datetime.now(timezone.utc)
        start = end - timedelta(days=lookback_days)
        req = StockBarsRequest(
            symbol_or_symbols=list(symbols),
            timeframe=TimeFrame(minutes, TimeFrameUnit.Minute),
            start=start,
            end=end,
            feed=self.feed,
        )
        bar_set = self.data.get_stock_bars(req)
        out: dict[str, pd.DataFrame] = {}
        if bar_set is None or bar_set.df is None or bar_set.df.empty:
            return out
        df = bar_set.df
        for symbol in df.index.get_level_values(0).unique():
            frame = df.xs(symbol).copy()
            frame.index = pd.to_datetime(frame.index, utc=True)
            frame = frame[["open", "high", "low", "close", "volume"]].sort_index()
            out[symbol] = frame
        return out

    # --- orders -----------------------------------------------------------
    def bracket_order(self, symbol: str, side: str, qty: float, stop: float, target: float):
        """Market entry with attached stop-loss and take-profit."""
        order_side = OrderSide.BUY if side == "long" else OrderSide.SELL
        req = MarketOrderRequest(
            symbol=symbol,
            qty=round(qty, 2),
            side=order_side,
            time_in_force=TimeInForce.DAY,      # auto-cancels at the close
            order_class=OrderClass.BRACKET,
            take_profit=TakeProfitRequest(limit_price=round(target, 2)),
            stop_loss=StopLossRequest(stop_price=round(stop, 2)),
        )
        return self.trading.submit_order(req)

    def flatten_all(self) -> None:
        """Close every position and cancel working orders."""
        self.trading.close_all_positions(cancel_orders=True)
