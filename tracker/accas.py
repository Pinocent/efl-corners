"""
The two accumulators: a Banker acca (lands most weeks, small price) and a Fun
acca (small stake, lands rarely).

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
top three of the same four. The Fun acca is 4-5 of the board's own calls from
other matches, one per match, priced ones first.

No imports from evaluate.py, which imports this.
"""

import math

from . import markets
from .model import PARAMS

MARKET = "Banker leg"
BANKER_CAP = 0.93          # a leg this safe pays next to nothing
BANKER_LEGS = 4
FUN_MIN, FUN_MAX = 4, 5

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
    """Did a banker leg's pick come off, given the corners (home, away)?"""
    if pick.startswith(("Over", "Under")):
        side, line = pick.split()
        return hc + ac > float(line) if side == "Over" else hc + ac < float(line)
    side, spec = pick.split()
    mine, theirs = (hc, ac) if side == "Home" else (ac, hc)
    if spec.startswith("+"):
        return mine - theirs + float(spec[1:]) > 0
    return mine >= int(spec.rstrip("+"))


def describe(leg, home, away):
    """The leg in words."""
    pick = leg["pick"]
    if pick.startswith(("Over", "Under")):
        return f"{pick} corners in the match"
    side, spec = pick.split()
    team = home if side == "Home" else away
    if spec.startswith("+"):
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
    out = {"legs": legs, "p": round(p, 4), "fair": round(1 / p, 2),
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


FUN_MARKETS = ("Corner dominance", "Corners total", "Both 4+ corners")   # corner bets only


def fun_ok(r, c):
    """
    Corner markets only (the ones bet from the board; BTTS and goals lost money
    on priced calls). League 2 corner dominance isn't a fun leg (live calls there
    landed 56% of 36).
    """
    if c["market"] not in FUN_MARKETS:
        return False
    return not (c["market"] == "Corner dominance" and r["league"] == "League 2")


def pick_fun(rows, skip=()):
    """
    4-5 of the board's own calls, one per match, from matches not in `skip`
    (home, away pairs). Calls with a Sky Bet price first, then the most likely.
    [] if fewer than 4 matches have a call.
    """
    best = []
    for r in rows:
        if (r["home"], r["away"]) in skip:
            continue
        cs = [c for c in (r.get("calls") or []) if fun_ok(r, c)]
        if cs:
            c = max(cs, key=lambda c: (bool(c.get("sb_dec")), c["p"]))
            best.append((bool(c.get("sb_dec")), c["p"], r["home"], r, c))
    best.sort(key=lambda t: (-t[0], -t[1], t[2]))
    top = [_leg(r, c, None) for _, _, _, r, c in best[:FUN_MAX]]
    return top if len(top) >= FUN_MIN else []


def build(rows):
    """One gameweek's accas: banker (4), banker3 (the top 3 of the same legs) and fun."""
    b = pick_banker(rows)
    if not b:                                  # fewer than four: show what there is, as a 3-leg
        b3 = pick_banker(rows, 3)
    else:
        b3 = b[:3]
    used = {(l["home"], l["away"]) for l in (b or b3)}
    return {"banker": acca(b), "banker3": acca(b3), "fun": acca(pick_fun(rows, used))}


def record(weeks):
    """
    weeks: [{"n": gameweek no., "final": bool, "banker": acca|None, ...}].
    Running record: legs landed and accas landed, counting only gameweeks whose
    last match has kicked off (until then the legs can still change) and whose
    acca is decided.
    """
    out = {}
    for kind in ("banker", "banker3", "fun"):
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
                     "accas": a_n, "accas_hit": int(a_hit), "accas_said": round(a_said / a_n, 3) if a_n else None,
                     "weeks": rows}
    return out
