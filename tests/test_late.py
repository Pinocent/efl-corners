"""
The "results late" warning: a match is late more than 24 hours after kick-off
(UK time) with no result, unless it was called off; 14 days back at most.

  python3 -m unittest discover tests
"""

import os
import sys
import unittest
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tracker.late import results_late  # noqa: E402

# 15:00 UK in August is 14:00 UTC
F = {"date": date(2026, 8, 15), "time": "15:00", "league": "League 1", "home": "Wigan", "away": "Barnsley"}


def utc(day, hh, mm=0):
    return datetime(2026, 8, day, hh, mm, tzinfo=timezone.utc)


class Late(unittest.TestCase):
    def test_24_hour_edge_in_uk_time(self):
        self.assertEqual(results_late([F], [], set(), utc(16, 14)), [])
        self.assertEqual(results_late([F], [], set(), utc(16, 14, 1)),
                         [{"date": "2026-08-15", "league": "League 1", "home": "Wigan", "away": "Barnsley"}])

    def test_result_present(self):
        self.assertEqual(results_late([F], [{"home": "Wigan", "away": "Barnsley"}], set(), utc(18, 12)), [])

    def test_called_off_excluded(self):
        off = {("Wigan", "Barnsley", date(2026, 8, 15))}
        self.assertEqual(results_late([F], [], off, utc(18, 12)), [])

    def test_only_the_last_14_days(self):
        self.assertEqual(len(results_late([F], [], set(), utc(29, 14))), 1)
        self.assertEqual(results_late([F], [], set(), utc(29, 14, 1)), [])


if __name__ == "__main__":
    unittest.main()
