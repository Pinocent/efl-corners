#!/usr/bin/env python3
"""
Results from ESPN's public match feed, with no Claude/LLM involved. Runs in the
GitHub Action before the board is built.

Finds EFL matches (last few days) that neither the official feed nor
manual_results.csv has yet (the same list collect_todo.py calls
"results_needed"), reads each finished one from ESPN and appends a row to
manual_results.csv. ESPN has no crosses or referee, so those stay blank.
Existing rows are never changed or repeated. A network failure just prints
and exits 0, so it can never break the build.

  python3 espn_results.py
"""

import contextlib
import io
import json
import sys

import espn_check as ec

NUM = {"HomeGoals": "goals", "HomeCorners": "wonCorners", "HomePossession": "possessionPct",
       "HomeYellow": "yellowCards", "HomeRed": "redCards", "HomeFouls": "foulsCommitted"}


def needed():
    """collect_todo's results_needed (its other output is discarded)."""
    import collect_todo
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        collect_todo.main()
    return json.loads(buf.getvalue())["results_needed"]


def _num(v):
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return None


def build_row(m, get):
    """(row, None) for a finished match ESPN has, else (None, reason)."""
    seen = {}

    def spy(url):
        j = get(url)
        if "summary" in url:
            seen["summary"] = j
        return j

    stats = ec.espn_stats(m, spy)
    if stats is None:
        return None, "not found on ESPN"
    try:
        status = seen["summary"]["header"]["competitions"][0]["status"]["type"]
        done = status.get("completed") or status.get("name") == "STATUS_FULL_TIME"
    except (KeyError, IndexError, TypeError):
        done = False
    if not done:
        return None, "not finished"
    row = {"date": m["date"], "league": m["league"], "home": m["home"], "away": m["away"]}
    for field, key in NUM.items():
        for side in ("Home", "Away"):
            row[side + field[4:]] = _num(stats[side.lower()].get(key))
    if row["HomePossession"] is not None and row["AwayPossession"] is not None \
            and not 98 <= row["HomePossession"] + row["AwayPossession"] <= 102:
        row["HomePossession"] = row["AwayPossession"] = None
    row["HomeCrosses"] = row["AwayCrosses"] = None
    bad = ec.sanity(row)
    if bad:
        return None, "rejected: " + "; ".join(bad)
    return row, None


def run(todo, get=ec._get, path=ec.MANUAL):
    rows = []
    for m in todo:
        if m["league"] not in ec.ESPN_LEAGUE:
            continue
        try:
            row, why = build_row(m, get)
        except Exception as e:  # one bad match must not stop the others
            row, why = None, f"error {e}"
        if row:
            rows.append(row)
        else:
            print(f"  skip {m['date']} {m['home']} v {m['away']}: {why}")
    written = ec.append(rows, path)
    for r in written:
        print(f"  wrote {r['date']} {r['home']} {r['HomeGoals']}-{r['AwayGoals']} {r['away']} "
              f"corners {r['HomeCorners']}-{r['AwayCorners']}")
    return written


def main():
    try:
        todo = needed()
    except Exception as e:
        print(f"espn_results: can't work out what is needed ({e}); nothing done")
        return 0
    print(f"espn_results: {len(todo)} match(es) need results")
    try:
        run(todo)
    except Exception as e:
        print(f"espn_results: failed ({e}); nothing more done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
