"""
The Banker and Fun accas: which legs qualify, one leg per match, the cap on
legs too safe to pay anything, what the Fun acca leaves out, how legs are
marked, and the goal-difference term in the corner split.

  python3 -m unittest discover tests
"""

import json
import math
import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tracker import accas  # noqa: E402
from tracker import evaluate as ev  # noqa: E402
from tracker.model import PARAMS, Model, _gd_records  # noqa: E402


def row(home, bank=None, calls=None, league="Championship", **kw):
    return dict({"home": home, "away": home + " Away", "league": league, "date": "2026-12-05", "time": "15:00",
                 "bank": [dict(market=accas.MARKET, pick="Home +2.5", p=p, kind="fav+2.5") for p in (bank or [])],
                 "calls": calls or []}, **kw)


def call(market, p, **kw):
    return dict({"market": market, "pick": "Home", "p": p}, **kw)


class BankerLegs(unittest.TestCase):
    def test_a_leg_is_only_kept_between_its_bar_and_the_cap(self):
        for eh, ea in ((5, 5), (6, 4), (7, 4), (7.5, 3.5), (9, 3), (4.5, 4.5), (5.5, 5), (4, 3.5)):
            leg = accas.banker_leg(eh, ea)
            chances = accas._leg_chances(eh, ea)
            ok = {k: v for k, v in chances.items() if accas.BANKER_BAR[k] <= v[0] <= accas.BANKER_CAP}
            if not ok:
                self.assertIsNone(leg, (eh, ea))
            else:
                best = max(ok, key=lambda k: ok[k][0])
                self.assertEqual(leg["kind"], best)
                self.assertAlmostEqual(leg["p"], ok[best][0], places=3)
                self.assertLessEqual(leg["p"], accas.BANKER_CAP)
                self.assertGreaterEqual(leg["p"], accas.BANKER_BAR[leg["kind"]] - 1e-3)

    def test_an_even_middling_match_gets_no_leg(self):
        self.assertIsNone(accas.banker_leg(5.0, 5.0))

    def test_the_cap_drops_near_certainties(self):
        # a huge mismatch: every fav leg is above 0.93, so a lower cap leaves nothing above it
        eh, ea = 9.5, 2.5
        self.assertTrue(any(v[0] > accas.BANKER_CAP for v in accas._leg_chances(eh, ea).values()))
        leg = accas.banker_leg(eh, ea)
        self.assertTrue(leg is None or leg["p"] <= accas.BANKER_CAP)
        self.assertIsNone(accas.banker_leg(eh, ea, cap=0.5))

    def test_the_bar_is_respected(self):
        high = {k: 0.999 for k in accas.BANKER_BAR}
        self.assertIsNone(accas.banker_leg(7, 4, bars=high))

    def test_only_the_leg_types_listed(self):
        self.assertEqual(set(accas.BANKER_BAR), {"fav+1.5", "fav+2.5", "fav+0.5", "fav4+", "away3+",
                                                 "under13.5", "under12.5", "over7.5"})

    def test_marking(self):
        self.assertTrue(accas.landed("Home +2.5", 3, 5))     # level on -2: handicap holds
        self.assertFalse(accas.landed("Home +2.5", 2, 5))
        self.assertTrue(accas.landed("Away +1.5", 6, 5))
        self.assertFalse(accas.landed("Away +1.5", 7, 5))
        self.assertTrue(accas.landed("Home +0.5", 4, 4))     # a level count holds a +0.5
        self.assertTrue(accas.landed("Home 4+", 4, 0))
        self.assertFalse(accas.landed("Away 4+", 9, 3))
        self.assertTrue(accas.landed("Away 3+", 9, 3))
        self.assertTrue(accas.landed("Under 13.5", 7, 6))
        self.assertFalse(accas.landed("Under 13.5", 7, 7))
        self.assertTrue(accas.landed("Over 7.5", 4, 4))
        self.assertFalse(accas.landed("Over 7.5", 4, 3))

    def test_row_freezes_and_marks_its_leg(self):
        r = {"model": "v3", "league": "Championship", "eh": "7.0", "ea": "4.0", "hc": "8", "ac": "3",
             "hg": "1", "ag": "0"}
        ev.add_bank(r)
        legs = json.loads(r["bank"])
        self.assertEqual(len(legs), 1)
        self.assertEqual(ev.mark_bank(r)[0]["hit"], True)
        before = r["bank"]
        r["eh"], r["ea"] = "4.0", "7.0"
        ev.add_bank(r)                                       # already worked out: left alone
        self.assertEqual(r["bank"], before)
        self.assertEqual(ev.add_bank({"model": "v2", "eh": "7", "ea": "4"}), None)


