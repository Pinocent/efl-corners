"""
Best bets per match, with a plain-English reason for each.

Pure functions. `results` are the season's played matches (dicts with date,
league, home, away, hc, ac); `lines` is checker.line_table() for the match.
Every number in a sentence comes from `results`; samples under MIN_N matches
are flagged, never hidden or padded.

League rules come from the caller (`offered(league, market)`), so League 2
only gets most corners and corner overs.
"""

MIN_N = 5
P_MIN, P_CAP = 0.70, 0.93
TEAM_NS = range(3, 8)
OVER_LINES = (7.5, 8.5, 9.5, 10.5, 11.5)
UNDER_LINES = (10.5, 11.5, 12.5, 13.5)


def _ord(n):
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def _done(m):
    return m.get("hc") is not None and m.get("ac") is not None


def team_matches(results, league, team):
    """[(date, venue, won, conceded)] oldest first, corner counts known."""
    out = []
    for m in sorted(results, key=lambda m: m["date"]):
        if m["league"] != league or not _done(m):
            continue
        if m["home"] == team:
            out.append((m["date"], "h", m["hc"], m["ac"]))
        elif m["away"] == team:
            out.append((m["date"], "a", m["ac"], m["hc"]))
    return out


def _avg(xs):
    return sum(xs) / len(xs) if xs else None


def split(results, league, team, venue):
    """(avg won, avg conceded, n) for the team at home ('h') or away ('a')."""
    ms = [x for x in team_matches(results, league, team) if x[1] == venue]
    return _avg([x[2] for x in ms]), _avg([x[3] for x in ms]), len(ms)


def rank(results, league, team, venue, which):
    """(rank, of) of the team's average won ('won') or conceded ('conc') at venue; 1 = highest."""
    teams = {t for m in results if m["league"] == league for t in (m["home"], m["away"])}
    vals = {}
    for t in teams:
        w, c, n = split(results, league, t, venue)
        v = w if which == "won" else c
        if v is not None:
            vals[t] = v
    if team not in vals:
        return None
    return 1 + sum(1 for v in vals.values() if v > vals[team]), len(vals)


def form(results, league, home, away):
    def side(team, venue):
        w, c, n = split(results, league, team, venue)
        last = [x[2] for x in team_matches(results, league, team)][-6:]
        return {"cf": None if w is None else round(w, 1), "ca": None if c is None else round(c, 1),
                "last": last, "n": n}
    return {"h": side(home, "h"), "a": side(away, "a")}


def _small(n, what):
    return f" (only {n} {what} match{'es' if n != 1 else ''} so far)" if n < MIN_N else ""


def _team_why(results, league, team, opp, venue, n):
    """venue = the picked team's venue."""
    ov = "a" if venue == "h" else "h"
    w, _, nw = split(results, league, team, venue)
    _, oc, no = split(results, league, opp, ov)
    if w is None or oc is None:
        return f"Not enough {league} corner data yet for {team} or {opp}."
    where, owhere = ("at home", "away") if venue == "h" else ("away", "at home")
    rk = rank(results, league, opp, ov, "conc")
    tail = ""
    if rk and rk[0] <= 5:
        tail = f", {_ord(rk[0])} most in {league}"
    elif rk and rk[0] > rk[1] - 5 and rk[1] >= 10:
        tail = f", {_ord(rk[1] - rk[0] + 1)} fewest in {league}"
    return (f"{team} average {w:.1f} corners {where}{_small(nw, where)}; "
            f"{opp} concede {oc:.1f} {owhere}{tail}{_small(no, owhere)}. Target is {n}+.")


def _total_why(results, league, home, away, line, over):
    th, ta = team_matches(results, league, home), team_matches(results, league, away)
    if not th or not ta:
        return "Not enough corner data for these sides yet."
    ah, aa = _avg([x[2] + x[3] for x in th]), _avg([x[2] + x[3] for x in ta])
    lh, la = [x[2] + x[3] for x in th][-10:], [x[2] + x[3] for x in ta][-10:]
    hit = (lambda t: t > line) if over else (lambda t: t < line)
    word = "cleared" if over else "stayed under"
    s = (f"{home} matches average {ah:.1f} total corners and {away} matches {aa:.1f}; "
         f"{sum(map(hit, lh))} of {home}'s last {len(lh)} and {sum(map(hit, la))} of {away}'s last {len(la)} "
         f"{word} {line}.")
    small = [f"{t} ({len(x)})" for t, x in ((home, th), (away, ta)) if len(x) < MIN_N]
    if small:
        s += " Small sample: " + ", ".join(small) + "."
    return s


def _most_why(results, league, team, opp, venue):
    ov = "a" if venue == "h" else "h"
    w, c, nw = split(results, league, team, venue)
    ow, oc, no = split(results, league, opp, ov)
    if w is None or ow is None:
        return "Not enough corner data for these sides yet."
    d, od = w - c, ow - oc
    where, owhere = ("at home", "away") if venue == "h" else ("away", "at home")
    s = (f"{team} average a corner difference of {d:+.1f} {where} (won minus conceded); "
         f"{opp} average {od:+.1f} {owhere}.")
    small = [f"{t} ({n})" for t, n in ((team, nw), (opp, no)) if n < MIN_N]
    if small:
        s += " Small sample: " + ", ".join(small) + "."
    return s


def make_picks(fx, lines, results, offered):
    """Up to 3 picks for one fixture, one per kind, most ambitious line with
    P_MIN <= p <= P_CAP (overs/team corners: highest line; unders: lowest line)."""
    lg, home, away = fx["league"], fx["home"], fx["away"]
    best = []

    def keep(kind, market, pick, p, why):
        best.append({"market": market, "pick": pick, "p": round(p, 3), "kind": kind, "why": why})

    def ok(p):
        return p is not None and P_MIN <= p <= P_CAP

    if offered(lg, "team_corners"):
        c = []
        for n in TEAM_NS:
            for side, team, opp, v in (("h", home, away, "h"), ("a", away, home, "a")):
                p = lines.get(f"{side}{n}+")
                if ok(p):
                    c.append((n, p, team, opp, v))
        if c:
            n, p, team, opp, v = max(c, key=lambda x: (x[0], x[1]))
            keep("team_corners", "Team corners", f"{team} {n}+ corners", p,
                 _team_why(results, lg, team, opp, v, n))
    if offered(lg, "most_corners"):
        c = [(lines.get(k), t, o, v) for k, t, o, v in (("hm", home, away, "h"), ("am", away, home, "a"))
             if ok(lines.get(k))]
        if c:
            p, t, o, v = max(c)
            keep("most_corners", "Most corners", f"{t} most corners", p, _most_why(results, lg, t, o, v))
    if offered(lg, "corners_over"):
        c = [(L, lines[f"o{L}"]) for L in OVER_LINES if ok(lines.get(f"o{L}"))]
        if c:
            L, p = max(c)
            keep("corners_over", "Total corners", f"Over {L}", p, _total_why(results, lg, home, away, L, True))
    if offered(lg, "corners_under"):
        c = [(L, 1 - lines[f"o{L}"]) for L in UNDER_LINES
             if f"o{L}" in lines and ok(1 - lines[f"o{L}"])]
        if c:
            L, p = min(c)
            keep("corners_under", "Total corners", f"Under {L}", p, _total_why(results, lg, home, away, L, False))
    best.sort(key=lambda b: -b["p"])
    return best[:3]
