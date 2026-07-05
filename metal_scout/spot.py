"""Live spot prices for gold/silver with caching and honest failure modes.

Primary provider: gold-api.com (free, no key):
    GET https://api.gold-api.com/price/XAU  -> {"name": "Gold", "price": <USD per troy oz>, ...}
    GET https://api.gold-api.com/price/XAG

A cached price is served for `spot_cache_minutes`. If every provider fails,
we return the last known price marked stale=True (and its age) so the
dashboard can show a warning instead of silently using bad numbers. If we
have never fetched a price, spot is None and melt math is skipped — we never
invent a price.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional

import requests

log = logging.getLogger("metal_scout.spot")

TROY_OZ_G = 31.1034768

PROVIDERS = [
    {
        "name": "gold-api.com",
        "urls": {"gold": "https://api.gold-api.com/price/XAU",
                 "silver": "https://api.gold-api.com/price/XAG"},
        "parse": lambda payload: float(payload["price"]),  # USD / troy oz
    },
    # Add fallback providers here with the same shape if you find another
    # keyless endpoint you trust.
]


@dataclass
class SpotQuote:
    metal: str
    usd_per_ozt: float
    usd_per_gram: float
    fetched_at: float          # unix time
    provider: str
    stale: bool = False        # True when serving beyond cache window after failures

    def age_minutes(self) -> float:
        return (time.time() - self.fetched_at) / 60.0


class SpotPriceService:
    def __init__(self, cache_minutes: int = 15, cache_file: str | Path = "spot_cache.json"):
        self.cache_minutes = cache_minutes
        self.cache_file = Path(cache_file)
        self._cache: dict[str, SpotQuote] = {}
        self.last_error: Optional[str] = None
        self._load_disk_cache()

    # ---------- public ----------

    def get(self, metal: str) -> Optional[SpotQuote]:
        """Return a quote for 'gold' or 'silver', refreshing if cache expired.

        Returns None only if no price has EVER been fetched successfully.
        """
        q = self._cache.get(metal)
        if q and q.age_minutes() < self.cache_minutes:
            return q

        fresh = self._fetch(metal)
        if fresh:
            self._cache[metal] = fresh
            self._save_disk_cache()
            return fresh

        if q:  # fetch failed but we have an old price: serve it, marked stale
            q.stale = True
            return q
        return None

    def status(self) -> dict:
        out = {"error": self.last_error}
        for m, q in self._cache.items():
            d = asdict(q)
            d["age_minutes"] = round(q.age_minutes(), 1)
            out[m] = d
        return out

    # ---------- internals ----------

    def _fetch(self, metal: str) -> Optional[SpotQuote]:
        for prov in PROVIDERS:
            url = prov["urls"].get(metal)
            if not url:
                continue
            try:
                r = requests.get(url, timeout=10)
                r.raise_for_status()
                per_ozt = prov["parse"](r.json())
                if per_ozt <= 0:
                    raise ValueError(f"non-positive price {per_ozt}")
                self.last_error = None
                return SpotQuote(
                    metal=metal,
                    usd_per_ozt=per_ozt,
                    usd_per_gram=per_ozt / TROY_OZ_G,
                    fetched_at=time.time(),
                    provider=prov["name"],
                )
            except Exception as e:  # noqa: BLE001 - we surface it, not hide it
                self.last_error = f"{prov['name']} {metal}: {e}"
                log.warning("Spot fetch failed: %s", self.last_error)
        return None

    def _save_disk_cache(self):
        try:
            data = {m: asdict(q) for m, q in self._cache.items()}
            self.cache_file.write_text(json.dumps(data), encoding="utf-8")
        except OSError as e:
            log.warning("Could not write spot cache: %s", e)

    def _load_disk_cache(self):
        if not self.cache_file.exists():
            return
        try:
            data = json.loads(self.cache_file.read_text(encoding="utf-8"))
            for m, d in data.items():
                d.pop("age_minutes", None)
                self._cache[m] = SpotQuote(**d)
        except Exception as e:  # corrupted cache is not fatal
            log.warning("Ignoring corrupted spot cache: %s", e)
