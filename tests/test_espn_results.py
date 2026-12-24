import csv
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import espn_results as er  # noqa: E402


def summ(done=True, corners=(6, 3), yc=(1, 2), poss=(55, 45)):
    return {"header": {"competitions": [{"status": {"type": {"completed": done}}, "competitors": [
                {"homeAway": "home", "score": "2", "team": {"id": "1"}},
                {"homeAway": "away", "score": "1", "team": {"id": "2"}}]}]},
            "boxscore": {"teams": [
                {"team": {"id": str(i + 1)}, "statistics": [
                    {"name": "wonCorners", "displayValue": str(corners[i])},
                    {"name": "possessionPct", "displayValue": str(poss[i])},
                    {"name": "yellowCards", "displayValue": str(yc[i])},
                    {"name": "redCards", "displayValue": "0"},
                    {"name": "foulsCommitted", "displayValue": "10"}]} for i in (0, 1)]}}


def fetcher(sm):
    board = {"events": [{"id": "9", "competitions": [{"competitors": [
        {"homeAway": "home", "team": {"displayName": "West Bromwich Albion"}},
        {"homeAway": "away", "team": {"displayName": "Sheffield United"}}]}]}]}
    return lambda url: sm if "summary" in url else board


M = {"date": "2026-12-18", "league": "Championship", "home": "West Brom", "away": "Sheffield Utd"}


class T(unittest.TestCase):
    def setUp(self):
        er._boards.clear()
        d = tempfile.mkdtemp()
        self.path = os.path.join(d, "m.csv")
        with open(self.path, "w") as f:
            f.write(",".join(er.FIELDS) + "\n")

    def test_maps_and_writes(self):
        w = er.run([M], fetcher(summ()), self.path)
        self.assertEqual(len(w), 1)
        r = list(csv.DictReader(open(self.path)))[0]
        self.assertEqual((r["Home"], r["HomeCorners"], r["AwayCorners"], r["HomeCrosses"]),
                         ("West Brom", "6", "3", ""))

    def test_unfinished_skipped(self):
        self.assertEqual(er.run([M], fetcher(summ(done=False)), self.path), [])

    def test_no_duplicates(self):
        er.run([M], fetcher(summ()), self.path)
        er._boards.clear()
        self.assertEqual(er.run([M], fetcher(summ(corners=(7, 7))), self.path), [])
        self.assertEqual(len(list(csv.DictReader(open(self.path)))), 1)

    def test_sanity_rejects(self):
        self.assertEqual(er.run([M], fetcher(summ(corners=(40, 3))), self.path), [])

    def test_unmatched_name(self):
        m = dict(M, home="Nowhere FC")
        self.assertEqual(er.run([m], fetcher(summ()), self.path), [])


def row(**kw):
    r = {"date": "2026-11-14", "league": "League 2", "home": "Fleetwood", "away": "Tranmere",
         "HomeGoals": 1, "AwayGoals": 0, "HomeCorners": 8, "AwayCorners": 6,
         "HomePossession": 51, "AwayPossession": 49, "HomeCrosses": None, "AwayCrosses": None,
         "HomeYellow": 1, "AwayYellow": 1, "HomeRed": 0, "AwayRed": 0, "HomeFouls": 9, "AwayFouls": 8}
    r.update(kw)
    return r


class Sanity(unittest.TestCase):
    def test_good_row_passes(self):
        self.assertEqual(er.sanity(row()), [])

    def test_missing_cards_rejected(self):
        self.assertIn("HomeYellow missing", er.sanity(row(HomeYellow=None)))

    def test_silly_numbers_rejected(self):
        for bad in ({"HomeCorners": 31}, {"HomePossession": 70}, {"AwayRed": -1}, {"HomeGoals": "2"}):
            self.assertTrue(er.sanity(row(**bad)), bad)


class Append(unittest.TestCase):
    def test_appends_once_and_keeps_existing_rows(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "manual_results.csv")
            with open(path, "w", newline="") as fh:
                fh.write(",".join(er.FIELDS) + "\n")
                fh.write("2026-10-24,League 2,York,Port Vale,2,0,2,8,48,52,13,18,0,1,0,0,13,7,David Webb")  # no newline
            self.assertEqual(len(er.append([row()], path)), 1)
            self.assertEqual(er.append([row(home="Fleetwood Town")], path), [])    # same match, other spelling
            with open(path, newline="") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual([r["Home"] for r in rows], ["York", "Fleetwood"])
            self.assertEqual(rows[0]["Referee"], "David Webb")
            self.assertEqual((rows[1]["HomeCrosses"], rows[1]["Referee"]), ("", ""))


if __name__ == "__main__":
    unittest.main()
