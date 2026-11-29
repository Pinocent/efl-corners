"""
The prediction model.

Old approach (v2): home side's corners = average of (its home corners won,
opponent's away corners conceded). Every match counts equally, one match of
data is trusted as much as twenty, and there's no allowance for who the
team has already played.

This version fits team ratings the way bookmakers' base models do:

  expected home corners = league home average x home attack x away defence
  expected away corners = league away average x away attack x home defence

  * attack / defence are fitted together, so beating weak sides counts for less
  * each team gets a home and an away adjustment, shrunk towards its overall
    level until there's enough evidence the venue really matters for them
  * ratings start from last season's (regressed halfway to average), so the
    first few weeks aren't guesswork, and fade as this season's data arrives.
    A club new to the division starts from how clubs arriving the same way
    have done in past seasons (e.g. sides relegated into League 1 have won
    about 7% more corners than average) - learned from the history at run time
  * recent matches weigh more (half-life in days)
  * corner ratings are blended with shot-volume ratings - shots are a steadier
    read on territorial pressure, which is what produces corners
  * goals use the same rating structure on a blend of goals, xG and shots on
    target, with heavier pulling towards average than corners need. Goals
    alone swing too much: "60%+" goals calls used to land only 52-57% of the
    time; with shots on target in the mix, over six seasons the model said
    62% on average and 62% landed.

Bookmaker odds are deliberately not used: every number is the model's own,
from match statistics alone.

All the settings live in PARAMS. They were chosen by `backtest.py tune` on
2018-19 and 2021-22 to 2023-24, then checked on 2024-25 and 2025-26, which
played no part in choosing them.
"""

import math
from datetime import timedelta

from . import markets

PARAMS = {
    "half_life": 60,        # days; a match 2 months ago counts half
    "k_team": 12.0,           # prior strength, in matches, for team ratings
    "k_venue": 80.0,         # prior strength for home/away adjustments
    "prior_regress": 0.7,    # last season's rating kept at this fraction
    "shot_blend": 0.4,       # weight of shot ratings in corner ratings
    "nb_size": 10.0,         # per-side corner spread, used by the warnings
    "dc_rho": -0.03,         # Dixon-Coles low-score correction
    "total_size": 40.0,      # joint corner model: spread of the match total
    "split_kappa": 18.0,     # joint corner model: spread of the split
    # goals
    "goal_mix": (0.1, 0.45, 0.45),  # goals, xG, shots on target x conversion
    "goal_k_team": 15.0,     # goals need more pulling towards average
    "goal_half_life": 120,
    # a manager change: a club's matches from before it count this much
    # (1.0 = no different) for this many days after it (tracker/managers.py).
    # Tested Oct 2026: a small gain on 2018-24 that didn't hold on 2024-26, for
    # corners or cards, so it's off; `backtest.py` can retest it later
    "mgr_weight": 1.0,
    "mgr_days": 90,
    # game state: move the corner split by this much (log-odds) per goal of
    # expected goal difference. Negative: the expected winner takes even more
    # of the corners than the corner ratings alone say. Chosen on 2018-24
    # (-0.15 to -0.2 best); on 2024-26 corner dominance calls went from 529 to
    # 806 at 73.6% landed (74.9% before), and every corner score improved
    "state_k": -0.15,
    # pull the expected match total towards the league mean (1.0 = off). Corner
    # totals barely differ between matches beyond the league level, so the
    # team-rating totals are slightly over-dispersed
    "total_shrink": 0.8,
    # goal-difference form: each club's recent goal difference per match
    # (weighted sum over weighted matches + gd_prior, half-life gd_half_life
    # days) shifts the corner split by gd_k log-odds per goal of difference
    # between the sides, keeping the total. Found in a 2018-24 screen; through
    # the real model it improved every corner score on 2024-25 and 2025-26 but
    # lowered the 70%+ dominance hit rate in both, so it is off (0). See README
    "gd_k": 0.0,
    "gd_half_life": 90,
    "gd_prior": 8.0,
}


LEAGUE_ORDER = {"Championship": 0, "League 1": 1, "League 2": 2}


