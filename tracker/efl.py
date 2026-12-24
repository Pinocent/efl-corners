"""
The EFL's referee appointments.

The EFL publishes each round's officials as a news article ("Referee
appointments: 3-6 October") one to five days before the matches, earlier than
football-data's fixtures file has them. The article is also the best early
sign of a postponement: the fixture list keeps a called-off match on its old
date, but the appointments list only the matches going ahead. On 26 Sep they
listed exactly the 14 of 24 fixtures that were played.

efl.com is a Nuxt app, but its server-rendered pages carry each article's
body as a JavaScript string in window.__NUXT__, so plain HTTP is enough: the
sitemap and the news page for links to the appointment articles (the news page
stopped listing them in autumn 2026), then each article.

Every article read is saved to efl_referees.csv, so the appointments outlive
the article dropping off the site, and a refused download falls back on
them (as with the fixture list: fixturedownload.com has refused the cloud).
"""

import csv
import html
import json
import os
import re
from datetime import date, datetime, timedelta

from . import sources
from .teams import TEAMS, canon

NEWS_URL = "https://www.efl.com/news/"
SITEMAP_URL = "https://www.efl.com/sitemap.xml"
SITE = "https://www.efl.com"
FILE = "efl_referees.csv"
FIELDS = ["date", "time", "league", "home", "away", "referee", "article", "published", "partial"]
KEEP_DAYS = 400             # saved appointments older than this are dropped
RECENT_DAYS = 14            # older articles aren't fetched

_LINK = re.compile(r"/news/\d{4}/[a-z]+/\d{1,2}/referee-appointments[a-z0-9-]*/")
_MATCH = re.compile(r"^(.+?)\s+v\s+(.+?)(?:\s*\((\d{1,2})[:.](\d{2})\))?$")
_DAY = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?\s+(January|February|March|April|May|June|July|"
                  r"August|September|October|November|December)(?:\s+(\d{4}))?", re.I)
_JS_STR = r'"((?:[^"\\]|\\.)*)"'
_TIME = re.compile(r"\(\d{1,2}[:.]\d{2}\)")
_OFFICIAL = re.compile(r"^(assistants?\b|fourth\b|4th\b|var\b|avar\b)", re.I)
_REFEREE = re.compile(r"^referee\b\s*:?\s*", re.I)
_CUP = ("trophy", "cup", "play-off", "playoff")


# ------------------------------------------------------------------ reading a page

def article_links(page):
    """Referee-appointment article URLs linked from an efl.com page or listed in its sitemap."""
    return sorted({SITE + p for p in _LINK.findall(page)})


def _url_date(url):
    """The date in '/news/2026/december/21/...', else None."""
    m = re.search(r"/news/(\d{4}/[a-z]+/\d{1,2})/", url)
    try:
        return datetime.strptime(m.group(1), "%Y/%B/%d").date() if m else None
    except ValueError:
        return None


def _recent_league(url, today):
    """A league (not cup) appointments article from the last RECENT_DAYS."""
    d = _url_date(url)
    slug = url.rstrip("/").rsplit("/", 1)[-1]
    return bool(d) and d >= today - timedelta(days=RECENT_DAYS) and not any(w in slug for w in _CUP)


def _js_string(s):
    """The value of a JavaScript string literal's body."""
    s = re.sub(r"\\x([0-9a-fA-F]{2})", r"\\u00\1", s).replace("\\'", "'")
    try:
        return json.loads(f'"{s}"', strict=False)
    except ValueError:
        return s.replace("\\n", "\n").replace('\\"', '"').replace("\\/", "/")


def article_body(page):
    """
    The article's text blocks, as HTML: every `content:` string with paragraphs
    or headings in it. (The others on the page are CSS.) The order of the keys
    around it has changed before, so they aren't relied on.
    """
    blocks = (_js_string(b) for b in re.findall(r"\bcontent:" + _JS_STR, page))
    return "\n".join(b for b in blocks if re.search(r"<(p|h[1-6])\b", b, re.I))


