"""
The three accumulators, all corner markets, pre-match: a Banker acca (lands
most weeks, small price), a Medium acca (bigger price, still realistic) and a
Long shot (the board's own corner calls, each stepped down to a safer line).

Banker legs are not the board's calls. They are very safe corner legs, read
from the model's joint home/away corner distribution (markets.corner_joint),
each with its own threshold. "Fav" is the side with the higher expected
corners. Chosen on 2018-19 and 2021-24, then checked on 2024-25 and 2025-26
(walk-forward, the board's own model; see README): every leg type landed
87-96% on both test seasons.

  fav +1.5 corners   fav +2.5   fav +0.5   fav 4+ corners   away team 3+ corners
  total under 13.5   total under 12.5   total over 7.5

Left out on purpose, because they didn't hold up: plain dominance, both teams
3+/4+, over 8.5, anything on the underdog.

Each match gets its best qualifying leg, frozen with the prediction at
kick-off (the "bank" column of data/predictions.csv). A leg above BANKER_CAP is
dropped: at that chance the price is worthless. The gameweek's Banker acca is
the four strongest of those legs, one per match; the 3-leg alternative is the
top three of the same four.

The accas are a ladder by length. Banker: the four safest legs. Medium: the
Banker made longer, the seven safest legs of the same pool and ranking (its
first four legs are the Banker's). Long shot: LONG_LEGS (12) of the model's
corner calls, each stepped down line by line (checker.safer) to a safer line
until the model gives it at least LONG_STEP, one leg per match; matches with
no call are topped up with the model's leaning (the side expected to win more
corners, or the total over/under the main line) treated the same way. The
Long shot's legs come from the calls frozen in the log (or the expected
corners eh, ea), so every logged gameweek can be rebuilt.

Back-test (walk-forward replay, 2024-25 and 2025-26, ~64 gameweeks each):
see README. Every leg type is checked on both seasons; fair odds are only
fair: the bookmaker's margin comes off every leg.

No imports from evaluate.py, which imports this.
"""

import json
import math

from . import markets
from .model import PARAMS

MARKET = "Banker leg"
BANKER_CAP = 0.93          # a leg this safe pays next to nothing
BANKER_LEGS = 4

MEDIUM_MARKET = "Medium leg"
LONG_MARKET = "Long shot leg"
CORNER_MARKETS = (MARKET, MEDIUM_MARKET, LONG_MARKET)

MEDIUM_LEGS = 7            # the Banker's pool and ranking, longer
# Long shot: 12 calls stepped down until the model gives each at least LONG_STEP
# (chosen by back-test, see README).
LONG_STEP = 0.90
LONG_FLOOR = 0.85             # a leg the table can't step to LONG_STEP (under 14.5, +3.5 are the last lines) still counts from here
LONG_LEGS = 12
LONG_EXTRA = 0.93             # past 12 legs, any further match whose leg is at least this sure joins too
LONG_MAX = 20
CALL_MARKETS = ("Corner dominance", "Corners total", "Both 4+ corners")

# name -> threshold. Chosen on 2018-19 + 2021-24 (the lowest chance at which the
# legs still landed 85%+), kept only if both 2024-25 and 2025-26 also did
BANKER_BAR = {
    "fav+1.5": 0.886,
    "fav+2.5": 0.847,
    "under13.5": 0.863,
    "under12.5": 0.857,
    "fav4+": 0.86,
    "away3+": 0.837,
    "fav+0.5": 0.836,
    "over7.5": 0.82,
}


def _leg_chances(eh, ea):
    """{leg name: (chance, pick text)} for one match, from the joint distribution."""
    j = markets.corner_joint(eh, ea, PARAMS["total_size"], PARAMS["split_kappa"])
    fav = "Home" if eh >= ea else "Away"
    fav_ahead = (lambda h, a: h - a) if fav == "Home" else (lambda h, a: a - h)
    fav_n = (lambda h, a: h) if fav == "Home" else (lambda h, a: a)

    def pr(f):
        return sum(p for (h, a), p in j.items() if f(h, a))
    return {
        "fav4+": (pr(lambda h, a: fav_n(h, a) >= 4), f"{fav} 4+"),
        "away3+": (pr(lambda h, a: a >= 3), "Away 3+"),
        "under13.5": (pr(lambda h, a: h + a < 13.5), "Under 13.5"),
        "under12.5": (pr(lambda h, a: h + a < 12.5), "Under 12.5"),
        "over7.5": (pr(lambda h, a: h + a > 7.5), "Over 7.5"),
    }


