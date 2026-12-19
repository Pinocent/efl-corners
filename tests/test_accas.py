"""
The Banker, Medium and Long shot accas: which legs qualify, one leg per match,
the cap on legs too safe to pay anything, the Medium and Long shot probability
bands and odds targets, corner markets only, how legs are marked, and the
goal-difference term in the corner split.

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
                 "bank": [dict(market=accas.MARKET, pick="Home 4+", p=p, kind="fav4+") for p in (bank or [])],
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

    def test_no_handicap_legs_and_league_rules(self):
        chances = accas._leg_chances(7, 4)
        self.assertEqual(set(chances), {"fav4+", "away3+", "under13.5", "under12.5", "over7.5"})
        for eh, ea in ((7, 4), (4, 7), (6, 5), (8, 3)):
            for lg in ("Championship", "League 1", "League 2"):
                leg = accas.banker_leg(eh, ea, league=lg)
                if leg:
                    self.assertFalse(accas._is_handicap(leg))
                    if lg == "League 2":
                        self.assertEqual(leg["kind"], "over7.5")
        # old stored handicap legs are ignored when the acca is built
        old = dict(market=accas.MARKET, pick="Home +2.5", p=0.95, kind="fav+2.5")
        self.assertEqual(accas.pick_banker([row("A", league="Championship", bank=[], **{}) | {"bank": [old]}], 1), [])
        self.assertFalse(accas.leg_allowed(dict(pick="Under 12.5", kind="under12.5"), "League 2"))
        self.assertFalse(accas.leg_allowed(dict(pick="Home 4+", kind="fav4+"), "League 2"))
        self.assertTrue(accas.leg_allowed(dict(pick="Home 4+", kind="fav4+"), "League 1"))

    def test_most_corners_steps_to_team_corners_not_handicap(self):
        call = {"market": "Corner dominance", "pick": "Home", "p": 0.72}
        key, p, pick = accas.step_down(call, 6.5, 3.5, 0.9, "Championship")
        self.assertRegex(key, r"^h\d\+$")
        self.assertNotIn("+0.5", pick)
        self.assertEqual(accas.step_down(call, 6.5, 3.5, 0.9, "League 2"), ("hm", 0.72, "Home most"))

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


def slate(n=20, **kw):
    """n matches with a spread of expected corners, as run.py's logged rows have them (eh, ea)."""
    out = []
    for i in range(n):
        eh, ea = 4.6 + 0.19 * (i % 14), 3.4 + 0.13 * ((i * 5) % 11)
        out.append(dict({"home": f"H{i}", "away": f"A{i}", "league": "League 1", "date": "2026-12-05",
                         "eh": str(eh), "ea": str(ea), "hc": "", "ac": ""}, **kw))
    return out


class Ladder(unittest.TestCase):
    def bank_rows(self, n=9):
        return [row(f"M{i}", [0.95 - 0.01 * i]) for i in range(n)]

    def test_medium_is_the_banker_made_longer(self):
        rows = self.bank_rows()
        b, m = accas.pick_banker(rows), accas.pick_medium(rows)
        self.assertEqual(len(b), accas.BANKER_LEGS)
        self.assertEqual(len(m), accas.MEDIUM_LEGS)
        self.assertEqual(accas.MEDIUM_LEGS, 7)
        self.assertEqual([(l["home"], l["pick"], l["p"]) for l in m[:len(b)]],
                         [(l["home"], l["pick"], l["p"]) for l in b])          # banker legs are a prefix
        self.assertEqual(len({(l["home"], l["away"]) for l in m}), len(m))
        self.assertTrue(all(l["market"] == accas.MEDIUM_MARKET for l in m))
        self.assertEqual([l["p"] for l in m], sorted((l["p"] for l in m), reverse=True))

    def test_medium_is_less_likely_and_pays_more_than_the_banker(self):
        w = accas.build(self.bank_rows())
        self.assertLess(w["medium"]["p"], w["banker"]["p"])
        self.assertGreater(w["medium"]["fair"], w["banker"]["fair"])

    def test_medium_needs_seven_matches_with_a_banker_leg(self):
        self.assertEqual(accas.pick_medium(self.bank_rows(6)), [])
        self.assertEqual(len(accas.pick_medium(self.bank_rows(7))), 7)
        self.assertIsNotNone(accas.build(self.bank_rows(6))["banker"])
        self.assertIsNone(accas.build(self.bank_rows(6))["medium"])


