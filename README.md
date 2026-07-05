# Metal Scout

Scans auction/marketplace listings for gold and silver lots priced at or below
a configurable percentage of melt value (default 80%) after all costs, and
shows them in a local dashboard.

**Estimates only.** Weights, purities, premiums, and shipping are parsed or
guessed from listing text. Verify everything on the actual listing before
bidding. Nothing here is financial advice.

## Quick start

```bash
pip install -r requirements.txt

# eBay credentials — get free keys at https://developer.ebay.com
# (create a Production keyset; App ID = client id, Cert ID = client secret)
export EBAY_CLIENT_ID="your-app-id"
export EBAY_CLIENT_SECRET="your-cert-id"

python run.py            # scans every 12 min, dashboard at http://127.0.0.1:8765
python run.py --once     # single scan, then exit
```

The dashboard auto-refreshes; errors (spot API down, source failed, missing
credentials) are shown as banners/status chips — never silently, never with
placeholder data.

## How the math works

```
melt      = weight_g × purity × spot_usd_per_gram
all-in    = price × (1 + buyer_premium) × (1 + sales_tax) + shipping
opportunity when all-in ≤ threshold_pct × melt        (default 0.80)
```

Spot prices come from gold-api.com (no key), cached 15 minutes, with stale-
price warnings if the provider goes down. Purity table: gold 24k/.999,
23k/.958, 22k/.9167, 21k/.875, 20k/.8333, 18k/.750, 15k/.625, 14k/.5833,
12k/.500, 10k/.4167, 9k/.375; silver .999 / .925 / .900 / .800.
Weights parsed from grams, dwt (×1.55517), troy oz (×31.1035), and bare "oz"
(ambiguous — configurable interpretation + confidence penalty).

## Risk handling

- **Gold-filled / plated / vermeil / gold-tone** → excluded from melt math
  entirely (the mark describes a coating, not the body metal).
- **Stones mentioned** → stated weight gets a haircut (default −15%).
- **No weight stated** → moved to a separate "needs review" list.
- **Untested / unmarked** → confidence penalty.
- Every listing gets a 0–100 confidence score (weight stated +40, purity
  stated +30, hallmark/stamp language +10, marks photographed +10,
  tested +10, penalties for untested/ambiguous oz/stones).
- Skipped/unparseable listings are logged to SQLite and shown in the
  dashboard's "skipped" panel so you can improve the parser.

## Sources

| Source | Status | Method |
|---|---|---|
| eBay | **working** | Official Browse API (OAuth client-credentials) |
| ShopGoodwill | built, **disabled by default** | Internal JSON endpoint — read the ToS warning in `metal_scout/scrapers/shopgoodwill.py` before enabling |
| HiBid | skeleton | See notes in module (per-house premiums!) |
| LiveAuctioneers | skeleton | See notes in module (20–28% premiums, expensive shipping) |

All scraped (non-API) sources: robots.txt is checked and honored fail-closed,
requests are rate-limited (default ≥4 s apart), a normal honest user agent is
used, and a block is treated as a stop signal, not a challenge. Automated
access may still violate a site's Terms of Service — enabling those modules is
your call and your responsibility.

Adding a source: subclass `BaseScraper` in a new module under
`metal_scout/scrapers/`, register it in `scrapers/__init__.py`, add a config
block. Use `self.polite_get()` for every request.

## Config

Everything lives in `config.yaml`: threshold %, tax rate (default 8.25%),
stone haircut, buyer's premium per source, search terms, scan interval,
plain-oz interpretation, dashboard port. Env vars `EBAY_CLIENT_ID` /
`EBAY_CLIENT_SECRET` override the YAML fields — prefer them so credentials
never end up in the file.

## Tests

```bash
python -m unittest discover -s tests -v    # 34 tests, all offline
```

## Files

```
run.py                        entry point (scheduler + HTTP server)
config.yaml                   all settings
metal_scout/
  spot.py                     spot prices, 15-min cache, stale handling
  parsing.py                  weight/purity/risk/confidence extraction
  melt.py                     melt + all-in + opportunity evaluation
  db.py                       SQLite storage, dedupe, skip log
  dashboard.py                writes data.json + dashboard.html
  scrapers/                   pluggable source modules
metal_scout.db                created at runtime
metal_scout.log               runtime log
dashboard_out/                served dashboard + data
```

## Known limitations (honest list)

- Buyer's premium on HiBid/LiveAuctioneers varies **per auction house**; a
  single config value is only a default. Parse per-auction terms before
  trusting all-in costs there.
- eBay Browse `shortDescription` is brief; weights stated only deep in the
  full description may be missed (those items land in "needs review").
  Fetching full descriptions per item (`getItem`) costs more API calls —
  an easy upgrade if needed.
- Sales tax is applied to price+premium, not shipping; some states differ.
- The parser takes the largest/"total"-hinted weight when several appear;
  mixed lots with per-item weights can fool it. Check the skip log.
- Bare "oz" is genuinely ambiguous in listings; both interpretations are
  wrong sometimes. It is flagged so you can eyeball those.