# the market kind (evaluate.MARKETS) each banker leg type needs. No handicap
# kinds: Sky Bet's corner handicap line is its own, so we never suggest one.
LEG_MARKET = {"fav4+": "team_corners", "away3+": "team_corners", "under13.5": "corners_under",
              "under12.5": "corners_under", "over7.5": "corners_over"}


def _is_handicap(leg):
    """A stored leg (older logs hold some) that is a +/- handicap line."""
    pick = (leg.get("pick") or "").split()
    return str(leg.get("kind", "")).startswith("fav+") or (len(pick) == 2 and pick[1][:1] in "+-")


def leg_allowed(leg, league):
    """Can the user place this stored/built corner leg in this league?"""
    from . import evaluate
    if _is_handicap(leg):
        return False
    kind = leg.get("kind")
    need = LEG_MARKET.get(kind)
    if need is None:                       # long-shot keys: o/u totals, team N+, hm/am, b
        k = str(kind or "")
        need = ("corners_under" if k[:1] == "u" else "corners_over" if k[:1] == "o"
                else "most_corners" if k in ("hm", "am") else "both_teams" if k[:1] == "b"
                else "team_corners")
    return evaluate.suggestible(league, need)


def banker_leg(eh, ea, bars=None, cap=BANKER_CAP, league=None):
    """
    The match's best qualifying banker leg as a stored call
    {market, pick, p, kind}, or None. Qualifying: at or above the leg type's
    bar and not above the cap.
    """
    bars = bars or BANKER_BAR
    best = None
    from . import evaluate
    for kind, (p, pick) in _leg_chances(eh, ea).items():
        if league and not evaluate.suggestible(league, LEG_MARKET[kind]):
            continue
        if bars[kind] <= p <= cap and (best is None or p > best[0]):
            best = (p, pick, kind)
    if not best:
        return None
    return {"market": MARKET, "pick": best[1], "p": round(best[0], 3), "kind": best[2]}


def landed(pick, hc, ac):
    """Did a corner leg's pick come off, given the corners (home, away)?"""
    if pick.startswith(("Over", "Under")):
        side, line = pick.split()
        return hc + ac > float(line) if side == "Over" else hc + ac < float(line)
    side, spec = pick.split()
    if side == "Both":
        return min(hc, ac) >= int(spec.rstrip("+"))
    mine, theirs = (hc, ac) if side == "Home" else (ac, hc)
    if spec == "most":
        return mine > theirs
    if spec[0] in "+-":
        return mine - theirs + float(spec) > 0
    return mine >= int(spec.rstrip("+"))


def describe(leg, home, away):
    """The leg in words (Sky Bet's wording)."""
    pick = leg["pick"]
    if pick.startswith(("Over", "Under")):
        return f"{pick} corners in the match"
    side, spec = pick.split()
    if side == "Both":
        return f"Both teams {spec} corners"
    team = home if side == "Home" else away
    if spec == "most":
        return f"{team} to take more corners than {away if side == 'Home' else home}"
    if spec[0] in "+-":
        return f"{team} {spec} corner handicap"      # old logs only; never suggested now
    return f"{team} {spec} corners"


# ---- building the accas for one gameweek
# rows: this gameweek's v3 prediction rows with "bank" (a list of stored legs,
# marked) and "calls" (marked), as run.py has them. Postponed matches left out.

def _leg(row, c, kind):
    return {"home": row["home"], "away": row["away"], "league": row["league"],
            "date": row["date"], "time": row.get("time", ""), "market": c["market"],
            "pick": c["pick"], "p": c["p"], "hit": c.get("hit"), "kind": kind,
            **{k: c[k] for k in ("sb", "sb_dec") if k in c}}


def acca(legs):
    """Combined chance (legs are different matches), its fair price, and the outcome so far."""
    if not legs:
        return None
    p = math.prod(l["p"] for l in legs)
    hits = [l["hit"] for l in legs]
    out = {"legs": legs, "p": round(p, 5), "fair": round(1 / p, 2),
           "status": "missed" if False in hits else "landed" if all(h is True for h in hits) else "pending"}
    if all(l.get("sb_dec") for l in legs):
        out["sb_dec"] = round(math.prod(l["sb_dec"] for l in legs), 2)
    return out


