import contextlib
import io
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import due as dd  # noqa: E402


def uk(text):
    return datetime.fromisoformat(text).replace(tzinfo=dd.UK)


def match(day, ko, home, away):
    return {"date": day, "time": ko, "league": "League 1", "home": home, "away": away}


# Saturday 12 Dec 2026, last kick-off 17:30
SAT = [match("2026-12-12", "12:30", "A", "B"), match("2026-12-12", "17:30", "C", "D")]
ALL = {("A", "B"), ("C", "D")}
OLD = uk("2026-12-01T12:00")


def run_timer(matches, start, days, have, slots=("17:20", "22:20"), last=OLD):
    """The times a refresh happens if due() is asked at each slot."""
    ran = []
    day = uk(start)
    for i in range(days):
        for slot in slots:
            h, m = map(int, slot.split(":"))
            now = (day + timedelta(days=i)).replace(hour=h, minute=m)
            if dd.due(now, matches, last, have):
                ran.append(now.strftime("%a %H:%M"))
                last = now
    return ran


class Windows(unittest.TestCase):
    def test_preview(self):
        self.assertIsNone(dd.due(uk("2026-12-11T16:59"), SAT, OLD, set()))
        self.assertIn("preview", dd.due(uk("2026-12-11T17:00"), SAT, OLD, set()))
        self.assertIn("preview", dd.due(uk("2026-12-12T12:29"), SAT, OLD, set()))
        self.assertIsNone(dd.due(uk("2026-12-12T12:30"), SAT, OLD, set()))
        self.assertIsNone(dd.due(uk("2026-12-11T22:20"), SAT, uk("2026-12-11T17:20"), set()))

    def test_results_after_last_kickoff(self):
        built = uk("2026-12-11T17:20")
        self.assertIsNone(dd.due(uk("2026-12-12T19:44"), SAT, built, set()))
        self.assertIn("results", dd.due(uk("2026-12-12T19:45"), SAT, built, set()))
        self.assertIsNone(dd.due(uk("2026-12-12T23:00"), SAT, uk("2026-12-12T22:20"), ALL))

    def test_blank_kickoff_is_three_oclock(self):
        m = [match("2026-12-12", "", "A", "B")]
        built = uk("2026-12-11T17:20")
        self.assertIsNone(dd.due(uk("2026-12-12T17:14"), m, built, set()))
        self.assertIn("results", dd.due(uk("2026-12-12T17:15"), m, built, set()))

    def test_thursday_to_sunday_round_runs_twice(self):
        m = [match("2026-12-10", "20:00", "A", "B"), match("2026-12-11", "20:00", "C", "D"),
             match("2026-12-12", "15:00", "E", "F"), match("2026-12-13", "15:00", "G", "H")]
        have = {(x["home"], x["away"]) for x in m}
        self.assertEqual(run_timer(m, "2026-12-07T00:00", 14, have), ["Wed 17:20", "Sun 17:20"])

    def test_backup_catches_missed_run(self):
        self.assertIn("results", dd.due(uk("2026-12-13T06:20"), SAT, uk("2026-12-11T17:20"), ALL))


class Retry(unittest.TestCase):
    def test_after_twenty_hours_only(self):
        built = uk("2026-12-12T22:20")
        have = {("A", "B")}
        self.assertIsNone(dd.due(built + timedelta(hours=20), SAT, built, have))
        self.assertIn("retry", dd.due(built + timedelta(hours=21), SAT, built, have))

    def test_stops_four_days_after_kickoff(self):
        built = uk("2026-12-15T17:20")
        self.assertIn("retry", dd.due(uk("2026-12-16T17:30"), SAT, built, set()))
        self.assertIsNone(dd.due(uk("2026-12-16T17:31"), SAT, built, set()))

    def test_postponed_match_is_not_endless(self):
        ran = run_timer(SAT, "2026-12-11T00:00", 30, {("A", "B")})
        self.assertEqual(ran, ["Fri 17:20", "Sat 22:20", "Sun 22:20", "Mon 22:20", "Tue 22:20"])


class ClockChanges(unittest.TestCase):
    def test_bst_from_utc(self):
        m = [match("2026-08-15", "15:00", "A", "B")]
        opens = datetime(2026, 8, 14, 16, 0, tzinfo=timezone.utc)   # 17:00 BST
        old = opens - timedelta(days=3)
        self.assertIsNone(dd.due(opens - timedelta(minutes=1), m, old, set()))
        self.assertIn("preview", dd.due(opens, m, old, set()))

    def test_preview_over_the_october_change(self):
        m = [match("2026-10-25", "12:00", "A", "B")]     # clocks go back that morning
        old = uk("2026-10-20T12:00")
        opens = datetime(2026, 10, 24, 16, 0, tzinfo=timezone.utc)
        self.assertIsNone(dd.due(opens - timedelta(minutes=1), m, old, set()))
        self.assertIn("preview", dd.due(opens, m, old, set()))


class Cli(unittest.TestCase):
    def call(self, **load):
        out = io.StringIO()
        with mock.patch.object(dd, "load", **load), contextlib.redirect_stdout(out):
            return dd.main(["--now", "2026-12-08T12:00"]), out.getvalue()

    def test_nothing_due(self):
        code, text = self.call(return_value=(SAT, OLD, set()))
        self.assertEqual(code, 3)
        self.assertIn("next: preview", text)
        self.assertIn("Fri 11 Dec 17:00 GMT", text)

    def test_unreadable_data_runs_anyway(self):
        code, text = self.call(side_effect=OSError("gone"))
        self.assertEqual(code, 0)
        self.assertIn("can't read", text)


if __name__ == "__main__":
    unittest.main()
