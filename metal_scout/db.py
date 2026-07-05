"""SQLite storage: listings, evaluations, dedupe, and a skipped-listings log."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from .schema import Evaluation, Listing

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
    source        TEXT NOT NULL,
    listing_id    TEXT NOT NULL,
    title         TEXT,
    url           TEXT,
    current_price REAL,
    buyer_premium_pct REAL,
    shipping_est  REAL,
    end_time      TEXT,
    is_auction    INTEGER,
    raw_description TEXT,
    evaluation    TEXT,          -- JSON blob of Evaluation
    first_seen    REAL,
    last_seen     REAL,
    alerted       INTEGER DEFAULT 0,
    PRIMARY KEY (source, listing_id)
);
CREATE TABLE IF NOT EXISTS skipped (
    ts REAL, source TEXT, listing_id TEXT, title TEXT, url TEXT, reason TEXT
);
CREATE INDEX IF NOT EXISTS idx_listings_seen ON listings(last_seen);
"""


class Store:
    def __init__(self, path: str | Path = "metal_scout.db"):
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def upsert(self, listing: Listing, ev: Evaluation) -> bool:
        """Insert or update. Returns True if this is a NEW opportunity that
        hasn't been alerted before (dedupe for alerting)."""
        now = time.time()
        cur = self.conn.execute(
            "SELECT alerted FROM listings WHERE source=? AND listing_id=?",
            (listing.source, listing.listing_id),
        )
        row = cur.fetchone()
        self.conn.execute(
            """INSERT INTO listings (source, listing_id, title, url, current_price,
                 buyer_premium_pct, shipping_est, end_time, is_auction,
                 raw_description, evaluation, first_seen, last_seen, alerted)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,COALESCE((SELECT alerted FROM listings
                 WHERE source=? AND listing_id=?),0))
               ON CONFLICT(source, listing_id) DO UPDATE SET
                 title=excluded.title, current_price=excluded.current_price,
                 shipping_est=excluded.shipping_est, end_time=excluded.end_time,
                 evaluation=excluded.evaluation, last_seen=excluded.last_seen""",
            (listing.source, listing.listing_id, listing.title, listing.url,
             listing.current_price, listing.buyer_premium_pct, listing.shipping_est,
             listing.end_time, int(listing.is_auction), listing.raw_description,
             json.dumps(ev.to_dict()), now, now,
             listing.source, listing.listing_id),
        )
        is_new_alert = ev.is_opportunity and (row is None or row["alerted"] == 0)
        if is_new_alert:
            self.conn.execute(
                "UPDATE listings SET alerted=1 WHERE source=? AND listing_id=?",
                (listing.source, listing.listing_id),
            )
        self.conn.commit()
        return is_new_alert

    def log_skip(self, listing: Listing, reason: str):
        self.conn.execute(
            "INSERT INTO skipped (ts, source, listing_id, title, url, reason) "
            "VALUES (?,?,?,?,?,?)",
            (time.time(), listing.source, listing.listing_id, listing.title,
             listing.url, reason),
        )
        self.conn.commit()

    def recent_listings(self, max_age_hours: float = 48.0) -> list[dict]:
        cutoff = time.time() - max_age_hours * 3600
        rows = self.conn.execute(
            "SELECT * FROM listings WHERE last_seen >= ? ORDER BY last_seen DESC",
            (cutoff,),
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["evaluation"] = json.loads(d["evaluation"] or "{}")
            out.append(d)
        return out

    def skip_summary(self, limit: int = 200) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM skipped ORDER BY ts DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]
