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
import csv
import io
import json
import os
import sys
import urllib.request

from tracker.teams import canon

HERE = os.path.dirname(os.path.abspath(__file__))
MANUAL = os.path.join(HERE, "manual_results.csv")
FIELDS = ["Date", "League", "Home", "Away", "HomeGoals", "AwayGoals", "HomeCorners", "AwayCorners",
          "HomePossession", "AwayPossession", "HomeCrosses", "AwayCrosses", "HomeYellow", "AwayYellow",
          "HomeRed", "AwayRed", "HomeFouls", "AwayFouls", "Referee"]
ESPN_LEAGUE = {"Championship": "eng.2", "League 1": "eng.3", "League 2": "eng.4"}
ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer/{lg}/{what}"
REQUIRED = ["HomeGoals", "AwayGoals", "HomeCorners", "AwayCorners",
            "HomeYellow", "AwayYellow", "HomeRed", "AwayRed"]
LIMITS = {"Goals": 12, "Corners": 25, "Yellow": 10, "Red": 4, "Fouls": 35, "Crosses": 80}

NUM = {"HomeGoals": "goals", "HomeCorners": "wonCorners", "HomePossession": "possessionPct",
       "HomeYellow": "yellowCards", "HomeRed": "redCards", "HomeFouls": "foulsCommitted"}


def sanity(row):
    """Reasons a finished row can't be trusted ([] if none)."""
    bad = [f"{k} missing" for k in REQUIRED if row.get(k) is None]
    for stat, top in LIMITS.items():
        for side in ("Home", "Away"):
            v = row.get(side + stat)
            if v is not None and not (isinstance(v, int) and 0 <= v <= top):
                bad.append(f"{side}{stat} {v!r} out of range")
    hp, ap = row.get("HomePossession"), row.get("AwayPossession")
    if hp is not None and ap is not None and not 98 <= hp + ap <= 102:
        bad.append(f"possession {hp}+{ap} doesn't add up to 100")
    for side in ("Home", "Away"):
        if (row.get(side + "Red") or 0) > 0 and row.get(side + "Yellow") is None:
            bad.append(f"{side} cards incomplete")
    return bad


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "efl-corners-board"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


_boards = {}


def espn_stats(row, get=_get):
    """{'home': {...}, 'away': {...}} from ESPN for this match, or None."""
    lg = ESPN_LEAGUE.get(row["league"])
    if not lg:
        return None
    key = (lg, row["date"])
    if key not in _boards:
        try:
            sb = get(ESPN.format(lg=lg, what="scoreboard") + "?dates=" + row["date"].replace("-", ""))
        except Exception:
            sb = {}
        _boards[key] = {}
        for e in sb.get("events", []):
            cs = {c["homeAway"]: c for c in e["competitions"][0]["competitors"]}
            if "home" in cs and "away" in cs:
                _boards[key][(canon(cs["home"]["team"]["displayName"]),
                              canon(cs["away"]["team"]["displayName"]))] = e["id"]
    eid = _boards[key].get((canon(row["home"]), canon(row["away"])))
    if not eid:
        return None
    try:
        s = get(ESPN.format(lg=lg, what="summary") + f"?event={eid}")
        side = {c["team"]["id"]: c["homeAway"] for c in s["header"]["competitions"][0]["competitors"]}
        score = {c["homeAway"]: c.get("score") for c in s["header"]["competitions"][0]["competitors"]}
        out = {side[t["team"]["id"]]: {x["name"]: x.get("displayValue") for x in t["statistics"]}
               for t in s["boxscore"]["teams"]}
        for k in ("home", "away"):
            out[k]["goals"] = score.get(k)
        return out
    except Exception:
        return None


def existing(path=MANUAL):
    if not os.path.exists(path):
        return set()
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return {(r["Date"], canon(r["Home"]), canon(r["Away"])) for r in csv.DictReader(fh)}


def append(rows, path=MANUAL):
    """Add rows to manual_results.csv (header kept, nothing existing touched)."""
    have = existing(path)
    new = [r for r in rows if (r["date"], canon(r["home"]), canon(r["away"])) not in have]
    if not new:
        return []
    with open(path, "rb") as fh:
        data = fh.read()
    with open(path, "a", newline="", encoding="utf-8") as fh:
        if data and not data.endswith(b"\n"):
            fh.write("\n")
        w = csv.writer(fh, lineterminator="\n")
        for r in new:
            w.writerow([r["date"], r["league"], r["home"], r["away"]] +
                       ["" if r.get(f) is None else r[f] for f in FIELDS[4:]])
    return new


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

    stats = espn_stats(m, spy)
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
    bad = sanity(row)
    if bad:
        return None, "rejected: " + "; ".join(bad)
    return row, None


def run(todo, get=_get, path=MANUAL):
    rows = []
    for m in todo:
        if m["league"] not in ESPN_LEAGUE:
            continue
        try:
            row, why = build_row(m, get)
        except Exception as e:  # one bad match must not stop the others
            row, why = None, f"error {e}"
        if row:
            rows.append(row)
        else:
            print(f"  skip {m['date']} {m['home']} v {m['away']}: {why}")
    written = append(rows, path)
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
