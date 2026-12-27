from flask import Flask, render_template_string, jsonify, request

import schedule
from sonogames_page import SONOGAMES_HTML

app = Flask(__name__)

# === 1) Data ===
# calendars.json (QGenda feeds), the peds Amion schedule and the ultrasound calendar are
# loaded in schedule.py. Data is fetched on first use and refreshed every CACHE_MINUTES.
schedule.warm_in_background()


def _status(data):
    peds = data["peds"]
    return {
        "errors": data["errors"],
        "peds": {
            "enabled": peds.get("enabled", False),
            "ok": peds.get("ok", False),
            "count": peds.get("count", 0),
            "covered_from": peds.get("covered_from"),
            "covered_to": peds.get("covered_to"),
            "conflicts": peds.get("conflicts", []),
        },
        "fetched_at": schedule.to_eastern(data["fetched_at"]).strftime("%b %d, %I:%M %p"),
    }


@app.route("/events.json")
def get_events():
    data = schedule.get_data()
    return jsonify({"events": schedule.events_by_day(data["shifts"]), "status": _status(data)})


def _num(name, default, lo, hi):
    try:
        return max(lo, min(hi, float(request.args.get(name, default))))
    except (TypeError, ValueError):
        return default


@app.route("/sonogames.json")
def get_sonogames():
    earliest = _num("earliest", 7, 0, 23)
    latest = _num("latest", 22, 1, 24)
    if latest <= earliest:
        latest = min(24, earliest + 1)
    return jsonify(schedule.build_sonogames(
        schedule.get_data(),
        earliest=earliest,
        latest=latest,
        min_hours=_num("min", 1, 0.5, 12),
        adj_hours=_num("adj", 1, 0.5, 6),
    ))


