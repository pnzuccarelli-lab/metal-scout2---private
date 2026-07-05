"""HiBid.com source — SKELETON (disabled by default).

Same ToS/robots cautions as ShopGoodwill apply: HiBid has no public API, and
you should read hibid.com's Terms of Use before enabling any automation.
Additional HiBid-specific realities:

  * Buyer's premium VARIES PER AUCTION HOUSE (typically 10-18%, sometimes 0 or
    25%+). The single `buyer_premium_pct` in config is only a default — a
    correct implementation must read the premium from each auction's terms,
    or your all-in cost will be wrong. Treat results as estimates until then.
  * Shipping is often quoted after the sale by the auction house; the config
    `default_shipping_est` is a guess. Many lots are PICKUP ONLY — filter
    those out or you'll "win" anvils in Nebraska.
  * hibid.com renders listing data via a GraphQL API behind a JS frontend;
    plain requests+BeautifulSoup on search pages may return an empty shell.
    If HTML scraping fails, Playwright rendering is the fallback the main
    README describes.

This skeleton intentionally raises ScrapeError so the dashboard shows an
honest "not implemented" error state instead of fabricated results. To
implement: fill in fetch() following the BaseScraper contract (use
self.polite_get for every request — it enforces robots.txt + rate limit),
and normalize into Listing objects like ebay_api.py does.
"""
from __future__ import annotations

from typing import Iterable

from ..schema import Listing
from .base import BaseScraper, ScrapeError


class HiBidScraper(BaseScraper):
    name = "hibid"

    def fetch(self) -> Iterable[Listing]:
        raise ScrapeError(
            "HiBid module is a skeleton — not implemented yet. "
            "See scrapers/hibid.py for implementation notes."
        )