def arrival(team, league, priors):
    """
    How a club came to be in this division, judged from last season's
    ratings: 'stayed', 'promoted', 'relegated', or None if unknown. A club
    missing from last season's data entirely came from outside these three
    divisions: relegated from the Premier League (into the Championship) or
    promoted from the National League (into League 2).
    """
    if not priors:
        return None
    if team in priors:
        plg = priors[team][2]
        if plg == league:
            return "stayed"
        if plg in LEAGUE_ORDER and league in LEAGUE_ORDER:
            return "promoted" if LEAGUE_ORDER[plg] > LEAGUE_ORDER[league] else "relegated"
        return None
    return {"Championship": "relegated", "League 2": "promoted"}.get(league)


def _w(age, half_life):
    return 0.5 ** (max(age, 0) / half_life) if half_life else 1.0


def manager_factor(changes, p, asof):
    """team, match date -> weight, lowering a club's matches from before a recent manager change."""
    if not changes or p.get("mgr_weight", 1.0) == 1.0:
        return lambda team, d: 1.0
    last = {}
    for t, ds in changes.items():
        before = [c for c in ds if c < asof]
        if before and (asof - before[-1]).days <= p["mgr_days"]:
            last[t] = before[-1]
    mw = p["mgr_weight"]
    return lambda team, d: mw if team in last and d < last[team] else 1.0


