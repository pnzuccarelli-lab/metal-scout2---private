"""Pluggable scraper framework.

Every source module subclasses BaseScraper and yields normalized Listing
objects. To add a source: create a module in this package, subclass
BaseScraper, set `name`, implement `fetch()`, and add a config block under
`sources:` in config.yaml. The registry in __init__.py picks it up.
"""
from __future__ import annotations

import logging
import time
import urllib.robotparser
from abc import ABC, abstractmethod
from typing import Iterable
from urllib.parse import urlparse

import requests

from ..schema import Listing, SourceStatus

log = logging.getLogger("metal_scout.scrapers")

# A normal, honest user agent. Do NOT disguise the tool as something it isn't;
# do NOT rotate agents to evade blocks — being blocked is a site's answer.
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0 Safari/537.36 MetalScout/0.1 (personal research tool)"
)


class ScrapeError(Exception):
    """Raised by scrapers; converted to an error SourceStatus upstream."""


class BaseScraper(ABC):
    name: str = "base"

    def __init__(self, source_cfg: dict):
        self.cfg = source_cfg
        self.min_interval = float(source_cfg.get("min_seconds_between_requests", 3.0))
        self._last_request = 0.0
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT

    # ----- politeness helpers ------------------------------------------

    def throttle(self):
        """Sleep so consecutive requests are >= min_interval apart."""
        wait = self.min_interval - (time.time() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.time()

    def robots_allows(self, url: str) -> bool:
        """Check robots.txt for the URL's host (cached per host).

        If robots.txt can't be fetched, we fail CLOSED (treat as disallowed)
        for scraped sites — official APIs don't go through this path.
        """
        host = urlparse(url).scheme + "://" + urlparse(url).netloc
        rp = self._robots.get(host)
        if rp is None:
            rp = urllib.robotparser.RobotFileParser()
            rp.set_url(host + "/robots.txt")
            try:
                rp.read()
            except Exception as e:
                log.warning("[%s] robots.txt unreadable (%s); treating as disallowed", self.name, e)
                rp.disallow_all = True
            self._robots[host] = rp
        return rp.can_fetch(USER_AGENT, url)

    def polite_get(self, url: str, **kw) -> requests.Response:
        if not self.robots_allows(url):
            raise ScrapeError(f"robots.txt disallows {url}")
        self.throttle()
        r = self.session.get(url, timeout=20, **kw)
        r.raise_for_status()
        return r

    # ----- interface ----------------------------------------------------

    @abstractmethod
    def fetch(self) -> Iterable[Listing]:
        """Yield normalized Listings. Raise ScrapeError on failure."""

    def run(self) -> tuple[list[Listing], SourceStatus]:
        """Wrapper that never lets one source take down the scan."""
        try:
            listings = list(self.fetch())
            return listings, SourceStatus(
                source=self.name, ok=True,
                message=f"{len(listings)} listings",
                listings_found=len(listings),
            )
        except ScrapeError as e:
            log.error("[%s] %s", self.name, e)
            return [], SourceStatus(source=self.name, ok=False, message=str(e))
        except Exception as e:  # noqa: BLE001
            log.exception("[%s] unexpected failure", self.name)
            return [], SourceStatus(source=self.name, ok=False,
                                    message=f"unexpected: {e}")
