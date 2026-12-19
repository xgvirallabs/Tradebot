"""Runtime configuration. Every field can be overridden with an env var."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


DEFAULT_SYMBOLS = ("SPY", "QQQ", "AAPL", "NVDA", "AMD", "TSLA")


def _env(name: str, default):
    raw = os.getenv(name)
    if raw is None:
        return default
    if isinstance(default, bool):
        return raw not in ("0", "false", "False", "")
    if isinstance(default, int):
        return int(raw)
    if isinstance(default, float):
        return float(raw)
    return raw


@dataclass
class Config:
    # --- credentials -----------------------------------------------------
    api_key: str = field(default_factory=lambda: os.getenv("ALPACA_API_KEY", ""))
    api_secret: str = field(default_factory=lambda: os.getenv("ALPACA_SECRET_KEY", ""))
    paper: bool = field(default_factory=lambda: _env("ALPACA_PAPER", True))

    # --- universe ---------------------------------------------------------
    symbols: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            s.strip().upper()
            for s in os.getenv("SYMBOLS", ",".join(DEFAULT_SYMBOLS)).split(",")
            if s.strip()
        )
    )

    # --- risk -------------------------------------------------------------
    risk_per_trade: float = field(default_factory=lambda: _env("RISK_PER_TRADE", 0.01))
    max_positions: int = field(default_factory=lambda: _env("MAX_POSITIONS", 2))
    max_daily_loss: float = field(default_factory=lambda: _env("MAX_DAILY_LOSS", 0.03))
    max_position_pct: float = field(default_factory=lambda: _env("MAX_POSITION_PCT", 0.50))

    # --- strategy ---------------------------------------------------------
    bar_minutes: int = field(default_factory=lambda: _env("BAR_MINUTES", 5))
    ema_fast: int = field(default_factory=lambda: _env("EMA_FAST", 9))
    ema_slow: int = field(default_factory=lambda: _env("EMA_SLOW", 21))
    atr_period: int = field(default_factory=lambda: _env("ATR_PERIOD", 14))
    breakout_lookback: int = field(default_factory=lambda: _env("BREAKOUT_LOOKBACK", 12))
    volume_mult: float = field(default_factory=lambda: _env("VOLUME_MULT", 1.5))
    atr_stop: float = field(default_factory=lambda: _env("ATR_STOP", 1.5))
    atr_target: float = field(default_factory=lambda: _env("ATR_TARGET", 2.5))

    # --- session (America/New_York) --------------------------------------
    entry_start: str = field(default_factory=lambda: _env("ENTRY_START", "09:45"))
    entry_end: str = field(default_factory=lambda: _env("ENTRY_END", "15:30"))
    flatten_at: str = field(default_factory=lambda: _env("FLATTEN_AT", "15:52"))

    # --- news blackout (optional, AnyAPI google.news) ----------------------
    anyapi_key: str = field(default_factory=lambda: os.getenv("ANYAPI_API_KEY", ""))
    news_blackout: bool = field(default_factory=lambda: _env("NEWS_BLACKOUT", True))
    news_sku: str = field(default_factory=lambda: _env("NEWS_SKU", "google.news"))
    news_timeframe: str = field(default_factory=lambda: _env("NEWS_TIMEFRAME", "1h"))
    news_lookback_minutes: int = field(default_factory=lambda: _env("NEWS_LOOKBACK_MINUTES", 10))

    # --- loop -------------------------------------------------------------
    poll_seconds: int = field(default_factory=lambda: _env("POLL_SECONDS", 30))

    @property
    def warmup_bars(self) -> int:
        """Bars needed before the first signal can be trusted."""
        return max(self.ema_slow, self.atr_period, self.breakout_lookback) + 5

    def validate(self) -> None:
        if not self.api_key or not self.api_secret:
            raise SystemExit(
                "Missing ALPACA_API_KEY / ALPACA_SECRET_KEY. "
                "Copy .env.example to .env and fill in paper keys from "
                "https://app.alpaca.markets/paper/dashboard/overview"
            )
        if self.ema_fast >= self.ema_slow:
            raise SystemExit("EMA_FAST must be shorter than EMA_SLOW.")
        if self.atr_stop <= 0 or self.atr_target <= 0:
            raise SystemExit("ATR_STOP and ATR_TARGET must be positive.")
        import re
        if not re.fullmatch(r"all|[1-9][0-9]*[hdwmy]", self.news_timeframe):
            raise SystemExit(
                "NEWS_TIMEFRAME must look like 1h, 2h, 30d, 6m (AnyAPI google.news)."
            )