class Ratings:
    """Multiplicative attack/defence ratings for one statistic, per league."""

    def __init__(self, hkey, akey, p=PARAMS):
        self.hkey, self.akey, self.p = hkey, akey, p
        self.priors, self.movers = {}, {}
        self.mu = {}                 # league -> (home mean, away mean)
        self.att, self.dfn = {}, {}  # team -> rating
        self.ah, self.aa, self.dh, self.da = {}, {}, {}, {}  # venue adjustments
        self.n = {}                  # team -> matches used
        self.league_of = {}

    def start(self, team, league):
        """Where a club's rating starts before this season's matches pull it."""
        cls = arrival(team, league, self.priors)
        if cls == "stayed":
            pa_, pd_, _ = self.priors[team]
            rg = self.p["prior_regress"]
            return 1 + rg * (pa_ - 1), 1 + rg * (pd_ - 1)
        return self.movers.get((league, cls), (1.0, 1.0))

    def fit(self, matches, asof, priors=None, league_prior=None, movers=None, changes=None):
        p = self.p
        self.priors, self.movers = priors or {}, movers or {}
        mf = manager_factor(changes, p, asof)
        rows = []
        for m in matches:
            x, y = m.get(self.hkey), m.get(self.akey)
            if x is None or y is None or m["date"] >= asof:
                continue
            w = _w((asof - m["date"]).days, p["half_life"])
            rows.append((m["league"], m["home"], m["away"], x, y, w,
                         w * mf(m["home"], m["date"]), w * mf(m["away"], m["date"])))
        teams = {}
        for lg, h, a, *_ in rows:
            teams[h] = lg
            teams[a] = lg
            self.n[h] = self.n.get(h, 0) + 1
            self.n[a] = self.n.get(a, 0) + 1
        self.league_of = teams

        # league means, leaning on last season's until ~40 matches are in.
        # A league with no matches yet (gameweek 1) uses last season's.
        for lg in set(teams.values()) | set(league_prior or {}):
            lr = [r for r in rows if r[0] == lg]
            sw = sum(r[5] for r in lr)
            mh = sum(r[3] * r[5] for r in lr) / sw if sw else 0
            ma = sum(r[4] * r[5] for r in lr) / sw if sw else 0
            if league_prior and lg in league_prior:
                ph_, pa_ = league_prior[lg]
                k = 40.0
                mh = (mh * sw + ph_ * k) / (sw + k)
                ma = (ma * sw + pa_ * k) / (sw + k)
            self.mu[lg] = (max(mh, 0.05), max(ma, 0.05))

        # a club only inherits last season's rating if it's in the same
        # division - a promoted side's League 1 numbers mean little in the
        # Championship; it starts from how promoted sides usually do instead
        prior = {t: self.start(t, teams[t]) for t in teams}
        att = {t: prior[t][0] for t in teams}
        dfn = {t: prior[t][1] for t in teams}
        ah = {t: 1.0 for t in teams}
        aa = {t: 1.0 for t in teams}
        dh = {t: 1.0 for t in teams}
        da = {t: 1.0 for t in teams}
        kt, kv = p["k_team"], p["k_venue"]

        for _ in range(12):
            num = {t: [0.0] * 8 for t in teams}   # obs / exp for att, dfn, ah, aa, dh, da
            for lg, h, a, x, y, _, wh, wa in rows:
                mh, ma = self.mu[lg]
                eh_base = mh * dfn[a] * da[a]            # before home attack
                ea_base = ma * dfn[h] * dh[h]
                num[h][0] += wh * x; num[h][1] += wh * eh_base * ah[h]
                num[a][0] += wa * y; num[a][1] += wa * ea_base * aa[a]
                # defence: what the side concedes vs what the attacker would expect
                num[a][2] += wa * x; num[a][3] += wa * mh * att[h] * ah[h] * da[a]
                num[h][2] += wh * y; num[h][3] += wh * ma * att[a] * aa[a] * dh[h]
                # venue adjustments
                num[h][4] += wh * x; num[h][5] += wh * eh_base * att[h]
                num[a][6] += wa * y; num[a][7] += wa * ea_base * att[a]
            for t, v in num.items():
                lg = teams[t]
                mbar = sum(self.mu[lg]) / 2
                att[t] = (v[0] + kt * mbar * prior[t][0]) / (v[1] + kt * mbar)
                dfn[t] = (v[2] + kt * mbar * prior[t][1]) / (v[3] + kt * mbar)
                ah[t] = (v[4] + kv * mbar) / (v[5] + kv * mbar)
                aa[t] = (v[6] + kv * mbar) / (v[7] + kv * mbar)
            # defensive venue adjustments, same pattern
            vd = {t: [0.0] * 4 for t in teams}
            for lg, h, a, x, y, _, wh, wa in rows:
                mh, ma = self.mu[lg]
                vd[a][0] += wa * x; vd[a][1] += wa * mh * att[h] * ah[h] * dfn[a]
                vd[h][2] += wh * y; vd[h][3] += wh * ma * att[a] * aa[a] * dfn[h]
            for t, v in vd.items():
                mbar = sum(self.mu[teams[t]]) / 2
                da[t] = (v[0] + kv * mbar) / (v[1] + kv * mbar)
                dh[t] = (v[2] + kv * mbar) / (v[3] + kv * mbar)
            # keep each league's average rating at 1 so the league mean means something
            for lg in self.mu:
                ts = [t for t in teams if teams[t] == lg]
                if not ts:
                    continue
                for d in (att, dfn, ah, aa, dh, da):
                    g = math.exp(sum(math.log(d[t]) for t in ts) / len(ts))
                    for t in ts:
                        d[t] /= g

        self.att, self.dfn = att, dfn
        self.ah, self.aa, self.dh, self.da = ah, aa, dh, da
        return self

    def expect(self, league, home, away):
        mh, ma = self.mu.get(league, (None, None))
        if mh is None:
            return None, None

        def g(d, t, i=None):
            # a club with no matches yet this season: its starting rating
            return d[t] if t in d else (self.start(t, league)[i] if i is not None else 1.0)
        eh = mh * g(self.att, home, 0) * g(self.ah, home) * g(self.dfn, away, 1) * g(self.da, away)
        ea = ma * g(self.att, away, 0) * g(self.aa, away) * g(self.dfn, home, 1) * g(self.dh, home)
        return eh, ea

    def table(self):
        return {t: {"att": self.att[t], "dfn": self.dfn[t], "home_att": self.ah[t],
                    "away_att": self.aa[t], "home_dfn": self.dh[t],
                    "away_dfn": self.da[t], "n": self.n.get(t, 0)}
                for t in self.att}


