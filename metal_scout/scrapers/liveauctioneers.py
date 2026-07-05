"""LiveAuctioneers.com source — SKELETON (disabled by default).

Read liveauctioneers.com's Terms of Service before enabling automation; like
HiBid and ShopGoodwill, there is no public API and their ToS restricts
automated access. Same good-citizen rules apply (robots.txt fail-closed,
>=4s between requests, honest user agent, stop when blocked).

LiveAuctioneers-specific realities:
  * Buyer's premiums are HIGH and vary per house (commonly 20-28%). The
    config default is a placeholder; parse the real premium from each
    auction's terms page or your math will flatter every lot.
  * Most sellers are auction houses that charge separately for shipping via
    third parties — often $20-60+ for small lots. Budget accordingly.
  * The site is a React app; expect to need either their internal JSON
    endpoints or Playwright rendering rather than static HTML parsing.

Raises ScrapeError so the dashboard shows an honest error state until you
implement fetch() per the BaseScraper contract.
"""
from __future__ import annotations

from typing import Iterable

from ..schema import Listing
from .base import BaseScraper, ScrapeError


class LiveAuctioneersScraper(BaseScraper):
    name = "liveauctioneers"

    def fetch(self) -> Iterable[Listing]:
        raise ScrapeError(
            "LiveAuctioneers module is a skeleton — not implemented yet. "
            "See scrapers/liveauctioneers.py for implementation notes."
        )
