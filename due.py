#!/usr/bin/env python3
"""
Is a refresh worth running now? Two per round of fixtures: a preview shortly
before it and a collection of results after it (plus a retry if results are
still missing). Used by the Mac's timer and the daily GitHub backup run.
No network.

  python3 due.py [--now 2026-12-26T17:20]     (UK time unless it has an offset)

Exit 0 = due (the reason is printed), 3 = nothing due. If the data can't be
read it says so and exits 0, so a fault never silently stops refreshes.
"""

import argparse
import json
import os
import sys
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from tracker import sources
from tracker.rounds import detect_rounds

HERE = os.path.dirname(os.path.abspath(__file__))
UK = ZoneInfo("Europe/London")
PREVIEW_AT = time(17, 0)                               # the day before a round starts
RESULTS_AFTER = timedelta(hours=2, minutes=15)         # after its last kick-off
RETRY_EVERY = timedelta(hours=20)
RETRY_FOR = timedelta(days=4)                          # espn_results.py's window


def _rounds(matches):
    """[(preview opens, first kick-off, results open, [(kick-off, match)])] per round."""
    items = []
    for m in matches:
        d = m["date"] if isinstance(m["date"], date) else date.fromisoformat(m["date"])
        items.append(dict(m, date=d, league=m.get("league", "")))
    grouped = {}
    info = detect_rounds(items)
    for it in items:
        hour, minute = map(int, ((it.get("time") or "").strip() or "15:00").split(":")[:2])
        ko = datetime.combine(it["date"], time(hour, minute), UK)
        grouped.setdefault(it["round"], []).append((ko, it))
    out = []
    for rid, r in info.items():
        games = sorted(grouped[rid], key=lambda g: g[0])
        opens = datetime.combine(r["start"] - timedelta(days=1), PREVIEW_AT, UK)
        out.append((opens, games[0][0], games[-1][0] + RESULTS_AFTER, games))
    return out


def _missing(games, have):
    return [(ko, m) for ko, m in games if (m["home"], m["away"]) not in have]


def due(now, matches, last_build, have):
    """
    Why a refresh is due at `now`, or None. `now` and `last_build` are aware
    datetimes, `matches` schedule rows, `have` the (home, away) pairs that
    already have a result.
    """
    now = now.astimezone(timezone.utc)
    for opens, first_ko, results, games in _rounds(matches):
        first = games[0][0]
        if opens <= now < first_ko and last_build < opens:
            return f"preview of the round starting {first:%a %-d %b}"
        if now < results:
            continue
        if last_build < results:
            return f"results of the round starting {first:%a %-d %b}"
        waiting = [m for ko, m in _missing(games, have) if now <= ko + RETRY_FOR]
        if waiting and now - last_build > RETRY_EVERY:
            return (f"retry: {len(waiting)} result(s) still missing, "
                    f"e.g. {waiting[0]['home']} v {waiting[0]['away']}")
    return None


def upcoming(now, matches, last_build, have):
    """(when, what) of the next refresh after `now`, or None."""
    found = []
    for opens, _, results, games in _rounds(matches):
        first = games[0][0]
        if opens > now:
            found.append((opens, f"preview of the round starting {first:%a %-d %b}"))
        if results > now:
            found.append((results, f"results of the round starting {first:%a %-d %b}"))
        else:
            retry = max(last_build + RETRY_EVERY, now)
            if any(retry <= ko + RETRY_FOR for ko, _ in _missing(games, have)):
                found.append((retry, "retry for missing results"))
    return min(found, key=lambda f: f[0]) if found else None


def load(now):
    season = sources.season_code(now.astimezone(UK).date())
    matches = sources.read_csv(sources.schedule_path(HERE, season))
    if not matches:
        raise ValueError(f"no fixtures for season {season}")
    with open(os.path.join(HERE, "docs", "data.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    last_build = datetime.strptime(data["meta"]["updated"], "%Y-%m-%d %H:%M UTC")
    have = {(m["h"], m["a"]) for m in data["matches"]}
    return matches, last_build.replace(tzinfo=timezone.utc), have


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--now", type=datetime.fromisoformat)
    now = ap.parse_args(argv).now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UK)
    try:
        matches, last_build, have = load(now)
        reason = due(now, matches, last_build, have)
        after = None if reason else upcoming(now, matches, last_build, have)
    except Exception as e:
        print(f"due: can't read the data ({e!r}), so refreshing anyway")
        return 0
    if reason:
        print(f"due: {reason}")
        return 0
    text = f"{after[1]}, {after[0].astimezone(UK):%a %-d %b %H:%M %Z}" if after else "none this season"
    print(f"nothing due; next: {text}")
    return 3


if __name__ == "__main__":
    sys.exit(main())
