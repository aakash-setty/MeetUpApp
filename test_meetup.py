"""Run with: python -m pytest test_meetup.py   (no network needed)"""
from datetime import datetime, timedelta

import pytz

import amion_peds
import schedule

E = pytz.timezone("US/Eastern")


def at(day, hour, minute=0):
    return E.localize(datetime(2027, 1, day, 0, 0)) + timedelta(hours=hour, minutes=minute)


def shift(title, start, end, person="A", source="qgenda", all_day=False):
    return {"person": person, "title": title, "start": start, "end": end, "all_day": all_day, "source": source}


SCAN = {"title": "Flor Scan", "start": at(12, 11), "end": at(12, 14), "kind": "scan", "tentative": False}


def test_scan_before_shift():
    o = schedule.scan_option(SCAN, [shift("Eve 1p-9p [X EM28]", at(12, 13), at(12, 21))])
    assert o["status"] == "adjacent" and o["adjacent"][0]["kind"] == "before"
    assert o["free"] == [(at(12, 11), at(12, 13))]
    assert o["label"].startswith("Before 1p shift")


def test_scan_after_shift():
    o = schedule.scan_option(SCAN, [shift("Day 6a-11:30a", at(12, 6), at(12, 11, 30))])
    assert o["status"] == "adjacent" and o["adjacent"][0]["kind"] == "after"
    assert o["free"] == [(at(12, 11, 30), at(12, 14))]


def test_scan_one_hour_gap_is_not_next_to_shift_until_widened():
    s = [shift("Eve 3p-11p", at(12, 15), at(12, 23))]
    o = schedule.scan_option(SCAN, s, adj_hours=1)
    assert o["status"] == "free" and "3p shift after" in o["label"]
    assert schedule.scan_option(SCAN, s, adj_hours=2)["status"] == "adjacent"


def test_scan_while_working():
    o = schedule.scan_option(SCAN, [shift("Day 7a-3p [X EM28]", at(12, 7), at(12, 15))])
    assert o["status"] == "working" and o["label"] == "Working Day 7a-3p"


def test_scan_after_overnight():
    s = [shift("Ngt 9p-7a", at(11, 21), at(12, 7))]
    assert schedule.scan_option(SCAN, s)["status"] == "free"
    assert "off shift at 7a" in schedule.scan_option(SCAN, s)["label"]


def test_back_to_back_shifts_count_as_one_stretch():
    s = [shift("A 3a-7a", at(12, 3), at(12, 7)), shift("B 7a-11a", at(12, 7), at(12, 11))]
    o = schedule.scan_option(SCAN, s)
    assert o["status"] == "adjacent" and o["adjacent"][0]["shift"] == "B 7a-11a"


def test_split_by_day_and_hours():
    parts = [(d.isoformat(), sh, eh) for d, sh, eh, _, _ in schedule.split_by_day(at(11, 21), at(12, 7))]
    assert parts == [("2027-01-11", 21.0, 24.0), ("2027-01-12", 0.0, 7.0)]
    assert schedule.fmt_hour(13.5) == "1:30p" and schedule.fmt_hour(0) == "12a" and schedule.fmt_hour(12) == "12p"


def test_interval_math():
    busy = schedule.merge([(3, 5), (1, 2), (4, 8)])
    assert busy == [(1, 2), (3, 8)]
    assert schedule.subtract(0, 10, busy) == [(0, 1), (2, 3), (8, 10)]
    assert schedule.intersect([(0, 5)], [(3, 9)]) == [(3, 5)]


def _data(shifts, us):
    return {"shifts": shifts, "errors": [], "peds": {}, "us": {"source": "snapshot", "as_of": "x", "events": us}, "fetched_at": at(1, 8)}


