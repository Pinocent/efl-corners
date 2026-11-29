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

Medium and Long shot legs are worked out from the expected corners frozen in
the same log (eh, ea), so every logged gameweek can be rebuilt. Each match
offers any line the Bet checker prices (checker.line_table: match totals, team
N+, both teams N+, handicaps), restricted to the leg types whose chances held
up out of sample, and each acca takes one leg per match:

  Medium     6 legs, each 60-75% (the match's most likely whitelisted leg in
             that band), the six most likely. Fair price about 4/1 to 6/1.
  Long shot  the board's own corner calls (Corner dominance, Corners total,
             Both 4+ corners), one per match (the strongest call), each
             stepped down line by line (checker.safer) until the model gives
             it at least LONG_STEP; the LONG_LEGS most likely, one per match.
             It's the calls with more certainty as the trade-off: the model
             thinks every leg should win, but usually one lets it down.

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

MEDIUM_LEGS = 6
MEDIUM_BAND = (0.60, 0.75)
# Long shot: chosen on 2018-19 and 2021-24 so that it lands in at least half the
# gameweeks it is built for in every season (confirmed on 2024-25, 2025-26): the
# biggest price that does that was 6 legs at 90%+. No cap on how safe a leg is:
# dropping legs above BANKER_CAP cost landing without adding price.
LONG_STEP = 0.90           # step each call down until the model's chance is at least this
LONG_LEGS = 6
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
        "fav+1.5": (pr(lambda h, a: fav_ahead(h, a) + 1.5 > 0), f"{fav} +1.5"),
        "fav+2.5": (pr(lambda h, a: fav_ahead(h, a) + 2.5 > 0), f"{fav} +2.5"),
        "fav+0.5": (pr(lambda h, a: fav_ahead(h, a) + 0.5 > 0), f"{fav} +0.5"),
        "fav4+": (pr(lambda h, a: fav_n(h, a) >= 4), f"{fav} 4+"),
        "away3+": (pr(lambda h, a: a >= 3), "Away 3+"),
        "under13.5": (pr(lambda h, a: h + a < 13.5), "Under 13.5"),
        "under12.5": (pr(lambda h, a: h + a < 12.5), "Under 12.5"),
        "over7.5": (pr(lambda h, a: h + a > 7.5), "Over 7.5"),
    }


# Leg types for the Medium. A kind is who ("fav" = the side with
# the higher expected corners, "dog" the other) and the line, over every line
# the Bet checker prices. Kept only if the model's chance and the real hit rate
# were within 3 points on 2018-19 + 2021-24 and on each of 2024-25 and 2025-26,
# over the chances it is used at (55-80%).
MEDIUM_KINDS = (
    "both 3+", "dog +2.5", "dog +3.5", "dog 3+", "dog 4+", "fav +0.5", "fav +1.5", "fav +2.5", "fav -0.5",
    "fav -1.5", "fav 4+", "fav 5+", "fav 6+", "over 7.5", "over 8.5", "under 10.5", "under 11.5",
    "under 12.5", "under 13.5")

TOTAL_LINES = [x + 0.5 for x in range(6, 15)]      # as checker.line_table
TEAM_N = range(3, 10)
BOTH_N = range(2, 7)
HANDICAPS = [x + 0.5 for x in range(-4, 4)]


def line_legs(eh, ea):
    """
    Every line the Bet checker prices for one match, as
    {kind: (chance, pick text)}.
    """
    j = markets.corner_joint(eh, ea, PARAMS["total_size"], PARAMS["split_kappa"])
    home_fav = eh >= ea
    role = {"h": "fav" if home_fav else "dog", "a": "dog" if home_fav else "fav"}
    name = {"h": "Home", "a": "Away"}

    def pr(f):
        return sum(p for (h, a), p in j.items() if f(h, a))
    out = {}
    for L in TOTAL_LINES:
        out[f"over {L}"] = (pr(lambda h, a, L=L: h + a > L), f"Over {L}")
        out[f"under {L}"] = (pr(lambda h, a, L=L: h + a < L), f"Under {L}")
    for n in BOTH_N:
        out[f"both {n}+"] = (pr(lambda h, a, n=n: h >= n and a >= n), f"Both {n}+")
    for s in "ha":
        mine = (lambda h, a: h) if s == "h" else (lambda h, a: a)
        theirs = (lambda h, a: a) if s == "h" else (lambda h, a: h)
        for n in TEAM_N:
            out[f"{role[s]} {n}+"] = (pr(lambda h, a, n=n, mine=mine: mine(h, a) >= n), f"{name[s]} {n}+")
        for L in HANDICAPS:
            out[f"{role[s]} {L:+.1f}"] = (pr(lambda h, a, L=L, mine=mine, theirs=theirs:
                                             mine(h, a) - theirs(h, a) + L > 0), f"{name[s]} {L:+.1f}")
    return out


