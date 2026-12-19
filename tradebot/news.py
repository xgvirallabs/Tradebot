"""Optional news blackout filter, powered by AnyAPI (getanyapi.com).

Before an entry the bot asks AnyAPI for fresh headlines about the symbol. If
something broke in the last `news_lookback_minutes`, the entry is skipped: a
volume spike that is really a headline is the one breakout most likely to
reverse on you.

Design rules:
* fail-open — any error (no key, bad SKU, network, schema mismatch) means
  "no blackout", so a data problem can never block trading;
* the search field name is read from the SKU's own inputSchema, because AnyAPI
  asks you to send only fields that schema declares;
* every call logs what it cost (`costUsd`).
"""
from __future__ import annotations

import logging
import re

import requests

from .config import Config

log = logging.getLogger("tradebot.news")

BASE = "https://api.getanyapi.com"

# company names give the search something better than a bare ticker
SYMBOL_NAMES = {
    "SPY": "S&P 500",
    "QQQ": "Nasdaq 100",
    "AAPL": "Apple stock",
    "NVDA": "Nvidia stock",
    "AMD": "AMD stock",
    "TSLA": "Tesla stock",
    "MSFT": "Microsoft stock",
    "META": "Meta stock",
    "AMZN": "Amazon stock",
}

QUERY_FIELDS = ("query", "q", "searchQuery", "keyword", "keywords", "term", "text", "search")
TITLE_KEYS = ("title", "headline", "name", "snippet", "text")
TIME_KEYS = ("publishedAt", "published_at", "date", "published", "time", "timestamp", "age")


def _parse_age_minutes(value) -> float | None:
    """Turn '2 hours ago', 'just now', an ISO stamp or an epoch into minutes."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        secs = float(value)
        if secs > 1e12:  # milliseconds
            secs /= 1000.0
        if secs < 1e9:   # relative seconds, not a unix stamp
            return secs / 60.0
        import time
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
    except Exception:  # noqa: BLE001 - not a date, we just do not know the age
        return None


def _iter_dicts(node):
    """Yield every dict inside AnyAPI's `output`, whatever its shape."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _iter_dicts(value)
    elif isinstance(node, list):
        for value in node:
            yield from _iter_dicts(value)


class NewsFilter:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.enabled = bool(cfg.news_blackout and cfg.anyapi_key)
        self._query_field: str | None = None
        self._session = requests.Session()
        self._session.headers["Authorization"] = f"Bearer {cfg.anyapi_key}"
        if not self.enabled:
            log.info("news blackout off (no ANYAPI_API_KEY or NEWS_BLACKOUT=0)")

    def _resolve_query_field(self) -> str | None:
        if self._query_field:
            return self._query_field
        resp = self._session.get(f"{BASE}/v1/apis/{self.cfg.news_sku}", timeout=15)
        resp.raise_for_status()
        schema = (resp.json().get("inputSchema") or {})
        props = schema.get("properties") or {}
        for name in QUERY_FIELDS:
            if name in props:
                self._query_field = name
                return name
        log.warning("SKU %s has no obvious query field; fields are %s", self.cfg.news_sku, list(props))
        return None

    def headlines(self, query: str) -> list[tuple[str, float | None]]:
        """Return [(title, age_minutes)] for a query. Empty list on any failure."""
        field = self._resolve_query_field()
        if not field:
            return []
        resp = self._session.post(
            f"{BASE}/v1/run/{self.cfg.news_sku}",
            json={field: query},
            timeout=25,
        )
        resp.raise_for_status()
        payload = resp.json()
        log.info("news check '%s': %d items, cost $%.5f", query, payload.get("items", 0), payload.get("costUsd", 0.0))
        out: list[tuple[str, float | None]] = []
        for item in _iter_dicts(payload.get("output")):
            title = next((str(item[k]) for k in TITLE_KEYS if item.get(k)), None)
            if not title:
                continue
            age = next((_parse_age_minutes(item[k]) for k in TIME_KEYS if k in item), None)
            out.append((title, age))
        return out

    def blackout(self, symbol: str) -> tuple[bool, str]:
        """(blocked, reason). Never raises."""
        if not self.enabled:
            return False, ""
        query = SYMBOL_NAMES.get(symbol, f"{symbol} stock")
        try:
            items = self.headlines(query)
        except Exception as exc:  # noqa: BLE001 - fail open
            log.warning("news check failed for %s: %s", symbol, exc)
            return False, ""
        limit = self.cfg.news_lookback_minutes
        for title, age in items:
            if age is not None and age <= limit:
                return True, f"fresh headline {age:.0f}m ago: {title[:90]}"
            if age is None and items:
                # search results arrive newest first; an undated top hit counts as fresh
                return True, f"undated top headline: {title[:90]}"
        return False, ""
