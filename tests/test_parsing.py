"""Offline unit tests: parsing, melt math, evaluation pipeline, dedupe.

Run:  python -m unittest discover -s tests -v
Note: the listing strings below are synthetic parser test fixtures, not real
listings, and are never shown in the dashboard.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from metal_scout.db import Store
from metal_scout.melt import all_in_cost, evaluate
from metal_scout.parsing import (
    detect_risk_flags,
    extract_metal_and_purity,
    extract_weight,
)
from metal_scout.schema import Listing
from metal_scout.spot import SpotQuote

import time


def spot(metal, per_ozt):
    return SpotQuote(metal=metal, usd_per_ozt=per_ozt,
                     usd_per_gram=per_ozt / 31.1034768,
                     fetched_at=time.time(), provider="test")


GOLD = spot("gold", 3110.35)     # -> exactly ~$100.00/g for easy math
SILVER = spot("silver", 31.1035)  # -> ~$1.00/g

CFG = {"threshold_pct": 0.80, "sales_tax_rate": 0.0825,
       "stone_weight_haircut": 0.15, "plain_oz_mode": "avoirdupois"}


class TestWeight(unittest.TestCase):
    def test_grams(self):
        g, unit, amb = extract_weight("14k gold ring 5.2 grams")
        self.assertAlmostEqual(g, 5.2)
        self.assertEqual(unit, "g")
        self.assertFalse(amb)

    def test_gram_abbreviations(self):
        for txt in ["scrap lot 12 g", "12g total", "12 gr sterling", "12 gm"]:
            g, _, _ = extract_weight(txt)
            self.assertAlmostEqual(g, 12.0, msg=txt)

    def test_dwt(self):
        g, unit, _ = extract_weight("gold chain 10 dwt")
        self.assertAlmostEqual(g, 15.5517, places=3)
        self.assertEqual(unit, "dwt")

    def test_troy_oz(self):
        g, unit, _ = extract_weight("5 troy oz silver bar")
        self.assertAlmostEqual(g, 155.5175, places=3)
        self.assertEqual(unit, "ozt")
        g2, _, _ = extract_weight("bar 5 ozt .999")
        self.assertAlmostEqual(g2, g, places=3)

    def test_plain_oz_ambiguous(self):
        g, unit, amb = extract_weight("silver lot 4 oz")
        self.assertAlmostEqual(g, 113.398, places=2)  # avoirdupois default
        self.assertTrue(amb)
        g2, _, _ = extract_weight("silver lot 4 oz", plain_oz_mode="troy")
        self.assertAlmostEqual(g2, 124.414, places=2)

    def test_prefers_total(self):
        g, _, _ = extract_weight("three rings, 3.1 grams, 4.0 grams, 11.5 grams total")
        self.assertAlmostEqual(g, 11.5)

    def test_multiple_takes_largest_without_total_hint(self):
        g, _, _ = extract_weight("ring 3 grams and chain 21 grams")
        self.assertAlmostEqual(g, 21.0)

    def test_no_weight(self):
        g, unit, _ = extract_weight("sterling silver spoon, nice patina")
        self.assertIsNone(g)
        self.assertIsNone(unit)

    def test_comma_decimal(self):
        g, _, _ = extract_weight("Silber 800, 55,5 gramm")  # tolerate comma decimals
        self.assertAlmostEqual(g, 55.5)


class TestPurity(unittest.TestCase):
    def test_gold_karats(self):
        cases = {"24k": 0.999, "23k": 0.9583, "22 kt": 0.9167, "21k": 0.875,
                 "20k": 0.8333, "18K": 0.750, "15k": 0.625, "14 karat": 0.5833,
                 "12k": 0.500, "10k": 0.4167, "9k": 0.375}
        for mark, purity in cases.items():
            m, p, _ = extract_metal_and_purity(f"{mark} gold ring")
            self.assertEqual(m, "gold", mark)
            self.assertAlmostEqual(p, purity, msg=mark)

    def test_gold_millesimal(self):
        m, p, _ = extract_metal_and_purity("gold chain marked 585")
        self.assertEqual((m, round(p, 4)), ("gold", 0.5833))

    def test_gold_millesimal_uncommon_karats(self):
        cases = {"375": 0.375, "500": 0.500, "625": 0.625, "833": 0.8333, "958": 0.9583}
        for code, purity in cases.items():
            m, p, _ = extract_metal_and_purity(f"gold ring marked {code}")
            self.assertEqual(m, "gold", code)
            self.assertAlmostEqual(p, purity, msg=code)

    def test_sterling(self):
        for txt in ["sterling flatware", "ring marked 925", "necklace .925"]:
            m, p, _ = extract_metal_and_purity(txt)
            self.assertEqual((m, p), ("silver", 0.925), txt)

    def test_fine_silver_beats_gold_999(self):
        m, p, _ = extract_metal_and_purity(".999 fine silver round")
        self.assertEqual((m, p), ("silver", 0.999))

    def test_coin_silver(self):
        for txt in ["90% silver Roosevelt dimes", "junk silver lot", "coin silver spoon"]:
            m, p, _ = extract_metal_and_purity(txt)
            self.assertEqual((m, p), ("silver", 0.900), txt)

    def test_euro_silver(self):
        m, p, _ = extract_metal_and_purity("continental 800 silver tray")
        self.assertEqual((m, p), ("silver", 0.800))

    def test_metal_without_purity(self):
        m, p, _ = extract_metal_and_purity("estate gold jewelry lot")
        self.assertEqual(m, "gold")
        self.assertIsNone(p)


class TestRiskFlags(unittest.TestCase):
    def test_gold_filled_variants(self):
        for txt in ["1/20 12k GF watch chain", "gold filled bracelet",
                    "rolled gold brooch", "vintage g.f. locket"]:
            self.assertIn("gold_filled", detect_risk_flags(txt), txt)

    def test_gold_filled_concatenated_karat_designator(self):
        # No space between the karat number and the designator letters —
        # a plain word-boundary regex misses these (K and G are both \w).
        for txt in ["14KGF chain 30 grams", "12KGP ring", "18KGE bracelet", "10GF scrap lot"]:
            flags = detect_risk_flags(txt)
            self.assertTrue({"gold_filled", "plated"} & set(flags), txt)

    def test_plated_variants(self):
        for txt in ["gold plated chain", "HGE ring", "gold tone necklace",
                    "vermeil earrings", "electroplated tray",
                    "goldwashed pendant", "gold over chain", "gold clad bracelet"]:
            self.assertIn("plated", detect_risk_flags(txt), txt)

    def test_stones(self):
        for txt in ["14k ring with diamonds", "sapphire pendant", "CZ solitaire"]:
            self.assertIn("stones", detect_risk_flags(txt), txt)

    def test_untested(self):
        self.assertIn("untested", detect_risk_flags("untested estate lot"))
        self.assertIn("untested", detect_risk_flags("unmarked, sold as-is"))

    def test_clean(self):
        self.assertEqual(detect_risk_flags("14k gold band 4.1 grams tested"), [])


class TestMeltAndEvaluate(unittest.TestCase):
    def _listing(self, title, desc="", price=100.0, bp=0.0, ship=5.0):
        return Listing(source="test", listing_id="x1", title=title, url="u",
                       current_price=price, buyer_premium_pct=bp,
                       shipping_est=ship, raw_description=desc)

    def test_all_in_cost(self):
        # 100 * 1.15 premium * 1.0825 tax + 10 ship = 134.49
        self.assertAlmostEqual(all_in_cost(100, 0.15, 0.0825, 10), 134.49, places=2)

    def test_gold_opportunity(self):
        # 10 g × .5833 × $100/g = $583.30 melt; all-in = 100*1.0825+5 = $113.25
        ev = evaluate(self._listing("14k gold chain 10 grams"), CFG, GOLD, SILVER)
        self.assertEqual(ev.metal, "gold")
        self.assertAlmostEqual(ev.melt_value, 583.29, delta=0.05)
        self.assertAlmostEqual(ev.all_in_cost, 113.25, places=2)
        self.assertTrue(ev.is_opportunity)
        self.assertGreaterEqual(ev.confidence, 70)

    def test_not_opportunity_above_threshold(self):
        # melt ≈ $92.50; all-in ≈ $113 -> ~122% of melt
        ev = evaluate(self._listing("sterling silver lot 100 grams"), CFG, GOLD, SILVER)
        self.assertFalse(ev.is_opportunity)
        self.assertGreater(ev.pct_of_melt, 1.0)

    def test_stone_haircut(self):
        ev = evaluate(self._listing("14k gold ring with diamond, 10 grams"),
                      CFG, GOLD, SILVER)
        self.assertIn("stones", ev.risk_flags)
        self.assertAlmostEqual(ev.weight_g, 8.5)  # 15% haircut

    def test_gold_filled_never_melted(self):
        ev = evaluate(self._listing("1/20 12k GF chain 30 grams"), CFG, GOLD, SILVER)
        self.assertIsNone(ev.melt_value)
        self.assertTrue(ev.needs_review)
        self.assertEqual(ev.skip_reason, "gold_filled_or_plated")

    def test_no_weight_needs_review(self):
        ev = evaluate(self._listing("sterling silver bowl, heavy!"), CFG, GOLD, SILVER)
        self.assertTrue(ev.needs_review)
        self.assertIn("no_weight", ev.risk_flags)
        self.assertIsNone(ev.melt_value)

    def test_no_spot_price_no_melt(self):
        ev = evaluate(self._listing("14k gold chain 10 grams"), CFG, None, None)
        self.assertIsNone(ev.melt_value)
        self.assertEqual(ev.skip_reason, "no_spot_price")
        self.assertFalse(ev.is_opportunity)

    def test_no_metal_detected(self):
        ev = evaluate(self._listing("vintage costume jewelry lot, no markings"),
                      CFG, GOLD, SILVER)
        self.assertIsNone(ev.metal)
        self.assertEqual(ev.skip_reason, "no_metal_detected")
        self.assertIsNone(ev.melt_value)
        self.assertFalse(ev.needs_review)

    def test_no_purity_detected_needs_review(self):
        ev = evaluate(self._listing("estate gold ring, 5 grams"), CFG, GOLD, SILVER)
        self.assertEqual(ev.metal, "gold")
        self.assertIsNone(ev.purity)
        self.assertEqual(ev.skip_reason, "no_purity_detected")
        self.assertTrue(ev.needs_review)
        self.assertIsNone(ev.melt_value)

    def test_untested_lowers_confidence(self):
        base = evaluate(self._listing("14k gold ring 5 grams tested"), CFG, GOLD, SILVER)
        risky = evaluate(self._listing("14k gold ring 5 grams untested"), CFG, GOLD, SILVER)
        self.assertGreater(base.confidence, risky.confidence)


class TestStoreDedupe(unittest.TestCase):
    def test_alert_only_once(self):
        store = Store(":memory:")
        lst = Listing(source="test", listing_id="A", title="14k 10g", url="u",
                      current_price=50, buyer_premium_pct=0, shipping_est=5)
        ev = evaluate(lst, CFG, GOLD, SILVER)
        self.assertTrue(ev.is_opportunity)
        self.assertTrue(store.upsert(lst, ev))    # first sighting -> alert
        self.assertFalse(store.upsert(lst, ev))   # second sighting -> no re-alert
        self.assertEqual(len(store.recent_listings()), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
