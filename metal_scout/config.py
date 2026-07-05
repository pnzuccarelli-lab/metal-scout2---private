"""Load and validate config.yaml, with env-var overrides for secrets."""
from __future__ import annotations

import os
from pathlib import Path

import yaml

DEFAULTS = {
    "threshold_pct": 0.80,
    "sales_tax_rate": 0.0825,
    "stone_weight_haircut": 0.15,
    "plain_oz_mode": "avoirdupois",
    "scan_interval_minutes": 12,
    "spot_cache_minutes": 15,
    "min_confidence_for_top": 50,
    "dashboard": {"host": "127.0.0.1", "port": 8765, "auto_refresh_seconds": 120},
    "sources": {},
}


def load_config(path: str | Path = "config.yaml") -> dict:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(
            f"Config file not found: {path}. Copy config.yaml from the project root."
        )
    with open(path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}

    merged = {**DEFAULTS, **cfg}
    merged["dashboard"] = {**DEFAULTS["dashboard"], **cfg.get("dashboard", {})}

    # Secrets: environment variables take precedence over the YAML file so
    # you never have to commit credentials. Set EBAY_CLIENT_ID / EBAY_CLIENT_SECRET.
    ebay = merged["sources"].get("ebay", {})
    ebay["client_id"] = os.environ.get("EBAY_CLIENT_ID", ebay.get("client_id", ""))
    ebay["client_secret"] = os.environ.get(
        "EBAY_CLIENT_SECRET", ebay.get("client_secret", "")
    )
    merged["sources"]["ebay"] = ebay

    if not 0 < merged["threshold_pct"] <= 1.5:
        raise ValueError("threshold_pct should be a fraction, e.g. 0.80")
    return merged