def _meta(page, key):
    m = re.search(key + r":" + _JS_STR, page)
    return _js_string(m.group(1)) if m else ""


def _text(fragment):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def _day(text, published=""):
    """The date in a heading like 'Saturday, 3 October 2026', else None."""
    m = _DAY.search(text)
    if not m:
        return None
    pub = sources.parse_date(published[:10]) if published else None
    year = int(m.group(3)) if m.group(3) else (pub or date.today()).year
    try:
        d = datetime.strptime(f"{m.group(1)} {m.group(2)} {year}", "%d %B %Y").date()
    except ValueError:
        return None
    if not m.group(3) and pub and d < pub - timedelta(days=60):
        d = d.replace(year=year + 1)          # published in December for January
    return d


def _league(heading):
    """Board division for a competition heading; None for cups and anything else."""
    t = heading.lower()
    if any(w in t for w in _CUP):
        return None
    if "championship" in t:
        return "Championship"
    if re.search(r"\bleague (one|1)\b", t):
        return "League 1"
    if re.search(r"\bleague (two|2)\b", t):
        return "League 2"
    return None


def _title_day(title, published):
    """The date of a one-day round named only in the title ('... Boxing Day')."""
    t = title.lower().replace("-", " ")
    pub = sources.parse_date(published[:10]) if published else None
    if not pub:
        return None
    if "boxing day" in t:
        return date(pub.year, 12, 26)
    if "new year" in t and "day" in t:
        return date(pub.year + (pub.month > 6), 1, 1)
    return None


def parse(body, published="", title=""):
    """
    The league matches in an appointments article: [{date, time, league, home,
    away, referee, known, partial}]. Headings give the date and the competition,
    in either order ('Saturday, 3 October 2026' then 'Sky Bet League One', or
    'Jersey Mike's Trophy' then the dates); a heading clears those below its
    level. An article with no date headings takes its date from the title
    ('Boxing Day'). A match is 'Home v Away (15:00)' in a paragraph or heading,
    with the referee on the next line or on a following 'Referee:' line.
    `known` is False when a club name isn't one of the board's. `partial` is '1'
    when something that looks like a match couldn't be read, so the article
    can't be trusted to say what has been called off.
    """
    ctx = []                                   # [(level, kind, value)], outermost first
    found = []                                 # every match, cups included
    current, dated = None, False
    fallback = _title_day(title, published)
    for tag, inner in re.findall(r"<(h[1-6]|p|li)\b[^>]*>(.*?)</\1>", body, re.S | re.I):
        level = int(tag[1]) if tag[0] in "hH" else None
        lines = [t for t in (_text(x) for x in re.split(r"<br\s*/?>", inner, flags=re.I)) if t]
        if not lines:
            continue
        text = " ".join(lines)
        is_match = bool(_MATCH.match(lines[0]))
        if level is None and tag.lower() == "p" and "<br" not in inner.lower() and not is_match \
                and not _REFEREE.match(text) and not _OFFICIAL.match(text) \
                and re.fullmatch(r"\s*<(strong|b)\b[^>]*>.*?</\1>\s*", inner, re.S | re.I):
            level = 7                          # a bold line as a sub-heading: '<p><strong>Sky Bet League One</strong></p>'
        if level is not None and not (is_match and (_TIME.search(text) or " v " in text and level > 4)):
            d = _day(text, published)
            dated = dated or bool(d)
            ctx = [c for c in ctx if c[0] < level] + [(level, "date" if d else "comp", d or text)]
            current = None
            continue
        named = False                          # the line before was this block's match
        for i, line in enumerate(lines):
            m = _MATCH.match(line)
            if m and not _REFEREE.match(line) and not _OFFICIAL.match(line) and (i == 0 or m.group(3)):
                comp = next((v for _, k, v in reversed(ctx) if k == "comp"), "")
                current = {"m": m, "comp": comp, "referee": None,
                           "day": next((v for _, k, v in reversed(ctx) if k == "date"), None)}
                found.append(current)
                named = True
                continue
            if current and current["referee"] is None and (
                    _REFEREE.match(line) or (named and not _OFFICIAL.match(line))):
                current["referee"] = _REFEREE.sub("", line).strip()
            named = False

    out, matches, lost = [], 0, False
    for c in found:
        m, ref = c["m"], c["referee"]
        if not m.group(3) and ref is None:
            continue                           # a sentence with ' v ' in it, not a match
        matches += 1
        if any(w in c["comp"].lower() for w in _CUP):
            continue
        day = c["day"] or (None if dated else fallback)
        league = _league(c["comp"])
        if not (day and league):
            lost = True
            continue
        home, away = canon(m.group(1)), canon(m.group(2))
        ref = ref or ""
        if re.search(r"\b(tbc|tba|to be (confirmed|announced))\b", ref, re.I):
            ref = ""                           # listed, so going ahead, but no referee yet
        if ref.isupper():
            ref = ref.title()                  # 'NEIL HAIR' -> 'Neil Hair', "O'CONNOR" -> "O'Connor"
        out.append({"date": day, "time": f"{int(m.group(3)):02d}:{m.group(4)}" if m.group(3) else "",
                    "league": league, "home": home, "away": away, "referee": ref,
                    "known": home in TEAMS and away in TEAMS})
    everything = _text(re.sub(r"<br\s*/?>", " ", body))
    # each match has one kick-off time and one fourth official
    lost = lost or max(len(_TIME.findall(everything)),
                       len(re.findall(r"\bfourth official\b", everything, re.I))) > matches
    for r in out:
        r["partial"] = "1" if lost else ""
    return out