def pick_banker(rows, n=BANKER_LEGS):
    """The n strongest banker legs, one per match. [] if fewer than n."""
    def ok(r):
        return [c for c in (r.get("bank") or []) if leg_allowed(c, r["league"])][:1]
    cands = [(c["p"], r["home"], r, c) for r in rows for c in ok(r)]
    cands.sort(key=lambda t: (-t[0], t[1]))
    top = [_leg(r, c, c.get("kind")) for _, _, r, c in cands[:n]]
    return top if len(top) == n else []


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def pick_medium(rows, n=MEDIUM_LEGS):
    """The Banker made longer: its n safest legs, one per match. [] if fewer than n."""
    return [dict(l, market=MEDIUM_MARKET) for l in pick_banker(rows, n)]


def _corner_calls(row):
    """
    The row's corner calls [{market, pick, p}]: the ones frozen with it if it
    has them, else worked out again from its expected corners the way the board
    does (evaluate.corner_calls).
    """
    from . import evaluate
    raw = row.get("calls")
    if isinstance(raw, str) and raw.strip():
        raw = json.loads(raw)
    if not isinstance(raw, list):
        eh, ea = _num(row.get("eh")), _num(row.get("ea"))
        if eh is None or ea is None:
            return []
        raw = evaluate.corner_calls(eh, ea, row.get("league"), _num(row.get("line")))
    lg = row.get("league")

    def fine(c):
        need = {"Corners total": "corners_under" if c["pick"].startswith("Under") else "corners_over",
                "Corner dominance": "most_corners", "Both 4+ corners": "both_teams"}.get(c["market"])
        return need is not None and (not lg or evaluate.offered(lg, need))
    return [c for c in raw if fine(c)]


def _call_key(c):
    """The checker.line_table key for a call."""
    if c["market"] == "Corners total":
        side, line = c["pick"].split()
        return ("o" if side == "Over" else "u") + line
    if c["market"] == "Corner dominance":
        return "hm" if c["pick"] == "Home" else "am"
    return "b4+"


def _key_pick(key):
    """The stored pick text (as landed() reads it) for a checker key."""
    if key[0] in "ou":
        return ("Over " if key[0] == "o" else "Under ") + key[1:]
    if key[0] == "b":
        return "Both " + key[1:]
    side = "Home" if key[0] == "h" else "Away"
    return f"{side} most" if key[1:] == "m" else f"{side} {key[1:]}"


def step_down(call, eh, ea, step=LONG_STEP, league=None):
    """
    One call stepped down to a safer line of the same market type until the
    model's chance for it is at least `step` (or the table runs out):
    (checker key, chance, pick text). A call already that sure is kept as it is.
    "Most corners" steps to the same side's team N+ corners (the highest N that
    reaches `step`, else 3+) where the league offers team corners, otherwise it
    stays at most corners. Never a handicap. With `league`, a step to a market
    the league doesn't offer is not taken.
    """
    from . import checker, evaluate
    table = checker.line_table(eh, ea)
    key, p = _call_key(call), call["p"]
    if key in ("hm", "am") and p < step:
        side = key[0]
        if league is None or evaluate.suggestible(league, "team_corners"):
            best = None
            for n in range(9, 2, -1):
                q = table.get(f"{side}{n}+")
                if q is not None and q >= step:
                    best = (f"{side}{n}+", q)
                    break
            best = best or (f"{side}3+", table[f"{side}3+"])
            if best[1] > p:
                key, p = best
    while p < step:
        nxt = checker.safer(key)
        q = checker.prob(table, nxt) if nxt else None
        if q is None:
            break
        key, p = nxt, max(q, p)          # a safer line is never less likely: guards rounding only
    return key, p, _key_pick(key)


def _lean(row, eh, ea, league=None):
    """
    The model's leaning on a match with no corner call, as a call-shaped dict:
    the more likely of "the expected-corners side wins more corners" and the
    total over/under the match's main line.
    """
    from . import checker, evaluate
    table = checker.line_table(eh, ea)
    opts = []
    key = "hm" if eh >= ea else "am"
    opts.append({"market": "Corner dominance", "pick": "Home" if key == "hm" else "Away", "p": table[key]})
    line = _num(row.get("line")) or evaluate.BOOK_LINE.get(row.get("league"), 10.5)
    o = table.get(f"o{line}")
    if o is not None:
        if o >= 0.5 and (not league or evaluate.offered(league, "corners_over")):
            opts.append({"market": "Corners total", "pick": f"Over {line}", "p": o})
        elif o < 0.5 and (not league or evaluate.offered(league, "corners_under")):
            opts.append({"market": "Corners total", "pick": f"Under {line}", "p": round(1 - o, 3)})
    return max(opts, key=lambda c: c["p"])


