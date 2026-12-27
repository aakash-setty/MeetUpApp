"""Pediatric ER shifts from the UM peds Amion schedule.

Python port of the trading app's amion-peds.mjs. Same source, same rules.

How access works (verified Dec 2026):
  1. GET  ocs?Lo=<login>   -> page whose links carry a fresh token, e.g.
                              ./ocs?File=!1a4bd2c8humi_peds&Page=Shift&Adb=1
  2. GET  that Shift link  -> "All shifts, 12/7 to 1/10, 2027" grid (one rotation)
  3. Each grid page links to its neighbours with
       <a href="./ocs?...Yjd=NNNNN..."><IMG SRC="../oci/frame_rt.gif" ... TITLE="Next rotation">
     We follow those links instead of computing Yjd ourselves.
No cookies are needed. The token in the URL is the session.

Grid layout: one <table border=1>. A header row (<TR BGCOLOR=#f6deac>) starts each
Sun-Sat week: [label col][Su][Mo]...[Sa]. Header cells hold the day number followed by
a weekday ("Mo"), a month name, or a holiday ("Thxgiving"). Data rows follow:
[<i>ER* 9p-7a</i>][7 cells]. A cell holds a name like "ED 2 - Setty", optionally followed
by a footnote marker. Out-of-range days are "&nbsp;" and empty slots are "--".
"""

import re
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta

import pytz
import requests

BASE = "https://www.amion.com/cgi-bin/"
UA = "Mozilla/5.0 (compatible; MeetUpUS/1.0; resident schedule viewer)"
EASTERN = pytz.timezone("US/Eastern")


class AmionError(Exception):
    pass


# ---------------- Small helpers ----------------

def _decode_entities(s):
    for pat, rep in (("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&#39;", "'")):
        s = re.sub(pat, rep, s, flags=re.I)
    return s


def _strip_tags(s):
    return re.sub(r"\s+", " ", _decode_entities(re.sub(r"<[^>]*>", " ", s))).strip()


def _d(s):
    return date.fromisoformat(s)


def _add_days(s, n):
    return (_d(s) + timedelta(days=n)).isoformat()


def _day_of_week(s):
    """0 = Sunday, like JavaScript's getUTCDay."""
    return (_d(s).weekday() + 1) % 7


def eastern_dt(date_str, minutes):
    """Wall-clock minutes after midnight on an Eastern calendar date -> aware datetime."""
    naive = datetime.combine(_d(date_str), datetime.min.time()) + timedelta(minutes=minutes)
    return EASTERN.localize(naive)


# ---------------- Parsing: row labels ----------------

_LABEL_RE = re.compile(
    r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m?\.?\s*[-\u2013]\s*(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m?\.?(?![a-z])",
    re.I,
)


def parse_label_times(label):
    """'ER* 9p-7a' -> (1260, 420). None when the label has no time range."""
    m = _LABEL_RE.search(label)
    if not m:
        return None
    if int(m.group(1)) > 12 or int(m.group(4)) > 12:
        return None

    def to_min(h, mm, ap):
        hh = int(h) % 12
        if ap.lower() == "p":
            hh += 12
        return hh * 60 + int(mm or 0)

    return to_min(m.group(1), m.group(2), m.group(3)), to_min(m.group(4), m.group(5), m.group(6))


def is_er_row_label(label):
    """Only ER rows are imported. Ward rows ('Red Senior PGY-3') are skipped."""
    return bool(re.match(r"\s*ER\b", label, re.I)) and parse_label_times(label) is not None


def peds_title(label):
    """'ER* 9p-7a' -> 'Peds ER 9p-7a'."""
    return "Peds " + re.sub(r"\s+", " ", label.replace("*", "")).strip()


# ---------------- Parsing: names ----------------

_EM_NAME_RE = re.compile(r"^\s*(ED|ER)\s*-?\s*([1-4])\s*-\s*(.+?)\s*$", re.I)


def parse_em_name(text):
    """'ED 2 - Setty' -> ('ED', 2, 'Setty'). Anything else (MP1 - X, peds names) -> None."""
    m = _EM_NAME_RE.match(text)
    if not m:
        return None
    return m.group(1).upper(), int(m.group(2)), m.group(3)


def norm_name(s):
    s = unicodedata.normalize("NFD", str(s))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z]", "", s.lower())


def cell_names(cell_html):
    """Cell HTML -> list of display names, with footnote markers removed."""
    h = re.sub(r"<a\b[^>]*>\s*<img[^>]*pnote[^>]*>\s*</a>", "", cell_html, flags=re.I)
    h = re.sub(r"<img[^>]*>", "", h, flags=re.I)
    h = re.sub(r"<font[^>]*font-size:\s*8px[^>]*>[^<]*</font>", "", h, flags=re.I)
    names = [_strip_tags(part) for part in re.split(r"<br\s*/?>", h, flags=re.I)]
    return [t for t in names if t and t != "--"]


