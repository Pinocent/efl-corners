import unittest
from datetime import date, timedelta

from tracker import evaluate as ev
from tracker import why


def mk(n, home, away, hc, ac, league="Championship", start=date(2026, 9, 1)):
    return [{"date": start + timedelta(days=7 * i), "league": league, "home": home, "away": away,
             "hc": hc, "ac": ac} for i in range(n)]


def lines(**kw):
    t = {f"o{x + .5}": 0.5 for x in range(6, 15)}
    t.update({f"h{n}+": 0.4 for n in range(3, 10)})
    t.update({f"a{n}+": 0.4 for n in range(3, 10)})
    t.update(hm=0.4, am=0.4, draw=0.2)
    t.update(kw)
    return t


class WhyTests(unittest.TestCase):
    def setUp(self):
        self.res = (mk(8, "Swansea", "X", 8, 3) + mk(8, "Y", "Preston", 4, 6)
                    + mk(8, "A", "B", 5, 5))
        self.fx = {"league": "Championship", "home": "Swansea", "away": "Preston"}

    def test_sentence_uses_real_numbers(self):
        s = why._team_why(self.res, "Championship", "Swansea", "Preston", "h", 5)
        self.assertIn("Swansea average 8.0 corners at home", s)
        self.assertIn("Preston concede 4.0 away", s)
        self.assertNotIn("only", s)

    def test_small_sample_flagged(self):
        res = mk(3, "Swansea", "X", 8, 3) + mk(3, "Y", "Preston", 4, 6)
        s = why._team_why(res, "Championship", "Swansea", "Preston", "h", 5)
        self.assertIn("only 3 at home matches", s)

    def test_total_why_counts_last_ten(self):
        s = why._total_why(self.res, "Championship", "Swansea", "Preston", 9.5, True)
        self.assertIn("11.0", s)
        self.assertIn("8 of Swansea's last 8", s)
        self.assertIn("cleared 9.5", s)

    def test_form(self):
        f = why.form(self.res, "Championship", "Swansea", "Preston")
        self.assertEqual(f["h"], {"cf": 8.0, "ca": 3.0, "last": [8] * 6, "n": 8})
        self.assertEqual(f["a"]["cf"], 6.0)
        self.assertEqual(f["a"]["ca"], 4.0)

    def test_picks_bounds_and_one_per_kind(self):
        ln = lines(**{"h3+": .97, "h4+": .9, "h5+": .75, "h6+": .5, "o8.5": .95, "o9.5": .8,
                      "o10.5": .72, "o11.5": .5, "o11.5": .5, "o12.5": .2, "o13.5": .1, "am": .71})
        pk = why.make_picks(self.fx, ln, self.res, ev.offered)
        self.assertLessEqual(len(pk), 3)
        self.assertEqual(len({p["kind"] for p in pk}), len(pk))
        self.assertEqual([p["p"] for p in pk], sorted((p["p"] for p in pk), reverse=True))
        for p in pk:
            self.assertTrue(0.70 <= p["p"] <= 0.93)
            self.assertTrue(p["why"])
        by = {p["kind"]: p for p in pk}
        self.assertEqual(by["team_corners"]["pick"], "Swansea 5+ corners")
        self.assertEqual(by["corners_over"]["pick"], "Over 10.5")

    def test_league_two_rules(self):
        ln = lines(**{"h5+": .8, "o9.5": .8, "o12.5": .1, "hm": .75})
        fx = {"league": "League 2", "home": "Swansea", "away": "Preston"}
        pk = why.make_picks(fx, ln, self.res, ev.offered)
        kinds = {p["kind"] for p in pk}
        self.assertTrue(kinds <= {"most_corners", "corners_over"})
        self.assertEqual(kinds, {"most_corners", "corners_over"})


if __name__ == "__main__":
    unittest.main()