class Selection(unittest.TestCase):
    def test_four_strongest_one_per_match(self):
        rows = [row("A", [0.91, 0.99]), row("B", [0.90]), row("C", [0.88]), row("D", [0.87]), row("E", [0.86])]
        top = accas.pick_banker(rows)
        self.assertEqual([l["home"] for l in top], ["A", "B", "C", "D"])
        self.assertEqual(len({(l["home"], l["away"]) for l in top}), 4)
        self.assertEqual(top[0]["p"], 0.91)                  # a match's first (best) stored leg only

    def test_three_leg_version(self):
        rows = [row("A", [0.91]), row("B", [0.90]), row("C", [0.88]), row("D", [0.87])]
        w = accas.build(rows)
        self.assertEqual([l["home"] for l in w["banker3"]["legs"]], ["A", "B", "C"])
        self.assertAlmostEqual(w["banker"]["p"], 0.91 * 0.90 * 0.88 * 0.87, places=4)

    def test_fewer_than_four_legs_gives_no_four_leg(self):
        rows = [row("A", [0.91]), row("B", [0.90]), row("C", [0.88]), row("D")]
        w = accas.build(rows)
        self.assertIsNone(w["banker"])
        self.assertEqual(len(w["banker3"]["legs"]), 3)

    def test_fun_leaves_out_banker_matches_and_league_2_dominance(self):
        rows = [row("A", [0.9], calls=[call("Corner dominance", 0.80)]),
                row("B", calls=[call("Corner dominance", 0.79)], league="League 2"),
                row("C", calls=[call("Corners total", 0.62)]), row("D", calls=[call("Both 4+ corners", 0.61)]),
                row("E", calls=[call("Corners total", 0.60)]), row("F", calls=[call("Corner dominance", 0.59)]),
                row("G", calls=[call("BTTS", 0.90)])]
        fun = accas.pick_fun(rows, skip={("A", "A Away")})
        self.assertEqual([l["home"] for l in fun], ["C", "D", "E", "F"])   # no A (banker), B (League 2 dom), G (not corners)

    def test_fun_keeps_league_2_other_markets_and_prefers_priced(self):
        rows = [row("A", calls=[call("Corners total", 0.70)]), row("B", calls=[call("Corners total", 0.65)]),
                row("C", calls=[call("Corners total", 0.64)]), row("D", calls=[call("Corners total", 0.63)]),
                row("E", calls=[call("Corners total", 0.62)]),
                row("F", calls=[call("Corners total", 0.58, sb="4/6", sb_dec=1.667)], league="League 2")]
        fun = accas.pick_fun(rows)
        self.assertEqual(len(fun), 5)
        self.assertEqual(fun[0]["home"], "F")                # priced first, though least likely
        self.assertEqual([l["home"] for l in fun], ["F", "A", "B", "C", "D"])

    def test_fun_one_leg_per_match_and_needs_four_matches(self):
        rows = [row("A", calls=[call("Corners total", 0.7), call("Corner dominance", 0.8), call("BTTS", 0.9)]),
                row("B", calls=[call("Corners total", 0.6)]), row("C", calls=[call("Corners total", 0.6)]),
                row("X", calls=[call("Goals 2.5", 0.9)])]
        self.assertEqual(accas.pick_fun(rows), [])          # X's only call isn't a corner bet
        rows.append(row("D", calls=[call("Corners total", 0.6)]))
        fun = accas.pick_fun(rows)
        self.assertEqual(len(fun), 4)
        self.assertEqual([l["p"] for l in fun if l["home"] == "A"], [0.8])

    def test_combined_chance_and_status(self):
        a = accas.acca([dict(p=0.9, hit=True), dict(p=0.8, hit=None)])
        self.assertAlmostEqual(a["p"], 0.72)
        self.assertEqual(a["status"], "pending")
        self.assertEqual(accas.acca([dict(p=0.9, hit=True), dict(p=0.8, hit=False)])["status"], "missed")
        self.assertEqual(accas.acca([dict(p=0.9, hit=True)])["status"], "landed")

    def test_record_counts_only_finished_gameweeks(self):
        def week(n, final, *hits):
            return {"n": n, "final": final, "banker": accas.acca([dict(p=0.9, hit=h) for h in hits])}
        rec = accas.record([week(1, True, True, True), week(2, True, True, False), week(3, False, True, True),
                            week(4, True, True, None)])["banker"]
        self.assertEqual((rec["accas"], rec["accas_hit"]), (2, 1))   # weeks 1 and 2; 3 isn't final, 4 undecided
        self.assertEqual((rec["legs"], rec["legs_hit"]), (5, 4))


