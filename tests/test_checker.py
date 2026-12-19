"""
The Bet checker's maths: every line comes from the joint corner distribution,
safer() only ever moves towards a likelier bet, bar_for() picks the banker bar,
and every club spelling resolves through the alias map the page uses.

  python3 -m unittest discover tests
"""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tracker import accas, checker, markets  # noqa: E402
from tracker import teams  # noqa: E402
from tracker.model import PARAMS  # noqa: E402

PAIRS = ((6.6, 4.8), (5.0, 5.0), (4.2, 6.9), (7.5, 3.5))


def J(eh, ea):
    return markets.corner_joint(eh, ea, PARAMS["total_size"], PARAMS["split_kappa"])


def pr(j, f):
    return sum(p for (h, a), p in j.items() if f(h, a))


class LineTable(unittest.TestCase):
    def test_entries_are_direct_sums_over_the_joint(self):
        for eh, ea in PAIRS:
            j, t = J(eh, ea), checker.line_table(eh, ea)
            for L in checker.TOTALS:
                self.assertAlmostEqual(t[f"o{L}"], pr(j, lambda h, a: h + a > L), places=3)
            for n in checker.TEAM_N:
                self.assertAlmostEqual(t[f"h{n}+"], pr(j, lambda h, a: h >= n), places=3)
                self.assertAlmostEqual(t[f"a{n}+"], pr(j, lambda h, a: a >= n), places=3)
            for n in checker.BOTH_N:
                self.assertAlmostEqual(t[f"b{n}+"], pr(j, lambda h, a: h >= n and a >= n), places=3)
            for L in checker.HCAPS:
                self.assertAlmostEqual(t[f"h{L:+.1f}"], pr(j, lambda h, a: h + L > a), places=3)
                self.assertAlmostEqual(t[f"a{L:+.1f}"], pr(j, lambda h, a: a + L > h), places=3)
            self.assertAlmostEqual(t["hm"], pr(j, lambda h, a: h > a), places=3)
            self.assertAlmostEqual(t["am"], pr(j, lambda h, a: a > h), places=3)
            self.assertAlmostEqual(t["draw"], pr(j, lambda h, a: h == a), places=3)
            self.assertAlmostEqual(t["hm"] + t["am"] + t["draw"], 1.0, places=2)

    def test_the_numbers_match_what_the_board_already_shows(self):
        for eh, ea in PAIRS:
            t = checker.line_table(eh, ea)
            m = markets.corner_markets(eh, ea, None, PARAMS["total_size"], PARAMS["split_kappa"])
            self.assertAlmostEqual(t["o10.5"], m["totals"][10.5], places=3)
            self.assertAlmostEqual(t["b4+"], m["both4"], places=3)
            self.assertAlmostEqual(t["hm"], m["dom_home"], places=3)
            self.assertAlmostEqual(t["h4+"], m["home4"], places=3)

    def test_over_and_under_are_consistent(self):
        for eh, ea in PAIRS:
            t = checker.line_table(eh, ea)
            for L in checker.TOTALS:
                self.assertAlmostEqual(checker.prob(t, f"u{L}") + t[f"o{L}"], 1.0, places=3)
            # a team's "under 3.5" is the complement of "4+"
            self.assertAlmostEqual(checker.prob(t, "hu3.5"), 1 - t["h4+"], places=3)
            self.assertAlmostEqual(checker.prob(t, "au8.5"), 1 - t["a9+"], places=3)
            self.assertIsNone(checker.prob(t, "u99.5"))

    def test_plus_half_handicap_is_not_losing_on_corners(self):
        for eh, ea in PAIRS:
            t = checker.line_table(eh, ea)
            j = J(eh, ea)
            self.assertAlmostEqual(t["h+0.5"], pr(j, lambda h, a: h >= a), places=3)
            self.assertAlmostEqual(t["a+0.5"], pr(j, lambda h, a: a >= h), places=3)
            self.assertAlmostEqual(t["h+0.5"], t["hm"] + t["draw"], places=2)

    def test_the_stored_joint_sums_to_one_and_rebuilds_a_line(self):
        eh, ea = 6.6, 4.8
        cells = checker.joint_list(eh, ea)
        self.assertAlmostEqual(sum(p for _, _, p in cells), 1.0, places=3)
        self.assertAlmostEqual(sum(p for h, a, p in cells if h + a > 10.5), checker.line_table(eh, ea)["o10.5"], places=2)
        self.assertLess(len(cells), 400)