# === 2) UI with availability highlight, select/deselect all, groups ===
INDEX_HTML = '''
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Miami Baddies Work Shifts</title>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&family=Poppins:wght@700&display=swap" rel="stylesheet">
  <style>
    :root { --bg: #fff0f6; --fg: #333; --accent: #e91e63; --shift: #ff5722; --peds: #5c6bc0; --free: #4caf50; --header-bg: #ffffff; --row-alt: #ffeef8; --today-bg: rgba(233,30,99,0.1); --font-body: 'Inter',sans-serif; --font-heading: 'Poppins',sans-serif; --row-height: 32px; --font-small: 0.75em; }
    body { margin:0; background:var(--bg); color:var(--fg); font-family:var(--font-body); }
    header { position:sticky; top:0; background:var(--header-bg); padding:1rem; display:flex; flex-wrap:wrap; align-items:center; box-shadow:0 2px 4px rgba(0,0,0,0.1); z-index:5; }
    header h1 { font-family:var(--font-heading); color:var(--accent); margin:0 2rem 0 0; }
    nav.tabs { width:100%; display:flex; gap:0.5rem; margin-bottom:0.75rem; }
    nav.tabs a { padding:0.35em 0.9em; border-radius:999px; text-decoration:none; font-weight:600; font-size:0.9em; color:var(--accent); border:1px solid var(--accent); }
    nav.tabs a.active { background:var(--accent); color:#fff; }
    .person-controls { margin-right:1rem; }
    .person-selector { display:flex; flex-wrap:wrap; align-items:center; }
    .person-selector label { margin-right:0.5rem; font-weight:600; white-space:nowrap; }
    .person-selector input { margin-right:0.25rem; }
    .person-controls button { font-size:0.9em; padding:0.25em 0.5em; border:none; background:var(--accent); color:#fff; border-radius:4px; cursor:pointer; margin-right:0.5rem; margin-top:0.25rem; }
    .person-controls button.group { background:#fff; color:var(--accent); border:1px solid var(--accent); }
    .week-selector { margin-right:2rem; }
    .label { width:150px; flex:none; margin-right:1rem; }
    #scrollArea { max-height:calc(100vh - 100px); overflow-y:auto; padding:0.5rem; }
    .day-header { font-family:var(--font-heading); color:var(--accent); margin:1rem 0 0.5rem; }
    .hour-row, .row { display:flex; align-items:center; height:var(--row-height); margin-bottom:0.5rem; }
    .hour-row .label { width:150px; }
    .hour-row .timeline, .row .timeline {
      position:relative; flex:1; height:var(--row-height); background:#f3f3f3; border-radius:4px;
      background-image:repeating-linear-gradient(
        to right, transparent, transparent calc(100%/24 - 1px), rgba(0,0,0,0.1) calc(100%/24 - 1px), rgba(0,0,0,0.1) calc(100%/24)
      );
    }
    .hour-row .hour-label { position:absolute; top:-1.2em; font-size:var(--font-small); color:var(--accent); transform:translateX(-50%); }
    .row.today { background:var(--today-bg); }
    .shift { position:absolute; top:0; height:var(--row-height); background:var(--shift); border-radius:4px; display:flex; align-items:center; justify-content:center; font-size:var(--font-small); color:#fff; overflow:hidden; white-space:nowrap; }
    .shift.peds { background:var(--peds); }
    .free-slot { position:absolute; top:0; height:var(--row-height); background:var(--free); opacity:0.4; border-radius:4px; display:flex; align-items:center; justify-content:center; font-size:var(--font-small); color:#fff; }
    .legend { font-size:0.8rem; margin-top:0.5rem; width:100%; }
    .legend .sw { display:inline-block; width:0.9em; height:0.9em; border-radius:3px; vertical-align:-0.1em; margin:0 0.3em 0 0.8em; }
    #status { color:#777; }
    #status.warn { color:#b71c1c; }
    @media (max-width:600px) { .person-selector, .person-controls, .week-selector { width:100%; } }
  </style>
</head>
<body>
  <header>
    <nav class="tabs"><a class="active" href="/">All Shifts</a><a href="/sonogames">Ultrasound SonoGames Meet Up</a></nav>
    <h1>Miami Baddies Work Shifts</h1>
    <div class="person-selector" id="personSelect"></div>
    <div class="person-controls">
      <button id="clearAll">Deselect All</button>
      <button id="selectAll">Select All</button>
      <span id="groupButtons"></span>
    </div>
    <div class="week-selector"><label for="weekSelect">Week:</label><select id="weekSelect"></select></div>
    <div style="font-size:0.9rem;"><p>🔎 Use the checkboxes to toggle team members’ shifts, or tap a group to show only that group.📆 Select the week from the dropdown.📊 Scroll down to view schedules and highlighted free windows.</p></div>
    <div class="legend"><span class="sw" style="background:var(--shift);margin-left:0"></span>QGenda shift<span class="sw" style="background:var(--peds)"></span>Peds ER (Amion)<span class="sw" style="background:var(--free);opacity:0.4"></span>Everyone selected is free <span id="status"></span></div>
  </header>
  <div id="scrollArea"><div id="contentArea"></div></div>
  <script src="https://unpkg.com/clusterize.js@0.18.1/clusterize.min.js"></script>
  <script>
    const persons = {{ people|tojson }};
    const groups = {{ groups|tojson }};
    let events = [], weekGroups = {};
    function formatKey(dt) { return `${dt.getFullYear()}-${String(dt.getMonth()+1).padStart(2,'0')}-${String(dt.getDate()).padStart(2,'0')}`; }
    const todayDateKey = formatKey(new Date());

    function getMonday(d) { const dt=new Date(d), day=dt.getDay(); return new Date(dt.setDate(dt.getDate()-day+(day===0?-6:1))); }
    function formatDate(d) { return d.toLocaleDateString(undefined,{month:'short',day:'numeric'}); }
    function formatTime(h) { const hr=Math.floor(h)%24, pm=hr>=12, hh=hr%12||12, mm=Math.round((h-Math.floor(h))*60); return `${hh}${mm?':'+String(mm).padStart(2,'0'):''}${pm?'pm':'am'}`; }
    function esc(s) { return String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
    function currentWeek() { return document.getElementById('weekSelect').value; }

    function init() {
      const personDiv = document.getElementById('personSelect');
      persons.forEach(name => {
        const lbl = document.createElement('label');
        const chk = document.createElement('input'); chk.type='checkbox'; chk.value=name; chk.checked=true;
        chk.onchange = () => renderWeek(currentWeek());
        lbl.appendChild(chk); lbl.appendChild(document.createTextNode(name));
        personDiv.appendChild(lbl);
      });
      document.getElementById('clearAll').onclick = () => {
        document.querySelectorAll('#personSelect input').forEach(chk => chk.checked = false);
        renderWeek(currentWeek());
      };
      document.getElementById('selectAll').onclick = () => {
        document.querySelectorAll('#personSelect input').forEach(chk => chk.checked = true);
        renderWeek(currentWeek());
      };
      // One button per group in groups.json. A group shows only its members.
      const groupDiv = document.getElementById('groupButtons');
      Object.keys(groups).forEach(g => {
        const btn = document.createElement('button'); btn.className = 'group'; btn.textContent = g;
        btn.title = groups[g].join(', ');
        btn.onclick = () => {
          document.querySelectorAll('#personSelect input').forEach(chk => chk.checked = groups[g].includes(chk.value));
          renderWeek(currentWeek());
        };
        groupDiv.appendChild(btn);
      });
      const wanted = new URLSearchParams(location.search).get('group');
      if (wanted && groups[wanted]) document.querySelectorAll('#personSelect input').forEach(chk => chk.checked = groups[wanted].includes(chk.value));

      fetch('/events.json').then(r=>r.json()).then(payload => {
        showStatus(payload.status);
        events = payload.events;
        events.forEach(e => {
          const [y,mo,da] = e.date.split('-').map(Number);
          const wkKey = formatKey(getMonday(new Date(y,mo-1,da)));
          (weekGroups[wkKey] = weekGroups[wkKey]||[]).push(e);
        });
        const weekKeys = Object.keys(weekGroups).sort();
        const select = document.getElementById('weekSelect');
        weekKeys.forEach(key => {
          const [y,mo,da] = key.split('-').map(Number);
          const start = new Date(y,mo-1,da);
          const opt = document.createElement('option'); opt.value = key;
          opt.textContent = `${formatDate(start)} – ${formatDate(new Date(y,mo-1,da+6))}`;
          select.appendChild(opt);
        });
        const todayWeekKey = formatKey(getMonday(new Date()));
        select.value = weekKeys.includes(todayWeekKey) ? todayWeekKey : weekKeys[0];
        select.onchange = () => renderWeek(select.value);
        window.clusterize = new Clusterize({ scrollId:'scrollArea', contentId:'contentArea', rows: [] });
        renderWeek(select.value);
      }).catch(() => { const el = document.getElementById('status'); el.className = 'warn'; el.textContent = ' · Could not load schedules. Reload to try again.'; });
    }

    function showStatus(st) {
      const el = document.getElementById('status'), bits = [];
      if (st.peds.enabled && st.peds.ok) bits.push(`Peds ER through ${st.peds.covered_to}`);
      bits.push(`updated ${st.fetched_at} ET`);
      if (st.errors.length) { el.className = 'warn'; bits.push('Missing: ' + st.errors.map(e => e.source).join(', ')); }
      el.textContent = ' · ' + bits.join(' · ');
    }

    function renderWeek(key) {
      if (!key || !window.clusterize) return;
      const checked = Array.from(document.querySelectorAll('#personSelect input:checked')).map(i=>i.value);
      const rows = [], weekEvents = weekGroups[key]||[];
      for(let i=0;i<7;i++){
        const [y,mo,da] = key.split('-').map(Number);
        const d = new Date(y,mo-1,da+i);
        const dateKey = formatKey(d);
        const isToday = dateKey === todayDateKey;
        rows.push(`<div class="day-header${isToday?' today':''}">${d.toLocaleDateString(undefined,{weekday:'long',month:'short',day:'numeric'})}</div>`);
        let busy = [];
        checked.forEach(person => {
          const rec = weekEvents.find(e=>e.person===person&&e.date===dateKey);
          if(rec) rec.segments.forEach(s => busy.push([s.sh, s.eh]));
        });
        busy.sort((a,b)=>a[0]-b[0]);
        const merged = [], free = [];
        busy.forEach(iv => {
          if(merged.length && iv[0] <= merged[merged.length-1][1]) merged[merged.length-1][1] = Math.max(merged[merged.length-1][1], iv[1]);
          else merged.push(iv);
        });
        let le = 0;
        merged.forEach(iv => { if(iv[0]-le >= 2) free.push([le, iv[0]]); le = iv[1]; });
        if(24-le >= 2) free.push([le, 24]);
        let hrhtml = `<div class="hour-row${isToday?' today':''}"><div class="label"></div><div class="timeline">`;
        ['6','12','18'].forEach(h => hrhtml += `<span class="hour-label" style="left:${h/24*100}%">${h%12||12}${h<12?'am':'pm'}</span>`);
        free.forEach(f => {
          const left = (f[0]/24*100).toFixed(2)+'%', width = ((f[1]-f[0])/24*100).toFixed(2)+'%', label=`${formatTime(f[0])} - ${formatTime(f[1])}`;
          hrhtml += `<div class="free-slot" style="left:${left};width:${width}">${label}</div>`;
        });
        hrhtml += `</div></div>`;
        rows.push(hrhtml);
        checked.forEach(person => {
          const rec = weekEvents.find(e=>e.person===person&&e.date===dateKey);
          let html = '<div class="timeline">';
          if(rec) rec.segments.forEach(s => {
            const left = (s.sh/24*100).toFixed(2)+'%', width = ((s.eh-s.sh)/24*100).toFixed(2)+'%';
            html += `<div class="shift${s.source==='amion-peds'?' peds':''}" style="left:${left};width:${width}" title="${esc(s.title)}">${esc(s.title)}</div>`;
          });
          html += '</div>';
          rows.push(`<div class="row${isToday?' today':''}"><div class="label">${esc(person)}</div>${html}</div>`);
        });
      }
      clusterize.update(rows);
    }

    document.addEventListener('DOMContentLoaded', init);
  </script>
</body>
</html>
'''


@app.route('/')
def index():
    # Only names go to the browser. The QGenda feed URLs stay on the server.
    return render_template_string(INDEX_HTML, people=schedule.PEOPLE, groups=schedule.GROUPS)


@app.route('/sonogames')
def sonogames():
    return render_template_string(SONOGAMES_HTML, core=schedule.SONOGAMES.get("core", []), alternates=schedule.SONOGAMES.get("alternates", []))


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5001, debug=True)
