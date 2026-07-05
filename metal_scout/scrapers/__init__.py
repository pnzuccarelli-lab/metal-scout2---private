"""Scraper registry. Add a module + one line here to plug in a new source."""
from __future__ import annotations

from .base import BaseScraper
from .ebay_api import EbayScraper
from .hibid import HiBidScraper
from .liveauctioneers import LiveAuctioneersScraper
from .shopgoodwill import ShopGoodwillScraper

REGISTRY: dict[str, type[BaseScraper]] = {
    EbayScraper.name: EbayScraper,
    ShopGoodwillScraper.name: ShopGoodwillScraper,
    HiBidScraper.name: HiBidScraper,
    LiveAuctioneersScraper.name: LiveAuctioneersScraper,
}


def build_enabled_scrapers(cfg: dict) -> list[BaseScraper]:
    scrapers = []
    for name, source_cfg in (cfg.get("sources") or {}).items():
        if not source_cfg.get("enabled", False):
            continue
        cls = REGISTRY.get(name)
        if cls is None:
            raise KeyError(f"No scraper module registered for source '{name}'")
        scrapers.append(cls(source_cfg))
    return scrapers