class Safer(unittest.TestCase):
    def test_every_step_is_at_least_as_likely(self):
        for eh, ea in PAIRS:
            t = checker.line_table(eh, ea)
            keys = list(t) + [f"u{L}" for L in checker.TOTALS] + [f"{s}u{L}" for s in "ha" for L in checker.TEAM_U]
            for k in keys:
                s = checker.safer(k)
                if s is None:
                    continue
                self.assertIsNotNone(checker.prob(t, s), (k, s))
                self.assertGreaterEqual(checker.prob(t, s) + 1e-9, checker.prob(t, k), (eh, ea, k, s))

    def test_directions_and_edges(self):
        self.assertEqual(checker.safer("h+1.5"), None)      # handicap lines are never stepped to
        self.assertEqual(checker.safer("a-1.5"), None)
        self.assertEqual(checker.safer("hm"), None)
        self.assertEqual(checker.safer("a5+"), "a4+")
        self.assertEqual(checker.safer("h3+"), None)
        self.assertEqual(checker.safer("o10.5"), "o9.5")
        self.assertEqual(checker.safer("o6.5"), None)
        self.assertEqual(checker.safer("u12.5"), "u13.5")
        self.assertEqual(checker.safer("u14.5"), None)
        self.assertEqual(checker.safer("hu3.5"), "hu4.5")
        self.assertEqual(checker.safer("b4+"), "b3+")
        self.assertEqual(checker.safer("b2+"), None)
        self.assertEqual(checker.safer("draw"), None)


class Bars(unittest.TestCase):
    HOME_FAV = {"eh": 6.5, "ea": 4.0}
    AWAY_FAV = {"eh": 4.0, "ea": 6.5}
    B = accas.BANKER_BAR

    def test_favourite_handicaps_and_counts(self):
        f = self.HOME_FAV
        self.assertEqual(checker.bar_for("h+0.5", f), self.B["fav+0.5"])
        self.assertEqual(checker.bar_for("h+1.5", f), self.B["fav+1.5"])
        self.assertEqual(checker.bar_for("h+2.5", f), self.B["fav+2.5"])
        self.assertEqual(checker.bar_for("h5+", f), self.B["fav4+"])
        self.assertEqual(checker.bar_for("a+1.5", self.AWAY_FAV), self.B["fav+1.5"])
        self.assertEqual(checker.bar_for("a4+", self.AWAY_FAV), self.B["fav4+"])

    def test_underdog_legs_get_the_default(self):
        self.assertEqual(checker.bar_for("a+1.5", self.HOME_FAV), checker.DEFAULT_BAR)
        self.assertEqual(checker.bar_for("h5+", self.AWAY_FAV), checker.DEFAULT_BAR)
        self.assertEqual(checker.bar_for("hm", self.AWAY_FAV), checker.DEFAULT_BAR)
        self.assertEqual(checker.bar_for("b3+", self.HOME_FAV), checker.DEFAULT_BAR)

    def test_away_counts_and_totals(self):
        self.assertEqual(checker.bar_for("a3+", self.HOME_FAV), self.B["away3+"])
        self.assertEqual(checker.bar_for("u13.5", self.HOME_FAV), self.B["under13.5"])
        self.assertEqual(checker.bar_for("u12.5", self.HOME_FAV), self.B["under12.5"])
        self.assertEqual(checker.bar_for("o10.5", self.HOME_FAV), self.B["over7.5"])

    def test_the_favourite_is_the_side_with_more_expected_corners(self):
        self.assertEqual(checker.favourite(self.HOME_FAV), "h")
        self.assertEqual(checker.favourite(self.AWAY_FAV), "a")


class Aliases(unittest.TestCase):
    def test_every_alias_resolves_to_its_club(self):
        amap = teams.alias_map()
        for club, alts in teams.TEAMS.items():
            for name in [club] + alts:
                self.assertEqual(amap[teams.norm(name)], club, name)

    def test_keys_are_lowercase_without_punctuation(self):
        for k in teams.alias_map():
            self.assertRegex(k, r"^[a-z0-9]+( [a-z0-9]+)*$")
        self.assertEqual(teams.alias_map()["nott m forest"], "Nottm Forest")

    def test_extra_names_are_added_but_never_override(self):
        amap = teams.alias_map({"Some FC", "Wrexham"})
        self.assertEqual(amap["some fc"], "Some FC")
        self.assertEqual(amap["wrexham"], "Wrexham")

    def test_the_page_uses_the_same_normaliser(self):
        # the dashboard lowercases and turns every run of non-alphanumerics into a space
        html = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tracker", "dashboard.html"),
                    encoding="utf-8").read()
        self.assertIn('.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim()', html)
        self.assertEqual(re.sub(r"[^a-z0-9]+", " ", "Nott'm Forest".lower()).strip(), teams.norm("Nott'm Forest"))


if __name__ == "__main__":
    unittest.main()