def test_sonogames_windows_soft_and_unposted(monkeypatch):
    monkeypatch.setattr(schedule, "SONOGAMES", {"core": ["A", "B"], "alternates": ["C"]})
    monkeypatch.setattr(schedule, "PEOPLE", ["A", "B", "C"])
    shifts = [
        shift("Day 7a-3p", at(5, 7), at(5, 15), "A"),
        shift("Eve 5p-11p", at(5, 17), at(5, 23), "B"),
        shift("Sick Call 1", at(6, 7), at(7, 7), "A"),            # does not block
        shift("JMH Res Conference", at(6, 0), at(7, 0), "B", all_day=True),  # does not block
        shift("Day 7a-3p", at(8, 7), at(8, 15), "A"),
        shift("Day 7a-3p", at(20, 7), at(20, 15), "B"),
        shift("Day 7a-3p", at(5, 7), at(5, 15), "C"),
        shift("Day 7a-3p", at(20, 7), at(20, 15), "C"),
    ]
    out = schedule.build_sonogames(_data(shifts, [dict(SCAN)]), now=at(4, 9))
    by_date = {}
    for w in out["windows"]:
        by_date.setdefault(w["date"], []).append(w["time"])
    assert by_date["2027-01-05"] == ["3p\u20135p"]      # between A's day shift and B's evening
    assert by_date["2027-01-06"] == ["7a\u201310p"]     # sick call and conference ignored
    assert "2027-01-09" not in by_date                  # A's schedule ends Jan 8: unknown, not free
    assert out["covered_to"]["A"] == "2027-01-08"
    jan5 = next(w for w in out["windows"] if w["date"] == "2027-01-05")
    assert jan5["alternates_free"] == ["C"]
    scan = out["scans"][0]
    assert [p["status"] for p in scan["people"]] == ["unknown", "free", "free"]


def test_us_calendar_ics_repeats_and_cancellations():
    ics = "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0",
        "BEGIN:VEVENT", "UID:w1", "DTSTART;TZID=America/New_York:20270104T110000", "DTEND;TZID=America/New_York:20270104T140000",
        "RRULE:FREQ=WEEKLY;COUNT=4", "EXDATE;TZID=America/New_York:20270111T110000", "SUMMARY:Scan with Walsh", "END:VEVENT",
        "BEGIN:VEVENT", "UID:w1", "RECURRENCE-ID;TZID=America/New_York:20270118T110000", "DTSTART;TZID=America/New_York:20270118T130000",
        "DTEND;TZID=America/New_York:20270118T150000", "SUMMARY:Scan with Walsh (moved)", "END:VEVENT",
        "BEGIN:VEVENT", "UID:c1", "DTSTART:20270106T170000Z", "DTEND:20270106T180000Z", "STATUS:CANCELLED", "SUMMARY:Pyle scan", "END:VEVENT",
        "BEGIN:VEVENT", "UID:a1", "DTSTART;VALUE=DATE:20270104", "DTEND;VALUE=DATE:20270116", "SUMMARY:Rotator (scan block)", "END:VEVENT",
        "BEGIN:VEVENT", "UID:s1", "DTSTART:20270310T130000Z", "DTEND:20270310T180000Z", "SUMMARY:Jackson Sonogames", "END:VEVENT",
        "END:VCALENDAR", ""])
    ev = schedule.parse_us_ics(ics, at(1, 0), at(1, 0) + timedelta(days=120))
    got = [(e["title"], e["start"].strftime("%m-%d %H:%M"), e["kind"]) for e in ev]
    assert got == [
        ("Scan with Walsh", "01-04 11:00", "scan"),
        ("Scan with Walsh (moved)", "01-18 13:00", "scan"),
        ("Scan with Walsh", "01-25 11:00", "scan"),
        ("Jackson Sonogames", "03-10 08:00", "sonogames"),
    ]


def test_amion_labels_and_names():
    assert amion_peds.parse_label_times("ER* 9p-7a") == (1260, 420)
    assert amion_peds.parse_label_times("ER* 3PM - 11PM") == (900, 1380)
    assert amion_peds.parse_label_times("Red Senior PGY-3") is None
    assert amion_peds.is_er_row_label("ER-1 Weekend 8p-8a") and not amion_peds.is_er_row_label("Blue Senior")
    assert amion_peds.parse_em_name("ER 3 - Garza Cantu") == ("ER", 3, "Garza Cantu")
    assert amion_peds.parse_em_name("MP1 - Chang") is None
    assert amion_peds.parse_range("All shifts, 12/7 to 1/10, 2027") == ("2026-12-07", "2027-01-10")


