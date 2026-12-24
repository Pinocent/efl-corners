"""Matches that should have a result by now but don't, for the page's warning."""

from datetime import timedelta

from .evaluate import kickoff

LATE_AFTER = timedelta(hours=24)
LOOK_BACK = timedelta(days=14)


def results_late(schedule, results, called_off, now):
    """
    Fixtures that kicked off (UK time) more than 24 hours and at most 14 days
    before `now`, with no result from any source and not called off.
    `called_off` is efl.postponed's {(home, away, date)}.
    """
    have = {(m["home"], m["away"]) for m in results}
    out = []
    for f in schedule:
        if (f["home"], f["away"]) in have or (f["home"], f["away"], f["date"]) in called_off:
            continue
        ko = kickoff({"date": f["date"].isoformat(), "time": f.get("time", "")})
        # timestamps, so a clock change in between doesn't move the 24 hours
        age = timedelta(seconds=now.timestamp() - ko.timestamp())
        if LATE_AFTER < age <= LOOK_BACK:
            out.append((ko, f))
    return [{"date": f["date"].isoformat(), "league": f["league"], "home": f["home"], "away": f["away"]}
            for _, f in sorted(out, key=lambda x: (x[0], x[1]["home"]))]
