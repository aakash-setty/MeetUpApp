"""Schedule data for MeetUpUS.

Pulls three sources and turns them into one list of shifts:
  1. QGenda iCal feeds (calendars.json), one per person.
  2. The UM peds Amion schedule (Peds ER shifts for EM residents), see amion_peds.py.
  3. The ultrasound department Google Calendar (scanning shifts), for the SonoGames tab.

A shift is a dict: {person, title, start, end, all_day, source}. start/end are
timezone-aware datetimes. Everything shown to people is in US Eastern time.
"""

import json
import os
import re
import threading
import time as _time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta

import pytz
import requests
from dateutil.rrule import rrulestr
from icalendar import Calendar

import amion_peds

EASTERN = pytz.timezone("US/Eastern")
HERE = os.path.dirname(os.path.abspath(__file__))

# Peds Amion window, same as the trading app.
PEDS_LOOKBACK_DAYS = 21
PEDS_HORIZON_DAYS = 92
# Login code for the UM peds Amion ("Lo=" value). Override with AMION_PEDS_LOGIN.
# Set AMION_PEDS_LOGIN=off to turn the peds import off.
DEFAULT_PEDS_LOGIN = "umipe"

# How long fetched data is reused before the next page load refetches it.
CACHE_SECONDS = int(float(os.environ.get("CACHE_MINUTES", "15")) * 60)

# The ultrasound department calendar is private, so the server needs its
# "Secret address in iCal format" (Google Calendar > Settings > the calendar >
# Integrate calendar). Put that URL in the US_CALENDAR_ICS_URL environment variable.
# If you cannot get that address, US_CALENDAR_JSON_URL can point at an Apps Script link instead.
# Without either, the SonoGames tab falls back to us_calendar_snapshot.json.
US_SNAPSHOT_FILE = os.path.join(HERE, "us_calendar_snapshot.json")
US_LOOKBACK_DAYS = 7
US_HORIZON_DAYS = 200

# On the SonoGames tab these titles do not block a meetup. They are drawn as striped bars.
# A free person's label mentions a shift that ends or starts within this many hours of the scan.
NEARBY_HOURS = 6
SOFT_TITLE_RE = re.compile(r"sick\s*call", re.I)
SCAN_RE = re.compile(r"scan", re.I)
# Shifts at another location do not count as "next to" a scanning shift, because the person
# is not at the Jackson ED before or after them. Same title rules as the trading app.
TRAUMA_RE = re.compile(r"trauma|\bdaytr\b|\bngttr\b|\btrsenior\b", re.I)
HCH_RE = re.compile(r"^\s*(day|eve|night|ngt)\s*[123]\b|^\s*podb\s*[12]\b|\bb side\b|^\s*(eve|ngt)\s+[abc][12]\b", re.I)


def shift_site(title):
    """'Trauma' or 'Holy Cross' for shifts that are not at the Jackson ED, else None."""
    t = short_title(title)
    if re.match(r"\s*peds\b", t, re.I):
        return None
    if TRAUMA_RE.search(t):
        return "Trauma"
    if HCH_RE.search(t):
        return "Holy Cross"
    return None
SONOGAMES_RE = re.compile(r"sono\s*games", re.I)


def _load_json(name):
    with open(os.path.join(HERE, name)) as f:
        return json.load(f)


calendars = _load_json("calendars.json")
_groups_cfg = _load_json("groups.json") if os.path.exists(os.path.join(HERE, "groups.json")) else {}
GROUPS = _groups_cfg.get("groups", {})
SONOGAMES = _groups_cfg.get("sonogames", {"core": [], "alternates": []})
PEOPLE = [c["name"] for c in calendars]


# ---------------- Time helpers ----------------

def to_eastern(dt):
    if isinstance(dt, date) and not isinstance(dt, datetime):
        dt = datetime.combine(dt, time(0, 0))
    if dt.tzinfo is None:
        return EASTERN.localize(dt)
    return dt.astimezone(EASTERN)


def midnight(d):
    return EASTERN.localize(datetime.combine(d, time(0, 0)))


def split_by_day(start, end):
    """Split [start, end) at Eastern midnights. Yields (date, start_hour, end_hour, seg_start, seg_end)."""
    cur, end = to_eastern(start), to_eastern(end)
    while cur < end:
        next_mid = midnight(cur.date() + timedelta(days=1))
        seg_end = min(end, next_mid)
        sh = cur.hour + cur.minute / 60
        eh = 24.0 if seg_end == next_mid else seg_end.hour + seg_end.minute / 60
        if eh > sh:
            yield cur.date(), sh, eh, cur, seg_end
        cur = seg_end