def season_priors(rat):
    """Final ratings from last season, keyed by team, for next season's start."""
    return ({t: (rat.att[t], rat.dfn[t], rat.league_of[t]) for t in rat.att},
            dict(rat.mu))


def learn_movers(history, p=PARAMS):
    """
    history: [(season_code, matches)] in date order. For each pair of
    consecutive seasons, rate every club over the later season and average
    the ratings of clubs that arrived by promotion or relegation. Returns
    {stat: {(league, 'promoted'|'relegated'): (attack, defence)}}.
    """
    gp = dict(p, k_team=p["goal_k_team"], half_life=p["goal_half_life"])
    sums = {}
    for (_, prev), (_, cur) in zip(history, history[1:]):
        if not prev or not cur:
            continue
        before = {}
        for m in prev:
            before[m["home"]] = (1.0, 1.0, m["league"])
            before[m["away"]] = (1.0, 1.0, m["league"])
        end = max(m["date"] for m in cur) + timedelta(days=1)
        fits = {"corners": Ratings("hc", "ac", p).fit(cur, end),
                "shots": Ratings("hs", "as_", p).fit(cur, end),
                "goals": Ratings("gsh", "gsa", gp).fit(_goal_signal(cur, p["goal_mix"]), end)}
        for stat, r in fits.items():
            for t, lg in r.league_of.items():
                cls = arrival(t, lg, before)
                if cls in ("promoted", "relegated"):
                    v = sums.setdefault(stat, {}).setdefault((lg, cls), [0, 0.0, 0.0])
                    v[0] += 1; v[1] += r.att[t]; v[2] += r.dfn[t]
    return {stat: {k: (v[1] / v[0], v[2] / v[0]) for k, v in d.items() if v[0] >= 5}
            for stat, d in sums.items()}


def _goal_signal(matches, mix):
    """
    Per match, each side's goal signal: a weighted blend of goals scored, xG,
    and shots on target converted at the league's goals-per-shot-on-target
    rate. Whatever is missing (xG before 2026-27) is left out and the rest
    re-weighted.
    """
    conv = {}
    for lg in {m["league"] for m in matches}:
        rs = [m for m in matches if m["league"] == lg and m.get("hst") is not None
              and m.get("hg") is not None]
        sot = sum(m["hst"] + m["ast"] for m in rs)
        conv[lg] = sum(m["hg"] + m["ag"] for m in rs) / sot if sot else 0.3
    wg, wx, ws = mix
    out = []
    for m in matches:
        m = dict(m)
        for side, g, xg, st in (("h", "hg", "hxg", "hst"), ("a", "ag", "axg", "ast")):
            if m.get(g) is None:
                m["gs" + side] = None
                continue
            parts = [(wg, m[g]), (wx, m.get(xg)),
                     (ws, m[st] * conv[m["league"]] if m.get(st) is not None else None)]
            parts = [(w, v) for w, v in parts if v is not None and w]
            m["gs" + side] = sum(w * v for w, v in parts) / sum(w for w, _ in parts)
        out.append(m)
    return out


def _gd_records(matches, asof):
    """{team: [(date, goal difference)]} for matches before asof with a known score."""
    out = {}
    for m in matches:
        if m["date"] >= asof or m.get("hg") is None or m.get("ag") is None:
            continue
        out.setdefault(m["home"], []).append((m["date"], m["hg"] - m["ag"]))
        out.setdefault(m["away"], []).append((m["date"], m["ag"] - m["hg"]))
    return out