# ------------------------------------------------------------------ the saved copy

def _read(path):
    out = []
    if not path or not os.path.exists(path):
        return out
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            d = sources.parse_date(r.get("date"))
            if d and r.get("home") and r.get("away"):
                r = {k: r.get(k, "") for k in FIELDS}
                r.update(date=d, known=r["home"] in TEAMS and r["away"] in TEAMS)
                out.append(r)
    return out


def _write(path, rows):
    rows = sorted(rows, key=lambda r: (r["date"], r["league"], r["home"]))
    sources.write_csv(path, [{k: r[k] for k in FIELDS} for r in rows], FIELDS)


def get_appointments(cache=None, log=print, status=None, today=None, fetch=None):
    """
    Every appointment known: the saved ones in `cache`, updated from the league
    appointment articles of the last RECENT_DAYS that efl.com's sitemap or news
    page lists. A saved article is read again only while any of its matches is
    still to come, so a late change of referee comes through. Returns rows
    (FIELDS plus `known`, `date` a date). `status` (a dict) gets what happened,
    for the page: `status` is 'ok', 'no recent article', 'unreadable' (found
    but none could be read) or 'unavailable' (neither list could be fetched);
    `source` is 'efl.com' when 'ok', else 'saved copy'.
    """
    fetch = fetch or sources.fetch
    today = today or date.today()
    saved = _read(cache)
    done = {r["article"] for r in saved}
    finished = done - {r["article"] for r in saved if r["date"] >= today}
    st = {"source": "efl.com", "status": "ok", "articles": [], "unknown": []}
    fresh, read = [], set()
    links, reached = set(), False
    for name, url in (("sitemap", SITEMAP_URL), ("news page", NEWS_URL)):
        try:
            links.update(article_links(fetch(url)))
            reached = True
        except Exception as e:
            log(f"  ! EFL {name} unavailable ({e})")
    links = sorted((u for u in links if _recent_league(u, today)), key=lambda u: (_url_date(u), u))
    for url in links:
        if url in finished:
            continue
        try:
            page = fetch(url)
        except Exception as e:
            log(f"  ! {url}: unavailable ({e})")
            continue
        pub = _meta(page, "publishedDateTime")
        title = _meta(page, "postTitle")
        rows = parse(article_body(page), pub, title or url.rstrip("/").rsplit("/", 1)[-1])
        if not rows:
            log(f"  ! {url}: no league appointments found")
            continue
        if rows[0]["partial"]:
            log(f"  ! {url}: only partly read, so not used to spot called-off matches")
        for r in rows:
            r.update(article=url, published=pub)
        fresh += rows
        read.add(url)
        st["articles"].append({"url": url, "title": title, "published": pub, "matches": len(rows)})
    # a re-read article replaces what was saved from it
    keep = [r for r in saved if r["article"] not in read and r["date"] >= today - timedelta(days=KEEP_DAYS)]
    rows = keep + fresh
    if cache and fresh:
        _write(cache, rows)
    st["unknown"] = sorted({t for r in rows if not r["known"] and r["date"] >= today - timedelta(days=7)
                            for t in (r["home"], r["away"]) if t not in TEAMS})
    if not reached:
        st["status"] = "unavailable"
    elif not links:
        st["status"] = "no recent article"
        log(f"  ! no EFL referee appointments article in the last {RECENT_DAYS} days")
    elif not read and not finished.intersection(links):
        st["status"] = "unreadable"
    if st["status"] != "ok":
        st["source"] = "saved copy"
    if status is not None:
        status.update(st)
    return rows


