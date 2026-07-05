"""Common data schema every scraper normalizes into."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass
class Listing:
    """Raw normalized listing produced by a scraper module."""
    source: str                      # "ebay", "shopgoodwill", ...
    listing_id: str                  # source-unique id (used for dedupe)
    title: str
    url: str
    current_price: float             # current bid or BIN price, USD
    buyer_premium_pct: float         # e.g. 0.15 for 15%
    shipping_est: float              # USD
    end_time: Optional[str] = None   # ISO-8601 UTC, None if BIN/no end
    raw_description: str = ""
    is_auction: bool = True


@dataclass
class Evaluation:
    """Result of parsing + melt math for one Listing."""
    metal: Optional[str] = None            # "gold" | "silver" | None
    weight_g: Optional[float] = None       # effective weight after haircut
    weight_g_stated: Optional[float] = None
    weight_unit_used: Optional[str] = None # "g" | "dwt" | "ozt" | "oz"
    purity: Optional[float] = None
    purity_label: Optional[str] = None     # "14k", "sterling", ...
    melt_value: Optional[float] = None
    all_in_cost: Optional[float] = None
    pct_of_melt: Optional[float] = None    # all_in / melt
    is_opportunity: bool = False
    needs_review: bool = False             # e.g. no weight stated
    risk_flags: list[str] = field(default_factory=list)
    confidence: int = 0                    # 0-100
    skip_reason: Optional[str] = None      # set when unparseable

    def to_dict(self):
        return asdict(self)


@dataclass
class SourceStatus:
    """Health of one scraper on the last scan (for honest error states)."""
    source: str
    ok: bool
    message: str = ""
    listings_found: int = 0
    listings_skipped: int = 0