# ---------------- Parsing: one grid page ----------------

def parse_range(html):
    """'All shifts, 12/7 to 1/10, 2027' -> ('2026-12-07', '2027-01-10'). The year is the end date's."""
    m = re.search(r"All shifts,\s*(\d{1,2})/(\d{1,2})\s+to\s+(\d{1,2})/(\d{1,2}),\s*(\d{4})", html, re.I)
    if not m:
        return None
    sm, sd, em, ed, ey = (int(x) for x in m.groups())
    sy = ey - 1 if sm > em else ey
    return date(sy, sm, sd).isoformat(), date(ey, em, ed).isoformat()


def _nav_link(html, gif):
    m = re.search(r'href="\./(ocs\?[^"]*)"\s*>\s*<IMG SRC="\.\./oci/' + gif + '"', html, re.I)
    return BASE + _decode_entities(m.group(1)) if m else None


def _split_cells(row_html):
    parts = re.split(r"<td\b[^>]*>", row_html, flags=re.I)[1:]
    out = []
    for c in parts:
        c = re.sub(r"</td>[\s\S]*$", "", c, flags=re.I)
        c = re.sub(r"</tr>[\s\S]*$", "", c, flags=re.I)
        out.append(c)
    return out


def parse_shift_page(html):
    """Returns {'range': (start, end), 'next', 'prev', 'entries': [{'date','label','name'}]}.

    Raises AmionError if the grid does not line up with the title's date range, so a
    layout change produces a visible error instead of shifts landing on the wrong days.
    """
    rng = parse_range(html)
    if not rng:
        raise AmionError("Amion page has no 'All shifts, M/D to M/D, YYYY' title")
    start, end = rng

    m = re.search(r"<table[^>]*border=1[^>]*>\s*<TR BGCOLOR=#f6deac>", html, re.I)
    if not m:
        raise AmionError("Amion page: shift grid not found")
    grid_end = html.find("</table>", m.start())
    grid = html[m.start(): grid_end if grid_end >= 0 else None]

    rows = re.split(r"<tr\b", grid, flags=re.I)[1:]
    entries = []
    week_dates = None
    sunday = _add_days(start, -_day_of_week(start))
    first_block = True
    last_seen = None

    for row in rows:
        is_header = bool(re.match(r"[^>]*BGCOLOR=#f6deac", row, re.I))
        cells = _split_cells(row)

        if is_header:
            if not first_block:
                sunday = _add_days(sunday, 7)
            first_block = False
            if len(cells) < 8:
                raise AmionError(f"Amion header row has {len(cells)} cells, expected 8")
            week_dates = []
            for j in range(7):
                d = _add_days(sunday, j)
                txt = _strip_tags(cells[1 + j])
                dm = re.match(r"(\d{1,2})\b", txt)
                in_range = start <= d <= end
                if dm:
                    if int(dm.group(1)) != _d(d).day:
                        raise AmionError(f"Amion header mismatch: column shows day {dm.group(1)} but expected {d}")
                    if not in_range:
                        raise AmionError(f"Amion header shows day {dm.group(1)} outside {start}..{end}")
                    last_seen = d
                elif in_range:
                    raise AmionError(f"Amion header missing day number for {d}")
                week_dates.append(d if in_range else None)
            continue

        if not week_dates or len(cells) < 8:
            continue  # separator rows (colspan=99) etc.
        label = _strip_tags(cells[0])
        if not is_er_row_label(label):
            continue
        for j in range(7):
            d = week_dates[j]
            if not d:
                continue
            for name in cell_names(cells[1 + j]):
                entries.append({"date": d, "label": label, "name": name})

    if last_seen != end:
        raise AmionError(f"Amion grid ended at {last_seen}, title says {end}")

    return {
        "range": (start, end),
        "next": _nav_link(html, r"frame_rt\.gif"),
        "prev": _nav_link(html, r"frame_left\.gif"),
        "entries": entries,
    }


# ---------------- Fetching ----------------

def _get_text(url, session=None):
    resp = (session or requests).get(url, headers={"User-Agent": UA, "Accept": "text/html"}, timeout=15)
    if resp.status_code != 200:
        raise AmionError(f"Amion HTTP {resp.status_code}")
    # Amion serves Latin-1 without declaring it. Decode explicitly so names keep their accents.
    return resp.content.decode("latin-1")


def shift_link_from_login(html):
    m = re.search(r'href="\./(ocs\?File=![^"]*?Page=Shift[^"]*)"', html, re.I)
    return BASE + _decode_entities(m.group(1)) if m else None


