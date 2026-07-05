#!/usr/bin/env python3
"""Metal Scout — run the scanner + local dashboard.

Usage:
    python run.py                # scan loop + dashboard at http://127.0.0.1:8765
    python run.py --once         # single scan, write dashboard, exit
    python run.py --config my.yaml
"""
from __future__ import annotations

import argparse
import functools
import http.server
import logging
import threading
import time
import webbrowser
from dataclasses import asdict
from pathlib import Path

from metal_scout.config import load_config
from metal_scout.dashboard import write_dashboard_html, write_data_json
from metal_scout.db import Store
from metal_scout.melt import evaluate
from metal_scout.scrapers import build_enabled_scrapers
from metal_scout.spot import SpotPriceService

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    handlers=[logging.StreamHandler(),
              logging.FileHandler("metal_scout.log", encoding="utf-8")],
)
log = logging.getLogger("metal_scout")

OUT_DIR = Path("dashboard_out")


def scan_once(cfg: dict, store: Store, spot: SpotPriceService):
    spot_gold = spot.get("gold")
    spot_silver = spot.get("silver")

    statuses = []
    scrapers = build_enabled_scrapers(cfg)
    if not scrapers:
        log.warning("No sources enabled in config.yaml")

    for scraper in scrapers:
        listings, status = scraper.run()
        skipped = 0
        for listing in listings:
            ev = evaluate(listing, cfg, spot_gold, spot_silver)
            new_alert = store.upsert(listing, ev)
            if ev.skip_reason and not ev.needs_review:
                store.log_skip(listing, ev.skip_reason)
                skipped += 1
            if new_alert:
                pct = f"{ev.pct_of_melt * 100:.1f}%" if ev.pct_of_melt else "?"
                log.info("OPPORTUNITY [%s] %s — all-in $%s vs melt $%s (%s)",
                         listing.source, listing.title[:70],
                         ev.all_in_cost, ev.melt_value, pct)
        status.listings_skipped = skipped
        statuses.append(status)

    write_data_json(
        OUT_DIR,
        listings=store.recent_listings(),
        statuses=[asdict(s) for s in statuses],
        spot_status=spot.status(),
        cfg=cfg,
        skipped=store.skip_summary(),
    )
    log.info("Scan complete: %s", "; ".join(f"{s.source}={'ok' if s.ok else 'ERR'}"
                                            for s in statuses) or "no sources")


def serve(cfg: dict):
    host, port = cfg["dashboard"]["host"], int(cfg["dashboard"]["port"])
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args, **kwargs):  # keep console readable
            pass

    handler = functools.partial(QuietHandler, directory=str(OUT_DIR))
    httpd = http.server.ThreadingHTTPServer((host, port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://{host}:{port}/dashboard.html"
    log.info("Dashboard: %s", url)
    return url


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--once", action="store_true", help="single scan then exit")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    cfg = load_config(args.config)
    store = Store()
    spot = SpotPriceService(cache_minutes=cfg["spot_cache_minutes"])
    write_dashboard_html(OUT_DIR)

    if args.once:
        scan_once(cfg, store, spot)
        return

    url = serve(cfg)
    if not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    interval = max(5, int(cfg["scan_interval_minutes"])) * 60
    while True:
        try:
            scan_once(cfg, store, spot)
        except Exception:
            log.exception("Scan cycle failed; will retry next interval")
        time.sleep(interval)


if __name__ == "__main__":
    main()
