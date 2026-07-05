"""ShopGoodwill.com source — DISABLED BY DEFAULT. Read this before enabling.

============================  TERMS-OF-SERVICE WARNING  ============================
ShopGoodwill has NO public API, and its Terms of Use (read the current version
at shopgoodwill.com before enabling this module) have historically prohibited
automated access, scraping, and use of bots without written permission.
Enabling this module is YOUR decision and your responsibility. Consequences of
ignoring a site's ToS can include IP blocks and account termination; in the US,
ToS-violating scraping has also produced civil litigation (though hiQ v.
LinkedIn suggests accessing public data is generally not a CFAA violation,
that is not the same as ToS immunity, and this tool is not legal advice).

Safer alternatives:
  * Ask ShopGoodwill for permission / a data feed.
  * Use their email alert feature ("saved searches") manually.

If you enable it anyway, this module tries to be a good citizen:
  * robots.txt is checked before every request and honored (fail-closed).
  * Requests are rate-limited (default 1 request / 4 seconds).
  * A normal, honest user agent identifies the tool; we do not rotate agents,
    use proxies, or otherwise evade blocks. If the site blocks us, we stop
    and report an error state — we do not fight it.
====================================================================================

Technical note: shopgoodwill.com is an Angular app; the HTML shell contains no
listing data, so classic BeautifulSoup scraping of the search page returns
nothing. The listing data is served by their buyer API
(buyerapi.shopgoodwill.com). This module targets that JSON endpoint. Because
it is an internal, undocumented API, IT CAN CHANGE AT ANY TIME — when it does,
this module will surface an error state in the dashboard rather than fake data.
If the endpoint shape changes, print the raw response and adjust _normalize().
"""
from __future__ import annotations

import logging
from typing import Iterable

from ..schema import Listing
from .base import BaseScraper, ScrapeError

log = logging.getLogger("metal_scout.shopgoodwill")

SEARCH_URL = "https://buyerapi.shopgoodwill.com/api/Search/ItemListing"
ITEM_URL = "https://shopgoodwill.com/item/{item_id}"


class ShopGoodwillScraper(BaseScraper):
    name = "shopgoodwill"

    def fetch(self) -> Iterable[Listing]:
        # robots.txt check against the main site; fail closed.
        if not self.robots_allows("https://shopgoodwill.com/search"):
            raise ScrapeError(
                "robots.txt disallows automated access (or could not be read). "
                "Not scraping."
            )

        seen: set[str] = set()
        for term in self.cfg.get("search_terms", []):
            self.throttle()
            payload = {
                "searchText": term,
                "page": 1,
                "pageSize": 40,
                "sortColumn": "1",
                "sortDescending": True,
                "closedAuctionEndingDate": "",
                "closedAuctionDaysBack": "",
                "categoryId": 0,
                "isFromHomePage": False,
                "isWeeklyDeal": False,
                "layout": "grid",
                "searchBuyNowOnly": "",
                "searchCanadaShipping": False,
                "searchClosedAuctions": False,
                "searchDescriptions": True,
                "searchInternationalShippingOnly": False,
                "searchNoPickupOnly": False,
                "searchOneCentShippingOnly": False,
                "searchPickupOnly": False,
                "searchUSOnlyShipping": True,
                "selectedGroup": "",
                "selectedSellerIds": [],
            }
            try:
                r = self.session.post(SEARCH_URL, json=payload, timeout=20)
                r.raise_for_status()
                data = r.json()
            except Exception as e:
                raise ScrapeError(f"search request failed for {term!r}: {e}") from e

            items = (data.get("searchResults") or {}).get("items") or []
            if not items and not (data.get("searchResults") or {}):
                # Endpoint responded but with an unexpected shape — the internal
                # API probably changed. Surface it; do not fabricate.
                raise ScrapeError(
                    f"unexpected response shape for {term!r}; the internal API "
                    f"may have changed. Keys seen: {list(data)[:8]}"
                )
            for item in items:
                lid = str(item.get("itemId", ""))
                if not lid or lid in seen:
                    continue
                seen.add(lid)
                yield self._normalize(item)

    def _normalize(self, item: dict) -> Listing:
        price = float(item.get("currentPrice", 0) or 0)
        # SGW returns shipping in various fields depending on item; fall back
        # to the configured estimate when absent.
        shipping = item.get("shippingPrice")
        try:
            shipping = float(shipping)
            if shipping <= 0:
                raise ValueError
        except (TypeError, ValueError):
            shipping = float(self.cfg.get("default_shipping_est", 12.0))

        return Listing(
            source=self.name,
            listing_id=str(item.get("itemId")),
            title=item.get("title", "") or "",
            url=ITEM_URL.format(item_id=item.get("itemId")),
            current_price=price,
            buyer_premium_pct=float(self.cfg.get("buyer_premium_pct", 0.0)),
            shipping_est=shipping,
            end_time=item.get("endTime"),
            raw_description=item.get("description", "") or "",
            is_auction=True,
        )