def band_leg(eh, ea, kinds, band, market):
    """
    The match's most likely leg of those kinds whose chance is inside the band
    (inclusive), as a stored-call-shaped dict {market, pick, p, kind}, or None.
    """
    lo, hi = band
    best = None
    for kind, (p, pick) in line_legs(eh, ea).items():
        if kind in kinds and lo <= p <= hi and (best is None or (p, kind) > (best[0], best[2])):
            best = (p, pick, kind)
    if not best:
        return None
    return {"market": market, "pick": best[1], "p": round(best[0], 3), "kind": best[2]}


def banker_leg(eh, ea, bars=None, cap=BANKER_CAP):
    """
    The match's best qualifying banker leg as a stored call
    {market, pick, p, kind}, or None. Qualifying: at or above the leg type's
    bar and not above the cap.
    """
    bars = bars or BANKER_BAR
    best = None
    for kind, (p, pick) in _leg_chances(eh, ea).items():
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
        return f"{team} {spec} corner handicap"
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
    cands = [(c["p"], r["home"], r) for r in rows for c in (r.get("bank") or [])[:1]]
    cands.sort(key=lambda t: (-t[0], t[1]))
    top = [_leg(r, r["bank"][0], r["bank"][0].get("kind")) for _, _, r in cands[:n]]
    return top if len(top) == n else []


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def match_legs(rows, kinds, band, market):
    """
    One leg per match with a prediction (expected corners eh, ea): the most
    likely of `kinds` inside `band`, marked if the corners are known. Sorted
    most likely first.
    """
    out = []
    for r in rows:
        eh, ea = _num(r.get("eh")), _num(r.get("ea"))
        if eh is None or ea is None:
            continue
        c = band_leg(eh, ea, kinds, band, market)
        if not c:
            continue
        hc, ac = _num(r.get("hc")), _num(r.get("ac"))
        if hc is not None and ac is not None:
            c["hit"] = bool(landed(c["pick"], int(hc), int(ac)))
        out.append((c["p"], r["home"], r, c))
    out.sort(key=lambda t: (-t[0], t[1]))
    return out


def pick_medium(rows, n=MEDIUM_LEGS):
    """The n most likely Medium legs, one per match. [] if fewer than n matches have one."""
    cands = match_legs(rows, MEDIUM_KINDS, MEDIUM_BAND, MEDIUM_MARKET)
    return [_leg(r, c, c["kind"]) for _, _, r, c in cands[:n]] if len(cands) >= n else []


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
    return [c for c in raw if c["market"] in CALL_MARKETS]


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


def step_down(call, eh, ea, step=LONG_STEP):
    """
    One call stepped down to a safer line of the same market type until the
    model's chance for it is at least `step` (or the table runs out):
    (checker key, chance, pick text). A call already that sure is kept as it is.
    """
    from . import checker
    table = checker.line_table(eh, ea)
    key, p = _call_key(call), call["p"]
    while p < step:
        nxt = checker.safer(key)
        q = checker.prob(table, nxt) if nxt else None
        if q is None:
            break
        key, p = nxt, max(q, p)          # a safer line is never less likely: guards rounding only
    return key, p, _key_pick(key)


def pick_long(rows, n=LONG_LEGS, step=LONG_STEP):
    """
    The Long shot: each match's strongest corner call stepped down to a safer
    line (see step_down), then the n most likely, one per match. [] if fewer
    than n matches have a call.
    """
    cands = []
    for r in rows:
        eh, ea = _num(r.get("eh")), _num(r.get("ea"))
        calls = _corner_calls(r)
        if eh is None or ea is None or not calls:
            continue
        call = max(calls, key=lambda c: c["p"])
        key, p, pick = step_down(call, eh, ea, step)
        c = {"market": LONG_MARKET, "pick": pick, "p": round(p, 3), "kind": key, "call": call}
        hc, ac = _num(r.get("hc")), _num(r.get("ac"))
        if hc is not None and ac is not None:
            c["hit"] = bool(landed(pick, int(hc), int(ac)))
        cands.append((c["p"], r["home"], r, c))
    cands.sort(key=lambda t: (-t[0], t[1]))
    top = [dict(_leg(r, c, c["kind"]), call=c["call"]) for _, _, r, c in cands[:n]]
    return top if len(top) == n else []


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