def fetch_peds_grid(login, from_date, to_date, get_text=_get_text, max_pages=8):
    """Fetch every rotation page that overlaps [from_date, to_date] (YYYY-MM-DD, Eastern)."""
    login_html = get_text(BASE + "ocs?Lo=" + requests.utils.quote(login, safe=""))
    shift_url = shift_link_from_login(login_html)
    if not shift_url:
        raise AmionError("Amion login page had no Shift link (login changed or schedule unpublished?)")

    first = parse_shift_page(get_text(shift_url))
    pages = [first]
    seen = {first["range"][0]}

    cur = first  # backwards, only as far as the lookback needs
    while cur["range"][0] > from_date and cur["prev"] and len(pages) < max_pages:
        p = parse_shift_page(get_text(cur["prev"]))
        if p["range"][0] in seen or p["range"][0] >= cur["range"][0]:
            break
        seen.add(p["range"][0])
        pages.append(p)
        cur = p

    cur = first  # forwards to the horizon
    while cur["range"][1] < to_date and cur["next"] and len(pages) < max_pages:
        p = parse_shift_page(get_text(cur["next"]))
        if p["range"][0] in seen or p["range"][0] <= cur["range"][0]:
            break
        seen.add(p["range"][0])
        pages.append(p)
        cur = p

    # Rotation pages overlap by a week. Merge per date, preferring the page whose own
    # range is centred on that date.
    by_date = {}
    for p in pages:
        per_date = {}
        for e in p["entries"]:
            per_date.setdefault(e["date"], []).append(e)
        s, e_ = _d(p["range"][0]), _d(p["range"][1])
        d = s
        while d <= e_:
            margin = min((d - s).days, (e_ - d).days)
            key = d.isoformat()
            if key not in by_date or margin > by_date[key][0]:
                by_date[key] = (margin, per_date.get(key, []))
            d += timedelta(days=1)

    covered = sorted(by_date)
    entries = []
    for d in covered:
        if from_date <= d <= to_date:
            entries.extend(by_date[d][1])
    return {
        "entries": entries,
        "covered_from": covered[0] if covered else None,
        "covered_to": covered[-1] if covered else None,
        "pages": len(pages),
    }


# ---------------- Matching to app people ----------------

_BRACKET_RE = re.compile(r"\[([^\]]+?)\s+EM\s*\d+\s*\]", re.I)


def last_names_from_qgenda(shifts):
    """QGenda titles end with '[Setty EM28]'. Use the most common bracket name per person."""
    counts = {}
    for s in shifts:
        m = _BRACKET_RE.search(str(s.get("title") or ""))
        if m:
            counts.setdefault(s["person"], Counter())[m.group(1).strip()] += 1
    return {person: c.most_common(1)[0][0] for person, c in counts.items()}


def to_app_shifts(entries, last_names):
    """Amion entries -> shift dicts {'person','title','start','end','source'}.

    last_names maps app person -> last name. EM residents whose last name matches nobody
    in the app are returned in 'unmatched'.
    """
    by_norm = {}
    collisions = set()
    for person, last in last_names.items():
        k = norm_name(last)
        if k in by_norm and by_norm[k] != person:
            collisions.add(k)
        by_norm[k] = person

    shifts, unmatched, seen = [], set(), set()
    for e in entries:
        em = parse_em_name(e["name"])
        if not em:
            continue  # not an EM resident (MP, FM, CHI, peds categorical...)
        program, pgy, last = em
        k = norm_name(last)
        if k in collisions:
            unmatched.add(f"{e['name']} (ambiguous last name)")
            continue
        person = by_norm.get(k)
        if not person:
            unmatched.add(e["name"])
            continue
        start_min, end_min = parse_label_times(e["label"])
        end_date = _add_days(e["date"], 1) if end_min <= start_min else e["date"]
        start = eastern_dt(e["date"], start_min)
        end = eastern_dt(end_date, end_min)
        key = (person, start, end)
        if key in seen:
            continue
        seen.add(key)
        shifts.append({
            "person": person,
            "title": f"{peds_title(e['label'])} [{last} {program}{pgy}]",
            "start": start,
            "end": end,
            "all_day": False,
            "source": "amion-peds",
        })
    return {"shifts": shifts, "unmatched": sorted(unmatched)}


def reconcile(peds_shifts, qgenda_shifts):
    """Drop Amion shifts QGenda already lists at the same times. Flag partial overlaps but keep them."""
    exact = set()
    by_person = {}
    for s in qgenda_shifts:
        if s.get("all_day"):
            continue
        exact.add((s["person"], s["start"], s["end"]))
        by_person.setdefault(s["person"], []).append(s)
    kept, conflicts = [], []
    for p in peds_shifts:
        if (p["person"], p["start"], p["end"]) in exact:
            continue
        clash = next((q for q in by_person.get(p["person"], []) if q["start"] < p["end"] and p["start"] < q["end"]), None)
        if clash:
            conflicts.append(f"{p['person']}: {p['title']} overlaps QGenda \"{clash['title']}\"")
        kept.append(p)
    return kept, conflicts
