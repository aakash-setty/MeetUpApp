"""HTML for the Ultrasound SonoGames Meet Up tab. All schedule logic lives in schedule.py."""

SONOGAMES_HTML = '''
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Ultrasound SonoGames Meet Up</title>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&family=Poppins:wght@700&display=swap" rel="stylesheet">
  <style>
    :root { --bg:#fff0f6; --fg:#333; --muted:#777; --accent:#e91e63; --shift:#ff5722; --peds:#5c6bc0; --free:#4caf50; --scan:#7b1fa2; --card:#fff; --line:#f3c6d8; --today-bg:rgba(233,30,99,0.1); --font-body:'Inter',sans-serif; --font-heading:'Poppins',sans-serif; --row-height:30px; --font-small:0.75em; }
    * { box-sizing:border-box; }
    body { margin:0; background:var(--bg); color:var(--fg); font-family:var(--font-body); }
    header { background:#fff; padding:1rem; box-shadow:0 2px 4px rgba(0,0,0,0.1); }
    nav.tabs { display:flex; gap:0.5rem; margin-bottom:0.75rem; flex-wrap:wrap; }
    nav.tabs a { padding:0.35em 0.9em; border-radius:999px; text-decoration:none; font-weight:600; font-size:0.9em; color:var(--accent); border:1px solid var(--accent); }
    nav.tabs a.active { background:var(--accent); color:#fff; }
    h1 { font-family:var(--font-heading); color:var(--accent); margin:0 0 0.25rem; font-size:1.6rem; }
    h2 { font-family:var(--font-heading); color:var(--accent); margin:1.75rem 0 0.25rem; font-size:1.2rem; }
    .sub { margin:0; font-size:0.9rem; }
    .hint { color:var(--muted); font-size:0.85rem; margin:0 0 0.75rem; max-width:70ch; }
    main { padding:0 1rem 3rem; max-width:1100px; margin:0 auto; }
    .controls { display:flex; flex-wrap:wrap; gap:0.5rem 1.25rem; align-items:center; margin-top:0.75rem; font-size:0.9rem; }
    .controls label { font-weight:600; white-space:nowrap; }
    .controls select { font:inherit; padding:0.15em 0.3em; }
    .banner { background:#fff8e1; border:1px solid #ffe082; border-radius:8px; padding:0.6rem 0.8rem; font-size:0.85rem; margin-top:1rem; }
    .banner.err { background:#ffebee; border-color:#ef9a9a; }
    .event { display:inline-block; background:var(--scan); color:#fff; border-radius:999px; padding:0.2em 0.8em; font-size:0.85rem; font-weight:600; margin-top:0.5rem; }

    .cal { display:grid; grid-template-columns:repeat(7, minmax(0, 1fr)); gap:4px; }
    .cal-head { font-size:0.75rem; font-weight:600; color:var(--muted); text-align:center; padding:0.2rem 0; }
    .cell { background:var(--card); border:1px solid var(--line); border-radius:6px; min-height:86px; padding:0.25rem 0.3rem; font-size:0.78rem; }
    .cell.past { opacity:0.45; }
    .cell.today { box-shadow:inset 0 0 0 2px var(--accent); }
    .cell.has-adj { background:#fff3e0; border-color:#fb8c00; }
    .cell-date { font-size:0.72rem; color:var(--muted); font-weight:600; }
    .cell-date b { color:var(--accent); }
    .cell-date .full { display:none; }
    .slot { margin-top:0.2rem; padding-top:0.2rem; }
    .slot + .slot { border-top:1px dashed var(--line); }
    .slot.dim { opacity:0.35; }
    .slot-time { font-weight:600; color:var(--scan); white-space:nowrap; }
    .slot-title { display:block; color:var(--muted); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
    .slot.tent .slot-time::after { content:" ?"; color:var(--muted); }
    .adj { display:block; margin-top:0.2rem; background:#fb8c00; color:#fff; border-radius:5px; padding:0.2rem 0.35rem; font-weight:600; line-height:1.2; }
    .adj small { display:block; font-weight:400; font-size:0.92em; }
    .dots { display:flex; flex-wrap:wrap; gap:3px; margin-top:0.25rem; }
    .dot { width:1.5em; height:1.5em; border-radius:50%; display:inline-flex; align-items:center; justify-content:center; font-size:0.72rem; font-weight:600; cursor:default; }
    .dot.free { background:var(--free); color:#fff; }
    .dot.working { background:#eee; color:#aaa; text-decoration:line-through; }
    .dot.unknown { background:#fff; color:#aaa; border:1px dashed #bbb; }
    .dot.alt { outline:2px dotted #888; outline-offset:1px; }
    .tip { position:relative; }
    .tip:hover::after, .tip:focus::after { content:attr(data-tip); position:absolute; left:50%; bottom:calc(100% + 6px); transform:translateX(-50%); background:#333; color:#fff; font-size:0.75rem; font-weight:400; line-height:1.3; padding:0.3rem 0.5rem; border-radius:5px; width:max-content; max-width:220px; white-space:normal; text-align:left; text-decoration:none; z-index:20; pointer-events:none; }
    .tip:focus { outline:2px solid var(--accent); outline-offset:1px; }
    .cal-key { font-size:0.8rem; margin:0.5rem 0; display:flex; flex-wrap:wrap; gap:0.3rem 1rem; align-items:center; }
    .cal-key .adj { display:inline-block; margin:0; }
    @media (max-width:700px) {
      .cal { grid-template-columns:1fr; }
      .cal-head, .cell.empty { display:none; }
      .cell { min-height:0; font-size:0.85rem; }
      .cell-date .short { display:none; }
      .cell-date .full { display:inline; }
    }

    .win-list { display:flex; flex-wrap:wrap; gap:0.4rem; margin:0.5rem 0 1rem; padding:0; list-style:none; }
    .win-list li { background:#e8f5e9; border:1px solid #a5d6a7; border-radius:6px; padding:0.3rem 0.6rem; font-size:0.85rem; }
    .win-list li small { color:var(--muted); }

    .day-header { font-family:var(--font-heading); color:var(--accent); margin:1.2rem 0 0.9rem; }
    .day-header small { font-family:var(--font-body); font-weight:400; color:var(--muted); font-size:0.75em; margin-left:0.5em; }
    .row { display:flex; align-items:center; min-height:var(--row-height); margin-bottom:0.35rem; }
    .row.today { background:var(--today-bg); }
    .label { width:120px; flex:none; margin-right:0.6rem; font-size:0.85rem; font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
    .label small { display:block; font-weight:400; color:var(--muted); font-size:0.8em; overflow:hidden; text-overflow:ellipsis; }
    .timeline { position:relative; flex:1; height:var(--row-height); background:#f3f3f3; border-radius:4px;
      background-image:repeating-linear-gradient(to right, transparent, transparent calc(100%/24 - 1px), rgba(0,0,0,0.1) calc(100%/24 - 1px), rgba(0,0,0,0.1) calc(100%/24)); }
    .timeline.unposted { background:repeating-linear-gradient(45deg, #f3f3f3, #f3f3f3 6px, #e4e4e4 6px, #e4e4e4 12px); }
    .hour-label { position:absolute; top:-1.2em; font-size:var(--font-small); color:var(--accent); transform:translateX(-50%); }
    .bar { position:absolute; top:0; height:var(--row-height); border-radius:4px; display:flex; align-items:center; justify-content:center; font-size:var(--font-small); color:#fff; overflow:hidden; white-space:nowrap; padding:0 2px; }
    .bar.shift { background:var(--shift); }
    .bar.peds { background:var(--peds); }
    .bar.soft { background:repeating-linear-gradient(45deg, #ffccbc, #ffccbc 5px, #ffe0d6 5px, #ffe0d6 10px); color:#8d4a34; }
    .bar.scan { background:var(--scan); }
    .bar.sonogames { background:var(--accent); }
    .bar.free { background:var(--free); opacity:0.55; }
    .legend { font-size:0.8rem; margin:0.5rem 0; }
    .legend .sw { display:inline-block; width:0.9em; height:0.9em; border-radius:3px; vertical-align:-0.1em; margin:0 0.3em 0 0.8em; }
    footer { color:var(--muted); font-size:0.8rem; margin-top:2rem; }
    @media (max-width:600px) { .label { width:70px; } }
  </style>
</head>
<body>
  <header>
    <nav class="tabs"><a href="/">All Shifts</a><a class="active" href="/sonogames">Ultrasound SonoGames Meet Up</a><a href="/?group=SonoGames">SonoGames group on All Shifts</a></nav>
    <h1>Ultrasound SonoGames Meet Up</h1>
    <p class="sub">Team: <b>{{ core|join(", ") }}</b>{% if alternates %} · Alternate (not required): <b>{{ alternates|join(", ") }}</b>{% endif %}</p>
    <div id="event"></div>
    <div class="controls">
      <span><label for="earliest">Practice between</label> <select id="earliest"></select> and <select id="latest"></select></span>
      <span><label for="min">At least</label> <select id="min"><option value="1">1 hour</option><option value="1.5">1.5 hours</option><option value="2">2 hours</option><option value="3">3 hours</option></select></span>
      <span><label for="adj">Next to a shift means within</label> <select id="adj"><option value="1">1 hour</option><option value="2">2 hours</option><option value="3">3 hours</option></select></span>
      <span><input type="checkbox" id="onlyAdj"> <label for="onlyAdj">Only scans next to someone’s shift</label></span>
    </div>
  </header>
  <main>
    <div id="banners"></div>

    <h2>Scanning shifts you can join</h2>
    <p class="hint">From the ultrasound department calendar. Orange means the scan is running in the hour before that person’s shift starts or the hour after it ends. Trauma and Holy Cross shifts do not count, because of location. Circles are everyone else. Hover or tap a circle to see how that person is free.</p>
    <div class="cal-key"><span class="adj">Name · next to a shift</span><span><span class="dot free">A</span> free</span><span><span class="dot working">A</span> working</span><span><span class="dot unknown">A</span> schedule not posted</span><span><span class="dot free alt">G</span> alternate</span></div>
    <div id="scans">Loading schedules…</div>

    <h2>Team practice windows</h2>
    <p class="hint">Times when {{ core|join(", ") }} are all off shift. {% if alternates %}{{ alternates|join(", ") }} is noted when also free. {% endif %}Sick call and all-day entries such as conference do not block a window.</p>
    <ul class="win-list" id="windows"></ul>

    <div class="controls" style="margin-bottom:0.5rem"><span><label for="weekSelect">Week</label> <select id="weekSelect"></select></span></div>
    <div class="legend"><span class="sw" style="background:var(--free);opacity:0.55;margin-left:0"></span>All of the team free<span class="sw" style="background:var(--scan)"></span>Scanning shift<span class="sw" style="background:var(--shift)"></span>QGenda shift<span class="sw" style="background:var(--peds)"></span>Peds ER (Amion)<span class="sw" style="background:#ffccbc"></span>Sick call</div>
    <div id="week"></div>
    <footer id="footer"></footer>
  </main>
  <script>
    let data = null;
    const $ = id => document.getElementById(id);
    function esc(s) { return String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
    function hourName(h) { const hh = h % 24; return `${hh % 12 || 12}${hh >= 12 ? 'pm' : 'am'}`; }

    function fillHours(sel, from, to, chosen) {
      for (let h = from; h <= to; h++) { const o = document.createElement('option'); o.value = h; o.textContent = h === 24 ? 'midnight' : hourName(h); if (h === chosen) o.selected = true; sel.appendChild(o); }
    }

    function load() {
      const q = new URLSearchParams({ earliest: $('earliest').value, latest: $('latest').value, min: $('min').value, adj: $('adj').value });
      fetch('/sonogames.json?' + q).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(d => { data = d; render(); })
        .catch(() => { $('scans').innerHTML = '<div class="banner err">Could not load schedules. Reload to try again.</div>'; });
    }

    function render() {
      renderBanners(); renderScans(); renderWindows();
      const sel = $('weekSelect'), keep = sel.value;
      sel.innerHTML = data.weeks.map(w => `<option value="${w.key}">${esc(w.label)}</option>`).join('');
      sel.value = data.weeks.some(w => w.key === keep) ? keep : data.current_week;
      renderWeek();
    }

    function renderBanners() {
      const out = [];
      if (data.event) $('event').innerHTML = `<span class="event">${esc(data.event.title)}: ${esc(data.event.day)}, ${esc(data.event.time)} · ${data.event.days_away} days away</span>`;
      if (data.us.source === 'snapshot') out.push(`<div class="banner">Scanning shifts are from a saved copy of the ultrasound calendar dated ${esc(data.us.as_of)}. Changes made on the calendar after that date are not shown here.</div>`);
      if (data.us.source === 'none') out.push('<div class="banner err">The ultrasound calendar is not connected, so no scanning shifts are listed.</div>');
      if (data.missing_people.length) out.push(`<div class="banner err">No calendar found for: ${esc(data.missing_people.join(', '))}. Check the names in groups.json against calendars.json.</div>`);
      if (data.errors.length) out.push(`<div class="banner err">Some schedules did not load, so people may look free when they are not: ${esc(data.errors.map(e => e.source).join(', '))}.</div>`);
      $('banners').innerHTML = out.join('');
      const cov = Object.entries(data.covered_to).map(([p, d]) => `${esc(p)} through ${d || 'unknown'}`).join(' · ');
      $('footer').innerHTML = `QGenda schedules posted: ${cov}. Past that date a person shows as “not posted”, never as free.<br>Updated ${esc(data.fetched_at)} ET. Unofficial tool. Check QGenda and Amion before you count on a time.`;
    }

    function addDays(key, n) { const [y, m, d] = key.split('-').map(Number); const t = new Date(Date.UTC(y, m - 1, d + n)); return t.toISOString().slice(0, 10); }
    const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

    function slotHtml(s, only) {
      const adj = s.people.filter(p => p.status === 'adjacent');
      const rest = s.people.filter(p => p.status !== 'adjacent');
      const dim = only && !adj.length;
      const head = `${s.day}, ${s.time}. ${s.title}${s.tentative ? ' (tentative on the calendar)' : ''}${s.together ? '. Together: ' + s.together : ''}`;
      const pills = adj.map(p => {
        const parts = p.label.split(' \u00b7 ');
        return `<span class="adj tip" tabindex="0" data-tip="${esc(p.name + (p.role === 'alternate' ? ' (alternate)' : '') + ': ' + p.label)}">${esc(p.name)}<small>${esc(parts[0])}</small></span>`;
      }).join('');
      const dots = rest.map(p => `<span class="dot tip ${p.status}${p.role === 'alternate' ? ' alt' : ''}" tabindex="0" data-tip="${esc(p.name + (p.role === 'alternate' ? ' (alternate)' : '') + ': ' + p.label)}">${esc(p.name.charAt(0).toUpperCase())}</span>`).join('');
      return `<div class="slot${dim ? ' dim' : ''}${s.tentative ? ' tent' : ''}"><span class="slot-time">${esc(s.time)}</span><span class="slot-title" title="${esc(head)}">${esc(s.title)}</span>${pills}<div class="dots">${dots}</div></div>`;
    }

    function renderScans() {
      const only = $('onlyAdj').checked;
      if (!data.scans.length) { $('scans').innerHTML = '<p class="hint">No upcoming scanning shifts on the calendar.</p>'; return; }
      const byDate = {};
      data.scans.forEach(s => (byDate[s.date] = byDate[s.date] || []).push(s));
      const today = data.today;
      const lastScan = data.scans[data.scans.length - 1].date;
      let d = addDays(today, -new Date(today + 'T00:00:00Z').getUTCDay());   // the Sunday on or before today
      let html = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map(n => `<div class="cal-head">${n}</div>`).join('');
      let first = true;
      while (d <= lastScan || new Date(d + 'T00:00:00Z').getUTCDay() !== 0) {
        const [, m, day] = d.split('-').map(Number);
        const scans = byDate[d] || [];
        const cls = ['cell'];
        if (!scans.length) cls.push('empty');
        if (d < today) cls.push('past');
        if (d === today) cls.push('today');
        if (scans.some(s => s.people.some(p => p.status === 'adjacent'))) cls.push('has-adj');
        const label = (first || day === 1) ? `<b>${MONTHS[m - 1]}</b> ${day}` : `${day}`;
        const wd = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][new Date(d + 'T00:00:00Z').getUTCDay()];
        html += `<div class="${cls.join(' ')}"><div class="cell-date"><span class="short">${label}</span><span class="full">${wd} ${MONTHS[m - 1]} ${day}</span></div>${scans.map(s => slotHtml(s, only)).join('')}</div>`;
        first = false;
        d = addDays(d, 1);
      }
      $('scans').innerHTML = `<div class="cal">${html}</div>`;
    }

    function renderWindows() {
      const w = data.windows.slice(0, 12);
      $('windows').innerHTML = w.length ? w.map(x => `<li><b>${esc(x.day)}</b> ${esc(x.time)} <small>${x.hours}h${x.alternates_free.length ? ' · ' + esc(x.alternates_free.join(', ')) + ' free too' : ''}${x.scans.length ? ' · during ' + esc(x.scans[0]) : ''}</small></li>`).join('') : '<li>No shared window with these settings in the posted schedules.</li>';
    }

    function bar(seg, cls, text) {
      const left = (seg.sh / 24 * 100).toFixed(2), width = ((seg.eh - seg.sh) / 24 * 100).toFixed(2);
      return `<div class="bar ${cls}" style="left:${left}%;width:${width}%" title="${esc(text)}">${esc(text)}</div>`;
    }

    function renderWeek() {
      const wk = data.weeks.find(w => w.key === $('weekSelect').value) || data.weeks[0];
      if (!wk) { $('week').innerHTML = ''; return; }
      const hoursRow = ['6', '12', '18'].map(h => `<span class="hour-label" style="left:${h / 24 * 100}%">${h % 12 || 12}${h < 12 ? 'am' : 'pm'}</span>`).join('');
      $('week').innerHTML = wk.days.map(d => {
        const t = d.today ? ' today' : '';
        const note = d.unposted.length ? `<small>${esc(d.unposted.join(', '))}: schedule not posted yet</small>` : '';
        let html = `<div class="day-header">${esc(d.label)}${note}</div>`;
        html += `<div class="row${t}"><div class="label">Team free</div><div class="timeline">${hoursRow}${d.free.map(f => bar(f, 'free', f.time)).join('')}</div></div>`;
        html += `<div class="row${t}"><div class="label">Ultrasound</div><div class="timeline">${d.us.map(u => bar(u, u.kind, u.title)).join('')}</div></div>`;
        d.rows.forEach(r => {
          const sub = r.role === 'alternate' ? 'alternate' : '';
          const notes = [sub].concat(r.notes).filter(Boolean).join(' · ');
          html += `<div class="row${t}"><div class="label" title="${esc(notes)}">${esc(r.name)}${notes ? `<small>${esc(notes)}</small>` : ''}</div><div class="timeline${r.posted ? '' : ' unposted'}">${r.segs.map(s => bar(s, s.kind, s.title)).join('')}</div></div>`;
        });
        return html;
      }).join('');
    }

    document.addEventListener('DOMContentLoaded', () => {
      fillHours($('earliest'), 5, 12, 7); fillHours($('latest'), 15, 24, 22);
      ['earliest', 'latest', 'min', 'adj'].forEach(id => $(id).onchange = load);
      $('onlyAdj').onchange = renderScans;
      $('weekSelect').onchange = renderWeek;
      load();
    });
  </script>
</body>
</html>
'''
