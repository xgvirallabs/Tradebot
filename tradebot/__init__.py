"""A small, honest day-trading bot for Alpaca (paper by default).

Modules
-------
config      runtime settings (env overridable)
indicators  VWAP, EMA, ATR, RSI
strategy    breakout signal + feature preparation (shared by live and backtest)
risk        position sizing and daily guard rails
broker      thin Alpaca wrapper (orders, clock, positions)
backtest    bar-by-bar simulation + stats
run         live paper-trading loop
"""

__all__ = ["config", "indicators", "strategy", "risk", "broker", "backtest"]
