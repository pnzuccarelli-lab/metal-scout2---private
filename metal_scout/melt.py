"""Melt value, all-in cost, and opportunity evaluation."""
from __future__ import annotations

from typing import Optional

from .parsing import (
    confidence_score,
    detect_risk_flags,
    extract_metal_and_purity,
    extract_weight,
)
from .schema import Evaluation, Listing
from .spot import SpotQuote


def all_in_cost(price: float, buyer_premium_pct: float, tax_rate: float,
                shipping: float) -> float:
    """price -> +premium -> +tax on (price+premium) -> +shipping.

    Tax treatment note: most US jurisdictions tax hammer + premium; shipping
    taxability varies by state, so we leave shipping untaxed here. If your
    state taxes shipping, fold it in by moving `shipping` inside the parens.
    """
    return round(price * (1 + buyer_premium_pct) * (1 + tax_rate) + shipping, 2)


def evaluate(listing: Listing, cfg: dict,
             spot_gold: Optional[SpotQuote],
             spot_silver: Optional[SpotQuote]) -> Evaluation:
    ev = Evaluation()
    text = f"{listing.title}\n{listing.raw_description}"

    ev.risk_flags = detect_risk_flags(text)
    metal, purity, label = extract_metal_and_purity(text)

    # Gold-filled / plated lots: the karat/purity mark describes a micron-thin
    # layer, not the body metal. Melt math on them is meaningless -> flag, no
    # melt, regardless of which metal (or none) was detected. Conservative by
    # design: "GF" without the word "gold" still lands here.
    if {"gold_filled", "plated"} & set(ev.risk_flags):
        ev.metal, ev.purity, ev.purity_label = metal, None, label
        ev.needs_review = True
        ev.skip_reason = "gold_filled_or_plated"
        ev.confidence = 0
        return ev

    ev.metal, ev.purity, ev.purity_label = metal, purity, label

    grams, unit, ambiguous_oz = extract_weight(text, cfg.get("plain_oz_mode", "avoirdupois"))
    if ambiguous_oz:
        ev.risk_flags.append("ambiguous_oz")
    ev.weight_g_stated = grams
    ev.weight_unit_used = unit

    ev.confidence = confidence_score(
        weight_stated=grams is not None,
        purity_stated=purity is not None,
        text=text,
        flags=ev.risk_flags,
        ambiguous_oz=ambiguous_oz,
    )

    if metal is None:
        ev.skip_reason = "no_metal_detected"
        return ev
    if purity is None:
        ev.needs_review = True
        ev.skip_reason = "no_purity_detected"
        return ev
    if grams is None:
        ev.needs_review = True
        ev.risk_flags.append("no_weight")
        ev.skip_reason = "no_weight_stated"
        return ev

    effective_g = grams
    if "stones" in ev.risk_flags:
        effective_g = grams * (1 - cfg.get("stone_weight_haircut", 0.15))
    ev.weight_g = round(effective_g, 3)

    spot = spot_gold if metal == "gold" else spot_silver
    if spot is None:
        ev.skip_reason = "no_spot_price"
        return ev

    ev.melt_value = round(effective_g * purity * spot.usd_per_gram, 2)
    ev.all_in_cost = all_in_cost(
        listing.current_price,
        listing.buyer_premium_pct,
        cfg.get("sales_tax_rate", 0.0825),
        listing.shipping_est,
    )
    if ev.melt_value > 0:
        ev.pct_of_melt = round(ev.all_in_cost / ev.melt_value, 4)
        ev.is_opportunity = ev.pct_of_melt <= cfg.get("threshold_pct", 0.80)
    return ev
