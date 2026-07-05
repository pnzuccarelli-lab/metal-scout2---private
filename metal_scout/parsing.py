"""Parse weight, purity, risk flags, and confidence from listing text.

Design notes
------------
* Risk-flag detection runs FIRST, because a "1/20 12k GF" listing must not be
  parsed as solid 12k gold. Gold-filled/plated flags suppress the gold-purity
  match that triggered them.
* All matching is on a lowercased combination of title + description.
* Every skipped/unparseable listing gets a skip_reason so the caller can log
  it for parser improvement.
"""
from __future__ import annotations

import re
from typing import Optional

# ---------------------------------------------------------------- constants

DWT_TO_G = 1.55517
TROY_OZ_TO_G = 31.1035
AVOIR_OZ_TO_G = 28.3495

GOLD_PURITY = {
    "24k": 0.999, "23k": 0.9583, "22k": 0.9167, "21k": 0.875, "20k": 0.8333,
    "18k": 0.750, "15k": 0.625, "14k": 0.5833, "12k": 0.500, "10k": 0.4167,
    "9k": 0.375,
}
# Millesimal stamps that map onto karat purities
GOLD_MILLESIMAL = {
    "999": 0.999, "958": 0.9583, "916": 0.9167, "875": 0.875, "833": 0.8333,
    "750": 0.750, "625": 0.625, "585": 0.5833, "500": 0.500, "417": 0.4167,
    "375": 0.375,
}
SILVER_PURITY = {
    "fine": 0.999, "sterling": 0.925, "coin": 0.900, "european": 0.800,
}

# ---------------------------------------------------------------- risk flags

# Order matters only for readability; all patterns are checked.
RISK_PATTERNS = {
    "gold_filled": r"\bgold[\s-]*filled\b|\bg\.?f\.?\b|\b1/(?:10|20)\s*\d{1,2}\s*k|\brolled\s+gold\b|\br\.?g\.?p\.?\b|\b\d{1,2}\s*k?(?:gf|gp|ge|gep|hge|hgp|rgp|f)\b",
    "plated": r"\bgold[\s-]*plated?\b|\bg\.?p\.?\b(?!\w)|\bh\.?g\.?e\.?\b|\belectroplat|\bgold[\s-]*tone[d]?\b|\bgold[\s-]*(?:wash(?:ed)?|over|clad)\b|\bsilver[\s-]*tone[d]?\b|\bsilver[\s-]*plated?\b|\bsilverplate\b|\bepns\b|\bvermeil\b|\bgilt\b",
    "stones": r"\bdiamonds?\b|\bgemstones?\b|\bstones?\b|\brub(?:y|ies)\b|\bsapphires?\b|\bemeralds?\b|\bopals?\b|\bturquoise\b|\bpearls?\b|\bc\.?z\.?\b|\bcubic\s+zirconia\b|\bonyx\b|\bgarnets?\b|\bamethyst\b|\btopaz\b|\bjade\b|\bcoral\b",
    "untested": r"\buntested\b|\bnot\s+tested\b|\bunmarked\b|\bas[\s-]*is\b|\bunknown\s+(?:purity|content|metal)\b",
}
RISK_RE = {name: re.compile(pat, re.I) for name, pat in RISK_PATTERNS.items()}

TESTED_RE = re.compile(r"\b(?:acid[\s-]*)?tested\b|\bxrf\b|\bassay(?:ed)?\b", re.I)
# "untested" contains "tested" — resolve in code, see detect_risk_flags().

MARKS_PHOTO_RE = re.compile(
    r"(?:hallmark|stamp|mark)s?\s+(?:are\s+)?(?:pictured|photographed|shown|in\s+photos?)"
    r"|see\s+photos?\s+(?:of|for)\s+(?:the\s+)?(?:hallmark|stamp|mark)s?"
    r"|photos?\s+of\s+(?:hallmark|stamp|mark)s?",
    re.I,
)
HALLMARK_WORD_RE = re.compile(r"\bhallmark(?:ed)?\b|\bstamped\b|\bmarked\b", re.I)

# ---------------------------------------------------------------- weight

_NUM = r"(\d{1,4}(?:[.,]\d{1,3})?)"
WEIGHT_PATTERNS = [
    # order: most specific unit tokens first
    ("dwt", re.compile(_NUM + r"\s*(?:dwt|pennyweights?)\b", re.I)),
    ("ozt", re.compile(_NUM + r"\s*(?:troy\s*(?:ounces?|oz)|ozt|toz|t\.?\s*oz)\b", re.I)),
    ("g",   re.compile(_NUM + r"\s*(?:gram(?:m(?:es?)?|s)?|gr\.?|gms?|g)\b", re.I)),
    ("oz",  re.compile(_NUM + r"\s*(?:ounces?|oz)\b(?!\s*t)", re.I)),
]
TOTAL_HINT_RE = re.compile(r"total|combined|tw\b|all\s+together|weighs", re.I)


def _to_float(s: str) -> float:
    return float(s.replace(",", "."))