def test_amion_matching_overnight_and_duplicates():
    entries = [{"date": "2027-01-05", "label": "ER* 9p-7a", "name": "ED 2 - Setty"},
               {"date": "2027-01-06", "label": "ER* 7a-3p", "name": "ED 2 - Setty"},
               {"date": "2027-01-06", "label": "ER* 7a-3p", "name": "ED 1 - Nobody"},
               {"date": "2027-01-06", "label": "ER* 7a-3p", "name": "MP1 - Chang"}]
    last = amion_peds.last_names_from_qgenda([{"person": "Akku", "title": "Z1 Day 7a-3p [Setty EM28]"}])
    got = amion_peds.to_app_shifts(entries, last)
    assert got["unmatched"] == ["ED 1 - Nobody"]
    night = got["shifts"][0]
    assert night["title"] == "Peds ER 9p-7a [Setty ED2]" and night["end"] - night["start"] == timedelta(hours=10)
    assert night["end"].date().isoformat() == "2027-01-06"
    q = [shift("Peds D 7a-3p [Setty EM28]", got["shifts"][1]["start"], got["shifts"][1]["end"], "Akku")]
    kept, conflicts = amion_peds.reconcile(got["shifts"], q)
    assert len(kept) == 1 and not conflicts   # the day shift QGenda already lists is dropped


def test_us_calendar_from_apps_script_link(monkeypatch):
    class R:
        def raise_for_status(self): pass
        def json(self): return {"as_of": "x", "events": [
            {"title": "Flor Scan", "start": "2027-01-12T16:30:00.000Z", "end": "2027-01-12T19:30:00.000Z"},
            {"title": "SCUF BoD meeting", "start": "2027-01-11T17:00:00.000Z", "end": "2027-01-11T19:00:00.000Z"}]}
    monkeypatch.setenv("US_CALENDAR_JSON_URL", "https://script.test/exec?key=k")
    monkeypatch.delenv("US_CALENDAR_ICS_URL", raising=False)
    monkeypatch.setattr(schedule.requests, "get", lambda url, **kw: R())
    got = schedule.fetch_us_calendar(at(4, 9))
    assert got["source"] == "live" and got["error"] is None
    assert [(e["title"], e["kind"], e["start"].strftime("%H:%M")) for e in got["events"]] == [
        ("SCUF BoD meeting", "other", "12:00"), ("Flor Scan", "scan", "11:30")]

    def boom(url, **kw):
        raise RuntimeError("down")
    monkeypatch.setattr(schedule.requests, "get", boom)
    got = schedule.fetch_us_calendar(at(4, 9))
    assert got["source"] == "snapshot" and "script.test" not in got["error"]


def test_trauma_and_holy_cross_shifts_are_not_next_to_a_scan():
    cases = [("DayTr 1p-9p [X EM28]", "Trauma"), ("TrSenior 1p-11p [X EM28]", "Trauma"), ("Eve1 1p-9p [X EM28]", "Holy Cross"),
             ("PODB1 1p-9p [X EM28]", "Holy Cross"), ("B Side 1p-9p [X EM28]", "Holy Cross"), ("Night2 1p-9p [X EM28]", "Holy Cross")]
    for title, site in cases:
        assert schedule.shift_site(title) == site, title
        o = schedule.scan_option(SCAN, [shift(title, at(12, 13), at(12, 21))])
        assert o["status"] == "free" and o["adjacent"] == [], title
        assert o["label"] == f"Free 11a\u20131p \u00b7 1p {site} shift after", o["label"]
    for title in ["Z1 Eve 1 1p-9p [X EM28]", "Z2 Day 2/3 9a-6p [X EM28]", "Peds ER 12p-10p [X ED2]", "Peds D 7a-3p [X EM28]", "UMH ICU 2 7a-7p"]:
        assert schedule.shift_site(title) is None, title
    after = schedule.scan_option(SCAN, [shift("Day1 6a-11a [X EM28]", at(12, 6), at(12, 11))])
    assert after["status"] == "free" and "off Holy Cross shift at 11a" in after["label"]
    # A Jackson shift straight after a Holy Cross one: the stretch ends at Jackson, so "after" counts.
    mixed = schedule.scan_option(SCAN, [shift("Day1 3a-7a", at(12, 3), at(12, 7)), shift("Z1 Day 7a-11a", at(12, 7), at(12, 11))])
    assert mixed["status"] == "adjacent"