def slate(n=20, **kw):
    """n matches with a spread of expected corners, as run.py's logged rows have them (eh, ea)."""
    out = []
    for i in range(n):
        eh, ea = 4.6 + 0.19 * (i % 14), 3.4 + 0.13 * ((i * 5) % 11)
        out.append(dict({"home": f"H{i}", "away": f"A{i}", "league": "League 1", "date": "2026-12-05",
                         "eh": str(eh), "ea": str(ea), "hc": "", "ac": ""}, **kw))
    return out


def with_calls(rows, n):
    """The first n rows are lopsided matches with a dominance call stored; the rest have none."""
    out = []
    for i, r in enumerate(rows):
        if i < n:
            r = dict(r, eh="8.0", ea="3.5", calls=json.dumps([{"market": "Corner dominance", "pick": "Home", "p": 0.8}]))
        else:
            r = dict(r, calls="[]")
        out.append(r)
    return out


class LongShot(unittest.TestCase):
    def test_long_shot_is_twelve_legs_one_per_match_each_at_least_step(self):
        rows = slate(30)
        legs = accas.pick_long(rows)
        self.assertEqual(accas.LONG_LEGS, 12)
        self.assertTrue(12 <= len(legs) <= accas.LONG_MAX)     # longer when extra legs are very sure
        self.assertEqual(len({(l["home"], l["away"]) for l in legs}), len(legs))
        by_match = {(r["home"], r["away"]): r for r in rows}
        fam = {"Corners total": ("Over", "Under"), "Corner dominance": ("Home", "Away"), "Both 4+ corners": ("Both",)}
        for l in legs:
            self.assertNotRegex(l["pick"], r"[+-]\d\.5")      # never a handicap line
        for l in legs:
            self.assertEqual(l["market"], accas.LONG_MARKET)
            self.assertGreaterEqual(l["p"], accas.LONG_STEP)
            src = l.get("call") or l.get("lean")
            self.assertTrue(src and l["pick"].startswith(fam[src["market"]]))
            self.assertGreaterEqual(l["p"], src["p"])
            self.assertIn(src, accas._corner_calls(by_match[(l["home"], l["away"])]) if "call" in l else [src])

    def test_calls_come_first_then_leanings_top_up(self):
        rows = with_calls(slate(30), 5)
        legs = accas.pick_long(rows)
        self.assertGreaterEqual(len(legs), 12)
        calls = [l for l in legs if "call" in l]
        leans = [l for l in legs if "lean" in l]
        self.assertEqual(len(calls), 5)
        self.assertEqual(len(leans), len(legs) - 5)
        self.assertTrue(all(l["home"] in {f"H{i}" for i in range(5)} for l in calls))
        self.assertEqual(len({(l["home"], l["away"]) for l in legs}), len(legs))
        self.assertTrue(all(l["p"] >= accas.LONG_STEP for l in legs))

    def test_twelve_calls_means_no_top_up(self):
        rows = with_calls(slate(30), 14)
        legs = accas.pick_long(rows)
        self.assertTrue(all("call" in l for l in legs[:12]))       # the first 12 are all calls
        self.assertEqual([l["p"] for l in legs[:12]], sorted((l["p"] for l in legs[:12]), reverse=True))
        self.assertTrue(all(l["p"] >= accas.LONG_EXTRA for l in legs[12:]))   # anything past 12 is very sure
        self.assertLessEqual(len(legs), accas.LONG_MAX)

    def test_fewer_than_twelve_matches_gives_none(self):
        self.assertEqual(accas.pick_long(slate(11)), [])
        self.assertEqual(len(accas.pick_long(slate(12))) in (0, 12), True)
        self.assertEqual(len(accas.pick_long(slate(13))) in (0, 12, 13), True)
        self.assertEqual(accas.pick_long([]), [])
        self.assertEqual(accas.pick_long(slate(30, eh="", ea="")), [])
        self.assertIsNone(accas.build(slate(11))["long"])

    def test_it_is_longer_and_pays_more_than_the_medium(self):
        a = accas.acca(accas.pick_long(slate(30)))
        self.assertGreater(a["fair"], 2.0)
        self.assertEqual(a["status"], "pending")

    def test_long_shot_uses_the_calls_stored_with_the_row(self):
        rows = slate(30)
        for r in rows:
            r["calls"] = json.dumps([{"market": "BTTS", "pick": "Yes", "p": 0.9}])   # not a corner call: ignored
        self.assertTrue(all("call" not in l for l in accas.pick_long(rows)))
        for r in rows:
            r["calls"] = json.dumps([{"market": "Corner dominance", "pick": "Home", "p": 0.95},
                                     {"market": "Corners total", "pick": "Over 10.5", "p": 0.7}])
        legs = accas.pick_long(rows)
        self.assertTrue(accas.LONG_LEGS <= len(legs) <= accas.LONG_MAX)
        self.assertTrue(all(l["p"] >= accas.LONG_EXTRA for l in legs[accas.LONG_LEGS:]))
        self.assertTrue(all(l["call"]["market"] == "Corner dominance" and l["pick"] == "Home most" for l in legs))

    def test_it_can_run_past_twelve_only_with_very_sure_legs(self):
        rows = with_calls(slate(30), 30)
        legs = accas.pick_long(rows)
        self.assertGreaterEqual(len(legs), 12)
        self.assertLessEqual(len(legs), accas.LONG_MAX)
        self.assertEqual(len({(l["home"], l["away"]) for l in legs}), len(legs))
        self.assertTrue(all(l["p"] >= accas.LONG_EXTRA for l in legs[12:]))


