# MeetUpUS

Flask site that shows everyone's shifts side by side and highlights shared free time.

## Pages

- `/` All Shifts. Checkboxes per person, a week picker, and group buttons (Brickell, SonoGames).
  `/?group=Brickell` opens with that group already selected.
- `/sonogames` Ultrasound SonoGames Meet Up. Scanning shifts the team can join, and practice windows.

## Where the data comes from

| Source | What | Config |
| --- | --- | --- |
| QGenda iCal feeds | Each person's shifts | `calendars.json` |
| Amion (UM peds) | Peds ER shifts for EM residents | `AMION_PEDS_LOGIN` (default `umipe`, `off` disables) |
| Ultrasound department Google Calendar | Scanning shifts | `US_CALENDAR_ICS_URL` or `US_CALENDAR_JSON_URL`, else `us_calendar_snapshot.json` |

Data is fetched on the first page load and reused for `CACHE_MINUTES` (default 15).
If one source fails, the rest still load and the page names what is missing.

### Peds ER (Amion)

Same source and rules as the trading app (`amion_peds.py` is a port of its `amion-peds.mjs`).
Only rows whose label starts with `ER` and has a time range are read. Only names written as
`ED 2 - Setty` or `ER 3 - Garza Cantu` are EM residents. Each is matched to a person by the
last name in their QGenda titles (`[Setty EM28]`). If someone's QGenda titles lack that, add
`"lastName": "..."` to their entry in `calendars.json`. A peds shift that QGenda already lists
at the same times is not added twice.

### Ultrasound calendar

The calendar is private, so the server cannot read it from the embed link. To make the
SonoGames tab live:

1. In Google Calendar open Settings, pick "JMH Ultrasound Scanning" on the left, and scroll to
   "Integrate calendar".
2. Copy "Secret address in iCal format". If that field is hidden, your access level does not
   include it and the calendar owner has to copy it for you.
3. In Vercel (Project > Settings > Environment Variables) add `US_CALENDAR_ICS_URL` with that address. Treat it like
   a password. Do not put it in the code.

If you cannot get the secret address, use an Apps Script link instead:

1. Signed in to the Google account that can see the calendar, open https://script.google.com and
   make a new project. Paste the code below and replace `KEY` with a long random string.
2. Deploy > New deployment > type "Web app". Execute as "Me". Who has access "Anyone".
   Approve the calendar permission when Google asks.
3. Copy the web app URL, add `?key=YOUR_KEY` to the end, and set that as `US_CALENDAR_JSON_URL`
   in Vercel (Project > Settings > Environment Variables), then redeploy. Treat it like a password.

```js
const CALENDAR_ID = 'dpissp0a247ae86h4g5i12aeao@group.calendar.google.com';
const KEY = 'replace-with-a-long-random-string';

function doGet(e) {
  const json = (o) => ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
  if (!e || !e.parameter || e.parameter.key !== KEY) return json({ error: 'forbidden' });
  const now = new Date();
  const start = new Date(now.getTime() - 7 * 86400000);
  const end = new Date(now.getTime() + 200 * 86400000);
  const events = CalendarApp.getCalendarById(CALENDAR_ID).getEvents(start, end)
    .filter((ev) => !ev.isAllDayEvent())
    .map((ev) => ({ title: ev.getTitle(), start: ev.getStartTime().toISOString(), end: ev.getEndTime().toISOString() }));
  return json({ calendar: 'JMH Ultrasound Scanning', as_of: now.toISOString(), events: events });
}
```

Until one of these is set the tab uses `us_calendar_snapshot.json`, a copy of the timed events taken on the
date in its `as_of` field, and says so on the page.

A scanning shift is any timed event whose title contains "scan". All-day entries (rotation
rosters) are ignored.

## Groups

`groups.json` uses the names from `calendars.json`:

```json
{
  "groups": { "Brickell": ["Gare-bear", "Gabby", "Davey", "JoeBro", "Akku"] },
  "sonogames": { "core": ["Jenna", "Davey", "Akku"], "alternates": ["Gabby"] }
}
```

Every entry under `groups` becomes a button on the All Shifts page. Alternates on the SonoGames
tab are shown but never required for a practice window.

## SonoGames tab rules

- Next to a shift: the scan is running at some point in the hour before the person's shift
  starts or the hour after it ends (the page can widen this to 2 or 3 hours).
- Trauma shifts (DayTr, NgtTr, TrSenior) and Holy Cross shifts (Day/Eve/Night 1-3, PODB, B Side,
  Eve/Ngt A-C) never count as next to a shift, because of location. The person still shows as free.
  The title rules are `TRAUMA_RE` and `HCH_RE` in `schedule.py`.
- Sick call and all-day QGenda entries (conference, EMS) do not block a window.
- A person's QGenda feed ends on some date. After that date they show as "not posted", never as free.

## Run and test

```
pip install -r requirements.txt
python app.py            # http://localhost:5001
python -m pytest test_meetup.py
```