class GoalDifferenceForm(unittest.TestCase):
    class Rat:
        mu = {"L": (5.0, 4.0)}

        def expect(self, lg, h, a):
            return 5.0, 4.0

    class NoShots:
        mu = {}

        def expect(self, lg, h, a):
            return None, None

    def model(self, **kw):
        m = Model(dict(PARAMS, total_shrink=1.0, state_k=0.0, **kw))
        m.corners, m.shots, m.goals = self.Rat(), self.NoShots(), self.Rat()
        m.asof = date(2026, 12, 1)
        m.gd = {"Hot": [(date(2026, 12, 1), 3)] * 8, "Cold": [(date(2026, 12, 1), -3)] * 8}
        return m

    def test_off_changes_nothing(self):
        m = self.model(gd_k=0.0)
        self.assertEqual(m.expect_corners({"league": "L", "home": "Hot", "away": "Cold"}), (5.0, 4.0))

    def test_split_moves_towards_the_better_form_and_keeps_the_total(self):
        m = self.model(gd_k=0.146)
        gh, ga = m.gd_form("Hot"), m.gd_form("Cold")
        self.assertAlmostEqual(gh, 24 / 16)                  # 8 matches of +3, shrunk by 8
        lo = math.log(5.0 / 4.0) + 0.146 * (gh - ga)
        ch, ca = m.expect_corners({"league": "L", "home": "Hot", "away": "Cold"})
        self.assertAlmostEqual(ch + ca, 9.0)
        self.assertAlmostEqual(math.log(ch / ca), lo)
        self.assertGreater(ch, 5.0)
        ch2, ca2 = m.expect_corners({"league": "L", "home": "Cold", "away": "Hot"})
        self.assertLess(ch2, 5.0)
        self.assertAlmostEqual(ch2 + ca2, 9.0)

    def test_unknown_clubs_and_equal_form_are_neutral(self):
        m = self.model(gd_k=0.146)
        self.assertEqual(m.gd_form("Nobody"), 0.0)
        ch, ca = m.expect_corners({"league": "L", "home": "X", "away": "Y"})
        self.assertAlmostEqual(ch, 5.0)

    def test_recent_matches_count_more_and_only_earlier_ones(self):
        ms = [{"date": date(2026, 9, 1), "home": "A", "away": "B", "hg": 3, "ag": 0},
              {"date": date(2026, 12, 1), "home": "A", "away": "B", "hg": 9, "ag": 0},   # not before asof
              {"date": date(2026, 9, 2), "home": "B", "away": "A", "hg": None, "ag": None}]
        rec = _gd_records(ms, date(2026, 12, 1))
        self.assertEqual(rec, {"A": [(date(2026, 9, 1), 3)], "B": [(date(2026, 9, 1), -3)]})
        m = self.model(gd_k=0.146)
        m.gd = {"A": [(date(2026, 12, 1), 2)], "B": [(date(2026, 9, 2), 2)]}   # 90 days: half weight
        self.assertAlmostEqual(m.gd_form("A"), 2 / 9)
        self.assertAlmostEqual(m.gd_form("B"), (2 * 0.5 ** (90 / 90)) / (0.5 + 8), places=2)


if __name__ == "__main__":
    unittest.main()