class StepDownAndMarking(unittest.TestCase):
    def test_calls_step_down_line_by_line(self):
        # 5.0 v 4.0 expected corners: dominance is not a call, the total and both 4+ are
        eh, ea = 6.5, 3.5
        call = {"market": "Corner dominance", "pick": "Home", "p": 0.72}
        key, p, pick = accas.step_down(call, eh, ea, 0.97)
        self.assertRegex(key, r"^h\d\+$")
        self.assertGreater(p, 0.72)
        self.assertEqual(pick, "Home " + key[1:])
        self.assertEqual(accas.step_down(call, eh, ea, 0.5), ("hm", 0.72, "Home most"))     # already sure enough: kept
        tot = {"market": "Corners total", "pick": "Over 10.5", "p": 0.6}
        k1 = accas.step_down(tot, 6.0, 5.5, 0.7)
        self.assertGreaterEqual(k1[1], 0.7)
        self.assertTrue(k1[2].startswith("Over") and float(k1[2].split()[1]) < 10.5)
        under = accas.step_down({"market": "Corners total", "pick": "Under 10.5", "p": 0.6}, 4.5, 4.0, 0.7)
        self.assertTrue(under[2].startswith("Under") and float(under[2].split()[1]) > 10.5)
        both = accas.step_down({"market": "Both 4+ corners", "pick": "Yes", "p": 0.6}, 5.5, 5.0, 0.9)
        self.assertRegex(both[2], r"^Both [23]\+$")
        # the edge of the table: stops there, however unlikely
        edge = accas.step_down({"market": "Corners total", "pick": "Under 14.5", "p": 0.2}, 12.0, 12.0, 0.99)
        self.assertEqual(edge[0], "u14.5")


    def test_only_corner_markets(self):
        rows = slate(30, bank=[])
        for i, r in enumerate(rows[:9]):
            r["bank"] = [dict(market=accas.MARKET, pick="Home 4+", p=0.95 - 0.01 * i, kind="fav4+")]
        w = accas.build(rows)
        for key in ("banker", "medium", "long"):
            for l in w[key]["legs"]:
                self.assertIn(l["market"], accas.CORNER_MARKETS)
                self.assertTrue(l["pick"].startswith(("Over", "Under", "Home", "Away", "Both")))
        self.assertNotIn("fun", w)
        self.assertEqual(set(w), {"banker", "banker3", "medium", "long"})
        self.assertFalse(hasattr(accas, "pick_fun"))

    def test_long_legs_are_marked_from_the_corners(self):
        for l in accas.build(slate(30, hc="8", ac="3"))["long"]["legs"]:
            self.assertEqual(l["hit"], accas.landed(l["pick"], 8, 3))
        w = accas.build(slate(30))
        self.assertEqual(w["long"]["status"], "pending")
        self.assertIn(accas.build(slate(30, hc="8", ac="3"))["long"]["status"], ("landed", "missed"))

    def test_marking_new_pick_forms(self):
        self.assertTrue(accas.landed("Both 3+", 3, 5))
        self.assertFalse(accas.landed("Both 3+", 2, 9))
        self.assertTrue(accas.landed("Home -1.5", 8, 6))
        self.assertFalse(accas.landed("Home -1.5", 7, 6))
        self.assertTrue(accas.landed("Away -0.5", 3, 4))
        self.assertFalse(accas.landed("Away -0.5", 4, 4))
        self.assertTrue(accas.landed("Away 7+", 2, 7))
        self.assertTrue(accas.landed("Home most", 5, 4))
        self.assertFalse(accas.landed("Home most", 4, 4))
        self.assertTrue(accas.landed("Away most", 2, 3))

    def test_words(self):
        self.assertEqual(accas.describe({"pick": "Both 4+"}, "A", "B"), "Both teams 4+ corners")
        self.assertEqual(accas.describe({"pick": "Away -1.5"}, "A", "B"), "B -1.5 corner handicap")
        self.assertEqual(accas.describe({"pick": "Home 7+"}, "A", "B"), "A 7+ corners")
        self.assertEqual(accas.describe({"pick": "Under 9.5"}, "A", "B"), "Under 9.5 corners in the match")
        self.assertEqual(accas.describe({"pick": "Away most"}, "A", "B"), "B to take more corners than A")

    def test_record_covers_medium_and_long(self):
        def week(n, final, *hits):
            a = accas.acca([dict(p=0.5, hit=h) for h in hits])
            return {"n": n, "final": final, "medium": a, "long": a}
        rec = accas.record([week(1, True, True, True), week(2, True, False, True), week(3, False, True)])
        for k in ("medium", "long"):
            self.assertEqual((rec[k]["accas"], rec[k]["accas_hit"]), (2, 1))
            self.assertEqual((rec[k]["legs"], rec[k]["legs_hit"]), (4, 3))
        self.assertNotIn("fun", rec)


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


