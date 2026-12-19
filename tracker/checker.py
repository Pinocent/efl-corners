"""
The Bet checker's maths, for one match. Everything is priced from the joint
home/away corner distribution (markets.corner_joint), never from the marginals,
so team handicaps, "both teams" and "most corners" agree with the totals.

line_table() gives the compact table the dashboard looks lines up in:

  o6.5 .. o14.5     match total over (under = 1 - over; the page uses "u" keys)
  h3+ .. h9+        home N+ corners        a3+ .. a9+   away N+ corners
                    (a team's "under N.5" is 1 - (N+1)+)
  b2+ .. b6+        both teams N+ corners
  h-3.5 .. h+3.5    home handicap, .5 lines: chance home corners + line > away's
  a-3.5 .. a+3.5    the same for away
  hm / am / draw    most corners: home strictly more / away strictly more / level

The page (tracker/dashboard.html) mirrors the key names, safer() and bar_for().
No imports from evaluate.py or run.py: pure functions.
"""

from . import markets
from .accas import BANKER_BAR
from .model import PARAMS

TOTALS = [x + 0.5 for x in range(6, 15)]            # 6.5 .. 14.5
TEAM_N = range(3, 10)                               # 3+ .. 9+
BOTH_N = range(2, 7)                                # 2+ .. 6+
HCAPS = [x + 0.5 for x in range(-4, 4)]             # -3.5 .. +3.5
TEAM_U = [x + 0.5 for x in range(2, 9)]             # a team's under 2.5 .. under 8.5
DEFAULT_BAR = 0.85
J_FLOOR = 0.0001                                    # cells below this are left out of the stored joint


def joint(eh, ea):
    return markets.corner_joint(eh, ea, PARAMS["total_size"], PARAMS["split_kappa"])


def _hkey(side, line):
    return f"{side}{line:+.1f}"


def line_table(eh, ea, j=None):
    """{key: chance} for one match, rounded to 3 places."""
    j = j or joint(eh, ea)

    def pr(f):
        return round(sum(p for (h, a), p in j.items() if f(h, a)), 3)
    t = {}
    for L in TOTALS:
        t[f"o{L}"] = pr(lambda h, a, L=L: h + a > L)
    for n in TEAM_N:
        t[f"h{n}+"] = pr(lambda h, a, n=n: h >= n)
        t[f"a{n}+"] = pr(lambda h, a, n=n: a >= n)
    for n in BOTH_N:
        t[f"b{n}+"] = pr(lambda h, a, n=n: h >= n and a >= n)
    for L in HCAPS:
        t[_hkey("h", L)] = pr(lambda h, a, L=L: h + L > a)
        t[_hkey("a", L)] = pr(lambda h, a, L=L: a + L > h)
    t["hm"] = pr(lambda h, a: h > a)
    t["am"] = pr(lambda h, a: a > h)
    t["draw"] = pr(lambda h, a: h == a)
    return t


def hcap_table(eh, ea, j=None):
    """
    For whole handicap lines 1..5 (Sky Bet's own line is unknown to us, so every
    plausible one is shown, display only): the favourite's chance of winning the
    corner count by more than L (win), exactly L (tie, a push) or fewer (lose).
    """
    j = j or joint(eh, ea)
    fav = "h" if eh >= ea else "a"
    out = []
    for L in range(1, 6):
        d = [((h - a) if fav == "h" else (a - h), p) for (h, a), p in j.items()]
        out.append({"line": L, "fav": fav,
                    "win": round(sum(p for x, p in d if x > L), 3),
                    "tie": round(sum(p for x, p in d if x == L), 3),
                    "lose": round(sum(p for x, p in d if x < L), 3)})
    return out


def joint_list(eh, ea, j=None, floor=J_FLOOR):
    """The joint as [[home, away, p], ...] for cells of at least `floor`, renormalised."""
    j = j or joint(eh, ea)
    cells = [(h, a, p) for (h, a), p in sorted(j.items()) if p >= floor]
    s = sum(p for _, _, p in cells)
    return [[h, a, round(p / s, 4)] for h, a, p in cells]


# ---- keys beyond the stored ones: "u<line>" total under, "hu<line>"/"au<line>" team under
def prob(table, key):
    """Chance for any key the page can build, or None if the line isn't priced."""
    if key in table:
        return table[key]
    if key.startswith("u") and "o" + key[1:] in table:
        return round(1 - table["o" + key[1:]], 3)
    if key[:2] in ("hu", "au"):
        try:
            n = int(float(key[2:]) + 0.5)
        except ValueError:
            return None
        up = f"{key[0]}{n}+"
        return round(1 - table[up], 3) if up in table else None
    return None


def safer(key):
    """The next safer line on the same match, or None at the edge of what's priced."""
    if key in ("hm", "am"):
        return None                   # accas.step_down moves most-corners to the side's N+ where allowed
    if key == "draw":
        return None
    if key[:2] in ("hu", "au"):
        L = float(key[2:]) + 1
        return f"{key[:2]}{L}" if L <= TEAM_U[-1] else None
    if key[0] == "u":
        L = float(key[1:]) + 1
        return f"u{L}" if L <= TOTALS[-1] else None
    if key[0] == "o":
        L = float(key[1:]) - 1
        return f"o{L}" if L >= TOTALS[0] else None
    if key[0] == "b":
        n = int(key[1:-1]) - 1
        return f"b{n}+" if n >= BOTH_N[0] else None
    if key[0] in "ha" and key.endswith("+") and key[1].isdigit():
        n = int(key[1:-1]) - 1
        return f"{key[0]}{n}+" if n >= TEAM_N[0] else None
    return None                       # handicap lines (h+1.5...) are never stepped to: Sky Bet's line is its own


def favourite(fixture):
    """'h' or 'a': the side expected to take more corners (home on a tie)."""
    return "h" if fixture["eh"] >= fixture["ea"] else "a"


def bar_for(key, fixture):
    """The banker bar (accas.BANKER_BAR) for this kind of leg, DEFAULT_BAR for kinds without one."""
    fav = favourite(fixture)
    if key[:2] in ("hu", "au", "hm", "am") or key[0] in "bd":
        return DEFAULT_BAR
    if key[0] == "u":
        return BANKER_BAR["under13.5"] if float(key[1:]) >= 13.5 else BANKER_BAR["under12.5"]
    if key[0] == "o":
        return BANKER_BAR["over7.5"]
    if key[0] in "ha" and key[1:2] in ("+", "-"):
        L = float(key[1:])
        if key[0] != fav or L < 0.5:
            return DEFAULT_BAR
        return BANKER_BAR["fav+0.5" if L < 1 else "fav+1.5" if L < 2 else "fav+2.5"]
    if key[0] in "ha" and key.endswith("+"):
        if key[0] == fav:
            return BANKER_BAR["fav4+"]
        return BANKER_BAR["away3+"] if key[0] == "a" else DEFAULT_BAR
    return DEFAULT_BAR
