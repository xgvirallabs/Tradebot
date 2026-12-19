"""Indicator math. Pure pandas, no look-ahead: every function only uses
data up to and including the row it returns a value for."""
from __future__ import annotations

import numpy as np
import pandas as pd

NY = "America/New_York"


def ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(50.0)


def true_range(df: pd.DataFrame) -> pd.Series:
    prev_close = df["close"].shift(1)
    ranges = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - prev_close).abs(),
            (df["low"] - prev_close).abs(),
        ],
        axis=1,
    )
    return ranges.max(axis=1)


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    return true_range(df).ewm(alpha=1 / period, adjust=False).mean()


def _session_dates(index: pd.Index):
    idx = index.tz_convert(NY) if index.tz is not None else index
    return idx.date


def vwap(df: pd.DataFrame) -> pd.Series:
    """Session VWAP, reset every trading day."""
    typical = (df["high"] + df["low"] + df["close"]) / 3
    volume = df["volume"].astype(float).replace(0, np.nan)
    day = _session_dates(df.index)
    pv = (typical * volume).groupby(day).cumsum()
    vv = volume.groupby(day).cumsum()
    return pv / vv


def session_high(df: pd.DataFrame) -> pd.Series:
    day = _session_dates(df.index)
    return df["high"].groupby(day).cummax()


def session_low(df: pd.DataFrame) -> pd.Series:
    day = _session_dates(df.index)
    return df["low"].groupby(day).cummin()