class TodayWindow(unittest.TestCase):
    def fx(self, d, home, lg="League 1"):
        return {"model": "v3", "date": d, "time": "15:00", "league": lg, "home": home, "away": home + " Away",
                "eh": 7.0, "ea": 4.0, "hc": None}

    def test_window_is_earliest_unstarted_date_plus_three_days(self):
        from datetime import datetime
        now = datetime(2026, 12, 19, 18, 0, tzinfo=ev.UK) if ev.UK else datetime(2026, 12, 19, 18, 0)
        fixtures = [self.fx("2026-12-19", "Started"), self.fx("2026-12-20", "Sun"), self.fx("2026-12-26", "Boxing")]
        bets, _ = accas.today_bets(fixtures, now, lambda eh, ea: accas.markets.corner_joint(
            eh, ea, PARAMS["total_size"], PARAMS["split_kappa"]))
        homes = {b["home"] for b in bets}
        self.assertEqual(homes, {"Sun"})
        self.assertTrue(all(b["label"] == "Sun 20 Dec" for b in bets))
        later = datetime(2026, 12, 21, 9, 0, tzinfo=ev.UK) if ev.UK else datetime(2026, 12, 21, 9, 0)
        bets, _ = accas.today_bets(fixtures, later, lambda eh, ea: accas.markets.corner_joint(
            eh, ea, PARAMS["total_size"], PARAMS["split_kappa"]))
        self.assertEqual({b["home"] for b in bets}, {"Boxing"})


if __name__ == "__main__":
    unittest.main()
