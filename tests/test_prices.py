"""
A call with a stored Sky Bet price (the `sb` column of older predictions) shows
it, and its edge is the model's chance times the price, less the stake.

  python3 -m unittest discover tests
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tracker import evaluate as ev  # noqa: E402

def price(row, odds, dec):
    row["sb"] = json.dumps({"Corner dominance|Home": {"odds": odds, "dec": dec}})


class Prices(unittest.TestCase):
    def setUp(self):
        self.store = {"k": {"model": "v3", "calls": json.dumps([{"market": "Corner dominance",
                                                                       "pick": "Home", "p": 0.74}])}}

    def test_price_and_edge_on_the_call(self):
        price(self.store["k"], "8/13", 1.615)
        c = ev.mark(self.store["k"])[0]
        self.assertEqual(c["sb"], "8/13")
        self.assertAlmostEqual(c["edge"], round(0.74 * 1.615 - 1, 3))

    def test_bet_needs_a_margin_over_the_price(self):
        # 0.74 at 8/13: shaded 0.715 x 1.615 = 1.155, a bet
        price(self.store["k"], "8/13", 1.615)
        self.assertTrue(ev.mark(self.store["k"])[0]["bet"])

    def test_thin_value_is_not_a_bet(self):
        # 0.74 at 4/11: 0.74 x 1.364 = 1.009 (a sliver of "value"), shaded 0.975, not a bet
        price(self.store["k"], "4/11", 1.364)
        c = ev.mark(self.store["k"])[0]
        self.assertGreater(c["edge"], 0)
        self.assertFalse(c["bet"])


if __name__ == "__main__":
    unittest.main()