def long_leg(row, step=LONG_STEP, floor=LONG_FLOOR):
    """
    One match's Long shot leg: (leg dict, from_call) or None. The strongest
    corner call, else the model's leaning, stepped down to at least `step`.
    """
    eh, ea = _num(row.get("eh")), _num(row.get("ea"))
    if eh is None or ea is None:
        return None
    lg = row.get("league")
    calls = _corner_calls(row)
    for src, base in (("call", max(calls, key=lambda c: c["p"]) if calls else None),
                      ("lean", _lean(row, eh, ea, lg))):
        if base is None:
            continue
        key, p, pick = step_down(base, eh, ea, step, lg)
        if p < min(step, floor):
            continue
        c = {"market": LONG_MARKET, "pick": pick, "p": round(p, 3), "kind": key, src: base}
        hc, ac = _num(row.get("hc")), _num(row.get("ac"))
        if hc is not None and ac is not None:
            c["hit"] = bool(landed(pick, int(hc), int(ac)))
        return c, src == "call"
    return None


def pick_long(rows, n=LONG_LEGS, step=LONG_STEP):
    """
    The Long shot: n legs, one per match. Every match's strongest corner call
    stepped down to a safer line (see step_down) comes first, the n most
    likely; if fewer than n matches have one, the rest are topped up from the
    other matches' leanings, stepped the same way. Every leg is stepped to at
    least `step` where the line table allows, and is at least LONG_FLOOR.
    [] if there aren't n such matches.
    """
    calls, leans = [], []
    for r in rows:
        got = long_leg(r, step)
        if got:
            (calls if got[1] else leans).append((got[0]["p"], r["home"], r, got[0]))
    for xs in (calls, leans):
        xs.sort(key=lambda t: (-t[0], t[1]))
    top = (calls[:n] + leans[:max(0, n - len(calls))])
    if len(top) == n:                  # it can run longer when more legs look this good
        more = sorted((t for t in calls[n:] + leans if t not in top and t[0] >= LONG_EXTRA),
                      key=lambda t: (-t[0], t[1]))
        top += more[:max(0, LONG_MAX - n)]
    legs = [dict(_leg(r, c, c["kind"]), **{k: c[k] for k in ("call", "lean") if k in c}) for _, _, r, c in top]
    return legs if len(legs) >= n else []


def build(rows):
    """One gameweek's accas: banker (4), banker3 (the top 3 of the same legs), medium and long."""
    b = pick_banker(rows)
    b3 = b[:3] if b else pick_banker(rows, 3)   # fewer than four: show what there is, as a 3-leg
    return {"banker": acca(b), "banker3": acca(b3), "medium": acca(pick_medium(rows)),
            "long": acca(pick_long(rows))}


KINDS = ("banker", "banker3", "medium", "long")


def record(weeks):
    """
    weeks: [{"n": gameweek no., "final": bool, "banker": acca|None, ...}].
    Running record: legs landed and accas landed, counting only gameweeks whose
    last match has kicked off (until then the legs can still change) and whose
    acca is decided.
    """
    out = {}
    for kind in KINDS:
        legs = hit = said = 0.0
        rows, a_n, a_hit, a_said = [], 0, 0, 0.0
        for w in weeks:
            a = w.get(kind)
            if not a or not w["final"]:
                continue
            settled = [l for l in a["legs"] if l["hit"] is not None]
            legs += len(settled)
            hit += sum(l["hit"] for l in settled)
            said += sum(l["p"] for l in settled)
            if a["status"] != "pending":
                a_n += 1
                a_hit += a["status"] == "landed"
                a_said += a["p"]
            rows.append({"n": w["n"], "round": w.get("round"), "status": a["status"],
                         "hit": sum(1 for l in a["legs"] if l["hit"]), "legs": len(a["legs"]),
                         "p": a["p"]})
        out[kind] = {"legs": int(legs), "legs_hit": int(hit), "legs_said": round(said / legs, 3) if legs else None,
                     "accas": a_n, "accas_hit": int(a_hit), "accas_said": round(a_said / a_n, 4) if a_n else None,
                     "weeks": rows}
    return out