class Model:
    """Everything needed to predict one round, fitted as of a date."""

    def __init__(self, p=PARAMS):
        self.p = p

    def fit(self, matches, asof, prior_model=None, movers=None, changes=None):
        """changes: {team: [manager change dates]} (tracker/managers.py), optional."""
        p = self.p
        pri, mv = prior_model or {}, movers or {}
        self.corners = Ratings("hc", "ac", p).fit(
            matches, asof, *pri.get("corners", (None, None)), movers=mv.get("corners"), changes=changes)
        self.shots = Ratings("hs", "as_", p).fit(
            matches, asof, *pri.get("shots", (None, None)), movers=mv.get("shots"), changes=changes)
        gp = dict(p, k_team=p["goal_k_team"], half_life=p["goal_half_life"])
        self.goals = Ratings("gsh", "gsa", gp).fit(
            _goal_signal(matches, p["goal_mix"]), asof, *pri.get("goals", (None, None)),
            movers=mv.get("goals"), changes=changes)
        self.asof = asof
        self.gd = _gd_records(matches, asof)
        return self

    def gd_form(self, team):
        """A club's weighted goal difference per match before the fit date, shrunk towards 0."""
        p = self.p
        recs = getattr(self, "gd", {}).get(team)
        if not recs:
            return 0.0
        num = den = 0.0
        for d, gd in recs:
            w = _w((self.asof - d).days, p.get("gd_half_life", 90))
            num += w * gd
            den += w
        return num / (den + p.get("gd_prior", 8.0))

    def priors(self):
        return {"corners": season_priors(self.corners),
                "shots": season_priors(self.shots),
                "goals": season_priors(self.goals)}

    def predict(self, fx, adjust=None):
        """
        fx: fixture dict (league, home, away). -> dict or None.
        adjust: optional (component, league, home, away) -> (home, away), the
        self-review's corrections to the expected counts (tracker/review.py).
        The expectations before any correction are kept in "raw".
        """
        p = self.p
        lg, h, a = fx["league"], fx["home"], fx["away"]
        ch, ca = self.expect_corners(fx)
        if ch is None:
            return None
        raw = {"c": [ch, ca]}
        if adjust:
            ch, ca = adjust("corners", lg, ch, ca)
        corners = markets.corner_markets(ch, ca, lg, p["total_size"], p["split_kappa"])
        return self._with_goals(fx, corners, adjust, raw)

    def expect_corners(self, fx):
        """Expected corners for each side, after the shots blend."""
        p = self.p
        lg, h, a = fx["league"], fx["home"], fx["away"]
        ch, ca = self.corners.expect(lg, h, a)
        if ch is None:
            return None, None
        sh, sa = self.shots.expect(lg, h, a)
        mh, ma = self.corners.mu[lg]
        smh, sma = self.shots.mu.get(lg, (None, None))
        b = p["shot_blend"]
        if sh and smh:
            # same relative strength, read from shots instead of corners
            ch = mh * (ch / mh) ** (1 - b) * (sh / smh) ** b
            ca = ma * (ca / ma) ** (1 - b) * (sa / sma) ** b
        ts = p.get("total_shrink", 1.0)
        if ts != 1.0:
            m = mh + ma
            t = m * ((ch + ca) / m) ** ts
            ch, ca = ch * t / (ch + ca), ca * t / (ch + ca)
        k = p.get("state_k", 0.0)
        if k:
            # game state: move the split towards (k < 0) the side expected to
            # score more, keeping the total
            gh, ga = self.goals.expect(lg, h, a)
            if gh is not None:
                t = ch + ca
                lo = math.log(ch / ca) - k * (gh - ga)
                ch = t / (1 + math.exp(-lo))
                ca = t - ch
        gk = p.get("gd_k", 0.0)
        if gk:
            # goal-difference form: the side with the better recent goal
            # difference takes a bit more of the corners; total unchanged
            t = ch + ca
            lo = math.log(ch / ca) + gk * (self.gd_form(h) - self.gd_form(a))
            ch = t / (1 + math.exp(-lo))
            ca = t - ch
        return ch, ca

    def _with_goals(self, fx, corners, adjust=None, raw=None):
        p = self.p
        lg, h, a = fx["league"], fx["home"], fx["away"]
        gh, ga = self.goals.expect(lg, h, a)
        gh, ga = max(gh, 0.15), max(ga, 0.15)
        raw = dict(raw or {}, g=[gh, ga])
        if adjust:
            gh, ga = adjust("goals", lg, gh, ga)
        goals = markets.goal_markets(max(gh, 0.15), max(ga, 0.15), p["dc_rho"])
        n = min(self.corners.n.get(h, 0), self.corners.n.get(a, 0))
        return {"corners": corners, "goals": goals, "sample": n, "raw": raw}

