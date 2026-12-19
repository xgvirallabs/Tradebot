"""Optional news blackout filter, powered by AnyAPI (getanyapi.com).

Uses the `google.news` endpoint (inputSchema checked live: query, timeframe,
gl, hl). Unlike `google.search`, its articles carry a real UTC publish time
(`createdUtc`, epoch seconds), which is what makes a "fresh news" check
trustworthy.

Before an entry the bot asks for headlines about the symbol from the last
`news_timeframe` (default 1h). If a relevant headline is younger than
`news_lookback_minutes` (default 10), the entry is skipped: a volume spike that
is really a headline is the one breakout most likely to reverse on you.

Measured facts (AnyAPI trailing 30 days, at build time):
* price: $0.00059 per request ($0.59 / 1k requests), flat per request;
* latency: p50 ~1.4 s, p99 ~8.4 s (timeout below is set to 30 s);
* called once per fired signal, not per poll.

Rules:
* fail-open — any error (no key, network, schema mismatch) means "no blackout",
  so a data problem can never block trading;
* only headlines whose title or snippet names the symbol/company can block;
* every call logs what it cost (`costUsd`).
"""
from __future__ import annotations

import logging
import re
import time

import requests

from .config import Config

log = logging.getLogger("tradebot.news")

BASE = "https://api.getanyapi.com"

# what to ask google.news for, per symbol
SYMBOL_QUERIES = {
    "SPY": "S&P 500 stock news",
    "QQQ": "Nasdaq 100 stock news",
    "AAPL": "Apple stock news",
    "NVDA": "Nvidia stock news",
    "AMD": "AMD stock news",
    "TSLA": "Tesla stock news",
    "MSFT": "Microsoft stock news",
    "META": "Meta stock news",
    "AMZN": "Amazon stock news",
}

# words in a headline that make it *about* the symbol, not the market in general
SYMBOL_TERMS = {
    "SPY": ("s&p", "s&p 500", "sp500", "spy"),
    "QQQ": ("nasdaq", "qqq"),
    "AAPL": ("apple", "aapl", "iphone"),
    "NVDA": ("nvidia", "nvda", "jensen"),
    "AMD": ("amd",),
    "TSLA": ("tesla", "tsla", "musk"),
    "MSFT": ("microsoft", "msft"),
    "META": ("meta", "facebook", "instagram"),
    "AMZN": ("amazon", "amzn"),
}


def _minutes_since(value) -> float | None:
    """Age in minutes of an epoch timestamp (s or ms), ISO stamp or '2 hours ago'."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        secs = float(value)
        if secs > 1e12:          # milliseconds
            secs /= 1000.0
        if secs < 1e9:            # relative seconds, not an epoch stamp
            return secs / 60.0
        return max(0.0, (time.time() - secs) / 60.0)
    text = str(value).strip().lower()
    if text in ("just now", "now", "moment ago", "seconds ago"):
        return 0.0
    m = re.search(r"(\d+)\s*(second|minute|hour|day|week)s?\s*ago", text)
    if m:
        n, unit = float(m.group(1)), m.group(2)
        return n * {"second": 1 / 60, "minute": 1, "hour": 60, "day": 1440, "week": 10080}[unit]
    try:
        from datetime import datetime, timezone
        stamp = datetime.fromisoformat(text.replace("z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - stamp).total_seconds() / 60.0)
    except Exception:  # noqa: BLE001 - not a date we understand
        return None


class NewsFilter:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.enabled = bool(cfg.news_blackout and cfg.anyapi_key)
        self._session = requests.Session()
        self._session.headers["Authorization"] = f"Bearer {cfg.anyapi_key}"
        if not self.enabled:
            log.info("news blackout off (no ANYAPI_API_KEY or NEWS_BLACKOUT=0)")

    def headlines(self, symbol: str) -> list[tuple[str, str, float | None]]:
        """[(title, snippet, age_minutes)] from the last `news_timeframe`."""
        body = {
            "query": SYMBOL_QUERIES.get(symbol, f"{symbol} stock news"),
            "timeframe": self.cfg.news_timeframe,
            "gl": "us",
            "hl": "en",
        }
        resp = self._session.post(
            f"{BASE}/v1/run/{self.cfg.news_sku}", json=body, timeout=30
        )
        resp.raise_for_status()
        payload = resp.json()
        output = payload.get("output") or {}
        items = ((output.get("data") or {}).get("items")) or []
        log.info(
            "news %s: %d headlines, cost $%.5f",
            symbol, len(items), float(payload.get("costUsd") or 0.0),
        )
        out = []
        for item in items:
            title = str(item.get("title") or "")
            snippet = str(item.get("snippet") or "")
            age = _minutes_since(item.get("createdUtc"))
            out.append((title, snippet, age))
        return out

    def blackout(self, symbol: str) -> tuple[bool, str]:
        """(blocked, reason). Never raises."""
        if not self.enabled:
            return False, ""
        try:
            items = self.headlines(symbol)
        except Exception as exc:  # noqa: BLE001 - fail open
            log.warning("news check failed for %s: %s", symbol, exc)
            return False, ""

        terms = SYMBOL_TERMS.get(symbol, (symbol.lower(),))
        for title, snippet, age in items:
            if age is None or age > self.cfg.news_lookback_minutes:
                continue
            text = f"{title} {snippet}".lower()
            if any(term in text for term in terms):
                return True, f"headline {age:.0f}m ago: {title[:90]}"
        return False, ""