# ------------------------------------------------------------------ using them

def referees(apps, today, known=()):
    """
    {(home, away): referee} for matches from three days ago to three weeks
    ahead, spelt the way the rest of the board does ('N Hair'). `known` is
    every referee name already on the board, so 'R Mcilravey' comes out as the
    'R McIlravey' football-data writes.
    """
    spelling = {k.lower(): k for k in known if k}
    out = {}
    for r in sorted(apps, key=lambda r: r["published"]):
        if today - timedelta(days=3) <= r["date"] <= today + timedelta(days=21) and r["referee"]:
            key = sources.ref_key(r["referee"])
            out[(r["home"], r["away"])] = spelling.get(key.lower(), key)
    return out


def postponed(apps, fixtures, played=()):
    """
    {(home, away, date)} for fixtures the appointments leave out. When an
    article lists a division's matches for a date, a fixture on that date in
    that division that isn't listed (on that date or within two weeks of it)
    has been called off or moved. The date is part of the key because a
    rearranged match keeps its pair of clubs. A date and division where any
    club name wasn't recognised, or whose article was only partly read, is left
    alone rather than trusted; so is one where more than twice as many
    matches would be off as are listed, which is more likely an incomplete
    article (26 Sep's real worst was 8 off, 4 listed). `fixtures`
    need date (a date or 'YYYY-MM-DD'), league, home and away.
    """
    covered, doubtful, listed = set(), set(), {}
    for r in apps:
        (covered if r["known"] and not r.get("partial") else doubtful).add((r["date"], r["league"]))
        listed.setdefault((r["home"], r["away"]), []).append(r["date"])
    off = {}                                   # (date, league) -> pairs left out
    for f in fixtures:
        d = f["date"] if isinstance(f["date"], date) else date.fromisoformat(f["date"])
        pair = (f["home"], f["away"])
        if (d, f["league"]) not in covered or (d, f["league"]) in doubtful or pair in played:
            continue
        if any(abs((x - d).days) <= 14 for x in listed.get(pair, [])):
            continue
        off.setdefault((d, f["league"]), set()).add(pair)
    out = set()
    for (d, league), pairs in off.items():
        there = {(r["home"], r["away"]) for r in apps if r["date"] == d and r["league"] == league}
        if len(pairs) <= 2 * len(there):
            out.update(pair + (d,) for pair in pairs)
    return out