def fmt_hour(h):
    """13.5 -> '1:30p', 0 or 24 -> '12a'."""
    total = int(round(h * 60))
    hh, mm = (total // 60) % 24, total % 60
    return f"{hh % 12 or 12}{':%02d' % mm if mm else ''}{'p' if hh >= 12 else 'a'}"


def fmt_dt(dt):
    dt = to_eastern(dt)
    return fmt_hour(dt.hour + dt.minute / 60)


def fmt_range(a, b):
    return f"{fmt_dt(a)}\u2013{fmt_dt(b)}"


def short_title(title):
    """'Z3 Eve 1 3p-11p [Setty EM28]' -> 'Z3 Eve 1 3p-11p'."""
    return re.sub(r"\s*\[[^\]]*\]\s*$", "", str(title)).strip()


def merge(intervals):
    out = []
    for s, e in sorted(intervals):
        if out and s <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return [(s, e) for s, e in out]


def subtract(a, b, busy):
    """The parts of [a, b) not covered by the merged intervals in busy."""
    out, cur = [], a
    for s, e in busy:
        if e <= cur:
            continue
        if s >= b:
            break
        if s > cur:
            out.append((cur, s))
        cur = max(cur, e)
    if cur < b:
        out.append((cur, b))
    return out


def intersect(xs, ys):
    out = []
    for a, b in xs:
        for c, d in ys:
            s, e = max(a, c), min(b, d)
            if s < e:
                out.append((s, e))
    return sorted(out)


def hours(a, b):
    return (b - a).total_seconds() / 3600


# ---------------- QGenda ----------------

def fetch_qgenda(cal):
    resp = requests.get(cal["url"], timeout=20)
    resp.raise_for_status()
    shifts = []
    for comp in Calendar.from_ical(resp.text).walk():
        if comp.name != "VEVENT" or comp.get("dtstart") is None or comp.get("dtend") is None:
            continue
        raw_start, raw_end = comp.get("dtstart").dt, comp.get("dtend").dt
        all_day = not isinstance(raw_start, datetime)
        start, end = to_eastern(raw_start), to_eastern(raw_end)
        if end <= start:
            continue
        shifts.append({
            "person": cal["name"],
            "title": str(comp.get("summary") or ""),
            "start": start,
            "end": end,
            "all_day": all_day,
            "source": "qgenda",
        })
    return shifts


# ---------------- Ultrasound department calendar ----------------

def _classify(title):
    if SONOGAMES_RE.search(title):
        return "sonogames"
    if SCAN_RE.search(title):
        return "scan"
    return "other"


def _us_event(title, start, end):
    title = str(title or "").strip()
    return {
        "title": title,
        "start": to_eastern(start),
        "end": to_eastern(end),
        "kind": _classify(title),
        "tentative": "?" in title,
    }


def parse_us_ics(text, window_start, window_end):
    """Timed events from the ultrasound calendar inside the window. Expands simple repeats."""
    cal = Calendar.from_ical(text)
    vevents = [c for c in cal.walk() if c.name == "VEVENT"]
    # A moved or edited instance of a repeating event carries RECURRENCE-ID. Skip the original instance.
    overridden = set()
    for c in vevents:
        rid = c.get("recurrence-id")
        if rid is not None:
            overridden.add((str(c.get("uid")), to_eastern(rid.dt)))

    out = []
    for c in vevents:
        if str(c.get("status") or "").upper() == "CANCELLED":
            continue
        if c.get("dtstart") is None:
            continue
        raw_start = c.get("dtstart").dt
        if not isinstance(raw_start, datetime):
            continue  # all-day entries are rotation rosters, not scanning shifts
        start = to_eastern(raw_start)
        if c.get("dtend") is not None:
            end = to_eastern(c.get("dtend").dt)
        elif c.get("duration") is not None:
            end = start + c.get("duration").dt
        else:
            end = start + timedelta(hours=1)
        length = end - start
        title = c.get("summary")

        starts = [start]
        rule = c.get("rrule")
        if rule is not None and c.get("recurrence-id") is None:
            rs = rrulestr(rule.to_ical().decode(), dtstart=start)
            starts = list(rs.between(window_start - length, window_end, inc=True))
            excluded = set()
            ex = c.get("exdate")
            for group in (ex if isinstance(ex, list) else [ex] if ex is not None else []):
                for d in group.dts:
                    excluded.add(to_eastern(d.dt))
            uid = str(c.get("uid"))
            starts = [s for s in starts if to_eastern(s) not in excluded and (uid, to_eastern(s)) not in overridden]
        for s in starts:
            s = to_eastern(s)
            if s + length > window_start and s < window_end:
                out.append(_us_event(title, s, s + length))
    out.sort(key=lambda e: e["start"])
    return out


def _iso(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def events_from_json(payload, window_start, window_end):
    """Events from {"events": [{"title", "start", "end"}]}: the snapshot file or the Apps Script link."""
    events = [_us_event(e["title"], _iso(e["start"]), _iso(e["end"])) for e in payload.get("events", [])]
    events = [e for e in events if e["end"] > window_start and e["start"] < window_end]
    events.sort(key=lambda e: e["start"])
    return events


def load_us_snapshot(window_start, window_end):
    if not os.path.exists(US_SNAPSHOT_FILE):
        return None, []
    snap = _load_json(os.path.basename(US_SNAPSHOT_FILE))
    return snap.get("as_of"), events_from_json(snap, window_start, window_end)


def fetch_us_calendar(now):
    """Returns {'source': 'live'|'snapshot'|'none', 'as_of', 'events', 'error'}."""
    ws, we = now - timedelta(days=US_LOOKBACK_DAYS), now + timedelta(days=US_HORIZON_DAYS)
    url = os.environ.get("US_CALENDAR_ICS_URL", "").strip()
    json_url = os.environ.get("US_CALENDAR_JSON_URL", "").strip()
    error = None
    if json_url and not url:
        # A Google Apps Script web app that runs as someone with access to the calendar
        # and returns its events as JSON (see README).
        try:
            resp = requests.get(json_url, timeout=30)
            resp.raise_for_status()
            payload = resp.json()
            if "events" not in payload:
                raise ValueError("no events in reply")
            return {"source": "live", "as_of": None, "events": events_from_json(payload, ws, we), "error": None}
        except Exception as e:
            # Never echo the URL: it carries a key.
            error = f"Could not read the live ultrasound calendar ({type(e).__name__})"
    if url:
        try:
            resp = requests.get(url, timeout=20)
            resp.raise_for_status()
            return {"source": "live", "as_of": None, "events": parse_us_ics(resp.text, ws, we), "error": None}
        except Exception as e:  # fall back to the snapshot, but say so
            # Never echo the URL: it is a secret address.
            error = f"Could not read the live ultrasound calendar ({type(e).__name__})"
    as_of, events = load_us_snapshot(ws, we)
    if as_of is None:
        return {"source": "none", "as_of": None, "events": [], "error": error}
    return {"source": "snapshot", "as_of": as_of, "events": events, "error": error}


# ---------------- Load everything ----------------

def _peds(now, qgenda_shifts):
    login = os.environ.get("AMION_PEDS_LOGIN", DEFAULT_PEDS_LOGIN)
    if login.lower() == "off":
        return [], {"enabled": False}
    today = to_eastern(now).date()
    grid = amion_peds.fetch_peds_grid(
        login,
        (today - timedelta(days=PEDS_LOOKBACK_DAYS)).isoformat(),
        (today + timedelta(days=PEDS_HORIZON_DAYS)).isoformat(),
    )
    # Last names: an explicit "lastName" in calendars.json wins, else QGenda's "[Setty EM28]".
    last_names = amion_peds.last_names_from_qgenda(qgenda_shifts)
    for c in calendars:
        if c.get("lastName"):
            last_names[c["name"]] = c["lastName"]
    matched = amion_peds.to_app_shifts(grid["entries"], last_names)
    kept, conflicts = amion_peds.reconcile(matched["shifts"], qgenda_shifts)
    info = {
        "enabled": True,
        "ok": True,
        "count": len(kept),
        "covered_from": grid["covered_from"],
        "covered_to": grid["covered_to"],
        "unmatched": matched["unmatched"],
        "people_without_last_name": [p for p in PEOPLE if p not in last_names],
        "conflicts": conflicts,
    }
    return kept, info


def load_all(now=None):
    now = now or datetime.now(EASTERN)
    shifts, errors = [], []

    def one(cal):
        try:
            return cal["name"], fetch_qgenda(cal), None
        except Exception as e:
            return cal["name"], [], f"{type(e).__name__}"

    with ThreadPoolExecutor(max_workers=8) as pool:
        us_future = pool.submit(fetch_us_calendar, now)
        for name, got, err in pool.map(one, calendars):
            shifts.extend(got)
            if err:
                errors.append({"source": name, "error": f"QGenda feed failed ({err})"})
        us = us_future.result()

    try:
        peds_shifts, peds = _peds(now, shifts)
        shifts.extend(peds_shifts)
    except Exception as e:
        peds = {"enabled": True, "ok": False}
        errors.append({"source": "Peds ER (Amion)", "error": str(e)[:200] or type(e).__name__})
    if us.get("error"):
        errors.append({"source": "Ultrasound calendar", "error": us["error"]})

    return {"shifts": shifts, "errors": errors, "peds": peds, "us": us, "fetched_at": now}


_cache = {"at": 0.0, "data": None}
_lock = threading.Lock()


def get_data():
    """Cached load_all(). If a refresh fails outright, keep serving the last good copy."""
    with _lock:
        if _cache["data"] is not None and _time.time() - _cache["at"] < CACHE_SECONDS:
            return _cache["data"]
        try:
            _cache["data"] = load_all()
            _cache["at"] = _time.time()
        except Exception:
            if _cache["data"] is None:
                raise
        return _cache["data"]


def warm_in_background():
    threading.Thread(target=lambda: get_data(), daemon=True).start()


# ---------------- Main page: per person, per day ----------------

def events_by_day(shifts):
    """[{person, date, segments: [{start, end, title, source, sh, eh}]}] with multi-day shifts split at midnight."""
    agg = {}
    for s in shifts:
        for d, sh, eh, seg_start, seg_end in split_by_day(s["start"], s["end"]):
            rec = agg.setdefault((s["person"], d), {"person": s["person"], "date": d.isoformat(), "segments": []})
            rec["segments"].append({
                "start": seg_start.isoformat(),
                "end": seg_end.isoformat(),
                "title": s["title"],
                "source": s["source"],
                "sh": round(sh, 4),
                "eh": round(eh, 4),
            })
    return list(agg.values())


# ---------------- SonoGames tab ----------------

def _blocking(shifts, person):
    return [s for s in shifts if s["person"] == person and not s["all_day"] and not SOFT_TITLE_RE.search(s["title"])]


def covered_to(shifts, person):
    """Last date this person's QGenda feed has a timed shift. After that their schedule is not posted yet."""
    ends = [s["end"] for s in shifts if s["person"] == person and s["source"] == "qgenda" and not s["all_day"]]
    return to_eastern(max(ends)).date() if ends else None


def scan_option(scan, person_shifts, adj_hours=1.0, min_join_hours=0.5):
    """Can this person join this scanning shift?

    status:
      'adjacent'  free for part of the scan, and the scan is running at some point in the
                  adj_hours before one of their shifts starts or after one ends
      'free'      free for at least min_join_hours of the scan, not next to a shift
                  (Trauma and Holy Cross shifts never count as next to: wrong location)
      'working'   on shift for (nearly) all of it
    """
    a, b = scan["start"], scan["end"]
    busy = merge([(s["start"], s["end"]) for s in person_shifts])
    free = [(s, e) for s, e in subtract(a, b, busy) if hours(s, e) >= min_join_hours]
    overlapping = [s for s in person_shifts if s["start"] < b and a < s["end"]]
    if not free:
        return {
            "status": "working",
            "label": "Working " + (short_title(overlapping[0]["title"]) if overlapping else ""),
            "free": [],
            "adjacent": [],
        }

    adj = timedelta(hours=adj_hours)
    adjacent = []
    blocks = []  # merged stretches of work, with the shift that starts and the shift that ends each one
    for bs, be in busy:
        inside = [s for s in person_shifts if s["start"] >= bs and s["end"] <= be]
        blocks.append((bs, be, min(inside, key=lambda s: s["start"]), max(inside, key=lambda s: s["end"])))
    for bs, be, first, last in blocks:
        for fs, fe in free:
            # the hour(s) before the shift starts: [bs - adj, bs). Trauma and Holy Cross shifts do not count.
            s, e = max(fs, bs - adj), min(fe, bs)
            if s < e and not shift_site(first["title"]):
                adjacent.append({"kind": "before", "shift": short_title(first["title"]), "shift_time": fmt_dt(bs), "join": (fs, fe)})
            # the hour(s) after the shift ends: [be, be + adj)
            s, e = max(fs, be), min(fe, be + adj)
            if s < e and not shift_site(last["title"]):
                adjacent.append({"kind": "after", "shift": short_title(last["title"]), "shift_time": fmt_dt(be), "join": (fs, fe)})

    full = len(free) == 1 and free[0] == (a, b)
    free_text = "whole time" if full else ", ".join(fmt_range(s, e) for s, e in free)
    # Nearby shifts that do not count as "next to" (too far, or at another location), for context.
    near = timedelta(hours=NEARBY_HOURS)
    context = []
    free_start, free_end = free[0][0], free[-1][1]
    before = [(be, last) for _, be, _, last in blocks if be <= free_start and free_start - be <= near]
    after = [(bs, first) for bs, _, first, _ in blocks if bs >= free_end and bs - free_end <= near]
    if before and not any(x["kind"] == "after" for x in adjacent):
        be, last = max(before, key=lambda x: x[0])
        site = shift_site(last["title"])
        context.append(f"off {site + ' ' if site else ''}shift at {fmt_dt(be)}")
    if after and not any(x["kind"] == "before" for x in adjacent):
        bs, first = min(after, key=lambda x: x[0])
        site = shift_site(first["title"])
        context.append(f"{fmt_dt(bs)} {site + ' ' if site else ''}shift after")
    tail = f" \u00b7 {', '.join(context)}" if context else ""
    if adjacent:
        parts = []
        for x in adjacent:
            if x["kind"] == "before":
                parts.append(f"before {x['shift_time']} shift")
            else:
                parts.append(f"after shift ends {x['shift_time']}")
        label = " and ".join(dict.fromkeys(parts)).capitalize() + (f" \u00b7 free {free_text}" if not full else "") + tail
        status = "adjacent"
    else:
        label = ("Free" if full else f"Free {free_text}") + tail
        status = "free"
    return {"status": status, "label": label, "free": free, "adjacent": adjacent}


def build_sonogames(data, now=None, earliest=7.0, latest=22.0, min_hours=1.0, adj_hours=1.0, weeks=10):
    """Everything the SonoGames tab shows, as plain JSON-ready data."""
    now = now or datetime.now(EASTERN)
    shifts = data["shifts"]
    core = [p for p in SONOGAMES.get("core", [])]
    alts = [p for p in SONOGAMES.get("alternates", [])]
    team = core + alts
    blocking = {p: _blocking(shifts, p) for p in team}
    busy = {p: merge([(s["start"], s["end"]) for s in blocking[p]]) for p in team}
    cover = {p: covered_to(shifts, p) for p in team}
    us_events = data["us"]["events"]

    # --- scanning shifts ---
    scans = []
    for ev in us_events:
        if ev["kind"] != "scan" or ev["end"] <= now:
            continue
        people, can = {}, []
        for p in team:
            if cover[p] is None or to_eastern(ev["start"]).date() > cover[p]:
                opt = {"status": "unknown", "label": "Schedule not posted yet", "free": [], "adjacent": []}
            else:
                opt = scan_option(ev, blocking[p], adj_hours)
            people[p] = opt
            if p in core and opt["status"] in ("free", "adjacent"):
                can.append(p)
        together = None
        if len(can) >= 2:
            common = [(ev["start"], ev["end"])]
            for p in can:
                common = intersect(common, people[p]["free"])
            common = [(s, e) for s, e in common if hours(s, e) >= 0.5]
            if common:
                together = ", ".join(fmt_range(s, e) for s, e in common)
        d = to_eastern(ev["start"])
        scans.append({
            "title": ev["title"],
            "tentative": ev["tentative"],
            "date": d.date().isoformat(),
            "day": d.strftime("%a %b ") + str(d.day),
            "time": fmt_range(ev["start"], ev["end"]),
            "core_can": can,
            "next_to_shift": [p for p in can if people[p]["status"] == "adjacent"],
            "together": together,
            "people": [{"name": p, "role": "core" if p in core else "alternate", "status": people[p]["status"], "label": people[p]["label"]} for p in team],
        })

    # --- the event itself, if it is on the calendar ---
    event = next((e for e in us_events if e["kind"] == "sonogames" and e["end"] > now), None)
    event_out = None
    if event:
        d = to_eastern(event["start"])
        event_out = {
            "title": event["title"],
            "day": d.strftime("%a %b ") + str(d.day),
            "time": fmt_range(event["start"], event["end"]),
            "days_away": (d.date() - to_eastern(now).date()).days,
        }

    # --- week by week timelines and shared free windows ---
    today = to_eastern(now).date()
    monday = today - timedelta(days=today.weekday())
    known = [c for c in cover.values() if c]
    last_day = min(monday + timedelta(days=7 * weeks - 1), max(known) if known else monday + timedelta(days=6))
    last_day = max(last_day, monday + timedelta(days=6))

    segs = {}  # (person, date) -> [segment]
    notes = {}  # (person, date) -> [all-day titles]
    for s in shifts:
        if s["person"] not in team:
            continue
        if s["all_day"]:
            d = to_eastern(s["start"]).date()
            while midnight(d) < s["end"]:
                notes.setdefault((s["person"], d), []).append(short_title(s["title"]))
                d += timedelta(days=1)
            continue
        kind = "soft" if SOFT_TITLE_RE.search(s["title"]) else ("peds" if s["source"] == "amion-peds" else "shift")
        for d, sh, eh, _, _ in split_by_day(s["start"], s["end"]):
            segs.setdefault((s["person"], d), []).append({"sh": round(sh, 4), "eh": round(eh, 4), "title": short_title(s["title"]), "kind": kind})
    us_segs = {}
    for ev in us_events:
        if ev["kind"] == "other":
            continue  # meetings, lectures and QA on Zoom are not scanning shifts
        for d, sh, eh, _, _ in split_by_day(ev["start"], ev["end"]):
            us_segs.setdefault(d, []).append({"sh": round(sh, 4), "eh": round(eh, 4), "title": ev["title"], "kind": ev["kind"]})

    weeks_out, windows = [], []
    d = monday
    while d <= last_day:
        if d.weekday() == 0:
            end = d + timedelta(days=6)
            weeks_out.append({"key": d.isoformat(), "label": f"{d.strftime('%b')} {d.day} \u2013 {end.strftime('%b')} {end.day}", "days": []})
        unposted = [p for p in core if cover[p] is None or d > cover[p]]
        free = []
        if not unposted and core:
            day_a = midnight(d) + timedelta(hours=earliest)
            day_b = midnight(d) + timedelta(hours=latest)
            common = [(day_a, day_b)]
            for p in core:
                common = intersect(common, subtract(day_a, day_b, busy[p]))
            for s, e in common:
                if s < now:  # today: start from the next half hour, not from this morning
                    n = to_eastern(now).replace(second=0, microsecond=0)
                    s = n + timedelta(minutes=(-n.minute) % 30)
                if hours(s, e) < min_hours:
                    continue
                alt_free = [p for p in alts if cover[p] and d <= cover[p] and subtract(s, e, busy[p]) == [(s, e)]]
                es, ee = to_eastern(s), to_eastern(e)
                w = {
                    "date": d.isoformat(),
                    "day": d.strftime("%a %b ") + str(d.day),
                    "sh": round(es.hour + es.minute / 60, 4),
                    "eh": round(ee.hour + ee.minute / 60, 4) or 24.0,
                    "time": fmt_range(s, e),
                    "hours": round(hours(s, e), 2),
                    "alternates_free": alt_free,
                    "scans": [ev["title"] for ev in us_events if ev["kind"] == "scan" and ev["start"] < e and s < ev["end"]],
                }
                free.append(w)
                windows.append(w)
        weeks_out[-1]["days"].append({
            "date": d.isoformat(),
            "label": d.strftime("%A, %b ") + str(d.day),
            "today": d == today,
            "unposted": unposted,
            "free": free,
            "us": sorted(us_segs.get(d, []), key=lambda x: x["sh"]),
            "rows": [{
                "name": p,
                "role": "core" if p in core else "alternate",
                "posted": bool(cover[p]) and d <= cover[p],
                "notes": notes.get((p, d), []),
                "segs": sorted(segs.get((p, d), []), key=lambda x: x["sh"]),
            } for p in team],
        })
        d += timedelta(days=1)

    return {
        "core": core,
        "alternates": alts,
        "settings": {"earliest": earliest, "latest": latest, "min_hours": min_hours, "adj_hours": adj_hours},
        "event": event_out,
        "scans": scans,
        "windows": windows,
        "weeks": weeks_out,
        "current_week": monday.isoformat(),
        "today": today.isoformat(),
        "covered_to": {p: (cover[p].isoformat() if cover[p] else None) for p in team},
        "us": {"source": data["us"]["source"], "as_of": data["us"]["as_of"]},
        "missing_people": [p for p in team if p not in PEOPLE],
        "errors": data["errors"],
        "fetched_at": to_eastern(data["fetched_at"]).strftime("%b %d, %I:%M %p").replace(" 0", " "),
    }