def extract_weight(text: str, plain_oz_mode: str = "avoirdupois"):
    """Return (grams, unit, ambiguous_oz) or (None, None, False).

    Strategy: collect every unit-tagged number. Prefer a match whose
    surrounding context (±40 chars) mentions "total"/"combined"; otherwise
    take the largest candidate (multi-item lots usually state per-item and
    total weights — the total is what matters for melt).
    """
    candidates = []  # (grams, unit, has_total_hint)
    consumed_spans = []
    for unit, rx in WEIGHT_PATTERNS:
        for m in rx.finditer(text):
            # don't let the loose "oz" pattern re-match a "troy oz" span
            if any(s <= m.start() < e for s, e in consumed_spans):
                continue
            consumed_spans.append((m.start(), m.end()))
            val = _to_float(m.group(1))
            if val <= 0 or val > 5000:  # sanity: ignore absurd values
                continue
            if unit == "dwt":
                grams = val * DWT_TO_G
            elif unit == "ozt":
                grams = val * TROY_OZ_TO_G
            elif unit == "g":
                grams = val
            else:  # bare "oz"
                factor = TROY_OZ_TO_G if plain_oz_mode == "troy" else AVOIR_OZ_TO_G
                grams = val * factor
            ctx = text[max(0, m.start() - 40): m.end() + 40]
            candidates.append((grams, unit, bool(TOTAL_HINT_RE.search(ctx))))

    if not candidates:
        return None, None, False

    totals = [c for c in candidates if c[2]]
    grams, unit, _ = max(totals or candidates, key=lambda c: c[0])
    return round(grams, 3), unit, unit == "oz"


# ---------------------------------------------------------------- purity

GOLD_KARAT_RE = re.compile(r"\b(24|23|22|21|20|18|15|14|12|10|9)\s*k(?:t|arat)?\b", re.I)
GOLD_MILLESIMAL_RE = re.compile(r"(?<!\d)\.?(999|958|916|875|833|750|625|585|500|417|375)(?!\d)")
GOLD_WORD_RE = re.compile(r"\bgold\b", re.I)

SILVER_STERLING_RE = re.compile(r"\bsterling\b|(?<!\d)\.?925(?!\d)", re.I)
SILVER_FINE_RE = re.compile(r"(?<!\d)\.?999(?!\d)\s*(?:fine\s+)?silver|\bfine\s+silver\b|\bpure\s+silver\b", re.I)
SILVER_COIN_RE = re.compile(r"\b90\s*%\s*silver\b|\bjunk\s+silver\b|\bcoin\s+silver\b|(?<!\d)\.?900(?!\d)\s*silver", re.I)
SILVER_EURO_RE = re.compile(r"(?<!\d)\.?800(?!\d)\s*silver|\b800\s+silver\b|\bsilver\s+800\b", re.I)
SILVER_WORD_RE = re.compile(r"\bsilver\b", re.I)


def extract_metal_and_purity(text: str):
    """Return (metal, purity, label) or (None, None, None).

    Silver-specific patterns are checked before generic gold millesimal marks
    because '999' alone is ambiguous — '.999 fine silver' must win over gold.
    """
    if SILVER_FINE_RE.search(text):
        return "silver", 0.999, ".999 fine"
    if SILVER_STERLING_RE.search(text):
        return "silver", 0.925, "sterling .925"
    if SILVER_COIN_RE.search(text):
        return "silver", 0.900, "90% coin"
    if SILVER_EURO_RE.search(text):
        return "silver", 0.800, ".800 european"

    m = GOLD_KARAT_RE.search(text)
    if m:
        label = m.group(1).lower() + "k"
        return "gold", GOLD_PURITY[label], label
    if GOLD_WORD_RE.search(text):
        m = GOLD_MILLESIMAL_RE.search(text)
        if m:
            code = m.group(1)
            return "gold", GOLD_MILLESIMAL[code], f".{code} gold"

    # Metal known but purity not stated — caller decides how to handle.
    if GOLD_WORD_RE.search(text):
        return "gold", None, None
    if SILVER_WORD_RE.search(text):
        return "silver", None, None
    return None, None, None


# ---------------------------------------------------------------- flags & confidence

def detect_risk_flags(text: str) -> list[str]:
    flags = [name for name, rx in RISK_RE.items() if rx.search(text)]
    # "untested" regex would also be triggered by the word inside itself only;
    # but TESTED_RE matches the substring inside "untested" — handled in score.
    return flags


def confidence_score(
    *, weight_stated: bool, purity_stated: bool, text: str,
    flags: list[str], ambiguous_oz: bool,
) -> int:
    """0-100 heuristic. Tune freely; the dashboard filter uses it directly."""
    score = 0
    if weight_stated:
        score += 40
    if purity_stated:
        score += 30
    if HALLMARK_WORD_RE.search(text):
        score += 10
    if MARKS_PHOTO_RE.search(text):
        score += 10
    # 'tested' bonus only if not actually 'untested'
    if TESTED_RE.search(text) and "untested" not in flags:
        score += 10
    if "untested" in flags:
        score -= 15
    if ambiguous_oz:
        score -= 10
    if "stones" in flags:
        score -= 5
    return max(0, min(100, score))
