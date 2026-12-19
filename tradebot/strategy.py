"""Signal generation, shared by the live loop and the backtester.

`prepare` adds all feature columns once, causally. `signal_at` reads a single
closed bar out of that frame. Stops and targets are returned as *distances*
(in dollars), so whoever fills the order can anchor them to the real fill price
instead of the signal bar's close.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import indicators as ind
from .config import Config


@dataclass
class Signal:
    symbol: str
    side: str            # "long" | "short"
    ref_price: float     # close of the signal bar
    stop_dist: float     # dollars
    target_dist: float   # dollars
    strength: float      # VWAP/EMA/volume confluence score, 0..3
    reason: str


def prepare(df: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """Add causal feature columns. Input must be sorted ascending by time."""
    out = df.copy().sort_index()
    out["vwap"] = ind.vwap(out)
    out["ema_fast"] = ind.ema(out["close"], cfg.ema_fast)
    out["ema_slow"] = ind.ema(out["close"], cfg.ema_slow)
    out["atr"] = ind.atr(out, cfg.atr_period)
    # everything volume-based is shifted one bar so it never sees the bar it trades
    out["vol_ma"] = out["volume"].rolling(cfg.breakout_lookback).mean().shift(1)
    out["hi_n"] = out["high"].rolling(cfg.breakout_lookback).max().shift(1)
    out["lo_n"] = out["low"].rolling(cfg.breakout_lookback).min().shift(1)
    out["atr_ma"] = out["atr"].rolling(10).mean()
    return out


def _finite(*values: float) -> bool:
    return all(v is not None and np.isfinite(v) for v in values)


def signal_at(features: pd.DataFrame, i: int, symbol: str, cfg: Config) -> Signal | None:
    """Evaluate the last *closed* bar at position `i`."""
    if i < max(cfg.breakout_lookback, cfg.atr_period, cfg.ema_slow) + 1:
        return None

    row = features.iloc[i]
    close = float(row["close"])
    vwap = float(row["vwap"]) if np.isfinite(row["vwap"]) else np.nan
    ema_f, ema_s = float(row["ema_fast"]), float(row["ema_slow"])
    atr = float(row["atr"])
    vol, vol_ma = float(row["volume"]), float(row["vol_ma"])
    hi_n, lo_n = float(row["hi_n"]), float(row["lo_n"])
    if not _finite(close, vwap, ema_f, ema_s, atr, vol_ma, hi_n, lo_n) or atr <= 0:
        return None

    volume_ok = vol > cfg.volume_mult * vol_ma
    if not volume_ok:
        return None

    stop_dist = atr * cfg.atr_stop
    target_dist = atr * cfg.atr_target
    if close - stop_dist <= 0:
        return None

    strength = 0.0
    # long: above session VWAP, fast EMA above slow, breaking the N-bar high
    if close > vwap and ema_f > ema_s and close > hi_n:
        strength = 1.0 + float(ema_f > ema_s) + float(close > vwap)
        return Signal(
            symbol=symbol,
            side="long",
            ref_price=close,
            stop_dist=stop_dist,
            target_dist=target_dist,
            strength=strength,
            reason=f"close {close:.2f} > {cfg.breakout_lookback}-bar high {hi_n:.2f}, "
                   f"vol {vol/vol_ma:.1f}x, ema{cfg.ema_fast}>{cfg.ema_slow}, above vwap",
        )
    # short: mirror image
    if close < vwap and ema_f < ema_s and close < lo_n:
        strength = 1.0 + float(ema_f < ema_s) + float(close < vwap)
        return Signal(
            symbol=symbol,
            side="short",
            ref_price=close,
            stop_dist=stop_dist,
            target_dist=target_dist,
            strength=strength,
            reason=f"close {close:.2f} < {cfg.breakout_lookback}-bar low {lo_n:.2f}, "
                   f"vol {vol/vol_ma:.1f}x, ema{cfg.ema_fast}<{cfg.ema_slow}, below vwap",
        )
    return None


def in_entry_window(ts_utc: pd.Timestamp, cfg: Config) -> bool:
    """True between ENTRY_START and ENTRY_END, New York time."""
    local = ts_utc.tz_convert(ind.NY) if ts_utc.tzinfo is not None else ts_utc
    hhmm = local.strftime("%H:%M")
    return cfg.entry_start <= hhmm < cfg.entry_end


def should_flatten(ts_utc: pd.Timestamp, cfg: Config) -> bool:
    local = ts_utc.tz_convert(ind.NY) if ts_utc.tzinfo is not None else ts_utc
    return local.strftime("%H:%M") >= cfg.flatten_at
