import csv
import os
import tempfile
import unittest

import espn_check as ec
import espn_results as er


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
        ec._boards.clear()
        d = tempfile.mkdtemp()
        self.path = os.path.join(d, "m.csv")
        with open(self.path, "w") as f:
            f.write(",".join(ec.FIELDS) + "\n")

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
        ec._boards.clear()
        self.assertEqual(er.run([M], fetcher(summ(corners=(7, 7))), self.path), [])
        self.assertEqual(len(list(csv.DictReader(open(self.path)))), 1)

    def test_sanity_rejects(self):
        self.assertEqual(er.run([M], fetcher(summ(corners=(40, 3))), self.path), [])

    def test_unmatched_name(self):
        m = dict(M, home="Nowhere FC")
        self.assertEqual(er.run([m], fetcher(summ()), self.path), [])


if __name__ == "__main__":
    unittest.main()