# ---- today's bets: single bets the user can place, from the model's joint distribution
TODAY_MIN_P = 0.65
TODAY_CAP = BANKER_CAP          # above this the price is worthless
TODAY_MAX = 40
TODAY_ACCA_LEGS = 4
TODAY_ACCA_MIN_P = 0.85
MARGIN = 1.05


def min_odds(p):
    """The lowest decimal price worth taking: fair odds plus a 5% margin, rounded up to 0.05."""
    return round(math.ceil(round(1 / p * MARGIN / 0.05, 6)) * 0.05, 2)


def match_candidates(fx, j):
    """Every placeable single corner bet for one match: [(kind, market, pick, p)]. Never a handicap."""
    from . import evaluate
    lg = fx["league"]

    def pr(f):
        return sum(p for (h, a), p in j.items() if f(h, a))
    out = []
    if evaluate.suggestible(lg, "team_corners"):
        for n in range(3, 7):
            out.append(("team_corners", "Team corners", f"{fx['home']} {n}+ corners", pr(lambda h, a, n=n: h >= n)))
            out.append(("team_corners", "Team corners", f"{fx['away']} {n}+ corners", pr(lambda h, a, n=n: a >= n)))
    if evaluate.suggestible(lg, "most_corners"):
        out.append(("most_corners", "Most corners", f"{fx['home']} most corners", pr(lambda h, a: h > a)))
        out.append(("most_corners", "Most corners", f"{fx['away']} most corners", pr(lambda h, a: a > h)))
    if evaluate.suggestible(lg, "corners_over"):
        for L in (7.5, 8.5, 9.5, 10.5):
            out.append(("corners_over", "Total corners", f"Over {L}", pr(lambda h, a, L=L: h + a > L)))
    if evaluate.suggestible(lg, "corners_under"):
        for L in (10.5, 11.5, 12.5, 13.5):
            out.append(("corners_under", "Total corners", f"Under {L}", pr(lambda h, a, L=L: h + a < L)))
    return out


def today_bets(fixtures, now, joint, span=3):
    """
    (bets, acca) for the unstarted, unfinished matches on the earliest date that
    still has any, plus any other dates within `span` days after it. bets: best bet per (match, kind) with p in [0.65, cap], strongest
    first, at most 40. acca: the 4 strongest legs of at least 0.85 from different
    matches.
    """
    from datetime import date, timedelta
    from . import evaluate
    live = [x for x in fixtures
            if x.get("model") == "v3" and x.get("hc") is None and not x.get("off") and x.get("eh") is not None
            and not evaluate.started(x, now)]
    if not live:
        return [], None
    first = min(date.fromisoformat(x["date"]) for x in live)
    horizon = first + timedelta(days=span)
    bets, pool = [], []
    for x in live:
        d = date.fromisoformat(x["date"])
        if d > horizon:
            continue
        best = {}
        for kind, market, pick, p in match_candidates(x, joint(x["eh"], x["ea"])):
            if p < TODAY_MIN_P or p > TODAY_CAP:
                continue
            b = {"date": x["date"], "time": x.get("time", ""), "league": x["league"], "home": x["home"],
                 "away": x["away"], "market": market, "pick": pick, "p": round(p, 3),
                 "min_odds": min_odds(p), "kind": kind,
                 "label": f"{d:%a} {d.day} {d:%b}"}
            pool.append(b)
            if kind not in best or p > best[kind]["p"]:
                best[kind] = b
        bets += best.values()
    bets.sort(key=lambda b: (-b["p"], b["home"], b["pick"]))
    legs, seen = [], set()
    for b in sorted(pool, key=lambda b: (-b["p"], b["home"], b["pick"])):
        if b["p"] >= TODAY_ACCA_MIN_P and (b["date"], b["home"]) not in seen:
            seen.add((b["date"], b["home"]))
            legs.append(b)
        if len(legs) == TODAY_ACCA_LEGS:
            break
    acca_out = None
    if len(legs) == TODAY_ACCA_LEGS:
        p = math.prod(l["p"] for l in legs)
        acca_out = {"legs": legs, "p": round(p, 4), "fair": round(1 / p, 2), "min_odds": min_odds(p)}
    return bets[:TODAY_MAX], acca_out
