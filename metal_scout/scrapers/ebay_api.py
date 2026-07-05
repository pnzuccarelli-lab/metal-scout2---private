"""eBay source via the official Browse API (no scraping).

Setup
-----
1. Create a free developer account at https://developer.ebay.com
2. Create an application keyset (Production). You need the App ID
   (client id) and Cert ID (client secret).
3. Export them as environment variables before running:
       export EBAY_CLIENT_ID="your-app-id"
       export EBAY_CLIENT_SECRET="your-cert-id"
   (or put them in config.yaml, but env vars are safer.)

Auth: OAuth2 client-credentials -> application access token (~2h TTL),
refreshed automatically here. Scope: https://api.ebay.com/oauth/api_scope
(basic public-data scope, sufficient for Browse search).

API docs: https://developer.ebay.com/api-docs/buy/browse/resources/item_summary/methods/search
"""
from __future__ import annotations

import base64
import logging
import time
from typing import Iterable

from ..schema import Listing
from .base import BaseScraper, ScrapeError

log = logging.getLogger("metal_scout.ebay")

ENDPOINTS = {
    "production": {
        "token": "https://api.ebay.com/identity/v1/oauth2/token",
        "search": "https://api.ebay.com/buy/browse/v1/item_summary/search",
    },
    "sandbox": {
        "token": "https://api.sandbox.ebay.com/identity/v1/oauth2/token",
        "search": "https://api.sandbox.ebay.com/buy/browse/v1/item_summary/search",
    },
}


class EbayScraper(BaseScraper):
    name = "ebay"

    def __init__(self, source_cfg: dict):
        super().__init__(source_cfg)
        self.min_interval = 0.5  # official API; rate limits are generous
        self._token: str | None = None
        self._token_expires = 0.0
        env = source_cfg.get("environment", "production")
        if env not in ENDPOINTS:
            raise ScrapeError(f"unknown ebay environment: {env}")
        self.endpoints = ENDPOINTS[env]

    # ----- auth ---------------------------------------------------------

    def _get_token(self) -> str:
        if self._token and time.time() < self._token_expires - 60:
            return self._token
        cid = self.cfg.get("client_id", "")
        secret = self.cfg.get("client_secret", "")
        if not cid or not secret:
            raise ScrapeError(
                "eBay credentials missing. Set EBAY_CLIENT_ID and "
                "EBAY_CLIENT_SECRET environment variables (see module docstring)."
            )
        basic = base64.b64encode(f"{cid}:{secret}".encode()).decode()
        r = self.session.post(
            self.endpoints["token"],
            headers={
                "Authorization": f"Basic {basic}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={
                "grant_type": "client_credentials",
                "scope": "https://api.ebay.com/oauth/api_scope",
            },
            timeout=20,
        )
        if r.status_code != 200:
            raise ScrapeError(f"eBay token request failed: {r.status_code} {r.text[:200]}")
        payload = r.json()
        self._token = payload["access_token"]
        self._token_expires = time.time() + int(payload.get("expires_in", 7200))
        return self._token

    # ----- fetch --------------------------------------------------------

    def fetch(self) -> Iterable[Listing]:
        token = self._get_token()
        headers = {
            "Authorization": f"Bearer {token}",
            "X-EBAY-C-MARKETPLACE-ID": self.cfg.get("marketplace", "EBAY_US"),
        }
        limit = int(self.cfg.get("results_per_search", 50))
        seen: set[str] = set()

        for term in self.cfg.get("search_terms", []):
            self.throttle()
            r = self.session.get(
                self.endpoints["search"],
                headers=headers,
                params={
                    "q": term,
                    "limit": limit,
                    # auctions + fixed price; US-shippable
                    "filter": "buyingOptions:{AUCTION|FIXED_PRICE}",
                },
                timeout=20,
            )
            if r.status_code == 401:
                # token might have been revoked; force refresh once
                self._token = None
                headers["Authorization"] = f"Bearer {self._get_token()}"
                r = self.session.get(self.endpoints["search"], headers=headers,
                                     params={"q": term, "limit": limit}, timeout=20)
            if r.status_code != 200:
                raise ScrapeError(f"Browse search failed ({term!r}): "
                                  f"{r.status_code} {r.text[:200]}")

            for item in r.json().get("itemSummaries", []):
                item_id = item.get("itemId", "")
                if not item_id or item_id in seen:
                    continue
                seen.add(item_id)
                yield self._normalize(item)

    def _normalize(self, item: dict) -> Listing:
        buying = item.get("buyingOptions", [])
        is_auction = "AUCTION" in buying
        # Auctions expose currentBidPrice; BIN listings expose price.
        price_obj = item.get("currentBidPrice") or item.get("price") or {}
        price = float(price_obj.get("value", 0) or 0)

        shipping = None
        for opt in item.get("shippingOptions", []) or []:
            cost = (opt.get("shippingCost") or {}).get("value")
            if cost is not None:
                shipping = float(cost)
                break
        if shipping is None:
            shipping = float(self.cfg.get("default_shipping_est", 6.0))

        return Listing(
            source=self.name,
            listing_id=item.get("itemId", ""),
            title=item.get("title", ""),
            url=item.get("itemWebUrl", ""),
            current_price=price,
            buyer_premium_pct=float(self.cfg.get("buyer_premium_pct", 0.0)),
            shipping_est=shipping,
            end_time=item.get("itemEndDate"),
            raw_description=item.get("shortDescription", "") or "",
            is_auction=is_auction,
        )
