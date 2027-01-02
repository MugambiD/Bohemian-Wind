/* Bohemian Wind: the interface. Plain JavaScript; the only library is the map (Leaflet, drawn by map.js), carried with the program.
   The frame (doc 60): a light top bar (the name, the Explore, Measure, Design and Decide menus, undo, saved, export, the
   panels, light or dark, settings), the task bar under it (the task, its pages, the level: tasks.js), a panel at the left
   (the sixteen tasks and the scenarios) and one at the right (the inspector and the workflow), both folded away until they
   are asked for, and one status line. A page with a map has one column for what is asked and what came out, and the map
   takes all the rest. The map is one map for every page: its place, its layers and what is chosen on it stay. */
(() => {
  'use strict';

  const TOKEN = document.querySelector('meta[name="bw-token"]').content;
  const PAGE = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : String(Math.random()).slice(2) + Date.now();   // this window
  const $ = (s, el = document) => el.querySelector(s);
  const main = $('#main'), rail = $('#rail'), tip = $('#tip');
  const topbar = $('#topbar'), side = $('#inspector'), shell = $('#shell'), menu = $('#menu');

  let S = null;            // state from the application
  let view = 'home';       // 'home' or a step key
  let job = null;          // the run in progress
  let logLines = [];
  let lastError = null;    // {step, steps, message, kind, log}
  let ws = 'Explore';      // the workspace in view: it follows the screen that is open
  let SEL = null;          // what is selected, on the map, in the chart, in the table and in the right panel: {kind, id}
  let menuOpen = null;     // 'export' or 'settings'
  const canvasMode = {};   // map, chart or table, per screen, as the user left it
  const DRAFT = {};        // what was typed into a field and not yet saved, per screen: kept while moving about
  const UNDO = [];         // settings as they were before each change, newest last
  const WSS = ['Explore', 'Measure', 'Design', 'Decide'];
  const WS_WHY = { Explore: 'Find a site and see what is known about it: wind, land, constraints and what is missing.',
    Measure: 'Plan a campaign, check what the mast recorded and put the measured months in proportion to the long term.',
    Design: 'Map the wind over the terrain, place turbines, estimate energy and screen the homes for noise and shadow flicker.',
    Decide: 'Set the options side by side, review each stage and write the record and the reports.' };
  const UI = (() => { let u = {}; try { u = JSON.parse(localStorage.getItem('bw-ui') || '{}') || {}; } catch (e) { u = {}; }
    const mine = u.v === 2;             // both panels start folded: what an earlier version kept of them does not count
    return { v: 2, left: mine && !!u.left, right: mine && !!u.right, work: u.work !== false, level: u.level === 'advanced' ? 'advanced' : 'guided', lw: Number(u.lw) || 0, rw: Number(u.rw) || 0, ask: u.ask !== false,
      tab: u.tab === 'guide' ? 'guide' : 'inspect', theme: ['light', 'dark'].includes(u.theme) ? u.theme : 'auto' }; })();
  const keepUI = () => { try { localStorage.setItem('bw-ui', JSON.stringify(UI)); } catch (e) { /* the choice lasts for this window only */ } };
  // light or dark: the computer's own setting unless the switch in the top bar chose one
  const DARK_Q = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  const isDark = () => UI.theme === 'dark' || (UI.theme !== 'light' && !!(DARK_Q && DARK_Q.matches));
  const applyTheme = () => { if (UI.theme === 'auto') document.documentElement.removeAttribute('data-theme'); else document.documentElement.setAttribute('data-theme', UI.theme); };
  applyTheme();

  const STEP = {
    data: { title: 'Mast data', verb: 'Check the mast data', short: 'Quality checks and statistics', photo: 'mast.jpg',
      why: 'Reads the logger files, flags the records that cannot be trusted and describes the wind that was measured.',
      empty: ['No measurements yet', 'Add a mast file to see wind speed and data quality. Choose the folder that holds the logger files, then check the mast data.'] },
    longterm: { title: 'Long-term correction', verb: 'Correct to the long term', short: 'Scale to 20 years', photo: 'land.jpg',
      why: 'Sets the measured months against 20 years of reference data, so a windy or a calm campaign is put in proportion.',
      empty: ['Not corrected yet', 'Without this step the measured period is used as it is.'] },
    map: { title: 'Wind map', verb: 'Draw the wind map', short: 'Wind across the site', photo: 'hero.jpg',
      why: 'Carries the wind from the mast across the terrain around it.',
      empty: ['No wind map yet', 'The terrain is downloaded once for the area around the mast, then the wind is computed over it.'] },
    layout: { title: 'Layout and energy', verb: 'Place turbines and estimate energy', short: 'Constraints, turbines, P50 and P90', photo: 'hero.jpg',
      why: 'Applies your exclusion zones and buffers, places turbines where the wind is best, and estimates wakes, losses and yearly energy.',
      empty: ['No layout yet', 'Add your exclusion zones and homes if you have them, choose a turbine size and a number, then place the turbines.'] },
    environment: { title: 'Noise and shadow flicker', rail: 'Noise and flicker', verb: 'Check noise and shadow flicker', short: 'Screening at homes', photo: 'land.jpg',
      why: 'Screens every home for turbine noise and for worst-case shadow flicker, against the limits you set.',
      empty: ['Not screened yet', 'This step needs a layout and the homes round the site: get the buildings from open data in Layout and energy, or give a file of your own.'] },
    pack: { title: 'Environmental and permitting evidence', verb: 'Create the evidence folder', short: 'Tables, maps and GIS files', photo: 'mast.jpg',
      why: 'Collects coordinates, maps and tables into one folder to start the conversation with authorities and consultants.',
      empty: ['Not created yet', 'The folder holds turbine coordinates with tip heights, GIS files, the constraint record, the screening tables and a summary page.'] },
  };
  const ORDER = ['data', 'longterm', 'map', 'layout', 'environment', 'pack'];
  // fetching the buildings for the layout runs like a calculation and shows on the layout's page, but is not one of its own
  STEP.buildings = { title: 'Buildings from open data', verb: 'Get buildings', short: '', photo: 'hero.jpg', why: '', empty: ['', ''] };
  STEP.desk = { title: 'Desk baseline from open data', verb: 'Ask OpenStreetMap', short: '', photo: 'land.jpg', why: '', empty: ['', ''] };       // the same, on the page of the baseline assessment
  const pageOf = k => k === 'buildings' ? 'layout' : k === 'desk' ? 'baseline' : k;
  // what a calculation, a screen or a tool is called: the program's own list knows every one of them, so no key reaches the screen
  const itemOf = k => ((S && S.app && S.app.modules) || []).flatMap(m => m.items).find(i => i.key === k);
  const stepTitle = k => k === 'compare' ? 'Model comparison' : (STEP[k] || {}).title || (itemOf(k) || {}).title || (String(k).startsWith('tool:') ? 'a tool' : 'a calculation');
  const small = t => /^[A-Z][a-z]/.test(t) ? t[0].toLowerCase() + t.slice(1) : t;       // inside a sentence; "CFD" stays as it is

  const ICON = {
    doc: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4"/><path d="M10 12h5M10 16h5"/></svg>',
    check: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="8" cy="8" r="6.5"/><path d="M5 8.2l2 2 4-4.2"/></svg>',
    warn: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 2l6.5 11.5h-13z"/><path d="M8 6.5v3.2M8 11.6v.1"/></svg>',
    cross: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="8" cy="8" r="6.5"/><path d="M5.7 5.7l4.6 4.6M10.3 5.7l-4.6 4.6"/></svg>',
    ring: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="8" cy="8" r="6.5"/></svg>',
    explore: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M15.5 8.5l-2 5-5 2 2-5z"/></svg>',
    measure: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19V5M4 19h16"/><path d="M7 15l3.5-4 3 2.5L19 7"/></svg>',
    flow: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 9h10.5a2.5 2.5 0 1 0-2.4-3.2"/><path d="M3 13h15a2.5 2.5 0 1 1-2.4 3.2"/><path d="M3 17h7"/></svg>',
    farm: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="9" r="1.4"/><path d="M12 7.6V2.5M13.2 9.7l4.4 2.6M10.8 9.7l-4.4 2.6M12 10.4V21M9 21h6"/></svg>',
    impact: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 20V11l5-4 5 4v9z"/><path d="M8 20v-5h2v5"/><path d="M17 9a4 4 0 0 1 0 6M19.5 6.5a7.5 7.5 0 0 1 0 11"/></svg>',
    compare: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3.5" y="4.5" width="7" height="15" rx="1.5"/><rect x="13.5" y="4.5" width="7" height="15" rx="1.5"/><path d="M6 9h2M6 12h2M16 9h2M16 12h2M16 15h2"/></svg>',
    undo: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 5L4 9l4 4"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/></svg>',
    out: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 15V3.5M7.5 8L12 3.5 16.5 8"/><path d="M4.5 13v5.5a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V13"/></svg>',
    gear: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/></svg>',
    panelL: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M9 4.5v15"/></svg>',
    panelR: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M15 4.5v15"/></svg>',
    map: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 4.5l-5.5 2v13l5.5-2 6 2 5.5-2v-13l-5.5 2z"/><path d="M9 4.5v13M15 6.5v13"/></svg>',
    chart: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 20h16"/><path d="M7 20v-7M12 20V6M17 20v-10"/></svg>',
    table: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M3.5 9.5h17M3.5 14.5h17M9.5 9.5v10"/></svg>',
    tools: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5"/></svg>',
    play: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M10 8.5l5.5 3.5-5.5 3.5z"/></svg>',
    mark: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 8.5h11a3 3 0 1 0-2.9-3.7"/><path d="M3 12.5h15.5a3 3 0 1 1-2.9 3.7"/><path d="M3 16.5h7"/></svg>',
    guide: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="6" cy="6" r="2"/><circle cx="6" cy="18" r="2"/><path d="M6 8v8"/><path d="M11 6h9M11 12h9M11 18h9"/></svg>',
    sun: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/></svg>',
    moon: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/></svg>',
    home: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 11l8-6.5 8 6.5"/><path d="M6 9.5V20h12V9.5"/></svg>',
    swap: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 7h12l-3.5-3.5M17 17H5l3.5 3.5"/></svg>',
    layers: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4l9 4.5-9 4.5-9-4.5z"/><path d="M3 13l9 4.5 9-4.5"/></svg>',
    cups: '<svg class="cups" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="16" cy="16" r="2.2" fill="currentColor" stroke="none"/><path d="M16 16V6.5M16 16l8.2 4.8M16 16l-8.2 4.8"/><circle cx="16" cy="4.6" r="2.8"/><circle cx="26.2" cy="22" r="2.8"/><circle cx="5.8" cy="22" r="2.8"/></svg>',
  };

  // ---------- small helpers ----------
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const ok = v => v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v));
  const num = (v, d = 1) => ok(v) ? Number(v).toLocaleString('en-GB', { minimumFractionDigits: d, maximumFractionDigits: d }) : '–';
  const km2 = v => num(v, v >= 9.995 ? 1 : 2);      // the size of the project area is written one way on every page, as in the reports
  const get = (o, path) => path.split('.').reduce((a, k) => (a == null ? a : a[k]), o);
  let laySet = null;
  const setPath = (o, path, v) => { const ks = path.split('.'); let a = o; ks.slice(0, -1).forEach(k => { a = a[k] = a[k] || {}; }); a[ks[ks.length - 1]] = v; return o; };
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  // how long a record is, in the measure that every page and report uses: months, and years from two on (climate.span_words)
  const spanOf = ([a, b]) => { const m = (Date.parse(String(b).replace(' ', 'T')) - Date.parse(String(a).replace(' ', 'T'))) / 86400000 / (365.25 / 12); return m < 24 ? `${num(m, 1)} <small>months</small>` : `${num(m / 12, 1)} <small>years</small>`; };
  const day = s => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(s || '')); return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}` : '–'; };
  const when = s => { const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}:\d{2})/.exec(String(s || '')); return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]}, ${m[4]}` : ''; };
  const monthName = s => { const m = /^(\d{4})-(\d{2})/.exec(String(s)); return m ? `${MONTHS[Number(m[2]) - 1]} ${m[1]}` : String(s); };
  const fileUrl = (rel, v) => '/files/' + TOKEN + '/' + shownId() + '/' + String(rel).split('/').map(encodeURIComponent).join('/') + (v ? '?v=' + encodeURIComponent(v) : '');
  const stepOf = key => S.project.steps.find(s => s.key === key);
  // what the run is at now, in the words of the screens
  const jobTitle = () => { const i = Math.max(0, job.steps.indexOf(job.current || job.steps[Math.min(job.done.length, job.steps.length - 1)])); return (job.titles || [])[i] || stepTitle(job.steps[i]); };
  // where a run of several calculations is: never "6 of 6", which read as the six steps of old
  const runPos = () => { const n = job.steps.length, i = Math.min(job.done.length + 1, n); return i === n ? 'the last calculation of this run' : `calculation ${i} of ${n} in this run`; };
  const compass = deg => ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW'][Math.round(((deg % 360) + 360) % 360 / 22.5) % 16];

  // the project this window shows: said with every request, so that the program never changes another one
  const shownId = () => (S && S.project && S.project.id) || '';
  async function api(path, body, wait) {
    const opt = { headers: { 'X-BW-Token': TOKEN, 'X-BW-Page': PAGE, 'X-BW-Project': shownId() } };
    if (body !== undefined) { opt.method = 'POST'; opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    let r;
    if (wait && window.AbortSignal && AbortSignal.timeout) opt.signal = AbortSignal.timeout(wait);       // a question that is asked again soon does not wait for ever
    try { r = await fetch(path, opt); } catch (e) { whoIsThere(); throw new Error('Bohemian Wind does not answer. If it has ended, start it again: this window then comes back by itself.'); }
    if (r.status === 403) whoIsThere(); else { heard = Date.now(); quietBar(); }       // refused: it may be another copy of the program by now
    const data = await r.json().catch(() => ({}));
    if (r.status === 409 && data.other_project) { otherProject(data.other_project); const e = new Error(data.error); e.other = true; throw e; }
    if (!r.ok) throw new Error(data.error || `The request failed (${r.status}).`);
    return data;
  }

  // "Stop", wherever work shows: one click, no question. Solvers, tools and the layout end at once; any other calculation
  // of a run of several finishes first, and the button says so.
  const stopWord = () => job.stopping ? 'Stopping ...' : 'Stop';
  const stopTip = () => 'Ends the run within seconds. Your last completed result stays as it is';
  const canStop = () => !!(job && job.status === 'running');
  const stopButton = (cls = '') => canStop() ? `<button class="btn stop${cls}" type="button" data-act="halt" title="${esc(stopTip())}"${job.stopping ? ' disabled' : ''}>${stopWord()}</button>` : '';
  function freshStops() {       // the run moved on, or a stop was asked for: every button says so, without drawing the page again
    document.querySelectorAll('.stop[data-act="halt"]').forEach(b => { b.hidden = !canStop(); if (canStop()) { b.textContent = stopWord(); b.title = stopTip(); b.disabled = !!job.stopping; } });
    if (canStop() && !$('#foot .stop')) renderFoot();
  }
  // No answer from the program for ten seconds during a run: the page says how to stop the run without it.
  let heard = Date.now();
  const QUIET_MS = 10000;
  function quietBar() {
    const box = $('#quiet'); if (!box || document.hidden) return;
    const on = !gone && !!(job && job.status === 'running') && Date.now() - heard > QUIET_MS;
    if (on === !box.hidden) return;
    box.hidden = !on;
    const w = S && S.app ? S.app.stop_outside : '';
    box.innerHTML = on ? `<b>Bohemian Wind has not answered for ten seconds.</b> The run may be taking all of this computer. ${esc(w)} Your last completed result stays as it is.` : '';
  }
  setInterval(quietBar, 1000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) { heard = Date.now(); whoIsThere(true); } });       // a hidden page asks seldom: its silence says nothing

  // The copy of the program behind this window. A window can outlive it. Every two seconds the window asks which copy answers at its
  // address ("/ping" tells nothing else). None: the program has ended, and the window says so in place of what was going on. Another
  // one: the program was started again, and the window loads itself anew. One that takes long to answer has not ended (quietBar).
  const COPY = document.querySelector('meta[name="bw-copy"]').content;
  const ASK_MS = 2000, AGAIN_MS = 700, HELD_MS = 5000, MISSES = 2;
  let gone = false, misses = 0, held = false, askTimer = 0, asking = false, endedRun = '';
  async function whoIsThere(now) {
    if (asking) return;
    asking = true; clearTimeout(askTimer);
    try {
      if (!now && !gone && !misses && Date.now() - heard < ASK_MS - 100) return;       // it has just answered something else
      let a = null, refused = false;
      try {
        const r = await fetch('/ping', { cache: 'no-store', ...(window.AbortSignal && AbortSignal.timeout ? { signal: AbortSignal.timeout(8000) } : {}) });
        a = await r.json();
      } catch (e) { refused = !/Timeout|Abort/.test(e.name); }
      held = !a && !refused;                                    // at full work: it is asked less often, so that the questions do not pile up
      if (a && a.app === 'bohemian-wind') {
        misses = 0;
        if (a.starting) ended(true);
        else if (a.copy !== COPY) loadAnew();
        else { heard = Date.now(); if (gone) await goOn(); }
      } else if (refused) { misses += 1; if (misses >= MISSES) ended(false); }
    } finally {
      asking = false;
      askTimer = setTimeout(whoIsThere, misses && !gone ? AGAIN_MS : held ? HELD_MS : ASK_MS);
    }
  }
  function ended(starting, words) {
    const first = !gone, box = $('#ended');
    gone = true;
    if (job && job.status === 'running') endedRun = jobTitle();
    const html = words || (starting ? '<b>Bohemian Wind is starting again.</b> This window comes back by itself in a moment.'
      : `<b>Bohemian Wind has ended.</b> ${endedRun ? `${esc(endedRun)} ended with it, unfinished; your last completed result stays as it is.` : 'What was saved stays as it is.'} Start it again, and this window comes back by itself.`);
    if (box.dataset.said !== html) { box.innerHTML = html; box.dataset.said = html; }       // said once to who listens to the page
    box.hidden = false; $('#quiet').hidden = true;
    if (first) { job = null; if (S) { freshStops(); render(true); } }       // nothing is at work any more: no card, no line and no "Stop" says so
  }
  async function goOn() {       // the same copy after all: the window goes on where it is, all of it at once
    let now;
    try { now = await api('/api/state'); } catch (e) { return; }                // it stays as it was, and asks again
    S = now; gone = false; endedRun = ''; $('#ended').hidden = true;
    job = S.job || null; logLines = []; if (job) poll(); render(true);
  }
  function loadAnew() {
    let last = 0;
    try { last = Number(sessionStorage.getItem('bw-anew')) || 0; sessionStorage.setItem('bw-anew', String(Date.now())); } catch (e) { /* the page may keep nothing: load it all the same */ }
    if (Date.now() - last < 8000) ended(false, '<b>This page is out of date.</b> Reload it.');       // it has just done so, and still is not the page of the copy that answers
    else location.reload();
  }

  // What the program found of a copy that ended in the middle of a CFD run or of a calculation, and has put in order: said once, until it is read.
  const leftCard = () => S.left && S.left.length ? `<div class="page said"><section class="card notice" role="status"><div><h2>${ICON.check}Put in order while opening</h2>${S.left.map(t => `<p class="note">${esc(t)}</p>`).join('')}</div>
      <div class="links"><button class="btn small" type="button" data-act="left-seen">OK</button></div></section></div>` : '';

  // The project file is held open by another program: the result is kept beside it, and this says so until it could be put in (project.settle).
  const heldCard = () => S.project && S.project.held ? `<div class="page said" id="held"><section class="card warnbox" role="status"><h2>${ICON.warn}The project file is open in another program</h2><p class="note">${esc(S.project.held)}</p></section></div>` : '';

  // A file outside the project that is no longer where the settings say: asked for on the pages that read it, once for all that lay beside it
  const AWAY = new Set();      // "Not now", for as long as the window is open
  const goneCard = () => {
    const G = ((S.project || {}).missing || []).filter(m => !AWAY.has(m.path));
    if (!G.length || !['home', 'data', 'longterm', 'map'].includes(view) || (job && job.status === 'running')) return '';
    const one = G.length === 1, show = (m, i) => `<button class="btn small${i ? '' : ' primary'}" type="button" data-act="show-file" data-path="${esc(m.path)}" data-kind="${m.kind}">Show where it is now</button>`;
    return `<div class="page said" id="gone-files"><section class="card warnbox notice" role="status"><div><h2>${ICON.warn}${one ? `${esc(G[0].what.replace(/^./, c => c.toUpperCase()))} ${/files$/.test(G[0].what) ? 'are' : 'is'} not where ${/files$/.test(G[0].what) ? 'they were' : 'it was'}` : `${G.length} files are not where they were`}</h2>
      <p class="note">The results you have stand. The next run of the step that reads ${one ? 'it' : 'them'} needs ${one ? 'it' : 'them'} again.${one ? ` <small>${esc(G[0].path)}</small>` : ' Show one of them, and those that lay beside it are found by the same move.'}</p>
      ${one ? '' : `<ul class="plain">${G.map((m, i) => `<li><span><b>${esc(m.what.replace(/^./, c => c.toUpperCase()))}</b><br><small>${esc(m.path)}</small></span>${show(m, i)}</li>`).join('')}</ul>`}</div>
      <div class="links">${one ? show(G[0], 0) : ''}<button class="btn quiet small" type="button" data-act="gone-later">Not now</button></div></section></div>`;
  };
  async function showFile(path, kind) {
    const picked = await api('/api/pick', { kind, title: kind === 'folder' ? 'The folder, where it is now' : 'The file, where it is now' });
    if (picked.error) { toast(picked.error, true); return; }
    if (!picked.path) return;
    let r = await api('/api/found', { path, now: picked.path });
    if (r.different) {
      const { answer } = await askFirst('This is not the same content', `<p>What is in ${esc(r.now)} differs from what the project worked with. Taken all the same, it is a new choice: the results that rest on it are then out of date.</p>`,
        [['take', 'Take it as a new choice'], ['back', 'Leave it']], { careful: true });
      if (answer !== 'take') return;
      r = await api('/api/found', { path, now: picked.path, anyway: true });
    }
    S = r.state; OV.data = null; render(true);
    toast(r.new_choice ? 'Taken as a new choice.' : `${r.found.length === 1 ? 'Found' : `${r.found.length} found by the same move`}. ${r.say}`);
  }

  // One question in the middle of the window, with a button for each answer; Escape gives the last one, which changes nothing. ticks: boxes that
  // go with the answer. careful: what the first button does cannot be taken back, so the last one has the keyboard
  function askFirst(title, html, buttons, { ticks = [], careful = false } = {}) {
    return new Promise(done => {
      const box = $('#other');
      box.dataset.folder = '';
      box.innerHTML = `<div class="other-card" role="alertdialog" aria-modal="true" aria-labelledby="other-h"><h2 id="other-h">${esc(title)}</h2>${html}
        ${ticks.map(([k, t]) => `<label class="check"><input type="checkbox" data-tick="${k}" checked><span>${esc(t)}</span></label>`).join('')}
        <div class="links">${buttons.map(([k, t], i) => `<button type="button" class="btn${i === 0 ? careful ? '' : ' primary' : i === buttons.length - 1 ? careful ? ' primary' : ' quiet' : ''}" data-answer="${k}">${esc(t)}</button>`).join('')}</div></div>`;
      box.hidden = false; $('#app').inert = true; [...box.querySelectorAll('.links button')].at(careful ? -1 : 0).focus();
      askFirst.done = k => { const on = Object.fromEntries([...box.querySelectorAll('[data-tick]')].map(x => [x.dataset.tick, x.checked])); askFirst.done = null; box.hidden = true; box.innerHTML = ''; $('#app').inert = false; done({ answer: k, ...on }); };
      askFirst.last = buttons[buttons.length - 1][0];
    });
  }
  document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('[data-answer]'); if (b && askFirst.done) askFirst.done(b.dataset.answer); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && askFirst.done) { e.preventDefault(); askFirst.done(askFirst.last); } });

  // Another window opened (or closed) a project. This one stands still and says so until the user has chosen:
  // nothing typed here may reach the other project, and nothing of the other project appears here unasked.
  function otherProject(o) {
    const box = $('#other');
    if (!box.hidden && box.dataset.folder === (o.folder || '')) return;
    const mine = S && S.project;
    box.dataset.folder = o.folder || '';
    box.innerHTML = `<div class="other-card" role="alertdialog" aria-modal="true" aria-labelledby="other-h"><h2 id="other-h">${o.name ? `Another window opened ${esc(o.name)}` : 'Another window closed the project'}</h2>
      <p>${mine ? `This window still shows <strong>${esc(mine.name)}</strong>. ` : ''}The program works on one project at a time. ${o.name ? 'Nothing was changed in it from here.' : 'Nothing was changed.'}</p>
      <div class="links">${mine ? `<button type="button" class="btn primary" data-other="mine">Work on ${esc(mine.name)} here</button>` : ''}<button type="button" class="btn${mine ? '' : ' primary'}" data-other="open">${o.name ? `Show ${esc(o.name)} here too` : 'Go to the start page'}</button></div></div>`;
    box.hidden = false; $('#app').inert = true;
    const b = box.querySelector('button'); if (b) b.focus();
  }
  async function leaveOther(which) {
    const box = $('#other'), mine = S && S.project;
    try {
      if (which === 'mine' && mine) S = await api('/api/project', { action: 'open', folder: mine.folder });
      else { S = null; S = await api('/api/state'); view = 'home'; }
    } catch (e) { toast(e.message, true); if (!S) S = { project: null, app: {}, recent: [] }; return; }
    box.hidden = true; box.innerHTML = ''; box.dataset.folder = ''; $('#app').inert = false;
    job = S.job || null; logLines = []; lastError = null; SEL = null; OV.data = null; smAgain(); REP = null; toolResult = null; toolError = null;
    if (job) poll(); render();
  }

  function toast(msg, bad) {
    const d = document.createElement('div');
    if (bad) d.className = 'bad';
    d.textContent = msg;
    placeToasts();
    $('#toast').appendChild(d);
    setTimeout(() => d.remove(), bad ? 11000 : 5500);
  }

  // ---------- building blocks ----------
  const tile = (k, v, s, lead) => `<div class="tile${lead ? ' lead' : ''}"><div class="k">${k}</div><div class="v">${v}</div>${s ? `<div class="s">${s}</div>` : ''}</div>`;
  const card = (title, body, cls = '') => `<section class="card ${cls}">${title ? `<h2>${title}</h2>` : ''}${body}</section>`;
  const countOr2 = k => /^(Turbines|Homes)\b/.test(k) ? 0 : 2;            // turbines and homes are counted, the rest is measured
  const cap = s => s ? s[0].toUpperCase() + s.slice(1) : '';
  const list = (items, cls = '') => `<ul class="plain ${cls}">${items.map(x => `<li>${esc(x)}</li>`).join('')}</ul>`;
  const state = (kind, text) => `<span class="state ${kind}">${kind === 'ok' ? ICON.check : kind === 'over' ? ICON.cross : ICON.warn}${esc(text)}</span>`;

  // a table of more than three rows sorts by any column: click its heading (again for the other way)
  const sortHead = (head, numeric, n) => head.map((h, i) => `<th${numeric.includes(i) ? ' class="num"' : ''}>${n > 3 && h ? `<button type="button" class="th-sort" data-sort-col="${i}">${h}</button>` : h}</th>`).join('');
  // a table of more than ten rows can be filtered: rows that hold every word typed stay, the others are hidden (not removed)
  const filterBox = n => n > 10 ? `<div class="tw-find"><input type="search" class="tw-filter" placeholder="Filter rows" aria-label="Filter the rows of this table"><span class="tw-count" aria-live="polite">${n} rows</span></div>` : '';
  function table(head, rows, numeric = []) {
    const tr = rows.map(r => '<tr>' + r.map((c, i) => `<td${numeric.includes(i) ? ' class="num"' : ''}>${c}</td>`).join('') + '</tr>').join('');
    return `${filterBox(rows.length)}<div class="tw"><table><thead><tr>${sortHead(head, numeric, rows.length)}</tr></thead><tbody>${tr}</tbody></table></div>`;
  }
  function filterTable(input) {
    const box = input.closest('.tw-find'), tw = box && box.nextElementSibling, tbl = tw && tw.querySelector('table');
    if (!tbl) return;
    const words = input.value.toLowerCase().split(/\s+/).filter(Boolean), rows = [...tbl.tBodies[0].rows];
    let shown = 0;
    rows.forEach(r => { const t = r.textContent.toLowerCase(), keep = words.every(w => t.includes(w)); r.hidden = !keep; shown += keep; });
    box.querySelector('.tw-count').textContent = words.length ? `${shown} of ${rows.length} rows` : `${rows.length} rows`;
  }
  function sortKey(td) {
    const t = (td ? td.textContent : '').trim();
    const n = t.replace(/[\u2212\u2013]/g, '-').replace(/[,\s]/g, '').match(/^[+-]?\d+(?:\.\d+)?/);
    return n ? { n: parseFloat(n[0]) } : { s: t.toLowerCase() };
  }
  function sortTable(btn) {
    const th = btn.closest('th'), tbl = btn.closest('table'), body = tbl.tBodies[0], col = Number(btn.dataset.sortCol);
    const dir = th.getAttribute('aria-sort') === 'ascending' ? -1 : 1;
    tbl.querySelectorAll('th[aria-sort]').forEach(x => x.removeAttribute('aria-sort'));
    th.setAttribute('aria-sort', dir === 1 ? 'ascending' : 'descending');
    const rows = [...body.rows].map((r, i) => ({ r, i, k: sortKey(r.cells[col]) }));
    rows.sort((a, b) => {
      const ea = a.k.n === undefined && !a.k.s, eb = b.k.n === undefined && !b.k.s;
      if (ea !== eb) return ea ? 1 : -1;                                    // empty cells last, either way
      if (a.k.n !== undefined && b.k.n !== undefined) return (a.k.n - b.k.n) * dir || a.i - b.i;
      if (a.k.n !== undefined) return -1 * dir;
      if (b.k.n !== undefined) return 1 * dir;
      return a.k.s.localeCompare(b.k.s) * dir || a.i - b.i;
    });
    rows.forEach(x => body.appendChild(x.r));
  }

  function pill(st) {
    const r = st.result;
    if (job && job.status === 'running' && job.current === st.key) return `<span class="pill">${ICON.ring}Working</span>`;
    if (st.status === 'done') return `<span class="pill done">${ICON.check}Done ${esc(when(r.at))}</span>`;
    if (st.status === 'stale') return `<span class="pill stale">${ICON.warn}Out of date</span>`;
    if (st.status === 'blocked') return `<span class="pill">${ICON.ring}Waiting for ${esc(st.needs.join(', ').toLowerCase())}</span>`;
    return `<span class="pill">${ICON.ring}Not run yet</span>`;
  }

  let uid = 0;
  function fNum(section, key, label, o = {}) {
    const v = get(S.project[section], key), id = 'f' + (++uid);
    return `<div class="field"><label for="${id}">${label}</label><input id="${id}" type="number" inputmode="decimal" step="${o.step || 'any'}"${o.min != null ? ` min="${o.min}"` : ''}${o.max != null ? ` max="${o.max}"` : ''} value="${ok(v) ? v : ''}" data-s="${section}" data-k="${key}" data-t="num"${o.placeholder ? ` placeholder="${esc(o.placeholder)}"` : ''}${o.disabled ? ' disabled' : ''}${o.rerender ? ' data-rerender="1"' : ''}>${o.help ? `<small>${o.help}</small>` : ''}</div>`;
  }
  function fText(section, key, label, o = {}) {
    const v = section === 'name' ? S.project.name : get(S.project[section], key), id = 'f' + (++uid);
    const input = `<input id="${id}" type="text" value="${esc(v || '')}" data-s="${section}" data-k="${key}"${o.placeholder ? ` placeholder="${esc(o.placeholder)}"` : ''}${o.rerender ? ' data-rerender="1"' : ''} spellcheck="false" autocomplete="off">`;
    const body = o.pick ? `<div class="with-btn">${input}<button class="btn" type="button" data-pick="${o.pick}" data-for="${id}" data-title="${esc(o.title || label)}">${o.orFile ? 'Choose folder' : 'Browse'}</button>${o.orFile ? `<button class="btn" type="button" data-pick="file" data-for="${id}" data-title="${esc(o.title || label)}">Choose file</button>` : ''}</div>` : input;
    return `<div class="field"><label for="${id}">${label}</label>${body}${o.help ? `<small>${o.help}</small>` : ''}</div>`;
  }
  function fSelect(section, key, label, options, o = {}) {
    const v = get(S.project[section], key), id = 'f' + (++uid);
    return `<div class="field"><label for="${id}">${label}</label><select id="${id}" data-s="${section}" data-k="${key}"${o.rerender ? ' data-rerender="1"' : ''}>${options.map(([val, text]) => `<option value="${esc(val)}"${String(val) === String(v) ? ' selected' : ''}>${esc(text)}</option>`).join('')}</select>${o.help ? `<small>${o.help}</small>` : ''}</div>`;
  }

  // two kept layouts, turbine by turbine, with the files of the comparison
  function twoLayouts(c) {
    return !c ? '' : `<div class="compare"><p class="note"><strong>${esc(c.headline)}</strong></p>
        ${(c.warnings || []).map(w => `<p class="note warn">${ICON.warn}${esc(w)}</p>`).join('')}
        ${table(['', esc(c.a), esc(c.b), 'Change', 'Change, %'], Object.entries(c.rows).map(([k, r]) => [esc(k), r.a == null && r.instead && r.instead[0] ? esc(r.instead[0]) : num(r.a, countOr2(k)), r.b == null && r.instead && r.instead[1] ? esc(r.instead[1]) : num(r.b, countOr2(k)), r.change == null ? '–' : (r.change > 0 ? '+' : '') + num(r.change, 2), r.change_pct == null ? '–' : (r.change_pct > 0 ? '+' : '') + num(r.change_pct, 2)]), [1, 2, 3, 4])}
        ${table(['Turbine', 'Moved, m', `Wake loss, %: ${esc(c.a)}`, esc(c.b), `Net, MWh: ${esc(c.a)}`, esc(c.b), 'Change, MWh'], c.turbines.map(t => [esc(t.id), t.in !== 'both' ? esc(t.in) : (t.moved ? num(t.moved_m, 0) : '–'), num(t.wake_loss_pct.a, 2), num(t.wake_loss_pct.b, 2), num(t.p50_mwh.a, 0), num(t.p50_mwh.b, 0), t.p50_mwh.change == null ? '–' : (t.p50_mwh.change > 0 ? '+' : '') + num(t.p50_mwh.change, 0)]), [1, 2, 3, 4, 5, 6])}
        <div class="links" style="margin-top:12px">${(c.files || []).map(f => `<a class="btn" href="${fileUrl(f)}">${f.endsWith('.csv') ? 'Download the table' : 'Download the one-page comparison'}</a>`).join('')}</div></div>`;
  }
  // turbines moved by figures, for those who have them. By hand they are moved on the map of the layout
  function byMetres() {
    const drafts = (S.project.layouts || { sets: [] }).sets, opt = (list, sel) => list.map(x => `<option value="${esc(x.key || x.name)}"${(x.key || x.name) === sel ? ' selected' : ''}>${esc(x.name)}</option>`).join('');
    return !drafts.length ? '' : `<details class="card more" data-fold="by-metres"${settingsOpen['by-metres'] ? ' open' : ''}><summary><b>Copy a layout and move turbines by metres</b></summary><div style="margin-top:10px">
        <div class="row2"><div class="field"><label for="ly-from">Copy</label><select id="ly-from">${opt(drafts)}</select></div>
          <div class="field"><label for="ly-new">as</label><div class="with-btn"><input id="ly-new" type="text" placeholder="Layout B" spellcheck="false" autocomplete="off"><button class="btn" type="button" data-lay="duplicate">Copy</button></div></div></div>
        <div class="row2"><div class="field"><label for="ly-set">Move a turbine of</label><select id="ly-set" data-lay-set="1">${opt(drafts, laySet)}</select></div>
          <div class="field"><label for="ly-turbine">Turbine</label><select id="ly-turbine">${((drafts.find(x => x.key === laySet) || drafts[0]).turbines).map(t => `<option>${esc(t)}</option>`).join('')}</select></div></div>
        <div class="row2"><div class="field"><label for="ly-east">To the east, m</label><input id="ly-east" type="number" step="any" placeholder="0"><small>Negative is to the west.</small></div>
          <div class="field"><label for="ly-north">To the north, m</label><input id="ly-north" type="number" step="any" placeholder="0"><small>Negative is to the south.</small></div></div>
        <div class="links"><button class="btn" type="button" data-lay="move">Move it</button><button class="btn" type="button" data-lay="use-set">Use these positions for the layout</button></div>
        <small>The positions are a GeoJSON file of points in the project's layouts folder: a GIS program can move them too.</small></div></details>`;
  }
  function expectedCard() {
    const E = S.project.environment, sun = E.sunshine_share;
    const shown = Array.isArray(sun) ? sun.join(', ') : (ok(sun) ? String(sun) : '');
    const state = shown ? (String(shown).includes(',') ? 'Entered: twelve monthly values.' : 'Entered: one value for the whole year.') : 'Not entered: the sun is taken to shine all day, so the expected hours come out high.';
    return card('Expected shadow flicker <small>optional</small>', `<p class="hint">Beside the worst case, each home gets expected hours a year: the rotor stands across the wind of each sector of the wind rose, the turbine runs between cut-in and cut-out, and the sun shines for the share of daylight entered here.</p>
      <div class="field"><label for="sun-share">Share of daylight with direct sun, 0 to 1</label><input id="sun-share" type="text" value="${esc(shown)}" data-sun="1" placeholder="for example 0.6, or twelve values from January" spellcheck="false" autocomplete="off"><small><strong>${state}</strong> One value for the year, or twelve separated by commas, January first. Take them from a weather service's sunshine hours for the site.</small></div>
      ${fNum('environment', 'flicker_budget_hours', 'Flicker budget: expected hours a year a home may have', { min: 0, placeholder: 'no budget', help: 'Over the budget, the turbines that shade the home are stopped as far as needed, and the energy this costs is reported.' })}`);
  }
  function modesCard() {
    const modes = (S.project.environment.noise_modes || []).concat([{}]).slice(0, 6);
    return card('Quiet operating modes <small>optional</small>', `<p class="hint">Enter the turbine's quiet modes as its manufacturer gives them. The screening then finds which turbines to run quieter so that every home is within the noise level, and what that costs in energy. Nothing entered here leaves your computer.</p>
      ${table(['Mode', 'Sound power, dB(A)', 'Energy, % of the full mode'], modes.map((m, i) => [
        `<input type="text" value="${esc(m.name || '')}" data-mode="${i}" data-mk="name" placeholder="Mode ${i + 1}" aria-label="Name of mode ${i + 1}">`,
        `<input type="number" step="any" value="${ok(m.sound_power_dba) ? m.sound_power_dba : ''}" data-mode="${i}" data-mk="sound_power_dba" aria-label="Sound power of mode ${i + 1}">`,
        `<input type="number" step="any" min="0" max="100" value="${ok(m.energy_pct) ? m.energy_pct : ''}" data-mode="${i}" data-mk="energy_pct" aria-label="Energy of mode ${i + 1}">`]))}
      <small>The full mode is the sound power entered above, at 100 % energy. A row counts once it has both numbers; clear both to remove it.</small>`);
  }

  // ---------- charts ----------
  function roseChart(sectors) {
    const R = 118, cx = 160, cy = 150, n = sectors.length, w = 360 / n, gap = 1.6, r0 = 7;
    const max = Math.max(...sectors.map(s => s.freq));
    const stepv = max > 0.32 ? 0.1 : max > 0.16 ? 0.05 : 0.02, top = Math.ceil(max / stepv) * stepv;
    const pt = (deg, r) => [cx + r * Math.sin(deg * Math.PI / 180), cy - r * Math.cos(deg * Math.PI / 180)];
    let g = '';
    for (let f = stepv; f <= top + 1e-9; f += stepv) {
      const r = r0 + (R - r0) * f / top;
      g += `<circle class="grid" cx="${cx}" cy="${cy}" r="${r.toFixed(1)}"/><text x="${(cx + 4).toFixed(1)}" y="${(cy - r - 3).toFixed(1)}">${Math.round(f * 100)} %</text>`;
    }
    [['N', 0], ['E', 90], ['S', 180], ['W', 270]].forEach(([t, a]) => { const [x, y] = pt(a, R + 22); g += `<text class="ink" x="${x.toFixed(1)}" y="${(y + 4).toFixed(1)}" text-anchor="middle" font-weight="700">${t}</text>`; });
    sectors.forEach(s => {
      const r = r0 + (R - r0) * s.freq / top, a0 = s.centre - w / 2 + gap, a1 = s.centre + w / 2 - gap;
      const [x0, y0] = pt(a0, r0), [x1, y1] = pt(a0, r), [x2, y2] = pt(a1, r), [x3, y3] = pt(a1, r0);
      const label = `<b>From ${Math.round(s.centre)}° (${compass(s.centre)})</b><span>${num(100 * s.freq, 1)} % of the time${ok(s.mean) ? `, mean ${num(s.mean, 1)} m/s` : ''}</span>`;
      g += `<path d="M${x0.toFixed(1)} ${y0.toFixed(1)}L${x1.toFixed(1)} ${y1.toFixed(1)}A${r.toFixed(1)} ${r.toFixed(1)} 0 0 1 ${x2.toFixed(1)} ${y2.toFixed(1)}L${x3.toFixed(1)} ${y3.toFixed(1)}A${r0} ${r0} 0 0 0 ${x0.toFixed(1)} ${y0.toFixed(1)}Z" fill="var(--series-1)" tabindex="0" data-tip="${esc(label)}"/>`;
    });
    return `<div class="chart rose"><svg viewBox="0 0 320 300" role="img" aria-label="Wind rose: share of time the wind comes from each direction">${g}</svg></div>`;
  }

  function lineChart(rows, series, yLabel) {
    // rows: [{label, values: [..]}]; series: [{name, colour}]
    const W = 760, H = 270, L = 46, Rr = 150, T = 12, B = 34, pw = W - L - Rr, ph = H - T - B;
    const all = rows.flatMap(r => r.values).filter(ok);
    let lo = Math.floor(Math.min(...all)), hi = Math.ceil(Math.max(...all));
    if (hi - lo < 2) { lo -= 1; hi += 1; }
    const x = i => L + (rows.length === 1 ? pw / 2 : pw * i / (rows.length - 1)), y = v => T + ph * (1 - (v - lo) / (hi - lo));
    let g = '';
    const ticks = hi - lo > 8 ? 2 : 1;
    for (let v = lo; v <= hi; v += ticks) g += `<line class="grid" x1="${L}" x2="${L + pw}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}"/><text x="${L - 8}" y="${(y(v) + 4).toFixed(1)}" text-anchor="end">${v}</text>`;
    const every = Math.ceil(rows.length / 8);
    rows.forEach((r, i) => { if (i % every === 0) g += `<text x="${x(i).toFixed(1)}" y="${H - 12}" text-anchor="middle">${esc(r.label)}</text>`; });
    g += `<text x="${L - 34}" y="${T + ph / 2}" transform="rotate(-90 ${L - 34} ${T + ph / 2})" text-anchor="middle">${esc(yLabel)}</text>`;
    const ends = [];
    series.forEach((s, k) => {
      const pts = rows.map((r, i) => ok(r.values[k]) ? [x(i), y(r.values[k])] : null).filter(Boolean);
      if (!pts.length) return;
      g += `<polyline fill="none" stroke="${s.colour}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" points="${pts.map(p => p.map(c => c.toFixed(1)).join(',')).join(' ')}"/>`;
      const e = pts[pts.length - 1];
      g += `<circle cx="${e[0].toFixed(1)}" cy="${e[1].toFixed(1)}" r="4.5" fill="${s.colour}" stroke="var(--surface)" stroke-width="2"/>`;
      ends.push({ y: e[1], name: s.name });
    });
    if (ends.length === 2 && Math.abs(ends[0].y - ends[1].y) >= 15) ends.forEach(e => { g += `<text class="ink" x="${L + pw + 12}" y="${(e.y + 4).toFixed(1)}">${esc(e.name)}</text>`; });
    const bw = rows.length > 1 ? pw / (rows.length - 1) : pw;
    rows.forEach((r, i) => {
      const label = `<b>${esc(r.label)}</b>` + series.map((s, k) => `<span>${esc(s.name)}: ${num(r.values[k], 2)} m/s</span>`).join('<br>');
      g += `<rect x="${(x(i) - bw / 2).toFixed(1)}" y="${T}" width="${bw.toFixed(1)}" height="${ph}" fill="transparent" tabindex="0" data-tip="${esc(label)}"/>`;
    });
    const legend = `<div class="legend">${series.map(s => `<span><i style="background:${s.colour}"></i>${esc(s.name)}</span>`).join('')}</div>`;
    return `<div class="chart">${legend}<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(yLabel)} by month">${g}</svg></div>`;
  }

  // ---------- the twelve modules: one list from the program (modules.py), used by every screen below ----------
  const MODS = () => (S && S.app.modules) || [];
  const modOf = k => MODS().find(m => m.key === k);
  const inModule = v => v.startsWith('mod:') ? modOf(v.slice(4)) : v === 'pack' ? modOf('reporting') : MODS().find(m => m.items.some(i => i.key === v));
  const modGo = m => m.key === 'reporting' && S.project ? 'reports' : 'mod:' + m.key;
  const ITEM_GO = { land: 'mod:land', costs: 'mod:economics' };
  const itemGo = i => i.key === 'still_open' ? 'data-go="home" data-then="still-open"' : `data-go="${ITEM_GO[i.key] || i.key}"`;
  const modState = m => ((S.project || {}).modules || {})[m.key] || { state: 'none', text: '', ran: {} };
  // what a menu or the panel lists for a module: inside a project, a tool that repeats a calculation on its own files is left to the module's page
  const itemsOf = m => m.items.filter(i => S.project ? !i.alone && !(m.key === 'economics' && i.key === 'costs') && !(m.key === 'land' && i.key === 'land') : i.kind === 'tool');
  const shortName = i => ({ baseline: 'Baseline assessment', environment: 'Noise and flicker', 'tool:baseline_assessment': 'Baseline assessment', 'tool:site_check': 'Site check', 'tool:wind_climate': 'Wind without a mast', 'tool:baseline_compare': 'Studies compared',
    'tool:scenarios': 'Layouts and parcels', 'tool:instrument_diagnostics': 'Instrument diagnostics', 'tool:data_rights': 'Data rights', 'tool:map_correction': 'Correct with masts',
    'tool:flow_compare': 'Two wind maps', 'tool:wake_compare': 'Two wake models', 'tool:lengths': 'Lengths', 'tool:generation_vs_demand': 'Against demand', 'tool:storage': 'Battery',
    'tool:project_economics': 'Break-even tariff', 'tool:project_report': 'Consolidated report', 'tool:decision_record': 'Decision record', 'tool:compare_sites': 'Several sites',
    'tool:mcp_compare': 'Long-term methods', 'tool:sensor_uncertainty': 'Uncertainty of the cups', 'tool:wind_profiles': 'Wind profile', 'tool:access_roads': 'Access roads', 'tool:design_chain': 'Layout to cost in one go',
    'tool:collector_network': 'Cables', 'tool:cfd_cell_check': 'CFD cell size', 'tool:cfd_solvers': 'CFD solvers', 'tool:civil_quantities': 'Quantities and rates', 'tool:earthworks': 'Earthworks',
    'tool:energy_methods': 'Fitted wind', 'tool:foundations': 'Foundations', 'tool:noise_bands': 'Noise in bands', 'tool:noise_receptors': 'Noise limits and modes',
    'tool:turbine_operation': 'Modes, storms and heat', 'tool:production_tables': 'Output by hour', 'tool:turbine_density': 'Curve in site air', 'tool:flicker_schedule': 'Flicker stops', 'tool:turbine_suitability': 'Beside the design class', 'tool:wildlife_stops': 'Wildlife stops', 'tool:stops_one_clock': 'All stops together', 'tool:restrictions_register': 'Restrictions register', 'tool:mast_cross_check': 'Test on your masts', 'tool:several_masts': 'Several masts', 'tool:turbine_compare':
    'Turbines side by side', 'tool:uncertainty_budget': 'P50 to P99', 'tool:wake_study': 'What wakes rest on', 'tool:visibility': 'Where they are seen', 'tool:map_confidence':
    'Trust in the map', 'tool:compare_projects': 'Alternatives', 'tool:line_rating': 'Line and weather', 'tool:grid_connection': 'Line to the grid', 'tool:economics_study': 'What moves the cost', 'tool:hybrid_connection': 'Sharing a connection', 'tool:loss_budget': 'Losses', 'tool:sensor_health': 'Sensor health', 'tool:instrument_watch': 'Instrument watch', 'tool:gap_filling': 'Gaps in the record', 'tool:turbine_import': 'Bring in a turbine', 'tool:land_cover': 'Land cover',
    'tool:parcels': 'Parcels and owners', 'tool:owner_change': 'If an owner leaves', 'tool:signed_land': 'Signed land only', 'tool:layout_search': 'Search for a layout', 'tool:turbine_count': 'How many turbines', 'tool:turbine_worth': 'What each turbine brings',
    'tool:layout_quiet_modes': 'Layout and quiet modes' })[i.key] || i.title;

  // ---------- the left panel: the sixteen tasks, each with where the project stands in it, and the kept scenarios ----------
  const STATUS_WORD = { done: 'Up to date', stale: 'Out of date', ready: 'Ready to run', blocked: 'Waiting for inputs', running: 'Calculating' };
  const stepState = key => (job && job.status === 'running' && (job.current || job.steps[0]) === key) ? 'running' : (stepOf(key) || {}).status;       // what is no calculation (a comparison, a tool) has none
  function renderRail() {
    const p = S.project;
    if (!p) { rail.innerHTML = ''; return; }
    const row = (go, icon, label) => `<button type="button" data-go="${go}"${view === go ? ' aria-current="page"' : ''}>${icon}<span class="lbl">${label}</span></button>`;
    const kind = p.demo_site ? 'Demonstration on public data' : p.demo ? 'Invented demonstration' : shortPath(p.folder, 34);
    let h = `<div class="ex-head"><b title="${esc(p.name)}">${esc(p.name)}</b><small title="${esc(p.folder)}">${esc(kind)}</small><button type="button" class="linkish" data-act="close">Switch project</button></div>
      <div class="ex">${row('home', ICON.home, 'Overview')}${row('sitemap', ICON.map, 'Site map')}</div>${WAY.rail()}`;
    const T = p.scenarios || {}, R = T.scenarios || [], D = T.drafts || [];
    if (R.length || D.length) h += `<h2 class="ex-sec">Scenarios</h2><div class="ex">`
      + R.map(r => `<button type="button" data-go="scenarios" class="${r.current ? 'cur' : ''}" title="${r.current ? 'In use' : 'Kept: restore it in Scenarios, without running it again'}"><span class="dot ${r.current ? 'done' : 'none'}" aria-hidden="true"></span><span class="lbl">${esc(r.name)}</span>${r.current ? '<span class="tag">In use</span>' : ''}</button>`).join('')
      + D.map(d => `<button type="button" data-go="scenarios"><span class="dot draft" aria-hidden="true"></span><span class="lbl">${esc(d.name)}</span><span class="tag">Draft</span></button>`).join('') + '</div>';
    h += `<div class="ex ex-foot">${row('toolbox', ICON.tools, 'Expert toolbox')}</div>`;
    rail.innerHTML = h;
  }

  // a module as a card: its question, where the project stands in it, and what it holds, each one click away
  function modCard(m, hit) {
    const st = modState(m), shown = m.items.filter(hit);
    return `<article class="modcard"><div class="mc-h"><h3><button type="button" data-go="${modGo(m)}">${esc(m.title)}</button></h3>${S.project ? `<span class="mc-s ${st.state}">${esc(st.text)}</span>` : ''}</div>
      <p>${esc(m.question)}</p><ul>${shown.map(i => `<li><button type="button" ${itemGo(i)} title="${esc(i.text)}">${esc(i.title)}</button></li>`).join('')
        || `<li><button type="button" data-go="${modGo(m)}">Open</button></li>`}</ul></article>`;
  }
  // The modules by workspace: a column for each, so that a short card leaves no hole beside a long one
  function modSets(cards) {
    return `<div class="modsets">${WSS.map(w => { const ms = cards(w); return ms.length ? `<section class="modset"><h2 class="start-h">${esc(w)}</h2>${ms.join('')}</section>` : ''; }).join('')}</div>`;
  }
  // ---------- evidence: the label says how far the model was tested, the run state says whether the run finished ----------
  const model = (family, key) => TM ? TM.models.find(m => m.family === family && (key ? m.key === key : m.default)) : null;
  function runState(st) {
    if (job && job.status === 'running' && job.current === st.key) return { kind: 'run', text: 'Running', icon: ICON.ring };
    if (!st.result) return { kind: 'none', text: 'Not run', icon: ICON.ring };
    if (st.status !== 'done') return { kind: 'stale', text: 'Out of date', icon: ICON.warn };
    return { kind: 'complete', text: 'Up to date', icon: ICON.check };
  }
  const stateHtml = x => `<span class="runstate ${x.kind}">${x.icon}${esc(x.text)}</span>`;
  // what a screen's results rest on: the models, the state of the run and the source, said once for the whole screen
  // the method a result was made with; the one chosen in the settings only while there is no result
  const madeWith = (r, k, chosen) => (r && (r[k] || (r.settings_used || {})[k])) || chosen;
  function evidenceFor(v) {
    if (v.startsWith('tool:')) {
      const t = TB && TB.tools.find(x => x.key === v.slice(5));
      const shown = toolResult && t && toolResult.tool === t.key;
      return t ? { models: [{ name: t.title, label: t.label }], state: shown ? standingOf(toolResult) : { kind: 'none', text: 'Not run', icon: ICON.ring },
        source: shown ? `Run of ${when(toolResult.at)}, saved with its inputs` : '' } : null;
    }
    if (!S.project || !STEP[v] || v === 'buildings' || v === 'desk') return null;
    const P = S.project, st = stepOf(v), r = st.result, ms = [];
    const src = (r && r.settings_used && v === 'data' && r.settings_used.source) || P.data.source || 'mast';
    if (v === 'data') ms.push(model('resource', src === 'mast' ? 'mast' : src === 'atlas' ? 'atlas_point' : 'table'));
    if (v === 'longterm') ms.push(model('longterm'));
    if (v === 'map' || v === 'layout') ms.push(model('flow', madeWith(r, 'engine', P.map.engine)));
    if (v === 'layout') ms.push(model('wake', madeWith(r, 'wake_model', P.layout.wake)));
    if (v === 'environment') ms.push(model('noise'), model('flicker'));
    let source = '';
    if (v === 'data') source = r && r.measured === false ? `Not measured: ${(r.source || {}).name || 'no mast'}` : P.data.folder ? `Measured: ${fileName(P.data.folder)}` : '';
    else if (v === 'pack') source = 'Collected from the steps above';
    else if (r) source = `Run of ${when(r.at)}`;
    return { models: ms.filter(Boolean).map(m => ({ name: m.name, label: m.label })), state: runState(st), source };
  }
  // the one record of a layout's energy, from the wind to the grid connection (energy/record.py)
  function energyCard(E) {
    if (!E) return '';
    const rows = [['Gross energy', '', num(E.gross_gwh, 1), 'the wind at every turbine through its power curve'], ['Wakes', num(E.wake_loss_pct, 1), '−' + num(E.wakes_gwh, 1), 'the wake model of this layout']]
      .concat(E.losses.map(x => [x.item, num(x.pct, x.electrical && E.electrical.how === 'calculated' ? 2 : 1), '−' + num(x.gwh, 1), x.basis]));
    return card('From the wind to the grid', `<div class="tablewrap"><table class="fitcols"><thead><tr><th>Step</th><th class="num">%</th><th class="num">GWh a year</th><th>What it rests on</th></tr></thead><tbody>${rows.map(r => `<tr><td>${esc(r[0])}</td><td class="num">${r[1]}</td><td class="num">${r[2]}</td><td class="wrap">${esc(r[3])}</td></tr>`).join('')}
      <tr><td><b>At the grid connection</b></td><td></td><td class="num"><b>${num(E.at_grid_gwh, 1)}</b></td><td class="wrap">${esc(E.words)}</td></tr></tbody></table></div>
      <p class="hint">An average year of ${num(E.hours_per_year, 0)} hours. Every tool, cost and report takes the energy from here.</p>`);
  }
  // the one cost of energy beside a layout: on the cost table of the project, else the first figure (economics/record.py)
  const costTile = c => !c || c.cost_of_energy == null ? '' : tile(c.first ? 'Cost of energy, first figure' : 'Cost of energy', `${num(c.cost_of_energy, 1)} <small>${esc(c.currency)} per MWh</small>`,
    `${esc(c.lengths)}: ${Object.entries(c.km).map(([k, v]) => `${esc(k)} ${num(v, 1)} km`).join(', ')}; not a financial model`);
  // the ground under the turbines in six states, by the parcels, the register and the zones as they stand now (landstates.py)
  const GROUND = ['signed', 'in negotiation', 'unknown', 'refused', 'restricted', 'needs a check'];
  function groundCard(U) {
    if (!U) return '';
    if (!U.states) return card('The ground under the turbines', `<p class="note warn">${esc(U.why)}</p>`);
    const open = U.turbines.filter(t => t.state !== 'signed' && t.state !== 'in negotiation');
    return card('The ground under the turbines', `<div class="tablewrap"><table class="fitcols"><thead><tr><th></th>${GROUND.map(s => `<th class="num">${cap(s)}</th>`).join('')}</tr></thead><tbody>
      <tr><td>Turbines</td>${GROUND.map(s => `<td class="num">${U.states[s].turbines}</td>`).join('')}</tr><tr><td>MW</td>${GROUND.map(s => `<td class="num">${num(U.states[s].mw, 1)}</td>`).join('')}</tr></tbody></table></div>`
      + U.notes.map(n => `<p class="note">${esc(n)}</p>`).join('')
      + (U.parcels || open.some(t => t.state !== 'unknown') ? (open.length ? `<details class="more"${open.length < 7 ? ' open' : ''}><summary>To settle: ${open.length} turbine${open.length > 1 ? 's' : ''}</summary>${list(open.map(t => `${t.id}: ${t.state}. ${cap(t.why)}`))}</details>` : '') : '')
      + `<p class="hint">${U.parcels ? `From ${esc(U.source)}. ` : ''}Your own record of the agreements, and no title search. <a href="#" data-go="tool:parcels">Land parcels and owners</a></p>`);
  }
  function designLoss() {
    const D = ((stepOf('layout') || {}).energy || {}).design, on = S.project.layout.electrical === 'calculated';
    return D ? `This project’s own design loses ${num(D.pct, 2)} %: cables ${num(D.cables_pct, 2)} %, transformers and line ${num(D.grid_pct, 2)} %. The energy holds one of the two losses, never both.`
      : on ? 'No cables and line are worked out for this layout yet. Until then the table counts: run “From the layout to its cost”.' : 'The energy holds one of the two losses, never both. The second needs a run of “From the layout to its cost”.';
  }
  const evidenceLine = e => e ? e.models.map(m => `${labelChip(m.label)} <b>${esc(m.name)}</b>`).concat([stateHtml(e.state)]).concat(e.source ? [`<span>${esc(e.source)}</span>`] : []).join(' ') : '';

  // ---------- what is out of date: one list for the calculations and the tools, each with its reason, and one button (standing.py) ----------
  let behindOpen = false, behindSaid = '', behindDrawn = '', counted = '';      // counted: the tool whose run that counts was on the screen when an update began
  const behindAlso = new Set();                      // the long ones that the user ticked
  const outdated = () => (S && S.project && S.project.behind) || { rows: [] };
  const behindCount = n => `${n} result${n === 1 ? ' is' : 's are'} out of date`;
  // what runs at the button: all but the long ones that are not ticked, and what rests on those (standing.chosen)
  function behindRuns() {
    const out = [];
    outdated().rows.forEach(r => { if ((!r.long || behindAlso.has(r.key)) && r.after.every(k => out.some(q => q.key === k))) out.push(r); });
    return out;
  }
  function behindTime(rows) {
    const s = rows.reduce((t, r) => t + (r.seconds || 0), 0);
    return !s ? '' : s < 50 ? 'Under a minute, as they went the last time.' : `About ${Math.round(s / 60)} min, as they went the last time.`;
  }
  function renderBehind() {
    const box = $('#behind'), rows = outdated().rows, runs = behindRuns(), busy = !!(job && job.status === 'running');
    if (!box) return;
    if (!rows.length) behindOpen = false;
    box.hidden = !behindOpen;
    if (!behindOpen) { box.innerHTML = behindDrawn = ''; return; }
    const html = `<h2 id="behind-h">${behindCount(rows.length)}</h2><p class="note">Something that each was worked out from has changed since. A new run brings it up to date; its earlier run is kept.</p>
      ${behindSaid ? `<p class="note warn">${esc(behindSaid)}</p>` : ''}
      <ul class="bh">${rows.map(r => `<li>${r.long ? `<label class="check"><input type="checkbox" data-behind-also="${esc(r.key)}"${behindAlso.has(r.key) ? ' checked' : ''}${busy ? ' disabled' : ''}> ${esc(r.title)}</label>` : `<button type="button" data-go="${r.kind === 'calc' ? r.key : 'tool:' + esc(r.key)}">${esc(r.title)}</button>`}
        <small>${esc(r.why.join(' '))}${r.long ? ` <b>${esc(r.seconds ? `It took ${Math.round(r.seconds / 60)} minutes the last time.` : 'It solves the wind by CFD: minutes to hours.')} Tick it to run it too.</b>` : runs.includes(r) || busy ? '' : ' <b>It waits for one that is not ticked.</b>'}</small></li>`).join('')}</ul>
      <div class="links"><button class="btn primary" type="button" data-act="update-all"${busy || !runs.length ? ' disabled' : ''}>${runs.length === rows.length ? 'Bring them up to date' : `Bring ${runs.length} up to date`}</button><button class="btn" type="button" data-behind>Close</button></div>
      <p class="hint">${esc(behindTime(runs))}</p>`;
    if (html === behindDrawn) return;                                     // the page is drawn anew under an open list: a click that has begun and the focus stay
    const kept = box.querySelector('.bh') ? box.querySelector('.bh').scrollTop : 0;
    box.innerHTML = behindDrawn = html;
    box.querySelector('.bh').scrollTop = kept;
  }
  // the overview says it on top, with the same button
  function behindCard() {
    const rows = outdated().rows;
    if (!rows.length || (job && job.status === 'running')) return '';
    return `<section class="card warnbox behind-card notice"><div><h2>${ICON.warn}${behindCount(rows.length)}</h2><p class="note">${esc(outdated().says.replace(/^.*?: /, ''))}</p>${behindSaid ? `<p class="note warn">${esc(behindSaid)}</p>` : ''}</div>
      <div class="links"><button class="btn primary" type="button" data-act="update-all"${behindRuns().length ? '' : ' disabled'}>${behindRuns().length === rows.length ? 'Bring them up to date' : `Bring ${behindRuns().length} up to date`}</button><button class="btn" type="button" data-behind aria-controls="behind">See each with its reason</button></div></section>`;
  }
  async function updateAll() {
    const also = [...behindAlso], steps = behindRuns().map(r => r.kind === 'calc' ? r.key : 'tool:' + r.key);
    if (!steps.length) return;
    behindOpen = false; behindSaid = ''; lastError = null;
    const ran = toolResult && ranOf(toolResult.tool);
    counted = ran && fileName(String(ran.folder)) === fileName(String(toolResult.folder || '')) ? toolResult.tool : '';
    try { await begin(() => api('/api/update', { also }), steps); } catch (e) { toast(e.message, true); }
  }
  // how the run of a tool that is on the screen stands in the project: the run that counts there, an earlier one, or one that is out of date
  function standingOf(rec) {
    const ran = !rec || rec.example || !S || !S.project ? null : Object.values(S.project.modules || {}).map(m => (m.ran || {})[rec.tool]).find(Boolean);
    const same = ran && fileName(String(ran.folder)) === fileName(String(rec.folder || ''));
    const why = same ? ran.why : (rec && rec.out_of_date) || [];
    return why.length ? { kind: 'stale', text: 'Out of date', icon: ICON.warn, why } : ran && !same ? { kind: 'complete', text: 'An earlier run', icon: ICON.check, why } : { kind: 'complete', text: 'Up to date', icon: ICON.check, why };
  }

  // The status line: one line, on every screen. Where the work is kept, whether anything goes out to the internet,
  // what the screen's results rest on, what is running, and the notice that never leaves the screen: its short form
  // here, the full text one click away, never cut mid-word (doc 60, A8).
  let noticeOpen = false;
  // The notice and the button beside it always stand whole, whatever else there is to say. What the page says itself gives way
  // first, one after the other from the right, and then the name of what is at work is shortened: "Stop" stays.
  function fitFoot() {
    const box = $('#foot .bits');
    if (!box) return;
    const over = () => { const edge = box.getBoundingClientRect().right + 0.5; return [...box.children].some(b => !b.hidden && b.getBoundingClientRect().right > edge); };
    [...box.children].forEach(b => { b.hidden = false; });
    box.classList.remove('tight');
    for (const b of [...box.querySelectorAll('.bit.opt')].reverse()) { if (!over()) break; b.hidden = true; }
    if (over()) box.classList.add('tight');
  }
  window.addEventListener('resize', fitFoot);
  function renderFoot() {
    const p = S.project, e = evidenceFor(view), working = job && job.status === 'running';
    const st = p && STEP[view] && view !== 'buildings' ? stepOf(view) : null;
    const warns = st && st.result ? ((st.result.warnings || []).length + (st.result.cautions || []).length) : 0;
    // what has to stand there always comes without a class; "opt" gives way where there is no room for all (fitFoot), and the page itself says it
    const bit = (html, opt) => `<span class="bit${opt === true ? ' opt' : opt ? ' ' + opt : ''}"><i class="sep"></i>${html}</span>`;
    // what stands behind the maps on this computer: known from the start, before any map is drawn. Not known, not said.
    const behind = BG.read ? BG.choice : (S.app.background || {}).choice;
    const bits = [bit(`<span class="st">${ICON.check}Saved locally</span>`, true)];
    if (behind) bits.push(bit(`<span class="st">${{ streets: 'Streets from OpenStreetMap, from the internet', own: 'My own map source, from the internet' }[behind] || 'Map background: terrain only'}</span>`, behind === 'terrain'));
    if (gone) bits.splice(0, bits.length, bit(`<span class="st warn">${ICON.warn}Not running</span>`));
    if (S.app.trial) bits.unshift(bit(`<span class="st trial" title="Made from commit ${esc(S.app.trial)} to be tried. It is not the released version ${esc(S.app.version)}."><span>Trial ${esc(S.app.trial)}<span class="more">: not a release</span></span></span>`));
    if (p && p.demo) bits.push(bit('<span class="st">Demo data</span>', true));
    if (p && p.demo_site) bits.push(bit('<span class="st">Public demonstration data</span>', true));
    if (working) bits.push(bit(`<span class="st" title="Working: ${esc(small(jobTitle()))}">${ICON.ring}<span>Working: ${esc(small(jobTitle()))}</span></span>${stopButton(' foot-stop')}`, 'work'));
    if (e && e.models.length) bits.push(bit(`<span class="st">${esc([...new Set(e.models.map(m => m.label || 'No label'))].join(' and '))} · ${esc(e.state.text)}</span>`, true));
    else if (e) bits.push(bit(`<span class="st">${esc(e.state.text)}</span>`, true));
    if (warns) bits.push(bit(`<span class="st warn">${ICON.warn}${warns} to check</span>`));
    if (p && outdated().rows.length && !working) bits.push(bit(`<button type="button" class="foot-btn old" data-behind aria-expanded="${behindOpen}" aria-controls="behind" title="Each with its reason, and one button for all">${ICON.warn}${outdated().rows.length} out of date</button>`));
    $('#foot').innerHTML = `<span class="bits">${bits.join('')}<span class="bit opt"><i class="sep"></i><span class="st" id="coords"></span></span></span>`
      + `<span class="notice-s">Screening estimates · Not for financing decisions</span><button type="button" class="foot-btn" data-notice aria-expanded="${noticeOpen}" aria-controls="notice">Read the notice</button>`;
    fitFoot();
    const box = $('#notice');
    if (box) {
      box.hidden = !noticeOpen;
      box.innerHTML = noticeOpen ? `<h2>Screening notice</h2><p>${esc(S.app.notice)}</p>
        <p>Every report the program writes carries the same notice.</p><button class="btn" type="button" data-notice>Close</button>` : '';
    }
    renderBehind();
  }

  // the top bar gives up its words one by one until everything in it fits, whatever the window and the typeface
  function fitTop() {
    for (let i = 0; i <= 5; i++) {
      topbar.className = Array.from({ length: i }, (_, k) => 'f' + (k + 1)).join(' ');
      const box = q => { const e = topbar.querySelector(q); return e ? e.getBoundingClientRect() : { left: 0, right: 0 }; };
      if (topbar.scrollWidth <= topbar.clientWidth && box('.brand').right <= box('.wsm').left && box('.wsm').right <= box('.tb-acts').left) return;
    }
  }
  // ---------- the top bar: the name, the four workspace menus and the actions ----------
  function renderTop() {
    const p = S.project, busy = !!(job && job.status === 'running');
    const canUndo = !!(p && UNDO.length && UNDO[UNDO.length - 1].folder === p.folder) && !busy;
    const onWs = view !== 'home' && view !== 'toolbox';
    const look = UI.theme === 'auto' ? 'Light or dark as this computer is set' : UI.theme === 'dark' ? 'Dark' : 'Light';
    topbar.innerHTML = `<a class="brand" href="#" data-go="home" title="${p ? 'Project overview' : 'Home'}">${ICON.mark}<span>Bohemian Wind</span></a>
      <nav class="wsm" aria-label="Workspaces">${WSS.map(w => `<button type="button" data-top="ws:${w}" aria-haspopup="true" aria-expanded="${menuOpen === 'ws:' + w}" class="${onWs && ws === w ? 'active' : ''}" title="${esc(WS_WHY[w])}">${w}</button>`).join('')}</nav>
      <div class="tb-acts">
        <button class="tb" type="button" data-top="undo"${canUndo ? '' : ' disabled'} title="Undo the last change to a setting" aria-label="Undo the last change to a setting">${ICON.undo}<span class="tl">Undo</span></button>
        <span class="tb saved" title="Every change is written to the project folder on this computer as it is made">${ICON.check}<span>Saved</span></span>
        <button class="tb" type="button" data-top="export" aria-haspopup="true" aria-expanded="${menuOpen === 'export'}" title="Files of the finished, up-to-date steps">${ICON.out}<span>Export</span></button>
        <i class="tb-sep" aria-hidden="true"></i>
        <button class="tb" type="button" data-top="right" aria-pressed="${UI.right}" title="Show or hide the inspector: evidence, questions and the workflow" aria-label="Inspector and workflow">${ICON.panelR}</button>
        <button class="tb" type="button" data-top="theme" title="Look: ${esc(look)}. Click to change." aria-label="Look: ${esc(look)}">${isDark() ? ICON.moon : ICON.sun}</button>
        <button class="tb" type="button" data-top="settings" aria-haspopup="true" aria-expanded="${menuOpen === 'settings'}" title="Settings" aria-label="Settings">${ICON.gear}</button>
      </div>`;
    fitTop();
  }
  function applyUI() {
    const bare = !S || !S.project;
    shell.classList.toggle('no-left', !UI.left || bare); shell.classList.toggle('no-right', !UI.right || (bare && !(S && evidenceFor(view))));
    if (UI.lw) shell.style.setProperty('--rail', UI.lw + 'px'); else shell.style.removeProperty('--rail');
    if (UI.rw) shell.style.setProperty('--side', UI.rw + 'px'); else shell.style.removeProperty('--side');
    placeToasts();
  }
  // messages stay clear of the right panel, also when it opens or closes while one is showing
  function placeToasts() {
    const t = $('#toast'), side = $('#inspector');
    if (!t) return;
    const right = !shell.classList.contains('no-right') && side && side.offsetWidth;
    t.style.right = (right ? side.offsetWidth + 18 : 18) + 'px';
  }
  // Export offers only what a finished, up-to-date step left: a result that is out of date is named, and held back.
  function exportItems() {
    return ORDER.map(k => {
      const st = stepOf(k), r = st.result, f = [];
      if (!r) return null;
      if (k === 'data') { if (r.report) f.push([r.report, 'Mast data report']); if (r.excel) f.push([r.excel, 'Excel summary']); }
      if (k === 'map' && r.map_print) f.push([r.map_print, 'Wind map, print version']);
      if (k === 'layout') { if (r.csv) f.push([r.csv, 'Turbine coordinates (CSV)']); if (r.map_print) f.push([r.map_print, 'Layout map, print version']);
        const h = r.hourly; if (h && !h.error) { if (h.typical_csv) f.push([h.typical_csv, 'A typical year, hour by hour']); if (h.measured_csv) f.push([h.measured_csv, 'Every measured hour']); } }
      if (k === 'environment') { if (r.noise_csv) f.push([r.noise_csv, 'Noise at every home (CSV)']); if (r.flicker_csv) f.push([r.flicker_csv, 'Shadow flicker at every home (CSV)']); }
      if (k === 'pack' && r.index) f.push([r.index, 'Summary page of the permitting evidence']);
      if (r.kmz) f.push([r.kmz, 'Google Earth file (.kmz)']);
      (r.reports || []).forEach(x => f.push([x.file, `${x.what} (${/\.pdf$/i.test(x.file) ? 'PDF' : 'Word'})`]));
      return f.length ? { key: k, stale: st.status !== 'done', at: r.at, files: f } : null;
    }).filter(Boolean);
  }
  function placeMenu() {
    const b = menuOpen && menuOpen.startsWith('ws:') ? topbar.querySelector(`[data-top="${menuOpen}"]`) : null;
    if (!b) { menu.style.left = ''; menu.style.right = ''; menu.style.width = ''; return; }
    const r = b.getBoundingClientRect(), w = Math.min(400, window.innerWidth - 20);
    menu.style.width = w + 'px'; menu.style.right = 'auto'; menu.style.left = Math.max(10, Math.min(r.left, window.innerWidth - w - 10)) + 'px';
  }
  function renderMenu() {
    menu.hidden = !menuOpen;
    placeMenu();
    if (!menuOpen) return;
    if (menuOpen.startsWith('ws:')) { menu.innerHTML = WAY.menu(menuOpen.slice(3)); return; }
    if (menuOpen === 'export') {
      const items = S.project ? exportItems() : [];
      menu.innerHTML = !S.project ? '<p>Open a project to export its results. A tool run on its own lists its files under its result.</p>'
        : (items.length ? items.map(it => `<h3>${esc(STEP[it.key].title)} · ${esc(when(it.at))}</h3>` + (it.stale
            ? `<div class="off">${ICON.warn}<span>Out of date: run it again to export it.<small>${it.files.length} file${it.files.length > 1 ? 's' : ''} held back, so that nothing out of date goes out.</small></span></div>`
            : it.files.map(([f, t]) => `<a href="${fileUrl(f, it.at)}" target="_blank" rel="noopener">${esc(t)}</a>`).join(''))).join('')
          : '<p>Nothing to export yet: run a calculation first.</p>')
          + '<h3>Reports</h3><button class="mi" type="button" data-go="reports">Reports<small>Each with what it holds, whether its calculations are up to date and the points still open</small></button>'
          + '<h3>Project</h3><button class="mi" type="button" data-act="reveal" data-path="">Open the project folder</button>'
          + `<p>${esc(S.app.estimate_note || S.app.notice)}</p>`;
    } else {
      menu.innerHTML = `<h3>Panels</h3>
        <button class="mi" type="button" data-top="left">${UI.left ? 'Hide' : 'Show'} the tasks<small>The sixteen tasks and the kept scenarios</small></button>
        <button class="mi" type="button" data-top="right">${UI.right ? 'Hide' : 'Show'} the inspector<small>Selected object, evidence, questions and the workflow</small></button>
        <button class="mi" type="button" data-top="reset-ui">Put the panels back as at the start</button>
        <h3>Ask Bohemian</h3><button class="mi" type="button" data-top="ask">${UI.ask ? 'Switch off' : 'Switch on'} Ask Bohemian<small>The assistant in the right panel. It reads the project's completed runs and changes nothing.</small></button>
        <div class="mi-form"><label for="ask-url">Local model (optional)</label><input id="ask-url" type="text" placeholder="http://localhost:11434/v1" value="${esc(((S.app.assistant_model || {}).url) || '')}" spellcheck="false" autocomplete="off">
          <label for="ask-model">Model name</label><input id="ask-model" type="text" placeholder="llama3.2" value="${esc(((S.app.assistant_model || {}).name) || '')}" spellcheck="false" autocomplete="off">
          <button class="mi" type="button" data-top="ask-model">Save the local model<small>Only an address on this computer. Without one, questions are recognised by their words.</small></button></div>
        <h3>Look</h3><button class="mi" type="button" data-top="theme">${UI.theme === 'auto' ? 'As this computer is set' : UI.theme === 'dark' ? 'Dark' : 'Light'}<small>Click to change: as this computer is set, light, or dark. The typeface is the computer's own.</small></button>
        <h3>About</h3><p>Bohemian Wind ${esc(S.app.version)}.${S.app.trial ? ` <b>This is a trial made from commit ${esc(S.app.trial)}. It is not a release.</b>` : ''} Free for every user, every tool included: no account, and nothing is sent anywhere unless you ask for a download or switch on an online map.</p><p>${esc(S.app.notice)}</p>`;
    }
  }

  // ---------- the right panel: what is selected, this screen, and what its results rest on ----------
  // a home of a site baseline goes by its name or what it is, with where it is and its ID under that; any other by the name in its own file
  const homeCalled = x => x.called || x.what || x.name, homeUnder = x => [x.called ? x.what : '', x.where, x.name].filter(Boolean).join(' · ');
  const homeCell = x => x.where ? `${esc(homeCalled(x))}<small class="called">${esc(homeUnder(x))}</small>` : esc(x.name);
  function selected() {
    if (!SEL || !S.project) return null;
    if (SEL.kind === 'turbine') {
      const st = stepOf('layout'), r = st.result, t = r && r.positions.find(x => x.id === SEL.id);
      return t ? { st, r, t } : null;
    }
    const st = stepOf('environment'), r = st.result;
    const n = r && r.noise.receptors.find(x => x.name === SEL.id), f = r && r.flicker.receptors.find(x => x.name === SEL.id);
    return n || f ? { st, r, n, f } : null;
  }
  // The guided workflow: the modules the goal touches, under Explore, Measure, Design and Decide, each with its question,
  // where the project stands in it (the same words as the left panel and the overview) and what it holds for this goal.
  // Nothing is numbered and nothing has to come first; a calculation that cannot run yet names the one it waits for.
  // "Run workflow" runs only what is missing or out of date and never a report. With nothing missing, the guide points to
  // the first open question that belongs to this goal, by the decision record's own list; with none, it says nothing.
  const GWO = {};                                    // which modules the user opened or folded, by workflow
  let gwList = false;                                // on the overview, which has the modules itself, their list here is folded until the user opens it
  const runningNow = k => !!(job && job.status === 'running' && (job.current || job.steps[0]) === k);
  function guideItem(it) {
    const st = runningNow(it.key) ? 'running' : it.status;
    const word = st === 'running' ? 'Calculating' : it.kind === 'tool' && it.ran_at ? `Run ${when(it.ran_at)}${st === 'stale' ? ', out of date' : ''}` : it.word;
    const go = it.key === 'still_open' ? 'data-go="home" data-then="still-open"' : `data-go="${esc(it.opens)}"`;
    return `<li><button type="button" ${go}${view === it.opens && it.key !== 'still_open' ? ' aria-current="true"' : ''}><span class="dot ${it.waits_for || st === 'skipped' ? 'none' : st}" aria-hidden="true"></span><span class="gt"><b>${esc(it.title)}</b><small>${esc(word)}</small></span></button></li>`;
  }
  function guidePanel() {
    const g = S.project && S.project.workflow;
    if (!g) return '<p class="gw-intro">Open a project to follow a workflow.</p>';
    const busy = !!(job && job.status === 'running'), W = S.app.workflows || [], items = Object.fromEntries(g.items.map(i => [i.key, i]));
    const pick = `<div class="gw-pick"><label for="gw-pick">What you want to do</label><select id="gw-pick"${busy ? ' disabled' : ''}>${W.map(w => `<option value="${esc(w.key)}"${w.key === g.key ? ' selected' : ''}>${esc(w.title)}</option>`).join('')}</select></div>`;
    const all = S.app.workflow_items || [];
    const own = g.key === 'own' ? `<details class="gw-own"${(g.own_steps || []).length ? '' : ' open'}><summary>Choose what is in it</summary>${MODS().map(m => { const mine = all.filter(x => x.module === m.key);
      return mine.length ? `<fieldset><legend>${esc(m.title)}</legend>${mine.map(x => `<label class="check"><input type="checkbox" data-own="${esc(x.key)}"${(g.own_steps || []).includes(x.key) ? ' checked' : ''}> ${esc(x.title)}</label>`).join('')}</fieldset>` : ''; }).join('')}</details>` : '';
    // the calculation at work, or the one that is missing or out of date, or else the first open question of this goal
    const now = busy ? items[g.todo.find(runningNow)] : null, nx = now || (g.todo.length ? items[g.todo[0]] : null);
    const inv = !nx && OV.stamp === ovStamp() && OV.data ? OV.data.next_by_task[g.key] : null;
    if (!busy) loadOverview();
    const why = nx && nx.kind === 'calc' ? (stepOf(nx.key).status === 'stale' ? stepOf(nx.key).why || 'Its inputs changed since it ran.' : STEP[nx.key].why) : 'Every wind map and wake model that can run here, side by side.';
    const look = now ? `<section class="gw-next"><h3>Being calculated</h3><p><b>${esc(now.title)}</b></p><p class="note">${esc(why)}</p></section>`
      : nx ? `<section class="gw-next"><h3>${nx.status === 'stale' ? 'Out of date' : 'Not there yet'}</h3><p><b>${esc(nx.title)}</b></p><p class="note">${esc(why)}</p><div class="links"><button class="btn quiet" type="button" data-go="${esc(nx.opens)}">Open</button></div></section>`
      : inv ? `<section class="gw-next"><h3>Worth looking into</h3><p><b>${esc(inv.what)}</b></p><p class="note">${esc(inv.why)}</p><div class="links"><button class="btn quiet" type="button" data-go="home" data-then="still-open">See what is still open</button></div></section>` : '';
    const main = g.todo.length
      ? `<button class="btn primary wide" type="button" data-act="run-workflow"${busy ? ' disabled' : ''}>Run workflow</button>
         <p class="hint">Runs ${esc(g.todo.map(stepTitle).join(', '))}: what is missing or out of date. It never builds a report.</p>`
      : busy ? '<button class="btn primary wide" type="button" disabled>Finishing the run ...</button>' : '';
    // the modules: the one with something missing and the one of the present page are open, until the user opens or folds one
    const here = (inModule(view) || {}).key, kept = GWO[g.key] || {};
    const mods = WSS.map(w => { const ms = g.modules.filter(m => m.workspace === w); return !ms.length ? '' : `<h3 class="gw-ws">${w}</h3>` + ms.map(m => {
      const st = modState(m), mine = m.items.map(k => items[k]), run = mine.some(i => runningNow(i.key)), full = modOf(m.key);
      const open = m.key in kept ? kept[m.key] : m.key === here || (nx && m.items.includes(nx.key)) || g.modules.length < 3;
      const dot = run ? 'running' : st.state === 'part' ? 'ready' : st.state, more = itemsOf(full).length;
      // a module nobody has touched asks its question; one with work in it says what came out
      const points = m.key === 'reviews' && OV.data && OV.stamp === ovStamp() ? OV.data.open_count : 0;
      const says = run ? 'Calculating' : points ? `${points} point${points === 1 ? '' : 's'} still open` : st.fact ? st.line : st.state === 'none' ? m.question : st.text;
      return `<details class="gm" data-gm="${m.key}"${open ? ' open' : ''}><summary><span class="dot ${dot}" aria-hidden="true"></span><span class="gt"><b>${esc(m.title)}</b><small>${esc(says)}</small>${says === m.question ? `<span class="sr">${esc(st.text)}</span>` : ''}</span></summary>
        ${says === m.question ? '' : `<p class="gm-q">${esc(m.question)}</p>`}<ul>${mine.map(guideItem).join('')}</ul>
        <button type="button" class="linkish" data-go="${modGo(full)}">${more > mine.length ? `Everything in this module (${more})` : 'Open this module'}</button></details>`; }).join(''); }).join('');
    const report = `<p class="gw-report"><button class="btn ${g.todo.length || busy ? 'quiet small' : 'primary wide'}" type="button" data-act="create-report"${busy ? ' disabled' : ''}>Create a report</button> <small>${esc(g.report.title)}. Write it when you want one.</small></p>`;
    const again = !g.todo.length && !busy && g.progress.total ? `<details class="gw-more"><summary>More</summary><button class="btn quiet small" type="button" data-act="run-workflow-again">Run again</button></details>` : '';
    const then = g.next ? `<p class="gw-then">From here: <button class="btn quiet small" type="button" data-wf="${esc(g.next.key)}">${esc(g.next.title)}</button></p>` : '';
    const n = g.modules.length, order = n > 2 ? ' Open any module, in any order: none has to come before another.' : '';
    const list = view === 'home' ? `<details class="gw-list"${gwList ? ' open' : ''}><summary>${n === 1 ? 'The module of this task' : `The ${n} modules of this task`}</summary><div class="gw">${mods}</div></details>` : `<div class="gw">${mods}</div>`;
    return `${pick}<p class="gw-intro">${esc(g.text)}.${order}</p>${own}${main}${look}${list}${report}${again}${then}`;
  }
  // a place chosen on a map that no calculation of the project lists: what the map knows of it
  function placePanel() {
    const a = SEL.about, row = (k, v) => v ? `<dt>${k}</dt><dd>${v}</dd>` : '', D = SM.data || {};
    const near = (D.turbines || []).filter(t => String(t.id) !== SEL.id).map(t => [BWMap.metres([a.lat, a.lon], [t.lat, t.lon]), t]).filter(x => x[0] < 1e5).sort((x, y) => x[0] - y[0])[0];
    const w = BWMap.placeWords(a.lat, a.lon).split(' · ');
    return `<h2>Selected</h2><h3>${esc(a.name || SEL.id)}</h3><p>${esc(a.layer || '')}</p><dl class="kv" style="margin-top:10px">${row('What it is', a.info === a.name ? '' : esc(a.info || ''))}${a.name && a.name !== SEL.id ? row('Its ID', esc(SEL.id)) : ''}${row('On site', esc(a.status || ''))}${row('Position', `${esc(w[0])}<br><small>${esc(w[1])}</small>`)}
      ${near ? row('Nearest turbine', `${esc(near[1].id)} <small>${num(near[0], 0)} m</small>`) : ''}</dl><div class="links"><button class="btn quiet" type="button" data-show="clear">Clear</button></div>`;
  }
  const row_ = (k, v) => `<dt>${k}</dt><dd>${v}</dd>`;
  // What the project knows of the place of the chosen turbine beside its energy: the nearest home, the land, the rules, the road and the cable
  // (chosen.py). Asked for once for each state of the project
  const NEAR = { of: '', asked: '', data: null };
  async function askNear(id) {
    const of = smStamp() + '|' + id;
    if (NEAR.of === of || NEAR.asked === of) return;
    NEAR.asked = of;
    let d;
    try { d = await api('/api/chosen?turbine=' + encodeURIComponent(id)); } catch (e) { d = { trouble: e.message }; }
    if (NEAR.asked !== of) return;
    NEAR.data = d; NEAR.of = of; NEAR.asked = '';
    if (SEL && SEL.kind === 'turbine' && SEL.id === id) renderInspector();
  }
  function nearRows(id) {
    if (NEAR.of !== smStamp() + '|' + id) { askNear(id); return '<p class="hint" role="status">Looking up the place ...</p>'; }
    const d = NEAR.data, row = row_, old = x => x && x.out_of_date ? ` <span class="old" title="${esc(x.because || '')}">out of date</span>` : '';
    if (!d || d.unknown || d.trouble) return d && d.trouble ? `<p class="hint">${esc(d.trouble)}</p>` : '';
    const h = d.home, n = h.noise, f = h.flicker, L = d.land, R = d.road, C = d.cable, none = t => `<small>${esc(t)}</small>`;
    const homes = h.why ? row('Nearest home', none(h.why)) : row('Nearest home', `${num(h.distance_m, 0)} <small>m${h.called ? ', ' + esc(h.called) : ''}</small>`)
      + (h.screened === 'not run' ? row('Noise and flicker there', none('Not screened yet.')) : row('Noise there', n ? `${num(n.level_dba, 1)} <small>dB(A), level used ${num(n.limit_dba, 0)}</small> ${n.over ? state_('over', 'Over') : n.over_with_allowance ? state_('near', 'Over with allowance') : state_('ok', 'Within')}` : none('not assessed'))
        + row('Shadow flicker there', f ? `${num(f.hours_per_year, 1)} <small>h a year, worst case</small>` : none('not assessed')) + (h.screened === 'out of date' ? row('', '<span class="old">the screening is out of date</span>') : ''));
    const lands = L.why === undefined && !L.state ? '' : (L.parcel ? row('Parcel', `${esc(L.parcel)} <small>${esc(L.agreement)}</small>`) : row('Parcel', none(L.parcels ? 'none holds this place' : 'no parcels given')))
      + row('Rules here', (L.rules || []).length ? state_('over', `${L.rules.length} not kept`) : state_('ok', 'None broken'));
    const broken = [...(L.rules || []), ...(L.checks || [])];
    return `<dl class="kv">${homes}${lands}</dl>${broken.length ? `<ul class="plain broken">${broken.map(t => `<li>${esc(cap(t))}</li>`).join('')}</ul>` : ''}
      <dl class="kv">${row('Road', R.length_m == null ? none(R.why || 'not known') : `${num(R.length_m, 0)} <small>m from ${esc(R.from)}${R.steepest_pct != null ? `, up to ${num(R.steepest_pct, 1)} %` : ''}</small>${old(R)}`)}
        ${row('Cable', C.length_m == null ? none(C.why || 'not known') : `${num(C.length_m, 0)} <small>m to ${esc(C.to)}, ${esc(C.cable)}${C.side_by_side > 1 ? `, ${C.side_by_side} side by side` : ''}</small>${old(C)}`)}</dl>`;
  }
  // A turbine that was moved on the map and not run yet: its panel says so first, because what stands under it is of the place where it stood
  function movedHtml(id) {
    const m = view === 'layout' && SM.moved && SM.markers.find(x => x.id === id), at = m && m.marker.getLatLng();
    if (!m || m.added || (Math.abs(at.lat - m.lat) < 1e-7 && Math.abs(at.lng - m.lon) < 1e-7)) return '';
    const q = SM.preview && !SM.preview.error && SM.previewOf === SM.stamp + SM.rev ? SM.preview.turbines.find(x => x.id === id) : null, off = q && (SM.preview.ruled_out || []).includes(id);
    return `<div class="moved-note" role="status"><p><span class="chip prelim">Preliminary</span> ${!q ? 'Moved. Working out the estimate ...' : `Moved ${num(q.moved_m, 0)} m: ${q.preliminary_mwh === null ? 'off the wind map, no estimate' : `about <b>${num(q.preliminary_mwh, 0)} MWh a year</b>, ${q.change_mwh > 0 ? '+' : q.change_mwh < 0 ? '−' : '±'}${num(Math.abs(q.change_mwh), 0)}`}.`}</p>
      ${off ? '<p class="warn">On land that the siting rules of the last run leave out.</p>' : ''}<p class="hint">What follows is of the last run, at the place where it stood.</p></div>`;
  }
  // what is chosen, wherever it was chosen: a turbine, a home, or a place that only the map knows
  function chosenHtml() {
    const x = selected(), row = row_;
    if (x && SEL.kind === 'turbine') {
      const t = x.t, hub = (x.r.turbine || {}).hub_m, state = runState(x.st);
      return `<h2>Selected</h2><h3>Turbine ${esc(t.id)}</h3><p>${esc((x.r.turbine || {}).name || '')}, hub ${num(hub, 0)} m · ${stateHtml(state)}</p>${movedHtml(t.id)}
        <dl class="kv" style="margin-top:8px">${row('Net energy', `${num(t.p50_mwh, 0)} <small>MWh a year</small>`)}${row('Wind', `${num(t.free_ws, 2)} <small>m/s at ${num(hub, 0)} m</small>`)}
        ${row('Wake loss', `${num(t.wake_loss_pct, 1)} <small>%</small>`)}${row('Capacity factor', `${num(100 * t.capacity_factor, 1)} <small>%</small>`)}
        ${t.sigma_energy_pct != null ? row('Uncertainty', `${num(t.sigma_energy_pct, 1)} <small>% of energy</small>`) : t.horizontal_unc_pct != null && (x.r.uncertainty || {}).withheld ? row('Wind uncertainty', `${num(t.horizontal_unc_pct, 1)} <small>% of the wind speed; no P90: ${esc(x.r.uncertainty.instead)}</small>`) : ''}
        ${row('Ground', `${num(t.ground_elev_m, 0)} <small>m</small>`)}${row('From the mast', `${num(t.dist_mast_km, 1)} <small>km</small>`)}${row('Position', `${num(t.lat, 5)}, ${num(t.lon, 5)}`)}</dl>${nearRows(t.id)}
        <div class="links"><button class="btn" type="button" data-show="layout:map">Show on the map</button><button class="btn" type="button" data-show="layout:table">Show in the table</button><button class="btn quiet" type="button" data-show="clear">Clear</button></div>
        ${x.st.status === 'done' && x.r.positions.length > 1 ? `<div class="links"><button class="btn" type="button" data-scn="remove-selected" data-id="${esc(t.id)}" title="The layout you have now is kept as a scenario first and stays as it is">Remove in a new scenario</button></div>` : ''}`;
    } else if (x) {
      const n = x.n, f = x.f, state = runState(x.st), lim = x.r.noise.limit_dba;
      return `<h2>Selected</h2><h3>${esc(homeCalled(n || f))}</h3><p>${(n || f).where ? esc(homeUnder(n || f)) + '<br>' : ''}Home or other receptor · ${stateHtml(state)}</p><dl class="kv" style="margin-top:10px">
        ${n ? row('Noise level', `${num(n.level_dba, 1)} <small>dB(A), level used ${num(lim, 0)}</small>`) + row('Against the level', n.over_limit ? state_('over', 'Over') : n.over_limit_with_uncertainty ? state_('near', 'Over with allowance') : state_('ok', 'Within'))
          + row('Nearest turbine', `<button class="btn quiet" type="button" data-pick-sel="turbine:${esc(n.nearest_turbine)}">${esc(n.nearest_turbine)}</button> <small>${num(n.distance_m, 0)} m</small>`) : row('Noise level', 'not assessed')}
        ${f ? row('Shadow flicker, worst case', `${num(f.hours_per_year, 1)} <small>h a year</small>`) + row('Longest day', `${num(f.max_minutes_per_day, 0)} <small>min</small>`) : ''}</dl>
        <div class="links"><button class="btn" type="button" data-show="environment:map">Show on the map</button><button class="btn" type="button" data-show="environment:table">Show in the table</button><button class="btn quiet" type="button" data-show="clear">Clear</button></div>`;
    }
    return S.project && SEL && SEL.about ? placePanel() : '';
  }
  // it stands over the map, beside the thing itself; with the panel at the right open it stands there
  function renderChosen() {
    const box = $('#chosen');
    if (!box) return;
    const h = UI.right ? '' : chosenHtml();
    box.hidden = !h;
    box.innerHTML = h ? `<button type="button" class="chosen-x" data-show="clear" aria-label="Close" title="Close">×</button>${h}` : '';
  }
  function renderInspector() {
    shell.classList.toggle('no-right', !UI.right || ((!S || !S.project) && !(S && evidenceFor(view)))); placeToasts();
    renderChosen();
    const tabs = S.project ? `<div class="itabs" role="tablist" aria-label="Right panel"><button type="button" role="tab" data-tab="inspect" aria-selected="${UI.tab !== 'guide'}">Inspector</button><button type="button" role="tab" data-tab="guide" aria-selected="${UI.tab === 'guide'}">Workflow</button></div>` : '';
    if (S.project && UI.tab === 'guide') { side.innerHTML = tabs + guidePanel(); return; }
    let h = tabs;
    h += chosenHtml() || (S.project && $('#sitemap') ? '<h2>Selected</h2><p>Nothing selected. Choose a turbine or a home on the map, in the chart or in the table: it stays selected in all of them, and when you move to another workspace.</p>' : '');
    const mod = inModule(view);
    if (S.project && view.startsWith('mod:') && mod) { const st = modState(mod); h += `<h2>Where it stands</h2><h3>${esc(st.fact || st.text)}</h3>${st.fact ? `<p>${esc(st.text)}</p>` : ''}`; }
    const e = evidenceFor(view);
    if (e) h += `<h2>Evidence</h2><div class="ev">${e.models.map(m => `<div class="row">${labelChip(m.label)}<b>${esc(m.name)}</b></div>`).join('')}
        <div class="row">${stateHtml(e.state)}${e.source ? `<span>${esc(e.source)}</span>` : ''}</div></div>
      <p style="margin-top:8px">The label says how far the model has been tested. “Up to date” says the run matches its inputs: it does not make the model validated, and it settles nothing.</p>`;
    if (S.project && UI.ask) h += askPanel();
    h += `<h2>Read as</h2><p>Screening estimates. Not for financing decisions.</p>`;
    const was = $('#ask-in'), caret = was && document.activeElement === was ? was.selectionStart : null;      // a question half typed survives the panel being drawn again
    side.innerHTML = h;
    const now = $('#ask-in');
    if (now && caret !== null) { now.focus({ preventScroll: true }); now.setSelectionRange(caret, caret); }
  }
  const state_ = (kind, text) => state(kind, text);

  // ---------- Ask Bohemian (U8): answers from the run record; a proposal runs nothing until it is approved ----------
  // The kind and the turbines of the last answer are remembered here while the window is open, so that "And T12?" has a meaning. Nothing of it is written.
  const ASK = { items: [], for: '', open: true, busy: false, kinds: false, typed: '' };
  function askPanel() {
    if (ASK.for !== S.project.folder) { ASK.items = []; ASK.typed = ''; ASK.for = S.project.folder; }
    const items = ASK.items.slice(-4).map((x, i, all) => {
      const k = ASK.items.length - all.length + i, r = x.r;
      if (!r) return `<div class="ask-q"><b>${esc(x.q)}</b><p class="loading">Reading the project ...</p></div>`;
      return `<div class="ask-q"><b>${esc(x.q)}</b><p>${r.insufficient ? '<span class="chip prelim">Evidence insufficient</span> ' : ''}${esc(r.answer)}</p>
        ${r.figures.length ? `<ul class="ask-figs">${r.figures.map(f => `<li>${esc(f.text)} <small>(${esc(f.run)}${f.out_of_date ? '; out of date' : ''})</small></li>`).join('')}</ul>` : ''}
        ${r.would_settle ? `<p class="ov-src">What would settle it: ${esc(r.would_settle)}</p>` : ''}
        ${r.proposal ? `<div class="ask-prop"><p class="note">${esc(r.proposal.says)}</p>${x.done ? '<p class="ov-src">Made. See Scenarios.</p>' : `<button class="btn" type="button" data-ask-approve="${k}">Approve: make “${esc(r.proposal.new)}”</button>`}</div>` : ''}
        ${(r.choices || []).length && !x.chosen ? `<div class="ask-two">${r.choices.map(c => `<button class="btn" type="button" data-ask-kind="${k}" data-kind="${esc(c.kind)}" title="${esc(c.says)}"${ASK.busy ? ' disabled' : ''}>${esc(c.name[0].toUpperCase() + c.name.slice(1))}</button>`).join('')}</div>` : ''}
        <p class="ov-src">${esc(r.how)}.</p></div>`;
    }).join('');
    return `<details class="ask"${ASK.open ? ' open' : ''}><summary><h2>Ask Bohemian</h2></summary>
      ${items || '<p class="hint">Ask about this project: why a turbine yields less, what removing one would do, what is missing. Answers quote the completed runs; nothing is changed without your approval.</p>'}
      <details class="ask-kinds"${ASK.kinds ? ' open' : ''}><summary>What it can answer</summary><ul>${(S.app.ask_kinds || []).map(([n, s]) => `<li><b>${esc(n[0].toUpperCase() + n.slice(1))}</b> ${esc(s)}</li>`).join('')}</ul></details>
      <form class="ask-form" data-ask-form="1"><label class="sr" for="ask-in">Question</label><input id="ask-in" type="text" placeholder="Why is T07 lower?" value="${esc(ASK.typed)}" spellcheck="false" autocomplete="off"${ASK.busy ? ' disabled' : ''}><button class="btn" type="submit"${ASK.busy ? ' disabled' : ''}>Ask</button></form></details>`;
  }
  async function askNow(q, kind) {
    if (!q) return;
    const last = ASK.items.map(x => x.r).filter(r => r && !['none', 'which_kind', 'not_for_banks', 'no_verdict'].includes(r.intent)).pop();
    ASK.items.push({ q, r: null }); ASK.busy = true; ASK.typed = ''; renderInspector();
    try { ASK.items[ASK.items.length - 1].r = await api('/api/ask', { question: q, kind: kind || '', before: last ? { kind: last.intent, turbines: last.turbines } : null }); } catch (e) { ASK.items.pop(); toast(e.message, true); }
    ASK.busy = false; renderInspector(); const f = $('#ask-in'); if (f) f.focus();
  }

  // ---------- start (no project) ----------
  // First launch: the demo is the way in. Returning: the last project takes the place of honour, with a map of the
  // site when it has one, and opens where the user left it. Create and Open are one click away in both.
  let startPanel = null;   // null, 'new' or 'open': the form shows only when it is chosen
  const shortPath = (p, n = 60) => {
    p = String(p || '');
    if (p.length <= n) return p;
    const sep = p.includes('\\') ? '\\' : '/', parts = p.split(sep);
    let tail = parts.pop();
    while (parts.length > 1 && (parts[0] + sep + '…' + sep + parts[parts.length - 1] + sep + tail).length <= n) tail = parts.pop() + sep + tail;
    const head = parts[0] + sep + '…' + sep;
    return (head + tail).length <= n + 8 ? head + tail : '…' + p.slice(-(n - 1));
  };
  const opened = t => { if (!t) return ''; const d = new Date(t.replace(' ', 'T')); return isNaN(d) ? '' : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }) + ', ' + t.slice(11, 16); };
  const viewName = v => v === 'sitemap' ? 'Site map' : v === 'baseline' ? 'Environmental and social screening' : v === 'scenarios' ? 'Scenarios' : v === 'compare' ? 'Model comparison' : v === 'reports' ? 'Reports' : STEP[v] ? STEP[v].title : (modOf(String(v).slice(4)) || {}).title || 'Overview';      // every place a project can be left at
  function startPanelHtml() {
    if (startPanel === 'new') return '<div class="start-form">' + card('Create project', `
        <div class="field"><label for="np-name">Project name</label><input id="np-name" type="text" placeholder="For example: Example Hill" autocomplete="off"></div>
        <div class="field"><label for="np-folder">Save in</label><div class="with-btn"><input id="np-folder" type="text" spellcheck="false" placeholder="${esc(S.app.projects_home)}" title="${esc(S.app.projects_home)}"><button class="btn" type="button" data-pick="folder" data-for="np-folder" data-title="Folder for the new project">Browse</button></div><small id="np-goes">The project gets a folder of its own there. Leave empty for your Bohemian Wind projects folder.</small></div>
        <details class="more"><summary>Site details <small>optional</small></summary>
          <div class="row3"><div class="field"><label for="np-lat">Latitude</label><input id="np-lat" type="number" step="any"></div>
          <div class="field"><label for="np-lon">Longitude</label><input id="np-lon" type="number" step="any"></div>
          <div class="field"><label for="np-elev">Elevation, m</label><input id="np-elev" type="number" step="any"></div></div>
          <p class="hint">Not needed if the logger files carry the mast's position: it is read from them.</p></details>
        <div class="links" style="margin-top:14px"><button class="btn primary" type="button" data-act="new">Create project</button><button class="btn quiet" type="button" data-act="start-panel" data-panel="">Cancel</button></div>`) + '</div>';
    if (startPanel === 'open') return '<div class="start-form">' + card('Open project', `
        <div class="field"><label for="op-folder">Project folder</label><div class="with-btn"><input id="op-folder" type="text" spellcheck="false" autocomplete="off"><button class="btn" type="button" data-pick="folder" data-for="op-folder" data-title="Project folder">Browse</button></div><small>The folder that holds project.json.</small></div>
        <div class="links" style="margin-top:14px"><button class="btn primary" type="button" data-act="open">Open project</button><button class="btn quiet" type="button" data-act="start-panel" data-panel="">Cancel</button></div>`) + '</div>';
    return '';
  }
  // where the new project will stand, told while its name and folder are typed
  let npAsked = '', npWait = 0;
  function newProjectGoes() {
    clearTimeout(npWait);
    npWait = setTimeout(async () => {
      const name = $('#np-name'), into = $('#np-folder'), at = $('#np-goes');
      if (!name || !into || !at) return;
      if (!name.value.trim()) { npAsked = ''; at.textContent = 'The project gets a folder of its own there. Leave empty for your Bohemian Wind projects folder.'; return; }
      const q = `name=${encodeURIComponent(name.value)}&into=${encodeURIComponent(into.value)}`;
      npAsked = q;
      let said;
      try { const r = await api('/api/project-folder?' + q); said = r.there ? `There is a project in ${r.folder} already: open it, or give another name.` : `The project's folder: ${r.folder}`; } catch (e) { said = e.message; }
      if (npAsked === q && $('#np-goes')) $('#np-goes').textContent = said;
    }, 250);
  }
  // Home (doc 60, A9): one question, the four jobs that need no project, one row of actions, and the sixteen tasks. No account, and no
  // project to set up first.
  // The demonstrations: five public met masts, each on a different kind of ground, with all a project needs to run offline
  let demoPicker = false;
  // month names: MONTHS, defined with the charts
  function demoPickerHtml() {
    const D = S.app.demos || [];
    if (!D.length) return `<section class="demos" id="demos">${card('Demonstrations', '<p class="note">The demonstration files are not in this copy of the program.</p>')}</section>`;
    return `<section class="demos" id="demos" aria-labelledby="demos-h"><div class="demos-head"><h2 id="demos-h">Five demonstrations on real measurements</h2>
        <p class="note">Each is a public met mast from the World Bank's wind measurement campaigns, with its terrain, the buildings round it and a long-term reference, so every calculation runs without the internet. The figures are screening estimates for learning the program, not assessments of these sites.</p></div>
      <div class="demo-grid">${D.map(d => `<article class="demo"><p class="demo-tags"><span class="chip terrain">${esc(d.terrain)}</span>${d.cfd ? '<span class="chip">CFD map included</span>' : ''}</p>
        <h3>${esc(d.name)}</h3><p>${esc(d.about)}</p><p><b>Shows:</b> ${esc(d.shows)}</p>
        <p class="demo-meta">${d.window ? `12 months, ${esc(monthName(d.window[0]))} to ${esc(monthName(d.window[1]))}` : ''}${d.top_height_m ? ` · ${num(d.top_height_m, 0)} m mast` : ''}</p>
        <button class="btn" type="button" data-act="demo" data-site="${esc(d.key)}">Open ${esc(d.name.split(',')[0])}</button></article>`).join('')}</div>
      <p class="hint">Sources: World Bank via ENERGYDATA.info, under a project funded by ESMAP (CC BY 4.0); NASA POWER; SRTM terrain (USGS); OpenStreetMap contributors (ODbL); Microsoft building footprints (CDLA Permissive 2.0).</p>
      <p class="hint">The invented site of earlier versions, which the worked example follows: <button class="btn quiet" type="button" data-act="demo" data-site="">Demo Ridge</button></p></section>`;
  }
  function viewStart() {
    const R = S.recent || [], last = R[0];
    return `<div class="home"><h1>What would you like to do today?</h1>
      ${WAY.first()}
      <div class="home-acts">${last ? `<button class="btn primary" type="button" data-act="resume" data-folder="${esc(last.folder)}" data-view="${esc(last.last_view)}" title="${esc(last.folder)}">Continue ${esc(last.name.length > 22 ? last.name.slice(0, 21) + '…' : last.name)}</button>` : ''}
        <button class="btn${last ? '' : ' primary'}" type="button" data-act="demos-open" aria-expanded="${demoPicker}" aria-controls="demos">Try a demonstration</button>
        <button class="btn" type="button" data-act="start-panel" data-panel="new" aria-expanded="${startPanel === 'new'}">Create project</button>
        <button class="btn" type="button" data-act="start-panel" data-panel="open" aria-expanded="${startPanel === 'open'}">Open project</button>
        </div>
      ${startPanelHtml()}
      ${demoPicker ? demoPickerHtml() : ''}
      ${R.length ? `<h2 class="start-h" style="margin-top:26px">Recent projects</h2><div class="recent-list">${R.map(r => `<button type="button" data-act="open-recent" data-folder="${esc(r.folder)}" data-view="${esc(r.last_view)}"><b>${esc(r.name)}</b><small class="rt">${r.opened ? esc(opened(r.opened)) : ''}</small><small title="${esc(r.folder)}">${r.calcs_run ? `${r.calcs_run} calculation${r.calcs_run === 1 ? '' : 's'} run` : 'Nothing run yet'} · ${esc(shortPath(r.folder, 70))}</small></button>`).join('')}</div>` : ''}
      <section class="mods-home"><div class="start-row"><h2 class="start-h">Or open any of the sixteen tasks</h2><button type="button" class="linkish" data-go="toolbox">Expert toolbox: every tool and every model</button></div>${WAY.board()}</section>
      <p class="hint" style="margin-top:22px">Free wind-project software that runs on your own computer, offline. No account.</p></div>`;
  }

  // A workspace on its own screen: its tasks, each with what it holds, and without a project the way to one.
  const noProject = () => `<section class="card noproj"><h3>No project is open</h3><p class="note">The tools here run on your own files. A project's calculations open with a project.</p>
      <div class="links"><button class="btn small" type="button" data-act="to-start" data-panel="new">Create a project</button><button class="btn small" type="button" data-act="to-start" data-panel="open">Open a project</button><button class="btn small" type="button" data-act="to-start" data-panel="demos">Open a demonstration</button></div></section>`;
  function viewWorkspace(w) {
    return `<div class="page modpage"><header><h1>${esc(w)}</h1><p>${esc(WS_WHY[w])}</p></header>${S.project ? '' : noProject()}${WAY.space(w)}
      <p class="hint" style="margin-top:14px">Each task opens on its own: none has to come before another. Every tool is free to every user.</p></div>`;
  }

  // One line of a module's page: what a calculation, a screen or a tool does, what it needs and what it gives; for what has
  // run in the project, its result. "You add" names what the project does not hold yet.
  function itemRow(m, i) {
    const p = S.project, st = p && i.kind === 'calc' ? stepOf(i.key) : null, r = p && i.kind === 'tool' ? (modState(m).ran || {})[i.key.slice(5)] : null;
    const line = st ? sumLine(i.key, st.result) || i.text : i.key === 'scenarios' && p ? scenarioLine() : i.key === 'compare' && p && p.lineup ? (p.lineup.headline || (p.lineup.result || {}).headline || i.text) : r && r.headline ? r.headline : i.text;
    const asks = p && i.asks ? i.asks.filter(k => !(p.inputs || []).includes(k)) : [];
    const t = asks.length && TB ? TB.tools.find(x => x.key === i.key.slice(5)) : null, add = t ? asks.map(k => (t.params.find(q => q.key === k) || {}).label).filter(Boolean).map(x => small(x.replace(/ \(CSV\)$/, ''))) : [];
    const told = line !== i.text || !i.gives, has = told && !!(st && st.result);       // a result, or a line that no "gives" repeats: shown beside a map as well
    return `<li><button type="button" class="mrow" ${itemGo(i)}><span class="mr-t"><b>${esc(i.title)}</b>${st ? pill(st) : r ? `<small class="ran">Run here ${esc(when(r.at))}</small>` : labelChip(i.label)}</span><span class="mr-w${told ? ' told' : ''}">${esc(line)}</span>
      ${i.needs && !has ? `<span class="mr-n"><i>Needs</i><span>${esc(i.needs)}${add.length ? `<em>You add: ${esc(add.join(', '))}</em>` : ''}</span></span>` : ''}${i.gives && !has ? `<span class="mr-n"><i>Gives</i><span>${esc(i.gives)}</span></span>` : ''}</button></li>`;
  }
  const itemList = (title, m, items) => items.length ? `${title ? `<h2>${title}</h2>` : ''}<ul class="mlist">${items.map(i => itemRow(m, i)).join('')}</ul>` : '';
  // A module on its own screen: the question it answers, what the open project has in it, its tools, its reports, and what stays outside.
  function viewModule(k) {
    const m = modOf(k), p = S.project;
    if (k === 'land' && p) {
      const L = landPanel();
      return stage({ key: 'mod:land', cls: 'landpage', over: outlineBar(), column: `<header><h1>${esc(m.title)}</h1><p>${esc(m.question)}</p></header>${L.head}<div class="smbar"><div class="links">${outlineButton()}</div></div>${L.body}<p class="hint outside"><b>Not here:</b> ${esc(m.outside)}</p>` });
    }
    if (!m) return '<div class="page"><p class="note">There is no module of that name.</p></div>';
    if (k === 'economics' && p) {
      const C = costsPanel(), ran = m.items.filter(i => i.kind === 'tool' && (modState(m).ran || {})[i.key.slice(5)]);
      return `<div class="page modpage costspage"><header><h1>${esc(m.title)}</h1><p>${esc(m.question)}</p></header>${C.head}<div class="mwide">${C.body}${ran.length ? itemList('What its tools said last', m, ran) : ''}</div><p class="hint outside"><b>Not here:</b> ${esc(m.outside)}</p></div>`;
    }
    const own = p ? m.items.filter(i => i.kind !== 'tool' && !['land', 'costs'].includes(i.key)) : [];
    const tools = m.items.filter(i => i.kind === 'tool'), main_ = tools.filter(i => !i.alone), alone = tools.filter(i => i.alone);
    const reports = p && m.key !== 'reporting' && m.reports.length ? `<h2>Reports</h2><div class="links">${m.reports.map(r => `<button class="btn" type="button" data-go="reports">${esc(r.title)}</button>`).join('')}</div>` : '';
    // Environmental and social screening: its seven parts, each with the tools reached from it. With a project, a part's name opens it
    const byPart = m.parts ? m.parts.map(q => { const it = q.items.map(x => m.items.find(i => i.key === x)).filter(i => i && (p ? !i.alone && i.key !== 'baseline' : i.kind === 'tool'));
      return !p && !it.length ? '' : `<section class="mpart"><h2>${p ? `<button type="button" data-go="baseline" data-part="${q.key}">${esc(q.title)}</button>` : esc(q.title)}</h2><p class="note">${esc(q.text)}</p>${it.length ? `<ul class="mlist">${it.map(i => itemRow(m, i)).join('')}</ul>` : ''}</section>`; }).join('') : '';
    const lists = m.parts ? `${byPart}${p ? itemList('On its own, with files of your own', m, alone) : ''}` : `${itemList(p ? 'In this project' : '', m, own)}${itemList(p && own.length ? 'Tools' : '', m, p ? main_ : tools)}${p ? itemList('On its own, with files of your own', m, alone) : ''}`;
    const C = m.card, more = C ? card(esc(C.title), `<ul class="plain said-list">${C.lines.map(t => { const [a, ...r] = t.split(': '); return `<li><b>${esc(a)}.</b> ${esc(r.join(': ').replace(/^./, x => x.toUpperCase()))}</li>`; }).join('')}</ul><p class="hint">${esc(C.note)}</p>`) : '';
    const head = `<header><h1>${esc(m.title)}</h1><p>${esc(m.question)}</p></header>`, outside = `<p class="hint outside"><b>Not in this module:</b> ${esc(m.outside)}</p>`;
    if (p) return stage({ key: 'mod:' + k, cls: 'module-page', column: `${head}<div class="mside">${lists}${more}${reports}</div>${outside}` });
    return `<div class="page modpage">${head}
      <p class="note">No project is open. ${tools.length ? 'These tools run on their own files.' : 'This module opens with a project.'} <a href="#" data-go="home">Open or create a project</a></p>
      <div class="mwide">${lists}${more}</div>${outside}</div>`;
  }

  // Land and constraints, for the open project: what is kept clear, how much each rule takes, and what nobody has checked
  function landPanel() {
    const BL = S.project.baseline;
    const st = stepOf('layout'), r = st.result, L = S.project.layout, busy = !!(job && job.status === 'running');
    const o = OV.data && OV.stamp === ovStamp() ? OV.data : null;
    loadOverview();
    const alerts = lastError && lastError.step === 'buildings' ? errorPanel() : '';
    // an up-to-date layout says what its rules left; without one the same is worked out for the rules as they stand
    const own = r && r.constraints && st.status === 'done' ? r : null;
    if (!own && !busy) loadLand();
    const ln = own || LN.stamp !== lnStamp() ? null : LN.data;
    // until the answer for the rules of now is there, the last figure stays, and says so
    const last = own || ln ? null : LN.folder === S.project.folder && LN.data && LN.data.land ? LN.data.land : r && r.constraints ? r : null;
    const q = own || (ln ? ln.land : last);
    const steps = q ? q.constraints.steps : null;
    const first = steps && steps.length ? steps[0].removed_km2 + steps[0].left_km2 : null;
    const now_ = own ? 'up to date' : last ? (busy ? 'from before the last change' : 'being worked out again after your change ...') : `by the rules as they stand now${q && q.before ? `, before ${q.before}` : ''}`;
    const head = `${busy ? workingPanel() : alerts}${homesNote()}
      ${steps ? `<div class="tiles">${tile('Land left for turbines', `${num(q.constraints.buildable_km2, 1)} <small>km²</small>`, `of ${num(first, 1)} km² looked at; ${esc(now_)}`, true)}
          ${homesKnown(q) ? tile('Kept from homes', `${num(L.rules.receptor_setback_m, 0)} <small>m</small>`, 'a screening value you can change') : tile('Kept from homes', '<span class="tile-words">No homes loaded</span>', 'no distance was kept from any')}
          ${tile('Steepest ground used', `${num(L.rules.slope_max_pct, 0)} <small>%</small>`, 'steeper ground is ruled out')}
          ${o && o.land ? tile('Land rights', `<span class="tile-words">${esc(o.land.state)}</span>`, esc(o.land.note || '')) : ''}</div>`
        : `<p class="note">${ICON.ring}${ln && ln.why ? esc(ln.why) : busy ? 'The land left is worked out when the calculation has finished.' : 'The land left is being worked out ...'}</p>`}`;
    const body = `
      ${card('Baseline assessment <small>what is there, and what it rules out</small>', `<p class="note">${BL ? `${num(BL.features, 0)} features in ${esc(BL.file)}. What each takes from the land, what is not known, and which stated distances the layout keeps.` : 'Start it from open data, bring a baseline file, or add the first feature on the map.'}</p><div class="links"><button class="btn small" type="button" data-go="baseline">${BL ? 'Open the assessment' : 'Start the assessment'}</button></div>`)}
      ${st.status === 'stale' ? `<section class="card warnbox"><h2>${ICON.warn}The layout is out of date</h2><p class="note">Something it rests on has changed since it ran.</p><div class="links"><button class="btn primary" type="button" data-run="layout"${busy ? ' disabled' : ''}>Run Layout and energy again</button></div></section>` : ''}
      <details class="settings" data-fold="land"${(settingsOpen.land ?? !r) ? ' open' : ''}><summary><span class="sf-t">What is kept clear</span><span class="sf-sum">${esc(landLine())}</span><span class="sf-act" aria-hidden="true"></span></summary>
        <div class="settings-grid">${layoutParts().land}</div></details>
      ${steps ? card(`What each rule takes <small>${num(q.constraints.buildable_km2, 1)} km² left${own ? '' : ', ' + esc(now_)}</small>`, table(['Rule', 'Removed, km²', 'Left, km²'], steps.map(s => [esc(s.rule), num(s.removed_km2, 2), num(s.left_km2, 2)]), [1, 2])) : ''}
      ${baselineResult()}${buildingsCard(q)}
      ${o ? card('What is known about the land', table(['Topic', 'State'], o.constraints.concat(o.land ? [o.land] : []).map(x => [esc(x.topic), state_(/confirmed|adequate/.test(x.state) ? 'ok' : 'near', x.state)])) + '<p class="hint">Unknown means nobody has checked. "None mapped" is never "none there".</p>') : ''}`;
    return { head, body };
  }
  // the homes the project holds now, and those a layout was made with
  const noneMapped = () => !!S.project.buildings && !(S.project.buildings.n > 0);      // the open data were asked and hold no building here
  const homesGiven = () => { const L = S.project.layout; return !!((L.buildings_file && !noneMapped()) || L.receptors_file || L.baseline_file); };
  const homesKnown = r => { const o = r && r.receptor_origin; return o ? !o.elsewhere_km && (o.inside || 0) + (o.outside || 0) > 0 : !!(r && r.receptors_in_area); };
  const homesLine = () => homesGiven() ? `${num(S.project.layout.rules.receptor_setback_m, 0)} m from homes` : 'no homes loaded: no distance kept from any';
  // first on the page of the layout and of the land, as long as the project holds no homes
  function homesNote() {
    const r = stepOf('layout').result, given = homesGiven(), off = job && job.status === 'running' ? ' disabled' : '';
    if (given && (!r || homesKnown(r))) return '';
    if (given && r.receptor_origin && r.receptor_origin.elsewhere_km && stepOf('layout').status === 'done') return `<section class="card warnbox homes-note"><h2>${ICON.warn}The homes are of another place</h2><p class="note">The nearest home of the list lies ${num(r.receptor_origin.elsewhere_km, 0)} km from here, so no distance was kept from any home at this site. Give a file of this place, or get the buildings from open data: the area is sent with the question.</p>
      <div class="links"><button class="btn primary" type="button" data-run="buildings"${off}>Get buildings</button><button class="btn" type="button" data-go="mod:land">Use a homes file</button></div></section>`;
    if (given) return `<section class="card warnbox homes-note"><h2>${ICON.warn}This layout was made without homes</h2><p class="note">No distance was kept from any. The project holds homes now: place the turbines again.</p>
      <div class="links"><button class="btn primary" type="button" data-run="layout"${off}>Place the turbines again</button></div></section>`;
    if (noneMapped()) return `<section class="card warnbox homes-note"><h2>${ICON.warn}No homes are loaded</h2><p class="note">The open data hold no building in this area, and that does not mean that nobody lives there. Check on imagery or on site, and give a file with a point for each home.</p>
      <div class="links"><button class="btn primary" type="button" data-go="mod:land">Use a homes file</button></div></section>`;
    return `<section class="card warnbox homes-note"><h2>${ICON.warn}No homes are loaded</h2><p class="note">${r ? 'No distance was kept from any: a turbine may stand close to one.' : 'No distance would be kept from any.'} “Get buildings” asks OpenStreetMap and Microsoft for the buildings of this area, so the area is sent with the question.</p>
      <div class="links"><button class="btn primary" type="button" data-run="buildings"${off}>Get buildings</button><button class="btn" type="button" data-go="mod:land">Use a homes file</button></div></section>`;
  }
  function landLine() {
    const L = S.project.layout, B = S.project.buildings;
    return [L.baseline_file ? 'Site baseline ' + fileName(L.baseline_file) : '', L.boundary_file ? 'boundary set' : 'no boundary set', L.exclusions_file ? 'zones set' : L.baseline_file ? '' : 'no zones set',
      B ? `${num(B.n, 0)} buildings from open data` : L.receptors_file ? 'homes set' : '', homesLine()].filter(Boolean).join('; ');
  }
  // Project economics, for the open project: its cost table, its terms and its own amounts, and the one cost of energy they give (economics/record.py)
  let COST = { of: '', record: null };
  async function loadCost() {
    const p = S.project, of = [p.folder, p.map_mark, JSON.stringify(p.economics), (stepOf('layout').result || {}).at, stepOf('layout').status].join('|');
    if (COST.of === of) return;
    COST = { of, record: COST.record };
    try { const r = await api('/api/cost'); if (COST.of === of) { COST.record = r.record; if (view === 'mod:economics') render(true); } } catch (e) { COST.of = ''; }
  }
  function termField(p) {
    const label = esc(p.label) + (p.unit ? ', ' + esc(p.unit) : ''), help = esc(p.help || '');
    return p.kind === 'choice' ? fSelect('economics', p.key, label, p.choices.map(c => [c, (p.words || {})[c] || c]), { help })
      : p.kind === 'file' ? fText('economics', p.key, label, { pick: 'file', title: p.label, help, placeholder: 'none yet' })
      : p.kind === 'text' ? fText('economics', p.key, label, { help })
      : fNum('economics', p.key, label, { min: p.low, max: p.high, help, placeholder: p.default == null ? 'none' : String(p.default) });
  }
  function costsPanel() {
    setTimeout(loadCost, 0);
    const st = stepOf('layout'), r = st.result, c = r && r.cost, busy = !!(job && job.status === 'running'), R = COST.record && COST.record.cost_of_energy ? COST.record : null, T = S.app.terms, E = S.project.terms;
    const stands = st.status === 'done' ? '' : '; the layout is out of date', per = x => `${esc(x)} per MWh`;
    const tiles = R ? tile('Cost of energy', `${num(R.cost_of_energy, 1)} <small>${per(R.currency)}</small>`, `${esc(R.lengths)} of roads and cables; your cost table${stands}`, true)
          + tile('Capital cost', `${num(R.capital / 1e6, 1)} <small>million ${esc(R.currency)}</small>`, `${num(r.capacity_mw, 1)} MW; ${Object.entries(R.km).map(([k, v]) => `${k} ${num(v, 1)} km`).join(', ')}`)
          + (R.npv == null ? '' : tile('Return', R.irr_pct == null ? 'none' : `${num(R.irr_pct, 1)} <small>% a year</small>`, `at a tariff of ${num(E.tariff_per_mwh, 1)}; before tax and debt`))
          + tile('Energy', `${num(R.energy_gwh, 1)} <small>GWh a year</small>`, 'at the grid connection, from the layout in use')
      : c && c.cost_of_energy_per_mwh ? tile('Cost of energy', `${num(c.cost_of_energy_per_mwh, 1)} <small>${per(c.currency)}</small>`, `a first figure on amounts per MW; ${esc(c.lengths || 'rough lengths')}${stands}`, true)
          + tile('Capital cost', `${num(c.capex / 1e6, 1)} <small>million ${esc(c.currency)}</small>`, `${num(r.capacity_mw, 1)} MW and ${num(c.link_m / 1000, 1)} km of cables and roads`)
          + tile('Cost a year', `${num(c.yearly_cost / 1e6, 2)} <small>million ${esc(c.currency)}</small>`, 'capital recovered over the life, and running cost')
          + tile('Energy', `${num(r.p50_gwh, 0)} <small>GWh a year</small>`, 'the P50 of the layout in use') : '';
    const why = COST.record && COST.record.why ? `<p class="note warn">${ICON.warn}${esc(COST.record.why)}</p>` : '';
    const missing = R && R.missing.length ? `<p class="note">${ICON.warn}${R.missing.length} item${R.missing.length > 1 ? 's' : ''} of the list ${R.missing.length > 1 ? 'have' : 'has'} no amount in your table: ${esc(R.missing.slice(0, 5).join(', '))}${R.missing.length > 5 ? ' and more' : ''}.</p>` : '';
    const head = `${busy ? workingPanel() : ''}${why}${missing}${tiles ? `<div class="tiles">${tiles}</div>` : `<p class="note">${ICON.ring}${r ? 'No costs are entered yet. The program holds no price list: give your own cost table, or amounts per MW for a first figure.' : 'The cost of energy stands here once there is a layout and costs of your own.'}</p>`}`;
    const fields = T.fields.filter(p => !T.more.includes(p.key)), more = T.fields.filter(p => T.more.includes(p.key)), set = more.some(p => ok((S.project.economics || {})[p.key]));
    const terms = card('Terms of this project', `<p class="hint">Every tool that works out a cost reads them here. The starting values are provisional; there is none for a price.</p>
        <div class="beside">${fields.map(termField).join('')}</div><details class="more"${set ? ' open' : ''}><summary>More terms</summary>${more.map(termField).join('')}</details>`);
    const body = `
      ${st.status === 'stale' ? `<div class="links" style="margin:10px 0"><button class="btn primary" type="button" data-run="layout"${busy ? ' disabled' : ''}>Run Layout and energy again</button></div>` : ''}
      <details class="settings" data-fold="costs"${(settingsOpen.costs ?? !tiles) ? ' open' : ''}><summary><span class="sf-t">Costs and terms of this project</span><span class="sf-sum">${E.costs ? esc(fileName(E.costs)) + '; ' : c ? `${num(c.inputs.capex_per_mw, 0)} ${esc(c.currency)} per MW; ` : 'No costs; '}${num(E.years, 0)} years at ${num(E.return_pct, 1)} %${E.ageing_pct ? `; ageing ${num(E.ageing_pct, 2)} % a year` : ''}${String(E.build_pct) !== '100' ? `; built over ${String(E.build_pct).split(/[,;]/).length} years` : ''}</span><span class="sf-act" aria-hidden="true"></span></summary>
        <div class="settings-grid">${terms}${layoutParts().costs}</div></details>`;
    return { head, body };
  }
  // the terms that a run took of its own, beside those of the project: with one click they count everywhere
  function ownTerms(rec) {
    const p = S.project, T = S.app.terms;
    if (!p || rec.example || !String(rec.folder || '').startsWith(p.folder)) return '';
    const plain = v => String(v ?? '').replace(/\s/g, ''), said = v => typeof v === 'number' ? num(v, 2).replace(/\.?0+$/, '') : fileName(String(v));
    const other = (T.of[rec.tool] || []).filter(k => ok(rec.inputs[k]) && plain(rec.inputs[k]) !== plain(p.terms[k]));
    if (!other.length) return '';
    const words = other.map(k => { const f = T.fields.find(x => x.key === k); const u = f.unit ? ' ' + esc(f.unit) : ''; return `${esc(f.label)}: ${esc(said(rec.inputs[k]))}${u} here, ${ok(p.terms[k]) ? esc(said(p.terms[k])) + u : 'nothing'} in the project`; });
    return `<section class="card own-terms"><p class="note">This run took ${other.length > 1 ? 'values' : 'a value'} of its own. ${words.join('. ')}.</p><div class="links"><button class="btn small" type="button" data-act="terms-keep" data-values="${esc(JSON.stringify(Object.fromEntries(other.map(k => [k, rec.inputs[k]]))))}">Use ${other.length > 1 ? 'these' : 'it'} in the whole project</button></div></section>`;
  }

  // ---------- scenarios (U6): every kept layout with its parent, side by side, restorable without a rerun ----------
  const SC = { preview: null, for: '' };     // the preliminary figures of the draft in use, while it has not been run
  function scenarioLine() {
    const T = (S.project || {}).scenarios || { scenarios: [] };
    return T.scenarios.length ? `${T.scenarios.length} kept${T.current ? ', ' + T.current + ' in use' : ''}. Duplicate, rename, compare and restore without copying folders.` : 'Keep a layout as a scenario, try a change from it, and come back to it without running it again.';
  }
  const signed = (v, d) => v == null ? '–' : (v > 0 ? '+' : v < 0 ? '−' : '±') + num(Math.abs(v), d);
  // ---------- Reports (doc 61, part 5): what can be written now, with what it rests on and what is still open ----------
  let REP = null;          // { folder, stamp, rows } from /api/reports, for the project open
  const repStamp = () => smStamp();      // what a report can say follows every change of the project: a setting, a run, a tool, the layout that is chosen
  function loadReports(force) {
    if (!S.project || (!force && REP && REP.stamp === repStamp())) return;
    const stamp = repStamp(), folder = S.project.folder;
    api('/api/reports').then(d => { REP = { folder, stamp, rows: d.reports, by: d.details }; if (view === 'reports') mainAgain(); }).catch(e => toast(e.message, true));
  }
  // Report details: who the reports are from. Optional, kept in the project and on this computer, never sent anywhere.
  const DET = { open: false, draft: null };
  function detailsCard(by) {
    if (!by) return '';
    const v = k => esc((DET.draft && k in DET.draft ? DET.draft[k] : by[k]) || '');
    const f = (k, label, ph, help) => `<div class="field"><label for="rd-${k}">${label}</label><input id="rd-${k}" data-rd="${k}" type="text" value="${v(k)}" placeholder="${esc(ph)}" spellcheck="false" autocomplete="off">${help ? `<small>${help}</small>` : ''}</div>`;
    return `<details class="card rep-by" id="rep-by"${DET.open ? ' open' : ''}><summary><b>${by.named ? `Prepared by: ${esc(by.who)}` : 'Your reports name nobody yet'}</b> <span>${by.named ? 'Change the report details' : 'Add your name, organisation and logo'}</span></summary>
      <p class="note">Your reports are yours. These details go on the cover, in the header and foot and in the file itself. All are optional; with no name a report says "Preparer not named". They stay in this project and on this computer for your next one.</p>
      <div class="row2">${f('name', 'Name', 'Your name')}${f('organisation', 'Organisation', 'Company, university or none')}</div>
      <div class="field"><label for="rd-logo">Logo</label><div class="with-btn"><input id="rd-logo" data-rd="logo" type="text" value="${v('logo') === 'true' ? '' : v('logo')}" placeholder="${by.logo ? 'A logo is kept: choose another to replace it' : 'A PNG or JPEG picture'}" spellcheck="false" autocomplete="off"><button class="btn" type="button" data-pick="file" data-for="rd-logo" data-title="Logo for your reports (PNG or JPEG)">Browse</button>${by.logo ? '<button class="btn quiet" type="button" data-act="report-logo-off">Remove</button>' : ''}</div></div>
      <div class="row2">${f('prefix', 'Prefix for document numbers', 'For example AB-', '')}${f('footer', 'Line at the foot of the page', 'For example your address or terms', '')}</div>
      <div class="links"><button class="btn primary" type="button" data-act="report-details">Save the details</button></div>
      <p class="hint">Reports written before stay as they were: create them again to carry new details. No calculation reads these, so nothing goes out of date.</p></details>`;
  }
  function viewReports() {
    const p = S.project, g = p.workflow, mine = g && g.report ? g.report.key : '', busy = !!(job && job.status === 'running');
    if (!REP || REP.folder !== p.folder || REP.stamp !== repStamp()) { loadReports(); }
    const rows = REP && REP.folder === p.folder ? REP.rows : null;
    const calcWords = r => r.calculations.length ? r.calculations.map(c => `${esc(c.title)}: ${esc((STATUS_WORD[c.state] || c.state).toLowerCase())}`).join(' · ') : '';
    const row = r => {
      const state = !r.can_create ? `<span class="runstate none">${ICON.ring}${esc(r.why_not)}</span>`
        : !r.calculations.length ? `<span class="runstate none">${ICON.ring}No calculation needed first</span>`
        : r.up_to_date ? `<span class="runstate complete">${ICON.check}Calculations up to date</span>` : `<span class="runstate stale">${ICON.warn}Out of date</span>`;
      const files = r.files.length ? `<div class="links rep-files">${r.files.map(f => `<a href="${fileUrl(f, REP.stamp)}" target="_blank" rel="noopener">${esc(f.split('/').pop())}</a>`).join('')}</div>${r.older ? `<small class="rep-older">${ICON.warn}It does not hold today's results: create it again.</small>` : ''}` : '';
      return `<tr${r.key === mine ? ' class="cur"' : ''} id="rep-${esc(r.key)}"><td><b>${esc(r.title)}</b>${r.key === mine ? ' <span class="chip cur">This workflow\'s report</span>' : ''}<br><small>${esc(r.holds)}</small>
          ${r.based_on ? `<br><small>${esc(r.based_on)}</small>` : ''}${r.again ? `<small class="rep-older">${ICON.warn}${esc(r.again.text)}</small><div class="links rep-again">${r.again.tools.map(t => `<button class="btn small" type="button" data-act="tool-again" data-tool="${esc(t.key)}"${busy ? ' disabled title="A calculation is running"' : ''}>Run “${esc(t.title)}” again</button>`).join('')}</div>` : ''}${files}</td>
        <td>${state}${calcWords(r) ? `<br><small>${calcWords(r)}</small>` : ''}</td>
        <td>${r.open ? `<button class="linkish" type="button" data-rep-open="${esc(r.key)}">${r.open} point${r.open === 1 ? '' : 's'} open</button>` : '<small>None recorded</small>'}</td>
        <td>${repButton(r, mine, busy)}</td></tr>
        ${repOpen === r.key && r.open ? `<tr class="rep-points"><td colspan="4">${list(r.open_points)}</td></tr>` : ''}`;
    };
    return `<div class="page step-page reports-page"><header><div class="step"><a href="#" data-ws="Decide">Decide</a></div><h1>${esc(modOf('reporting').title)}</h1>
        <p>Write a report from the results as they stand. Creating one runs no calculation, and a report whose calculations are out of date is held back until they run again. Every report lists the points still open on its first page.</p></header>
      ${rows ? detailsCard(REP.by) : ''}
      ${rows ? card('', `<div class="tablewrap"><table class="reports"><colgroup><col class="c1"><col class="c2"><col class="c3"><col class="c4"></colgroup><thead><tr><th>Report</th><th>Calculations</th><th>Open points</th><th><span class="sr">Action</span></th></tr></thead><tbody>${rows.map(row).join('')}</tbody></table></div>`)
        : card('', '<p class="note">Reading where each report stands ...</p>')}
      <p class="hint">${esc(S.app.notice)}</p></div>`;
  }
  let repOpen = null;
  // Reports are written one at a time. One that is asked for meanwhile waits in line, and a second click takes it off the line again.
  const REPQ = { on: false, now: '', wait: [], folder: '' };
  function askReport(key) {
    if (REPQ.now === key) return;
    if (REPQ.folder !== S.project.folder) { REPQ.wait = []; REPQ.folder = S.project.folder; }
    const at = REPQ.wait.indexOf(key);
    if (at >= 0) REPQ.wait.splice(at, 1); else REPQ.wait.push(key);
    if (REPQ.on) { if (view === 'reports') mainAgain(); return; }
    REPQ.on = true;
    writeReports().finally(() => { REPQ.on = false; REPQ.now = ''; });
  }
  async function writeReports() {
    const many = () => REPQ.wait.length > 0;
    let line = false;                                    // more than one was asked for: none opens a window of its own over the others
    while (REPQ.wait.length) {
      if (!S.project || S.project.folder !== REPQ.folder) { REPQ.wait = []; break; }
      if (job && job.status === 'running') { line = true; await new Promise(r => setTimeout(r, 700)); continue; }      // a calculation was started meanwhile: the line waits for it
      const key = REPQ.now = REPQ.wait.shift();
      line = line || many();
      if (view === 'reports') mainAgain();
      let made = null;
      try {
        const d = await api('/api/report', { key });
        S = d.state; REP = { folder: S.project.folder, stamp: repStamp(), rows: d.reports, by: (REP || {}).by };
        made = d.made; line = line || many();
        toast(`${made.title} written: ${made.files.length} file${made.files.length === 1 ? '' : 's'}.${many() ? ` ${REPQ.wait.length} more to write.` : ''}`);
      } catch (e) { toast(e.message, true); }            // the next in line still gets its turn
      REPQ.now = '';
      render(true);
      const first = made && made.files[0];
      if (first && !line && /\.(html|pdf)$/i.test(first)) window.open(fileUrl(first, made.at), '_blank', 'noopener');
    }
  }
  const repButton = (r, mine, busy) => {
    const now = REPQ.now === r.key, at = REPQ.folder === (S.project || {}).folder ? REPQ.wait.indexOf(r.key) : -1;
    if (now) return `<button class="btn" type="button" data-rep="${esc(r.key)}" disabled>Writing ...</button>`;
    if (at >= 0) return `<button class="btn" type="button" data-rep="${esc(r.key)}" title="It is written after the one before it. Click to take it off the line.">In line${REPQ.wait.length > 1 ? `, ${at + 1}` : ''}</button>`;
    return `<button class="btn${r.key === mine ? ' primary' : ''}" type="button" data-rep="${esc(r.key)}"${!r.can_create ? ` disabled title="${esc(r.why_not)}"` : busy ? ' disabled title="A calculation is running: reports can be written once it has finished"' : ''}>Create</button>`;
  };

  // one table for all layouts (comparison.py): energy, losses, lengths, homes, ground, costs. Asked for once for each state of the project
  const SIDE = { of: '', asked: '', data: null, base: '' };
  async function askSide() {
    const of = smStamp() + '|' + SIDE.base;
    if (SIDE.of === of || SIDE.asked === of) return;
    SIDE.asked = of;
    let d;
    try { d = await api('/api/layouts/table?base=' + encodeURIComponent(SIDE.base)); } catch (e) { d = { trouble: e.message, layouts: [], rows: [] }; }
    if (SIDE.asked !== of) return;
    SIDE.data = d; SIDE.of = of; SIDE.asked = ''; SIDE.folder = S.project ? S.project.folder : '';
    if (view === 'scenarios') mainAgain();
  }
  function sideTable(R) {
    const of = smStamp() + '|' + SIDE.base, d = SIDE.data && SIDE.folder === S.project.folder ? SIDE.data : null;
    if (SIDE.of !== of) askSide();
    if (!d) return card('All layouts side by side', '<p class="note" role="status">Putting the layouts side by side ...</p>');
    if (d.trouble) return card('All layouts side by side', `<p class="note warn">${esc(d.trouble)}</p>`, 'warnbox');
    const L = d.layouts, kept = Object.fromEntries(R.map(r => [r.name, r])), base = L.find(x => x.name === d.base) || L[0];
    if (!base) return '';
    const far = q => { if (!q) return ''; const bad = q.filter(x => x.too_near.length); return bad.length ? state('over', `Stated distance not kept: ${esc(bad.map(x => `${x.place} (${x.too_near.slice(0, 6).join(', ')}${x.too_near.length > 6 ? ' ...' : ''})`).join('; '))}`) : state('ok', 'Stated distances kept'); };
    const head = L.map(x => { const r = kept[x.name];
      return `<th scope="col"${x.in_use ? ' class="cur"' : ''}><b>${esc(x.name)}</b><span class="tags">${x.in_use ? '<span class="chip cur">In use</span>' : ''}${x.chosen ? `<span class="chip chosen-c" title="Marked ${esc(x.chosen_at)}">Chosen by you</span>` : ''}</span>
        ${r ? `<div class="links scn-acts">${r.current ? '' : `<button class="btn small" type="button" data-scn="restore" data-name="${esc(r.name)}"${r.restorable ? '' : ' disabled title="Kept by an earlier version without its run: use its positions and run Layout and energy, then Noise and shadow flicker"'}>Restore</button>`}
          <button class="btn quiet small" type="button" data-scn="choose" data-name="${esc(r.name)}" aria-pressed="${x.chosen}" title="A mark of your own: no figure changes, and the reports name it as chosen by you">${x.chosen ? 'Take the mark off' : 'Mark as chosen'}</button>
          <button class="btn quiet small" type="button" data-scn="rename-open" data-name="${esc(r.name)}">Rename</button>${r.current ? '' : `<button class="btn quiet small" type="button" data-scn="delete" data-name="${esc(r.name)}">Delete</button>`}</div>
          ${SC.rename === r.name ? `<div class="with-btn"><input id="scn-rename" type="text" value="${esc(r.name)}" aria-label="New name for ${esc(r.name)}" spellcheck="false" autocomplete="off"><button class="btn" type="button" data-scn="rename" data-name="${esc(r.name)}">Save name</button></div>` : ''}`
          : '<small>Not kept yet: keep it above to have it here for good.</small>'}</th>`; }).join('');
    const cell = (x, r) => { const v = x.values[r.key], w = x.says[r.key], b = base.values[r.key], land = r.key.startsWith('land:');
      if (v == null) return `<td class="num"><small>${esc(w || '–')}</small></td>`;
      const diff = x === base || b == null || Math.abs(v - b) < 0.5 * 10 ** -r.digits ? '' : `<small class="diff">${signed(v - b, r.digits)}</small>`;
      return `<td class="num">${r.key === 'capital' ? num(v / 1e6, 1) + ' M' : num(v, r.digits)}${land && w ? ` <small>${esc(w)}</small>` : ''}${r.key === 'capital' && x !== base && b != null && Math.abs(v - b) >= 5e4 ? `<small class="diff">${signed((v - b) / 1e6, 1)} M</small>` : r.key === 'capital' ? '' : diff}</td>`; };
    const body = d.groups.map(([g, n]) => `<tr class="grp"><th colspan="${L.length + 1}" scope="colgroup">${esc(n)}</th></tr>` + d.rows.filter(r => r.group === g).map(r => `<tr><th scope="row">${esc(r.label)}${r.unit ? ` <small>${esc(r.unit)}</small>` : ''}</th>${L.map(x => cell(x, r)).join('')}</tr>`).join('')
      + (g === 'lengths' ? `<tr><th scope="row">What they rest on</th>${L.map(x => `<td class="num"><small>${esc(x.lengths || '–')}</small></td>`).join('')}</tr>` : '')).join('')
      + (R.some(r => r.stated) ? `<tr><th scope="row">Stated distances</th>${L.map(x => `<td>${far((kept[x.name] || {}).stated)}</td>`).join('')}</tr>` : '');
    const why = L.filter(x => x !== base).map(x => `<li><b>${esc(x.name)}</b>${x.parent ? ` <small>from ${esc(x.parent)}</small>` : ''}<span>${esc(cap(x.changed.join('; ')))}.</span>${x.why.map(t => `<span>${esc(t)}</span>`).join('')}${x.mind.map(t => `<span class="mind">${ICON.warn}${esc(t)}</span>`).join('')}</li>`).join('');
    return card('All layouts side by side', `<div class="tablewrap sidewrap"><table class="side"><thead><tr><td><div class="field"><label for="side-base">Changes against</label><select id="side-base">${L.map(x => `<option${x === base ? ' selected' : ''}>${esc(x.name)}</option>`).join('')}</select></div></td>${head}</tr></thead><tbody>${body}</tbody></table></div>
        ${why ? `<h3>What changed, and why</h3><ul class="whys">${why}</ul>` : ''}
        <p class="hint">Every figure comes from the layout's own completed run. The ground is counted by the parcels, the register and the zones as they stand now: your own record, and no title search. The costs stand on your costs and terms of today. There is no score: which one to build is your decision.</p>`);
  }
  function viewScenarios() {
    const p = S.project, T = p.scenarios || { scenarios: [], drafts: [] }, lay = stepOf('layout'), env = stepOf('environment');
    const R = T.scenarios;
    const drafts = (T.drafts || []).map(d => {
      const pv = d.in_use && SC.preview && SC.for === d.key ? SC.preview : null;
      return `<div class="draft"><p><b>${esc(d.name)}</b> <span class="chip prelim">Draft</span> ${d.parent ? `from ${esc(d.parent)}` : ''}${d.changes.length ? ': ' + esc(d.changes.join('; ')) : ''} · ${d.turbines.length} turbines</p>
        ${pv ? `<p class="note"><span class="chip prelim">Preliminary</span> ${pv.total_gwh == null ? 'No preview: a turbine stands off the wind map.' : `about ${num(pv.total_gwh, 1)} GWh a year (${signed(pv.change_gwh, 1)} against the completed run), ${num(pv.capacity_mw, 1)} MW.`} ${esc(pv.method)} Never saved and never in a report.</p>` : ''}
        ${d.in_use ? `<p class="note">The layout takes these positions as given. Until it runs, energy, wakes, noise, flicker, lengths and cost are <b>out of date</b> for this draft, and export holds them back.</p>
          <div class="links"><button class="btn primary" type="button" data-scn="run">Run updated layout</button></div>`
          : `<div class="links"><button class="btn" type="button" data-lay="use" data-name="${esc(d.name)}">Use these positions</button><button class="btn quiet" type="button" data-scn="delete" data-draft="1" data-name="${esc(d.name)}">Delete</button></div>`}</div>`;
    }).join('');
    const notKept = lay && lay.result && lay.status === 'done' && !T.current;
    const ids = lay && lay.result ? lay.result.positions.map(q => q.id) : [];
    const fromOpts = R.map(r => `<option${r.current ? ' selected' : ''}>${esc(r.name)}</option>`).join('');
    const c = (p.layouts || {}).compare;
    return `<div class="page"><header><h1>Scenarios</h1>
        <p>Each scenario is a layout kept with its completed run. Restoring one brings its results back without running anything again.</p></header>
      ${!lay || !lay.result ? card('No layout yet', '<p class="note">Run Layout and energy to have a first layout. Keep it here as a scenario, then try changes from it.</p><div class="links"><button class="btn" type="button" data-go="layout">Go to Layout and energy</button></div>') : ''}
      ${notKept ? card('Keep the layout you have now', `<p class="note">The completed layout (${num(lay.result.n_placed, 0)} turbines, ${num(lay.result.p50_gwh, 1)} GWh a year) is not kept yet.${env && env.status === 'done' ? '' : ' Run Noise and shadow flicker first if you want its screening kept with it.'}</p>
          <div class="field"><label for="scn-keep">Name</label><div class="with-btn"><input id="scn-keep" type="text" placeholder="${R.length ? 'Layout B' : 'Original layout'}" spellcheck="false" autocomplete="off"><button class="btn" type="button" data-scn="keep">Keep as a scenario</button></div></div>`) : ''}
      ${R.length ? sideTable(R) : ''}
      ${drafts ? card('Drafts', drafts) : ''}
      ${R.length ? card('New scenario from a kept one', `<div class="row2"><div class="field"><label for="scn-base">From</label><select id="scn-base">${fromOpts}</select></div>
          <div class="field"><label for="scn-new">Name</label><input id="scn-new" type="text" placeholder="Reduced impact" spellcheck="false" autocomplete="off"></div></div>
          <fieldset class="field"><legend>Remove turbines</legend><div class="checks">${ids.map(id => `<label><input type="checkbox" data-scn-rm="${esc(id)}"> ${esc(id)}</label>`).join('')}</div>
          <small>The turbines of the layout in use. To move turbines, make the scenario, then drag them on the map of the layout.</small></fieldset>
          <div class="links"><button class="btn" type="button" data-scn="new">Make the scenario</button></div>`) : ''}
      ${R.length >= 2 ? `<details class="card more"${c || WAY.advanced() ? ' open' : ''}><summary><b>Compare two, turbine by turbine</b></summary><div style="margin-top:10px"><div class="row2"><div class="field"><label for="ly-a">Compare</label><select id="ly-a">${R.map((r, i) => `<option${i === 0 ? ' selected' : ''}>${esc(r.name)}</option>`).join('')}</select></div>
          <div class="field"><label for="ly-b">with</label><select id="ly-b">${R.map((r, i) => `<option${i === R.length - 1 ? ' selected' : ''}>${esc(r.name)}</option>`).join('')}</select></div></div>
          <div class="links"><button class="btn" type="button" data-lay="compare">Compare the two</button></div>
          ${twoLayouts(c)}</div></details>` : ''}
      ${byMetres()}
      <p class="hint">Scenarios live in the project's layouts folder: the positions as GeoJSON any GIS opens, the figures as JSON, and a copy of each completed run so that it can be restored.</p></div>`;
  }
  async function scenarioPreview() {
    const T = (S.project || {}).scenarios || {}, d = (T.drafts || []).find(x => x.in_use), lay = stepOf('layout');
    if (!d || !lay || !lay.result) { SC.preview = null; return; }
    const key = d.key + '|' + d.turbines.join(',') + '|' + lay.result.at;
    if (SC.for === d.key && SC.key === key) return;
    const ids = new Set(d.turbines), turbines = lay.result.positions.filter(q => ids.has(q.id)).map(q => ({ id: q.id, lat: q.lat, lon: q.lon }));
    if (d.changes.some(x => / moved /.test(x)) || !turbines.length) return;     // moves are previewed on the site map
    try { SC.preview = await api('/api/preview', { turbines }); SC.for = d.key; SC.key = key; if (view === 'scenarios') mainAgain(); } catch (e) { SC.preview = null; }
  }

  // A kept run comes back with the settings it was made with. What that changes is said before it happens, and so is a layout that is not kept
  async function restoreScenario(name) {
    const q = await api('/api/scenario?name=' + encodeURIComponent(name)), C = q.changes;
    let keep = true;
    if (C.length || q.unkept) {
      const r = await askFirst(`Restore ${name}?`,
        (C.length ? `<p>Its completed results come back with the settings they were made with. This changes:</p>
          <div class="tablewrap"><table><thead><tr><th>Setting</th><th>Now</th><th>With ${esc(name)}</th></tr></thead><tbody>${C.slice(0, 14).map(x => `<tr><td>${esc(x.what)}</td><td>${esc(x.now)}</td><td>${esc(x.then)}</td></tr>`).join('')}</tbody></table></div>
          ${C.length > 14 ? `<p class="note">And ${C.length - 14} more.</p>` : ''}` : '<p>Its completed results come back. The settings are the same as now.</p>')
        + ((q.moved_aside || []).length ? `<p class="note">${esc(q.moved_aside.join(', '))}: the file of now stays in the project, in constraints/earlier.</p>` : '')
        + (q.why_stale ? `<p class="note">${ICON.warn}The layout is out of date then. ${esc(q.why_stale)}</p>` : '')
        + (C.length ? '<p class="note">To keep the settings of now, take only its positions: the layout then has to run again.</p>' : ''),
        [['restore', 'Restore it with its settings'], ...(C.length ? [['use', 'Take only its positions']] : []), ['back', 'Leave everything as it is']],
        { ticks: q.unkept ? [['keep', 'Keep the layout of now as a scenario first: it is not kept yet']] : [] });
      if (r.answer === 'back') return;
      if (r.answer === 'use') { S = await api('/api/layout', { action: 'use', name }); toast(`The layout takes the positions of ${name}, with the settings of now. Run Layout and energy, then Noise and shadow flicker.`); render(true); return; }
      keep = r.keep !== false;
    }
    S = await api('/api/layout', { action: 'restore', name, keep_first: keep });
    SC.rename = null; SC.preview = null; SC.for = '';
    toast(`${name} is in use again, with its completed results. Nothing was run.`);
    render(true);
  }
  async function deleteScenario(name, draft) {
    const { answer } = await askFirst(`Delete ${name}?`, `<p>${draft ? 'Its positions go from the project.' : 'Its positions, its figures and the copy of its completed run go from the project.'} This cannot be undone.</p><p class="note">The layout in use and every other scenario stay as they are.</p>`,
      [['delete', 'Delete it'], ['back', 'Keep it']], { careful: true });
    if (answer !== 'delete') return;
    S = await api('/api/layout', { action: 'delete', name });
    toast(`${name} is deleted.`);
    render(true);
  }

  // ---------- model comparison (U5): every model on this site, never ranked without a withheld measurement ----------
  function viewCompare() {
    const p = S.project, rec = p.lineup, map = stepOf('map');
    const running = job && job.tool === 'model_lineup' && job.status === 'running';
    const stale = rec && (rec.out_of_date || []).length;
    const go = `<div class="links"><button class="btn${rec ? '' : ' primary'}" type="button" data-act="lineup"${running || !map.result ? ' disabled' : ''}>${rec ? 'Run the comparison again' : 'Run the comparison'}</button></div>`;
    let h = `<div class="page"><header><h1>Model comparison</h1>
      <p>Every wind flow model that can run on this site, and every wake model on its layout, side by side. Agreement between models is not accuracy: only a measurement neither was tied to can say which is closer.</p></header>`;
    if (!map.result) return h + card('Nothing to compare yet', '<p class="note">The comparison runs on a project with a wind map; with a layout it adds energy and wakes.</p><div class="links"><button class="btn" type="button" data-go="map">Go to Wind map</button></div>') + '</div>';
    if (running) h += workingPanel();
    if (!rec) return h + card('Not run yet', `<p class="note">It takes from seconds to a minute: each method is run on this project's terrain and wind, and each wake model on its layout. CFD is shown only if it has been run in Wind map.</p>${go}`) + '</div>';
    const r = rec.result, d = r.data || {}, F = d.flow || [], W = d.wake || [];
    h += card('Wind flow', `<div class="evhead"><b>Run ${esc(rec.at)}</b><span>Wind at ${num(d.height_m, 0)} m · energy preliminary (the layout's turbines scaled by each method's wind) · screening estimates</span></div>
      ${stale ? `<p class="note warn">Out of date: ${esc(rec.out_of_date.join(' '))}</p>` : ''}
      <div class="tablewrap"><table class="fitcols"><thead><tr><th>Method</th><th class="num">Mean wind, m/s</th><th class="num">At turbines, m/s</th><th class="num">Energy, GWh a year<br><span class="chip prelim">Preliminary</span></th><th>Evidence</th></tr></thead>
      <tbody>${F.map(x => `<tr><td>${esc(x.model)}${x.reference ? ' <span class="chip cur">In use</span>' : ''}<br><small>${x.stored_run_s != null ? `stored run, computed in ${num(x.stored_run_s / 60, 0)} min` : num(x.seconds, 1) + ' s'} · ${x.against_reference ? `against the map in use: ${num(x.against_reference.agree_share_pct, 0)} % close, ${num(x.against_reference.review_share_pct, 0)} % review, ${num(x.against_reference.look_share_pct, 0)} % investigate` : 'the reference: zero difference with itself'}</small></td>
        <td class="num">${num(x.mean_ms, 2)}</td><td class="num">${num(x.mean_at_turbines_ms, 2)}</td><td class="num">${x.energy_gwh == null ? '–' : num(x.energy_gwh, 1)}</td><td>${labelChip(x.label)}</td></tr>`).join('')}</tbody></table></div>
      ${(d.skipped || []).filter(s => !W.find(w => w.model === s.model)).length ? `<p class="hint">Not run here: ${esc(d.skipped.map(s => `${s.model} (${s.why})`).join('; '))}.</p>` : ''}`);
    h += card('Is one of them right?', `<p class="note">${esc(d.withheld)}</p><p class="note">${esc((r.cautions || [])[1] || '')}</p>`, 'warnbox');
    (r.images || []).forEach(im => { h += `<figure class="card mapcard"><a href="${toolFileUrl(rec, im.file)}" target="_blank" rel="noopener"><img src="${toolFileUrl(rec, im.file)}" alt="${esc(im.alt || '')}" loading="lazy"></a><figcaption>${esc(im.alt || '')}</figcaption></figure>`; });
    if (W.length) h += card('Wake models on this layout', `<div class="evhead"><span>Same wind at every turbine, ${esc(d.curve || 'a generic curve')} and the same turbulence for every model: the losses are for comparing models, not the layout's own figures</span></div>
      <div class="tablewrap"><table class="fitcols"><thead><tr><th>Model</th><th class="num">Wake loss, %</th><th class="num">After wakes, GWh a year</th><th>Evidence</th></tr></thead>
      <tbody>${W.map(x => `<tr><td>${esc(x.model)}${x.reference ? ' <span class="chip cur">In use</span>' : ''}<br><small>${num(x.seconds, 2)} s</small></td><td class="num">${num(x.wake_loss_pct, 2)}</td><td class="num">${num(x.after_wakes_gwh, 1)}</td><td>${labelChip(x.label)}</td></tr>`).join('')}</tbody></table></div>
      <p class="hint">Spread between the models: ${num(Math.min(...W.map(w => w.wake_loss_pct)), 2)} to ${num(Math.max(...W.map(w => w.wake_loss_pct)), 2)} %. The spread is a measure of what is not known about this layout's wake loss.</p>`);
    const T = Object.entries(d.turbines || {});
    if (T.length && F.length > 1) h += card('Turbine by turbine', selTable(['Turbine', ...F.map(x => esc(x.model) + ', m/s')], T.map(([id, v]) => ['turbine:' + id, [esc(id), ...F.map(x => num(v[x.key], 2))]]), F.map((_, i) => i + 1)));
    return h + go + `<p class="hint">Saved in ${esc(rec.folder)} with its record (run.json). Also as a tool: “Every model on this site”, from the command line and the assistant.</p></div>`;
  }

  // ---------- overview ----------
  function sumLine(key, r) {
    if (!r) return STEP[key].short;
    if (key === 'data' && r.measured === false) return `${num(r.mean_ws, 2)} m/s at ${num(r.height_m, 0)} m, not measured (${(r.source || {}).name || 'no mast'})`;
    if (key === 'data') return `${num(r.mean_ws, 2)} m/s at ${num(r.top_height_m, 0)} m (all records), ${num(r.recovery_pct, 1)} % valid, ${day(r.period[0])} to ${day(r.period[1])}`;
    if (key === 'longterm') return `Factor ${num(r.factor, 3)}: long-term mean ${num(r.long_term, 2)} m/s at ${num(r.height_m, 0)} m`;
    if (key === 'map') return `${num(r.min_ws, 1)} to ${num(r.max_ws, 1)} m/s at ${num(r.height_m, 0)} m over ${num(r.area_km2, 0)} km²`;
    if (key === 'layout') return `${r.n_placed} turbines, ${num(r.capacity_mw, 1)} MW, P50 ${num(r.p50_gwh, 0)} GWh a year`;
    if (key === 'environment') return `${num(r.noise.over_limit, 0)} of ${num(r.noise.n_receptors, 0)} homes over the noise level, ${num(r.flicker.over_limit, 0)} over a flicker limit`;
    return `${r.files.length + 1} files in ${r.folder}`;
  }

  // The work that is going on: what it is, how long such work takes, "Stop", and the working log. The same card on every page.
  const cfdJob = () => S.project && S.project.map.engine === 'cfd' && ['map', 'layout', 'environment', 'pack'].includes(job.current || job.steps[0]) || ['tool:cfd_cell_check', 'tool:cfd_solvers'].includes(job.steps[0]);
  function workingPanel() {
    const many = job.steps.length > 1 ? ` (${runPos()})` : '', tool = !!job.tool, cfd = cfdJob();
    const cut = cfd ? ` If this page stops answering, ${esc(small(S.app.stop_outside || ''))}` : '';
    return `<section class="card workcard" aria-live="polite"><div class="working">${ICON.cups}<div><div class="work-h"><h2 id="w-title">Working: ${esc(small(jobTitle()))}${many}</h2>${stopButton()}</div>
      <p class="note">${cfd && !(tool && job.tool === 'cfd_solvers') ? `A CFD run takes from minutes to hours: the log says how long at this computer's own pace.${S.app.asks_on_close ? ' You can close this window: Bohemian Wind then asks whether to stop the run or to keep it running.' : ' You can close this page: the run goes on.'}${cut}`
        : `This can take from a few seconds to a few minutes.${tool ? ' The result appears here.' : ''}${cut}`} You can look at other pages meanwhile.</p>
      <div class="logbox" id="w-log">${logLines.slice(-60).map(l => `<div>${esc(l)}</div>`).join('')}</div></div></div></section>`;
  }

  // A run that did not finish says what is missing, what it affects and how to go on. The settings stay
  // as they were typed and the last completed result stays on the page; nothing missing is ever shown as zero.
  const RECOVER = {
    import: () => ({ head: 'We couldn’t read this file. Check the supported formats or choose another file.',
      more: `<p class="note"><b>Tried:</b> ${esc(S.project ? S.project.data.folder || 'no folder chosen' : '')}</p><p class="note"><b>Supported:</b> ${esc(S.app.formats || '')}</p>`,
      acts: '<button class="btn primary" type="button" data-act="choose-data">Choose another file</button>' }),
    terrain: () => ({ head: 'Terrain is unavailable for this boundary. Terrain-dependent results are paused.',
      more: '<p class="note">Nothing is asked of the internet until you run it again. The mast analysis, the boundary and every tool that needs no terrain stay available.</p>',
      acts: '<button class="btn primary" type="button" data-act="load-terrain">Load local terrain</button>' }),
    cancelled: () => ({ head: 'You stopped this run.', icon: ICON.ring, more: '', acts: '', again: 'Run again' }),
    no_homes: () => ({ head: 'No homes are loaded, so there is nothing to screen.',
      more: '<p class="note">The layout kept no distance from any home. With the buildings loaded, the turbines are placed again and then screened. “Get buildings” asks OpenStreetMap and Microsoft for this area, so the area is sent with the question.</p>', again: false,
      acts: '<button class="btn primary" type="button" data-act="homes-then-all">Get buildings, then place and screen again</button><button class="btn" type="button" data-go="mod:land">Use a homes file</button>' }),
    noise_input: () => ({ head: 'The turbines have no sound power data. Add it to calculate noise.',
      more: '<p class="note">No noise result is shown: a missing input is never counted as no homes over the level. Shadow flicker does not need it and can run on its own.</p>',
      acts: '<button class="btn primary" type="button" data-act="review-noise">Review the sound power</button><button class="btn" type="button" data-go="tool:flicker">Run shadow flicker on its own</button>' }),
  };
  function errorPanel() {
    const E = lastError, st = S.project ? stepOf(pageOf(E.step)) : null, had = !!(st && st.result);
    const R = RECOVER[E.kind] ? RECOVER[E.kind]() : { head: 'This run didn’t finish.', more: '', acts: '' };
    return `<section class="card alert recover" role="alert"><h2>${R.icon || ICON.warn}${esc(R.head)}</h2>
      <p class="note"><b>${esc(stepTitle(E.step))}:</b> ${esc(E.message)}</p>${R.more}
      ${had ? `<p class="note">Your last completed result is kept${st.status === 'done' ? '' : ', marked out of date,'} and shown below. What you entered is kept too.</p>` : '<p class="note">What you entered is kept.</p>'}
      <div class="links">${R.acts}${R.again === false ? '' : `<button class="btn${R.acts ? '' : ' primary'}" type="button" data-act="retry">${R.again || 'Retry'}</button>`}<button class="btn quiet" type="button" data-act="dismiss-error">${had ? 'Return to the last result' : 'Dismiss'}</button></div>
      ${E.log.length ? `<details class="more"><summary>Show the working log</summary><div class="logbox" style="font-size:13px;color:var(--ink-2);display:grid;gap:3px">${E.log.map(l => `<div style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(l)}</div>`).join('')}</div></details>` : ''}</section>`;
  }

  // The overview (doc 60, A6): a slim header with no photograph and no coordinates, four headline figures each with
  // its run, its evidence label and whether it is complete, then where the project stands and what to look at next.
  function kpiCard(title, value, unit, go, st, label, src, extra = '', cls = '') {
    const rs = st ? runState(st) : null;
    return `<button type="button" class="kpi${cls ? ' ' + cls : ''}" data-go="${go}"><span class="k">${esc(title)}</span>
      <span class="v">${value == null ? '–' : value}${value == null || !unit ? '' : `<small>${esc(unit)}</small>`}</span>
      <span class="src">${esc(src)}</span>${rs ? `<span class="kpi-ev">${label ? labelChip(label) : ''}${stateHtml(rs)}${extra}</span>` : ''}</button>`;
  }
  // the recovery belongs to the time that was measured: how long that is stands beside it
  const recordOf = r => { const n = r.calendar_months ?? r.months_usable; return `Mast data${r.period && r.period[1] ? ` over ${spanOf(r.period).replace(/<[^>]+>/g, '')}` : ''}${n == null ? '' : `: ${num(n, 0)} of the 12 calendar months`}`; };
  function headline() {
    const d = stepOf('data'), lay = stepOf('layout'), env = stepOf('environment');
    const dr = d.result, lr = lay.result, er = env.result, measured = !(dr && dr.measured === false);
    const lab = (fam, key) => (model(fam, key) || {}).label;
    const P = S.project;
    return `<div class="kpis">`
      + kpiCard('Data recovery', dr && dr.recovery_pct != null ? num(dr.recovery_pct, 1) : null, '%', 'data', dr ? d : null, lab('resource', 'mast'), dr ? (measured ? recordOf(dr) : 'No mast: not measured') : 'Mast analysis not run yet')
      + kpiCard('Installed capacity', lr ? num(lr.capacity_mw, 1) : null, 'MW', 'layout', lr ? lay : null, '', lr ? `${lr.n_placed} turbines, Layout and energy` : 'Turbine layout not run yet')
      + kpiCard(measured ? 'Net energy · P50' : 'Energy indication', lr ? num(lr.p50_gwh, 0) : null, 'GWh/year', 'layout', lr ? lay : null, lab('flow', madeWith(lr, 'engine', P.map.engine)), lr ? `Energy calculation, wake model ${(model('wake', madeWith(lr, 'wake_model', P.layout.wake)) || {}).name || madeWith(lr, 'wake_model', P.layout.wake)}` : 'Energy calculation not run yet',
          lr && OV.data && OV.stamp === ovStamp() && OV.data.energy_caution ? `<span class="kpi-caution">${ICON.warn}${esc(OV.data.energy_caution)}</span>` : '')
      + kpiCard('Homes above a limit', er ? [['noise', er.noise.over_limit], ['flicker', er.flicker.over_limit]].map(([w, n]) => `<span${n > 0 ? ' class="hot"' : ''}>${num(n, 0)}<small> ${w}</small></span>`).join('') : null, '', 'environment', er ? env : null, lab('noise'),
          er ? `Of ${num(er.noise.n_receptors, 0)} homes. Flicker is the astronomical worst case` : 'Noise and flicker screening not run yet', '', 'pair')
      + `</div>`;
  }
  function demoGuide() {
    const p = S.project, doneAll = ['data', 'longterm', 'map', 'layout', 'environment'].every(k => (stepOf(k) || {}).status === 'done');
    const kept = ((p.layouts || {}).kept || []).length;
    const change = `<li><strong>Change the layout and see what it costs.</strong> Under <a href="#" data-go="scenarios">Scenarios</a> the designed layout is kept as “Baseline” and a draft, “Try a change”, has three turbines moved. Use its positions, run the updated layout, keep it and compare the two${kept >= 2 ? ' (you have kept ' + kept + ' layouts)' : ''}. Restore Baseline at any time: nothing is run again. Or drag a turbine on the map of <a href="#" data-go="layout">Layout and energy</a>: an estimate shows at once, and nothing is replaced until you run it.</li>`;
    if (p.demo_site) {
      const d = (S.app.demos || []).find(x => x.key === p.demo_site) || {};
      return `<details class="card more demo-guide"${doneAll ? '' : ' open'}><summary><b>Start here: this demonstration</b></summary>
        <p class="note">${esc(d.about || '')} The mast records are real and public (World Bank / ESMAP, CC BY 4.0): twelve months of one campaign. The figures are screening estimates for learning the program, not an assessment of this site.</p>
        <ol class="steps"><li><strong>Run workflow</strong>${doneAll ? ' (done)' : ''} with the button above: it runs what this demonstration's workflow needs. About a minute; no internet needed.</li>
          <li><strong>What this site shows.</strong> ${esc(d.shows || '')}</li>
          <li><strong>Read the checks.</strong> <a href="#" data-go="data">Mast data</a> says which records could not be trusted and why; <a href="#" data-go="longterm">Long-term correction</a> says whether the reference follows the mast closely enough to correct it.</li>
          <li><strong>Compare the models.</strong> <a href="#" data-go="compare">Model comparison</a> sets every wind map on this terrain side by side${d.cfd ? ', the CFD map included' : ''}, with how far each has been tested.</li>
          ${change}</ol></details>`;
    }
    return `<details class="card more demo-guide"${doneAll ? '' : ' open'}><summary><b>Start here: ten minutes with the demo</b></summary><p class="note">This is the invented demo project of earlier versions. Every number in it is invented: the mast records, the terrain, the reference, the homes and the zones. No result says anything about a real site. It runs without the internet.</p>
        <ol class="steps"><li><strong>Run workflow</strong>${doneAll ? ' (done)' : ''} with the button above. It takes a few minutes.</li>
          <li><strong>Find the planted faults.</strong> Open <a href="#" data-go="data">Mast data</a>: five faults were put into the records: three days with no records, a vane stuck for 30 hours, a cup dead for 20 hours, an impossible gust and an impossible standard deviation. The checks should name each with its dates.</li>
          <li><strong>Look at the wind map and the layout.</strong> <a href="#" data-go="map">Wind map</a> shows where the wind is; <a href="#" data-go="layout">Layout and energy</a> places ten turbines and gives the energy with its uncertainty.</li>
          ${change}<li><strong>Open a report.</strong> Every report the project can have is under Reports, each with its open points.</li></ol></details>`;
  }
  function viewHome() {
    const p = S.project;
    const done = p.steps.filter(s => s.status === 'done').length, stale = p.steps.some(s => s.status === 'stale');
    const running = job && job.status === 'running';
    const kind = p.demo_site ? 'Demonstration on public World Bank data' : p.demo ? 'Invented demonstration' : 'Project';
    const g = p.workflow, prog = g ? g.progress : null;
    // what has to run again is said in the card below, with its button; "Run workflow" is for what has not run yet
    const old = new Set(outdated().rows.map(r => r.kind === 'calc' ? r.key : 'tool:' + r.key));
    const mainBtn = old.size && g && g.todo.every(k => old.has(k)) && !running ? '' : g && !g.todo.length ? '<button class="btn primary" type="button" data-act="create-report">Create a report</button>'
      : `<button class="btn primary" type="button" data-act="run-workflow"${running ? ' disabled' : ''}>Run workflow</button>`;
    let h = `<header class="ov-head"><div class="t"><h1>${esc(p.name)}</h1><p>${esc(kind)}${g ? ' · ' + esc(g.title) : ''}${prog && prog.total ? ` · ${prog.up_to_date === prog.total ? (prog.total === 1 ? 'its calculation up to date' : `all ${prog.total} calculations up to date`) : `${prog.up_to_date} of ${prog.total} calculation${prog.total === 1 ? '' : 's'} up to date`}` : ''}${OV.data && OV.stamp === ovStamp() ? ` · <a href="#still-open" data-act="open-points">${OV.data.open_count} point${OV.data.open_count === 1 ? '' : 's'} open</a>` : ''}</p></div>
      <div class="acts">${mainBtn}
      <button class="btn" type="button" data-act="reveal" data-path="">Open the project folder</button></div></header><div class="page" style="padding-top:0">`;
    if (running) h += workingPanel() + '<div style="height:18px"></div>';
    else if (lastError) h += errorPanel() + '<div style="height:18px"></div>';
    h += behindCard() + headline();
    h += `<div class="ov-wrap"><div class="ov-site"><div id="sitemap" class="sitemap" role="img" aria-label="Map of the site. Press to open the site map."></div>
      <section class="card mods-ov"><h2>The project, task by task</h2>${WAY.board()}</section></div></div>`;
    if (p.demo || p.demo_site) h += demoGuide() + '<div style="height:18px"></div>';
    h += overviewCards();
    return h + '</div>';
  }

  // ---------- the project overview (U7): every figure with its run, the next investigation with its reason ----------
  const OV = { data: null, stamp: '', mark: '', asked: '' };
  const ovStamp = () => S.project ? S.project.folder + '|' + S.project.steps.map(x => x.status + (x.result || {}).at).join(',') + '|' + ((S.project.scenarios || {}).scenarios || []).length + '|' + ((S.project.workflow || {}).own_steps || []).join() : '';
  // It counts the open points and names the next one, and both follow every change of the project: it is asked for again then. What it said stays until the answer is there, as long as the calculations stand as they did.
  async function loadOverview() {
    const stamp = ovStamp(), mark = smStamp(), asks = stamp + '|' + mark;
    if ((OV.stamp === stamp && OV.mark === mark && OV.data) || OV.asked === asks) return;
    OV.asked = asks;
    try {
      const got = await api('/api/overview');
      if (OV.asked !== asks) return;                       // the project has moved on meanwhile, and the next answer is on its way
      OV.data = got; OV.stamp = stamp; OV.mark = mark;
      if (['home', 'mod:land'].includes(view) && S.project) mainAgain();
      if (S.project && UI.right && UI.tab === 'guide') sideAgain();
    } catch (e) { OV.data = null; } finally { if (OV.asked === asks) OV.asked = ''; }
  }
  // the land left by the rules as they stand, asked for once for each state of the rules, homes and files
  const LN = { data: null, stamp: '', asked: '', folder: '' };
  const lnStamp = () => { const p = S.project, L = p.layout; return JSON.stringify([p.folder, L.rules, L.turbine, L.hub_m, L.rated_kw, L.rotor_m, L.baseline_file, L.baseline_buffers, L.baseline_open, L.exclusions_file, L.boundary_file,
    L.receptors_file, L.buildings_file, (p.buildings || {}).at, (p.map || {}).half_km, p.study, p.steps.map(x => (x.result || {}).at)]); };
  async function loadLand() {
    const stamp = lnStamp();
    if (LN.stamp === stamp || LN.asked === stamp) return;
    LN.asked = stamp;
    let got;
    try { got = await api('/api/land'); } catch (e) { got = { land: null, why: e.message }; }
    if (LN.asked !== stamp) return;                 // the rules changed meanwhile: the newer question answers
    LN.data = got; LN.stamp = stamp; LN.asked = ''; LN.folder = S.project ? S.project.folder : '';
    if (view === 'mod:land' && S.project && lnStamp() === stamp) mainAgain();
  }
  const ASM = { rows: null, open: false };
  async function loadAssumptions(box) {
    try { const r = await api('/api/assumptions'); ASM.rows = r.rows; ASM.kinds = r.kinds; ASM.titles = r.step_titles; } catch (e) { box.innerHTML = `<p class="note">${esc(e.message)}</p>`; return; }
    box.innerHTML = assumptionTable();
  }
  function assumptionTable() {
    const kinds = (ASM.kinds || []).filter(k => k !== 'user-defined');
    const rows = ASM.rows.map(r => `<div class="asm-row"><div class="asm-what"><b>${esc(r.label)}</b><small>${esc(ASM.titles[r.step] || r.step)} · ${esc(r.shown)}</small></div>
      <div class="asm-kind">${esc(r.kind)}<small>${esc(r.source)}</small></div>
      ${r.path ? `<form class="asm-form" data-asm-path="${esc(r.path)}"><label class="sr" for="asm-k-${esc(r.path)}">What ${esc(r.label)} is</label>
        <select id="asm-k-${esc(r.path)}" name="kind">${kinds.map(k => `<option value="${esc(k)}"${(r.marked || 'engineering assumption') === k ? ' selected' : ''}>${esc(k)}</option>`).join('')}</select>
        <label class="sr" for="asm-s-${esc(r.path)}">Where it is written</label><input id="asm-s-${esc(r.path)}" name="source" placeholder="Where it is written" value="${r.marked ? esc(r.source) : ''}">
        <button class="btn small" type="submit">Save</button></form>` : '<p class="asm-fixed">A working rule of the program: changed in the program itself, not here.</p>'}</div>`).join('');
    return `<div class="asm-list">${rows}</div><p class="hint">A rule that applies, or a measured value, needs where it is written: a regulation by name and clause, or where the derivation can be read. Saying what a value is changes no number and no result; the next reports carry it. To change a value itself, use its step's settings.</p>`;
  }
  function traced(f, label) {
    if (!f) return '<p class="note">Not run yet.</p>';
    return `<div class="ov-fig">${esc(f.text)}</div>${label ? labelChip(label) + ' ' : ''}${f.stale ? state_('near', 'Out of date') : state_('ok', 'Up to date')}
      <p class="ov-src">From ${esc(stepTitle(f.step))}, run ${esc(f.ran_at)} · inputs ${esc(f.inputs_mark)}${f.files ? ' · ' + esc(f.files) : ''}${f.stale ? '<br>' + esc(f.stale) : ''}</p>`;
  }
  function overviewCards() {
    const o = OV.data;
    loadOverview();
    if (!o || OV.stamp !== ovStamp()) { return '<p class="loading">Reading where the project stands ...</p>'; }
    const n = o.next, c = o.campaign, hm = o.homes;
    let h = n ? card('Next investigation', `<div class="next-inv"><p><b>${esc(n.what)}</b></p><p class="note">Why: ${esc(n.why)}</p>
        <p class="note">What would change it: ${esc(n.would_change_it)}</p><p class="ov-src">Rule ${n.rule_number} of the decision record's fixed list, tried in order. Not an AI suggestion.</p></div>
        ${o.also.length ? `<details class="more"><summary>Also open (${o.also.length})</summary><ul>${o.also.map(x => `<li>${esc(x.what)}: ${esc(x.why)}</li>`).join('')}</ul></details>` : ''}`) : '';
    const opened = (o.open_points || []).filter(x => x.points.length);
    h += `<section class="card still-open" id="still-open"><h2>Still open <small>${o.open_count} point${o.open_count === 1 ? '' : 's'}</small></h2>
      <p class="note">A calculation up to date matches its inputs. These points are not settled by it: each says what is open and why.</p>
      ${opened.length ? opened.map(x => `<h3>${esc(x.title)}</h3><ul>${x.points.map(t => `<li>${esc(t)}</li>`).join('')}</ul>`).join('') : '<p class="note">None recorded.</p>'}</section>`;
    if (Object.keys(o.stale).length) h += `<section class="card warnbox"><h2>${ICON.warn}Out of date</h2><ul class="notes">${Object.entries(o.stale).map(([k, w]) => `<li>${esc(stepTitle(k))}: ${esc(w)}</li>`).join('')}</ul></section>`;
    h += `<details class="card more figs"${settingsOpen.figs ? ' open' : ''} data-fold="figs"><summary>Where each figure comes from</summary><div class="ov-grid">`;
    h += card('Layout', o.layout ? traced(o.layout.capacity) + `<p class="note">${esc(o.layout.turbine || '')}${o.scenario ? ` · scenario <a href="#" data-go="scenarios">${esc(o.scenario)}</a>` : ' · <a href="#" data-go="scenarios">not kept as a scenario</a>'}</p>
        <p class="ov-src">Boundary: ${o.boundary ? esc(o.boundary.state) + (o.boundary.source ? ', ' + esc(o.boundary.source) : '') : 'unknown'}</p>` : '<p class="note">No layout yet. <a href="#" data-go="layout">Layout and energy</a></p>');
    h += card('Estimated generation', o.energy ? traced(o.energy, o.energy_label) + `<p class="ov-src">The label is the least tested of the models the figure rests on: wake model ${esc(o.energy_model || '')}; wind map ${esc(o.flow_model || '')} (${esc(o.flow_label || '')}).</p>` : '<p class="note">Not estimated yet.</p>');
    h += card('Measurement campaign', c ? (c.measured ? `<div class="ov-fig">${num(c.recovery_pct, 1)} %<small> valid records</small></div>
        <p class="note">${c.months} of 12 calendar months · last data ${esc(day(c.last_data))}${c.last_checked ? ' · last checked ' + esc(c.last_checked) : ''}</p>
        <p class="ov-src">${c.sensors_flagged.length ? 'Flags on ' + esc(c.sensors_flagged.join(', ')) : 'No sensor flagged'} · <a href="#" data-go="data">Mast data</a></p>`
        : `<p class="note">No mast: the wind comes from ${esc(c.source || 'a model')}. ${state_('near', 'Not measured')}</p>`) : '<p class="note">No wind yet. <a href="#" data-go="data">Mast data</a></p>');
    h += card('Land', o.land ? `<p>${state_(/^confirmed/.test(o.land.state) ? 'ok' : 'near', o.land.state)} ${esc(o.land.topic)}</p><p class="ov-src">${esc(o.land.note || '')}</p>` : '<p class="note">Not recorded.</p>');
    h += card('Homes', hm ? `<div class="ov-fig">${num(hm.noise_over, 0)}<small> of ${num(hm.assessed, 0)} homes over ${num(hm.noise_limit_dba, 0)} dB(A)</small></div>
        <p class="note">${num(hm.flicker_over, 0)} over a shadow flicker limit (worst case) · ${hm.stale ? state_('near', 'Out of date') : state_('ok', 'Up to date')} run ${esc(hm.ran_at)}</p>` : '<p class="note">Not screened yet.</p>');
    h += card('Recent changes', `<ul>${o.changes.map(x => `<li><small>${esc(x.at)}</small> ${esc(x.what)}</li>`).join('')}</ul><p class="ov-src">From the run record (provenance.json) and the kept scenarios.</p>`);
    h += '</div></details>';
    const a = o.assumptions;
    if (a) h += card('Assumptions', `<div class="ov-fig">${num(a.provisional, 0)}<small> of ${num(a.total, 0)} are the program's provisional starting values</small></div>
        <p class="note">${num(a.user, 0)} set in this project · ${num(a.regulatory, 0)} marked as a rule that applies · ${num(a.validated, 0)} measurement-validated</p>
        <details class="more asm" data-asm${ASM.open ? ' open' : ''}><summary>See each one and say what it is</summary><div class="asm-body">${ASM.open && ASM.rows ? assumptionTable() : '<p class="loading">Reading ...</p>'}</div></details>
        <p class="ov-src">None of the program's starting values is a requirement of any country. The reports list them all.</p>`);
    return h + `<p class="hint">${esc(o.notice)}</p>`;
  }

  // What belongs to the advanced level stands under the inputs that matter, folded at the guided level and open at the other: a level hides nothing
  const further = (key, html, name = 'Methods and further settings', open = false) => !html ? '' : `<details class="more further" data-fold="further:${key}"${(settingsOpen['further:' + key] ?? (WAY.advanced() || open)) ? ' open' : ''}><summary>${name}</summary>${html}</details>`;
  // ---------- inputs per step ----------
  const INPUTS = {
    data() {
      const src = S.project.data.source || 'mast';
      const pick = fSelect('data', 'source', 'Where the wind comes from', [['mast', 'A met mast (logger files)'], ['atlas', 'No mast yet: the Global Wind Atlas'], ['table', 'No mast yet: a table of sectors']], { rerender: true });
      if (src !== 'mast') {
        const d = S.project.data;
        return card('Where the wind comes from', pick
          + `<p class="note">A site without a mast can be screened: the wind map, the layout and the noise and shadow flicker checks all run. Nobody measured this wind, so the energy is given as a range and no P90, the long-term step is skipped, and the Word reports and the permitting evidence are not written.</p>`
          + `<div class="row2">${fNum('site', 'lat', 'Latitude of the reference point')}${fNum('site', 'lon', 'Longitude of the reference point')}</div>`
          + (src === 'atlas'
            ? fText('data', 'atlas_dir', 'Folder with the Global Wind Atlas files', { pick: 'folder', help: 'GeoTIFF wind speed layers for the area from globalwindatlas.info, at one or more heights; the Weibull shape (combined-Weibull-k) layer too if you have it.' })
              + `<div class="row2">${fNum('data', 'atlas_height_m', 'Height of the wind, m', { min: 10, max: 300, placeholder: '100' })}${fSelect('data', 'rose', 'Wind rose', [['power', 'Download (NASA POWER, daily)'], ['file', 'Use a NASA POWER daily file'], ['none', 'None: every direction the same']], { rerender: true })}</div>`
              + (d.rose === 'file' ? fText('data', 'rose_file', 'NASA POWER daily file (WS50M and WD50M)', { pick: 'file' }) : '')
            : fText('data', 'table_file', 'Wind table (CSV)', { pick: 'file', help: 'One row per direction sector: centre_deg, frequency, and A and k (or mean_ws). A line "height_m,100" gives the height. 8, 12, 16 or 36 sectors from north.' }))
          + fText('name', 'name', 'Name of the site')
          + `<details class="more"><summary>Elevation and shear</summary>${fNum('site', 'elevation_m', 'Ground elevation, m', { placeholder: 'from the terrain' })}${fNum('data', 'shear_alpha', 'Shear exponent to use', { min: -0.2, max: 0.8, placeholder: 'from the source' })}</details>`);
      }
      return card('What to check', pick + fText('data', 'folder', 'Logger files: a folder, or one file', { pick: 'folder', orFile: true, help: 'One mast per folder. NRG SymphoniePRO (.rld or .txt), NRG Symphonie text exports (.txt from Symphonie Data Retriever), Campbell TOA5 (.dat), a Nomad2 export, a WindPRO time series export, an ESMAP wind measurement CSV with its header sheet, or a plain table (CSV or Excel) with a time and names such as ws_80m or Speed 80 m [m/s]. ZIP, RAR, 7z and tar archives of these files are opened as they are: nothing needs unpacking first.' })
        + `<details class="more"><summary>Which files need converting first</summary>${table(['What the logger gives', 'What to do'], [
            ['Campbell Scientific TOA5 (.dat); NRG text exports (.txt); a Nomad2 or WindPRO export; an ESMAP CSV with its header sheet', 'Nothing: choose the folder.'],
            ['A table from Windographer, Kintech, Ammonit, a database or Excel (.csv, .txt, .xlsx)', 'Nothing, if each wind speed names its height. If not, put a file columns.csv beside it that says what each column is.'],
            ['NRG SymphoniePRO raw files (.rld)', 'Install NRG\'s free SymPRO Desktop on this Windows computer and close its window: the files are converted for you. Or export them to .txt in SymPRO Desktop and choose that folder.'],
            ['NRG Symphonie raw files (.rwd)', 'Not read as they are. Export them to text with NRG\'s free Symphonie Data Retriever (Windows), then choose the folder with the .txt files.'],
            ['Files with no sensor heights (Nomad2), or with a wrong height or vane offset', 'Choose the folder, then give them under "Sensor heights and vane offsets, sensor by sensor" below.'],
          ].map(r => r.map(c => `<span style="white-space:normal">${esc(c)}</span>`)))}</details>`
        + fText('name', 'name', 'Name on the report')
        + `<details class="more"${ok(S.project.site.lat) || ok(S.project.site.elevation_m) || Number(S.project.data.direction_offset_deg) || ok(S.project.data.shear_alpha) || ok(S.project.data.work_height_m) || S.project.data.other_heights === false || S.project.data.exclusions_file ? ' open' : ''}><summary>Mast position, height to work from, vane and shear</summary>
           <div class="row2">${fNum('site', 'lat', 'Latitude', { placeholder: 'from the logger' })}${fNum('site', 'lon', 'Longitude', { placeholder: 'from the logger' })}</div>
           ${fNum('site', 'elevation_m', 'Ground elevation, m', { placeholder: 'from the logger', help: 'Fill these in only to replace what the logger files say, or when they say nothing.' })}
           <div class="row2">${fNum('data', 'direction_offset_deg', 'Vane correction, degrees', { min: -360, max: 360 })}${fNum('data', 'shear_alpha', 'Shear exponent to use', { min: -0.2, max: 0.8, placeholder: 'measured' })}</div>
           ${fNum('data', 'work_height_m', 'Height to work from, m', { min: 1, max: 300, placeholder: 'the highest', help: 'The anemometer every later step starts from. Leave it empty for the highest; the result says when another height has the better record.' })}
           <label class="check"><input type="checkbox" data-s="data" data-k="other_heights"${S.project.data.other_heights === false ? '' : ' checked'}><span>Leave out records in which a cup does not fit the other heights: ice or wear can leave it turning at a small part of the wind for weeks. Switched off, they are used, and still named. Experimental.</span></label>
           ${fText('data', 'exclusions_file', 'Records to leave out or correct (CSV)', { pick: 'file', help: 'Your own decisions beside the automatic checks: one line each, with the sensor, the period, a reason and who decided. An unsigned line is refused. The report shows the mean with and without them.' })}
           <p class="hint">The vane correction is added to every wind direction from the wind map onwards, for a vane mounted off north. Leave the shear exponent empty to use the measured one.</p></details>`
        + channelsEditor() + clockEditor());
    },
    longterm() {
      const src = S.project.longterm.source;
      return card('Reference data', `<div class="choice" role="radiogroup" aria-label="Where the reference comes from">
          <label><input type="radio" name="lt-src" value="power" data-s="longterm" data-k="source" data-rerender="1"${src !== 'file' ? ' checked' : ''}><span><b>Download from NASA POWER</b><br><small style="color:var(--muted)">MERRA-2 wind speed at 50 m for the mast's position. Needs the internet.</small></span></label>
          <label><input type="radio" name="lt-src" value="file" data-s="longterm" data-k="source" data-rerender="1"${src === 'file' ? ' checked' : ''}><span><b>Use files I already have</b><br><small style="color:var(--muted)">NASA POWER point files in JSON.</small></span></label></div>
          ${src === 'file' ? fText('longterm', 'monthly_file', 'Monthly file', { pick: 'file' }) + fText('longterm', 'daily_file', 'Daily file for the current year', { pick: 'file', help: 'Optional.' }) : ''}
          ${further('longterm', `${fText('longterm', 'second_file', 'Second reference, to set beside the first', { pick: 'file', help: 'Optional. A point time series of another reanalysis as CSV, for example the ERA5 hourly time series of the Copernicus Climate Data Store with the 100 m wind components (its zip is read as it comes). The step then shows both long-term means, and the uncertainty uses how far apart they are.', rerender: true })}
          ${S.project.longterm.second_file ? fSelect('longterm', 'carry', 'Reference carried forward', [['best', 'The one that follows the mast more closely'], ['first', 'Always the first'], ['second', 'Always the second (the file)']]) : ''}
          ${fNum('longterm', 'min_r2', 'Least monthly r² for a reference to correct the mast', { min: 0, max: 1, step: 0.05, placeholder: '0.8', help: 'Below this, the reference\'s long-term factor is shown but not applied, and the measured mean of monthly means stands for the long term.' })}`, 'A second reference and the least correlation', !!S.project.longterm.second_file)}`);
    },
    map() {
      const m = S.project.map;
      const start = (S.app.engines.find(e => e.key === 'linear') || S.app.engines[0]).key, method = fSelect('map', 'engine', 'Method', S.app.engines.map(e => [e.key, e.name]), { rerender: true })
        + (m.engine === 'atlas' ? fText('map', 'gwa_dir', 'Folder with the Global Wind Atlas files', { pick: 'folder', help: 'GeoTIFF wind speed layers for the area, from globalwindatlas.info.' }) : '')
        + (m.engine === 'roughness' ? fText('map', 'landcover_file', 'Land-cover map (GeoTIFF)', { pick: 'file', help: 'Leave empty to use the land cover the tool "Land cover and roughness" fetched for this project. It must reach 20 km beyond the map.' })
            + fText('map', 'roughness_table', 'Own table of roughness lengths (CSV)', { pick: 'file', help: 'Optional. Columns: class, z0_m. Without it, the table of the program is used.' })
            + fText('map', 'trees_file', 'Map of tree heights (GeoTIFF)', { pick: 'file', help: 'Leave empty to use the tree heights the tool "Land cover and roughness" fetched for this project, if it was asked to. Metres above the ground. Write none to go without.' }) : '')
        + (m.engine === 'several' ? fText('map', 'masts_file', 'List of masts (CSV)', { pick: 'file', help: 'Columns name, lat, lon, file; this project\'s own mast among them. The file is a mast analysis\'s timeseries_by_height.csv, its folder, or a table with ws_80m and wd_78m. The tool "Several masts" shows first what they say of each other.' })
            + fNum('map', 'masts_height_m', 'Height every mast measured, m', { min: 5, max: 300, help: 'Leave empty for the height this project works from.' }) : '')
        + (m.engine === 'cfd' ? fSelect('map', 'cfd_resolution', 'CFD cells over the map', (S.app.cfd.resolutions || []).map(r => [r.key, `${r.key[0].toUpperCase() + r.key.slice(1)}: ${num(r.cell_m, 0)} m`]),
            { help: S.app.cfd.available ? 'A quick run over 8 km each way takes hours for 12 wind directions; standard about four times as long, fine about sixteen. The log gives an estimate when the run starts, this computer\'s own pace after two minutes, and where the run is every five minutes. Few wind directions run at a time, so that the computer can still be worked on: the tool "CFD: solvers on this computer" measures how many suit it. Keep a laptop on its own charger. If this page ever does not answer, "Bohemian Wind - stop the CFD run" in the Start menu ends the run. The run is kept: changing the height or the turbines does not repeat it. Steady RANS with OpenFOAM, a screening model: a lender will still want an independent flow study.' : 'OpenFOAM was not found on this computer. The Windows setup program installs it with Bohemian Wind; on Linux install the openfoam package.' }) : '');
      return card('What to map', `<div class="row2">${fNum('map', 'height_m', 'Height above ground, m', { min: 10, max: 300 })}${fNum('map', 'half_km', 'Distance from the mast, km', { min: 2, max: 30, help: 'Each way.' })}</div>
           ${further('map', `${method}<div class="row2">${fNum('map', 'res_m', 'Cell size, m', { min: 30, max: 500, help: '50 for narrow ridges, 100 for open ground.' })}${fNum('map', 'z0_m', 'Roughness length, m', { min: 0.0002, max: 2, help: '0.03 grass, 0.05 farmland, 0.3 bush.' })}</div>`, 'Method, grid and roughness', m.engine !== start)}`);
    },
    layout() {
      const q = layoutParts();
      return q.turbines + card('Land and constraints', `<p class="note">${esc(landLine())}. <a href="#" data-go="mod:land">Open Land and constraints</a></p>`) + further('layout', q.spacing, 'Spacing, wakes and losses');
    },
    layout_parts() {      // the settings of the layout, in four parts: the land and the costs have modules of their own
      const W = S.project.turbine_where, L = S.project.layout, listed = S.app.turbines.some(t => t.key === L.turbine), custom = !W && !listed;
      // a turbine that came with the project stands in the list although this computer's library does not hold it
      const opts = S.app.turbines.map(t => [t.key, t.key]).concat(W && !listed ? [[L.turbine, L.turbine + (W.in_project ? ' (came with this project)' : ' (not on this computer)')]] : []).concat((S.app.reference_turbines || []).map(t => [t.key, `${t.name} · public reference turbine`]), [['custom', 'Another size']]);
      const own = !W || W.in_library ? '' : W.in_project ? `<p class="note">This turbine came with the project and is not in the turbine library on this computer. The project runs with its own copy.</p><div class="links"><button class="btn small" type="button" data-act="adopt-turbine">Add it to my library</button></div>`
        : W.reference ? `<p class="note warn">This turbine is not in the turbine library on this computer, and the project carries no copy of it. The program brings a reference turbine of the same name and size.</p><div class="links"><button class="btn small" type="button" data-act="adopt-turbine">Take the reference turbine</button></div>`
        : `<p class="note warn">This turbine is not in the turbine library on this computer, and the project carries no copy of it. The layout cannot run until you import its file here, or choose another turbine.</p><div class="links"><button class="btn small" type="button" data-go="tool:turbine_import">Import a turbine</button></div>`;
      const fileRow = (kind, label, help, ph = 'GeoJSON, KML, KMZ, CSV or shapefile') => {
        const cur = L[kind + '_file'];
        return `<div class="field"><span class="lab">${label}</span>${cur ? `<div class="with-btn"><input type="text" value="${esc(cur)}" disabled aria-label="${label}"><button class="btn" type="button" data-act="detach" data-kind="${kind}">Remove</button></div>` : `<div class="with-btn"><input id="at-${kind}" type="text" spellcheck="false" placeholder="${ph}" aria-label="${label}"><button class="btn" type="button" data-pick="file" data-for="at-${kind}" data-attach="${kind}" data-title="${esc(label)}">Browse</button></div>`}<small>${help}</small></div>`;
      };
      const BL = S.project.baseline, RF = S.project.baseline_refused, withBL = !!L.baseline_file;
      const refused = RF && !withBL ? `<div class="note warnbox" role="alert"><p><strong>${esc(RF.file)} was not taken: ${num(RF.errors, 0)} error${RF.errors === 1 ? '' : 's'}.</strong></p>
          ${list(RF.first.map(e => `${e.code}${e.layer ? ' · ' + e.layer : ''}${e.id ? ' · ' + e.id : ''}: ${e.text}`))}${RF.errors > RF.first.length ? `<p class="hint">And ${num(RF.errors - RF.first.length, 0)} more.</p>` : ''}
          <div class="links"><button class="btn" type="button" data-act="reveal" data-path="${esc(RF.check)}">Open the check list</button></div></div>` : '';
      const bufRows = BL ? BL.categories.map(c => {
        const used = c.buffers_m.length === 1 ? num(c.buffers_m[0], 0) : `${num(c.buffers_m[0], 0)}–${num(c.buffers_m[c.buffers_m.length - 1], 0)}`;
        const from = { yours: 'yours', file: 'the file', default: 'default', mixed: 'file and default' }[c.from] || c.from;
        return [`${esc(c.label)}<br><small>${num(c.n, 0)} feature${c.n === 1 ? '' : 's'}; default ${esc(c.default)}</small>`, `${used}<br><small>${esc(from)}</small>`,
          `<input type="number" min="0" max="20000" step="any" value="${c.yours == null ? '' : esc(c.yours)}" placeholder="–" data-blbuf="${esc(c.key)}" aria-label="Your buffer for ${esc(c.label)}, m" style="width:6.5em">`];
      }) : [];
      const baselineCard = card('Site baseline <small>one file for every constraint</small>',
        fileRow('baseline', 'Site baseline', withBL
          ? `${num(BL ? BL.features : 0, 0)} features and ${num(BL ? BL.receptors : 0, 0)} receptors${BL && BL.project_area_km2 ? `; project area ${km2(BL.project_area_km2)} km²` : ''}${BL && BL.warnings ? `; ${num(BL.warnings, 0)} warning${BL.warnings === 1 ? '' : 's'} in its check list` : ''}. Each feature keeps its own buffer, the turbines stay a rotor radius inside the project area, and the layout and the screening use its receptors.`
          : 'Optional. The project area, the study area round it and every feature of the site, each with its category and buffer, in one file: a zip of shapefiles, a GeoPackage or a KMZ, named like 20260610_CODE_Baseline1A_Rev01.zip. It is checked when chosen, and takes the place of the zones, homes and boundary files.',
          'Zip of shapefiles, GeoPackage or KMZ')
        + refused
        + `<div class="links" style="margin:8px 0 4px"><button class="btn" type="button" data-bl="template">Make an empty baseline</button><button class="btn" type="button" data-bl="example">The demo site's example</button>${withBL ? '<button class="btn" type="button" data-act="reveal" data-path="constraints/baseline_check.md">Open the check list</button>' : ''}</div>`
        + (BL && bufRows.length ? `<details class="more"><summary>Buffers by category</summary>${table(['Category', 'Used, m', 'Yours, m'], bufRows, [1])}
            <p class="hint">A buffer of yours applies to every feature of its category. Without one, a feature keeps the buffer the file gives it (Buffer_m), and otherwise the category's default. The defaults are screening values, not any country's rules.</p></details>` : ''));
      const B = S.project.buildings, busy = job && job.status === 'running';
      const half = S.project.buildings_half_km;
      const reach = ok(half) ? `within ${num(half, Number.isInteger(Number(half)) ? 0 : 1)} km of the mast` : 'round the search area';
      const buildingsRow = `<div class="field"><span class="lab">Buildings from open data</span>${B ? `<div class="with-btn"><input type="text" value="${esc(`${num(B.n, 0)} buildings, ${day(B.fetched)}`)}" disabled aria-label="Buildings from open data"><button class="btn" type="button" data-act="detach" data-kind="buildings">Remove</button></div>` : ''}
        <div class="links" style="margin:8px 0 6px"><button class="btn" type="button" data-run="buildings"${busy ? ' disabled' : ''}>${B ? 'Get them again' : 'Get buildings'}</button></div>
        <small>Downloads the buildings mapped in OpenStreetMap and those Microsoft detected in satellite and aerial imagery, ${reach}, and merges them. It needs the internet, and a first download can take several minutes. Every building counts as a home.</small></div>`;
      const losses = L.losses || [];
      const lossSum = 100 * (1 - losses.reduce((a, x) => a * (1 - x.pct / 100), 1));
      return { turbines: card('Turbines', fSelect('layout', 'turbine', 'Turbine size', opts, { rerender: true, help: 'Generic turbines of each size, the turbines of your own library, and public reference turbines. None is a choice of make.' }) + own
          + (custom ? `<div class="row2">${fNum('layout', 'rated_kw', 'Rated power, kW', { min: 500 })}${fNum('layout', 'rotor_m', 'Rotor diameter, m', { min: 40 })}</div>` : '')
          + `<div class="row2">${fNum('layout', 'hub_m', 'Hub height, m', { min: 40, max: 250 })}${fNum('layout', 'n_turbines', 'Number of turbines', { min: 1, max: 150, step: 1 })}</div>${fNum('environment', 'sound_power_dba', 'Sound power per turbine, dB(A)', { min: 85, max: 120, help: 'For the noise at the homes.' })}`
          + fileRow('positions', 'Turbine positions of your own', L.positions_file ? 'The layout is taken as given: the number of turbines, the spacing and the fine-tuning are not used. Remove the file to have a layout designed.' : 'Optional. One point per turbine, to work out the energy of a layout you already have.')),
        land: baselineCard
        + card(withBL ? 'Other constraints' : 'Your constraints', (withBL
            ? `<p class="hint">The site baseline takes the place of the zones, homes and boundary files. Buildings from open data count only beyond its study area.</p>`
            : fileRow('exclusions', 'Exclusion zones, roads and lines', 'Polygons are kept clear; lines get a buffer each side.'))
          + buildingsRow
          + (withBL ? '' : fileRow('receptors', B ? 'Homes of your own, on top' : 'Homes and other receptors', B ? 'One point per home, for example placemarks from Google Earth. Each counts, and stands for a fetched building within 30 m. A point or an outline named "not a home" takes fetched buildings out.' : 'One point per home. Also used for noise and shadow flicker.')
            + fileRow('boundary', 'Site boundary', 'Turbines stay inside it.'))
          + `<details class="more" open><summary>Buffers and limits</summary>
             <div class="row2">${fNum('layout', 'rules.receptor_setback_m', withBL ? 'Setback from fetched buildings, m' : 'Setback from homes, m', { min: 0 })}${withBL ? '' : fNum('layout', 'rules.exclusion_buffer_m', 'Buffer round zones, m', { min: 0 })}</div>
             <div class="row2">${withBL ? '' : fNum('layout', 'rules.line_buffer_m', 'Buffer along lines, m', { min: 0 })}${fNum('layout', 'rules.slope_max_pct', 'Steepest ground, %', { min: 1, max: 60 })}</div>
             <div class="row2">${fNum('layout', 'rules.radius_km', 'Search within, km of mast', { min: 1, max: 30 })}${fNum('layout', 'rules.min_mean_ws', 'Lowest wind speed, m/s', { placeholder: 'no limit', min: 0 })}</div></details>`),
        costs: card('Amounts per MW, for a first figure', `<p class="hint">Every cost is yours: the program holds no price list. Without a cost table these give a first cost of energy beside every layout. It is no financial model: no tax, debt, inflation or grid charges.</p>
            <div class="row2">${fNum('layout', 'costs.capex_per_mw', 'Capital cost, per MW installed', { min: 0, placeholder: 'none yet' })}${fNum('layout', 'costs.opex_per_mw_year', 'Running cost, per MW and year', { min: 0, placeholder: '0' })}</div>
            <div class="row2">${fNum('layout', 'costs.link_per_m', 'Cables and roads, per metre', { min: 0, placeholder: '0', help: 'On rough lengths: the shortest straight tree linking the turbines.' })}${fText('layout', 'costs.currency', 'Currency', { placeholder: 'USD' })}</div>`),
        spacing: card('Spacing, wakes and losses', `<div class="row2">${fNum('layout', 'cross_d', 'Across the wind, rotors', { min: 1.5, max: 15 })}${fNum('layout', 'along_d', 'Along the wind, rotors', { min: 1.5, max: 20 })}</div>
            ${fNum('layout', 'link_m', 'Keep every turbine within, m of another', { placeholder: 'no limit', min: 0, help: 'Keeps the wind farm in one piece for roads and cables.' })}
            ${fSelect('layout', 'wake', 'Wake model', S.app.wake_models.map(w => [w.key, w.name]))}
            <label class="check"><input type="checkbox" data-s="layout" data-k="refine"${L.refine ? ' checked' : ''}><span>Fine-tune positions against wakes (slower)</span></label>
            ${fSelect('layout', 'objective', 'Fine-tuning aims at', [['energy', 'Most energy'], ['cost', 'Lowest cost of energy (needs the costs in Project economics)']])}
            ${fSelect('layout', 'electrical', 'Loss in cables, transformers and line', [['assumed', 'As the table below assumes it'], ['calculated', 'As this project’s own cables and line give it']], { help: designLoss() })}
            <details class="more"><summary>Losses other than wakes: ${num(lossSum, 1)} %</summary>${losses.map((x, i) => `<div class="field"><label for="loss${i}">${esc(x.item)}, %</label><input id="loss${i}" type="number" step="any" min="0" max="99" value="${x.pct}" data-loss="${i}"><small>${esc(x.basis)}</small></div>`).join('')}</details>`) };
    },
    environment() {
      return card('Limits to screen against', `<div class="row2">${fNum('environment', 'sound_power_dba', 'Sound power per turbine, dB(A)', { min: 85, max: 120 })}${fNum('environment', 'noise_limit_dba', 'Noise level at homes, dB(A)', { min: 20, max: 80 })}</div>
        <div class="row2">${fNum('environment', 'flicker_hours_limit', 'Flicker, hours a year', { min: 0 })}${fNum('environment', 'flicker_minutes_limit', 'Flicker, minutes a day', { min: 0 })}</div>
        <p class="hint">Set the limits to what applies at the site. The defaults are common screening values, not a statement of any country's rules.</p>`)
        + further('environment', card('Terrain and the year', `${fNum('environment', 'year', 'Year for the sun positions', { min: 1950, max: 2099, step: 1 })}
        <label class="check"><input type="checkbox" data-s="environment" data-k="terrain_corrections"${S.project.environment.terrain_corrections ? ' checked' : ''}><span>Terrain corrections for noise, after the IOA Good Practice Guide: +3 dB across valleys, −2 dB where the ground hides the blade tips</span></label>
        <label class="check"><input type="checkbox" data-s="environment" data-k="terrain_flicker"${S.project.environment.terrain_flicker ? ' checked' : ''}><span>Terrain in shadow flicker: a minute counts only when the hills leave the sun in view from the home</span></label>`)
        + expectedCard() + modesCard(), 'Terrain, sunshine and quiet modes', !!(S.project.environment.noise_modes || []).length);
    },
    pack() {
      const env = stepOf('environment');
      return card('What goes in', list(['Turbine coordinates in latitude and longitude and in UTM, with ground elevation and blade tip height', 'The layout as GeoJSON and as KML for Google Earth, and the turbines as a shapefile in UTM',
        'The record of siting rules and the area each removed'].concat(S.project.layout.baseline_file ? ['The site baseline as the layout used it: shapefiles with each buffer, one point per receptor, the exclusion and buffer areas, a KMZ and its check list'] : []).concat([ env.status === 'done' ? 'Noise and shadow flicker tables and maps' : 'Noise and shadow flicker are left out until the screening is done and up to date',
        'A summary page to print or send'])));
    },
  };

  const layoutParts = () => INPUTS.layout_parts();

  // the way in (tasks.js), with what it needs of this file
  const WAY = BWTasks({ esc, ICON, UI, WSS, WS_WHY, STATUS_WORD, api, keepUI, S: () => S, view: () => view, goOf: k => k === 'still_open' ? 'home' : ITEM_GO[k] || k, shortName, stepState, leveled: () => Object.keys(settingsOpen).forEach(k => { if (k.startsWith('further:')) delete settingsOpen[k]; }),
    running: keys => !!(job && job.status === 'running' && keys.includes(job.current || job.steps[0])), nameOf: v => viewName(v), render: keep => render(keep),
    open: v => { view = v; menuOpen = null; render(); if (isToolView() && !TB) loadToolbox(); main.focus({ preventScroll: true }); },
    begun: r => { S = r; lastError = null; SEL = null; homesAsked.add(S.project.id); view = r.begin.shows; render(); runSteps(r.begin.runs); } });
  // the page of the baseline assessment (baseline.js), with what it needs of this one
  const BASE = BWBaseline({ esc, num, km2, ok, card, tile, state, ICON, day, api, toast, table, fileUrl, labelChip: l => labelChip(l), stage: o => stage(o), mode: k => canvasMode[k], S: () => S, setState: x => { S = x; }, job: () => job,
    view: () => view, lastError: () => lastError, workingPanel: () => workingPanel(), errorPanel: () => errorPanel(), render: keep => render(keep), run: steps => runSteps(steps), map: () => SM.m, open: k => !!settingsOpen[k],
    items: list => { const m = modOf('environment'); return `<ul class="mlist">${m.items.filter(i => list.includes(i.key)).map(i => itemRow(m, i)).join('')}</ul>`; },
    forget: start => { const d = DRAFT.baseline; if (d) Object.keys(d).forEach(k => { if (!start || k.startsWith('#' + start)) delete d[k]; }); } });
  function channelsEditor() {
    const ch = S.project.data.channels || {};
    const rows = Object.entries(ch).map(([port, v]) => [port, v.height_m, v.direction_offset_deg]).concat([['', '', '']]);
    return `<details class="more"${Object.keys(ch).length ? ' open' : ''}><summary>Sensor heights and vane offsets, sensor by sensor</summary>
      ${rows.map((r, i) => `<div class="row3 chrow"><div class="field"><label for="ch-p${i}">Port or channel</label><input id="ch-p${i}" type="text" data-ch="port" value="${esc(r[0])}" placeholder="A4 or CH7" autocomplete="off"></div>
        <div class="field"><label for="ch-h${i}">Height, m</label><input id="ch-h${i}" type="number" step="any" min="0" data-ch="height" value="${ok(r[1]) ? r[1] : ''}"></div>
        <div class="field"><label for="ch-o${i}">Vane offset, °</label><input id="ch-o${i}" type="number" step="any" data-ch="offset" value="${ok(r[2]) ? r[2] : ''}"></div></div>`).join('')}
      <p class="hint">For files that carry no sensor heights (SecondWind Nomad2), and to put right a height or a vane's north offset that the files give wrongly or not at all (NRG Symphonie text exports, WindPRO exports). Name the sensor as the file does: a port such as A4, a channel such as CH7, or V1 and D1 for a WindPRO export. Empty the name to take a line out.</p></details>`;
  }

  // the Google Earth file and the Word reports a step left, as download buttons
  function outputLinks(r) {
    let h = '';
    if (r.kmz) h += `<a class="btn" href="${fileUrl(r.kmz, r.at)}">${/mast\.kmz$/.test(r.kmz) ? 'Download the Google Earth file of the mast (.kmz)' : 'Download the Google Earth map (.kmz)'}</a>`;
    (r.reports || []).forEach(x => { h += `<a class="btn" href="${fileUrl(x.file, r.at)}">${esc(x.what)} (${/\.pdf$/i.test(x.file) ? 'PDF' : 'Word'})</a>`; });
    return h;
  }

  // the farm's output hour by hour, for hybrid design tools (energy/hourly.py)
  function hourlyCard(h, st) {
    if (!h) return '';
    if (h.error) return card('Hour by hour', `<p class="note">No hourly file this time: ${esc(h.error)}</p>`);
    const v = st.result.at;
    const links = [[h.typical_csv, 'Download a typical year, hour by hour'], [h.measured_csv, 'Download every measured hour'],
      [h.readme, 'What the files hold']].filter(x => x[0]).map(([f, t]) => `<a class="btn" href="${fileUrl(f, v)}">${t}</a>`).join('');
    let body = '';
    if (h.typical_csv) {
      const bh = h.by_hour_mw || [], hi = bh.indexOf(Math.max(...bh)), lo = bh.indexOf(Math.min(...bh));
      body += `<p class="note">A typical year of 8,760 hours gives ${num(h.typical_gwh, 1)} GWh, a capacity factor of ${num(100 * h.capacity_factor, 1)} %: the P50, spread over the hours as the mast measured them. `
        + `Every hourly wind speed was multiplied by ${num(h.factor, 3)} to meet the P50, and ${num(h.filled_pct, 1)} % of the hours were filled from another year or the month's mean day. `
        + (bh.length ? `On average the output is highest at ${String(hi).padStart(2, '0')}:00 (${num(bh[hi], 1)} MW) and lowest at ${String(lo).padStart(2, '0')}:00 (${num(bh[lo], 1)} MW), logger time.` : '') + '</p>'
        + table(['Month', 'GWh', 'Capacity factor, %'], (h.by_month || []).map(m => [esc(m.month) + (m.filled ? ' <small>filled, not measured</small>' : ''), num(m.gwh, 1), num(100 * m.capacity_factor, 1)]), [1, 2]);
    }
    // a calendar month the mast did not measure: filled only when it is asked for, and named as filled wherever it stands
    const gone = h.missing_months || [], names = gone.length > 1 ? gone.slice(0, -1).join(', ') + ' and ' + gone[gone.length - 1] : gone[0];
    if (gone.length && !(job && job.status === 'running')) body += (h.filled_months || []).length
      ? `<div class="links"><button class="btn small" type="button" data-act="fill-hours" data-fill="">Take the filled hours of ${esc(names)} out again</button></div>`
      : `<p class="note">The mast has no hour in ${esc(names)}, so there is no typical year yet. The long-term reference can stand in: its hours are marked as filled in the file, and the yearly energy stays as it is.</p>
        <div class="links"><button class="btn" type="button" data-act="fill-hours" data-fill="1">Fill ${esc(names)} from the reference</button></div>`;
    if (h.no_offer) body += `<p class="note">${esc(h.no_offer)}</p>`;
    body += `<p class="hint">${(h.notes || []).map(esc).join(' ')} For hybrid design tools that size solar and batteries beside the wind farm. ${((st.result || {}).turbine || {}).library ? 'Your own turbine data' : 'Generic turbine'}; a screening estimate.</p>`;
    return card('Hour by hour', body + `<div class="links" style="margin-top:12px">${links}</div>`);
  }

  function clockEditor() {
    const cc = S.project.data.clock_corrections || [];
    const rows = cc.map(c => [c.from, c.to, c.minutes, c.program || '', c.note || '']).concat([['', '', '', '', '']]);
    return `<details class="more"${cc.length ? ' open' : ''}><summary>Logger clock corrections</summary>
      ${rows.map((r, i) => `<div class="clkrow"><div class="row3"><div class="field"><label for="ck-f${i}">From, as the logger wrote it</label><input id="ck-f${i}" type="text" data-ck="from" value="${esc(r[0] || '')}" placeholder="2025-03-10 14:40" autocomplete="off"></div>
        <div class="field"><label for="ck-t${i}">To, as the logger wrote it</label><input id="ck-t${i}" type="text" data-ck="to" value="${esc(r[1] || '')}" placeholder="2025-04-02 09:10" autocomplete="off"></div>
        <div class="field"><label for="ck-m${i}">Minutes to add</label><input id="ck-m${i}" type="number" step="1" data-ck="minutes" value="${ok(r[2]) ? r[2] : ''}" placeholder="60"></div></div>
        <div class="row2"><div class="field"><label for="ck-p${i}">Logger program (optional)</label><input id="ck-p${i}" type="text" data-ck="program" value="${esc(r[3])}" autocomplete="off"></div>
        <div class="field"><label for="ck-n${i}">Why</label><input id="ck-n${i}" type="text" data-ck="note" value="${esc(r[4])}" autocomplete="off"></div></div></div>`).join('')}
      <p class="hint">For a period when the logger's clock was wrong, for example set to UTC+1 instead of UTC+2 at a site visit. The records written between the two times are moved by the minutes given before the checks run: 60 for a clock an hour behind. When the wrong clock came with a new logger program, name the program, so that two records the clock gave the same time are told apart. Campbell TOA5 files and the text exports. Empty both times to take a line out.</p></details>`;
  }

  // The run bar: where this step stands, why, and the button that runs it. It stays at the top of the page while
  // the results scroll under it, so a changed setting and the way to act on it are always in view.
  // a map drawn for print and reports: kept one click away, under the live map
  const drawn = (title, body) => `<details class="card more drawn"><summary>${title}</summary>${body}</details>`;
  function mapPic(dark, light, at, alt) {
    const d = fileUrl(dark, at), l = light ? fileUrl(light, at) : d;
    const src = light && isDark() ? d : l;          // the dark picture with the dark look, whether the computer or the switch chose it
    return `<a href="${src}" target="_blank" rel="noopener"><img class="map" src="${src}" alt="${alt}"></a>`;
  }
  function runBarParts(key, st) {
    const m = STEP[key], running = job && job.status === 'running';
    const now = running ? (job.current || job.steps[0]) : null;
    const blocked = st.status === 'blocked';
    const first = blocked ? [] : (st.redo || []);
    const names = first.map(k => esc(STEP[k].title));      // the names hold "and" themselves: several are set apart by "then"
    const before = names.length === 1 ? `Runs ${names[0]} again first: it is out of date.`
      : names.length ? `Runs ${names.join(', then ')} again first: they are out of date.` : '';
    let kind, icon, head, detail;
    if (running && pageOf(now) === key) {
      kind = 'busy'; icon = ICON.cups; head = 'Working';
      detail = job.steps.length > 1 ? `${runPos().replace(/^./, c => c.toUpperCase())}. The working log is above.` : 'The working log is above.';
    } else if (running) {
      kind = 'busy'; icon = ICON.cups; head = 'Working on another calculation';
      detail = `${esc(stepTitle(now))}. This one can run once it has finished.`;
    } else if (blocked) {
      kind = 'wait'; icon = ICON.ring; head = 'Waiting for an earlier calculation';
      detail = `Run first: ${esc(st.needs.join(', '))}.`;
    } else if (st.status === 'stale') {
      kind = 'stale'; icon = ICON.warn; head = 'Out of date';
      detail = `${esc(st.why || 'Something this works from changed after it ran.')}${st.result ? ` The results below are from ${esc(when(st.result.at))}.` : ''} ${before}`;
    } else if (st.status === 'done') {
      kind = 'done'; icon = ICON.check; head = 'Up to date';
      detail = `Run ${esc(when(st.result.at))}, ${st.result.made_with ? `version ${esc(st.result.made_with)}` : 'version 0.6.0 or earlier'}`;
    } else {
      kind = 'new'; icon = ICON.ring; head = 'Not run yet';
      detail = before || (key === 'data' && !S.project.data.folder && (S.project.data.source || 'mast') === 'mast' ? 'Choose the folder with the logger files in the settings below, then check the mast data.' : 'Check the settings, then run it.');
    }
    const button = `<button class="btn${kind === 'done' ? '' : ' primary'}" type="button" data-run="${key}"${first.length ? ` data-first="${first.join(',')}"` : ''}${blocked || running ? ' disabled' : ''} title="${esc(m.verb)}">${kind === 'done' ? 'Run again' : m.verb}</button>`;
    return { kind, text: `${icon}<p><b>${head}</b><span>${detail}</span></p>`, button };
  }
  function runBar(key, st) {
    const b = runBarParts(key, st);
    return `<section class="runbar ${b.kind}" id="runbar" aria-label="Where this step stands"><div class="rb"><div class="rb-text" role="status">${b.text}</div><div class="rb-act">${b.button}</div></div></section>`;
  }

  // The settings of a step fold into one line once it has run: that line says what the results were made with.
  const settingsOpen = {};      // the user's choice, per step, for as long as the window is open
  const fileName = p => String(p || '').split(/[\\/]/).pop();
  // What a long-term reference showed, applied or not: the correlation and how firmly it is known, the reason, and what
  // to look at when it is weak (longterm/evidence.py). Nothing the comparison found is dropped.
  function evidenceCard(r) {
    const e = r.evidence;
    if (!e) return '';
    const ci = e.r_range_95, o = e.one_month_out, s = e.shifted || {}, rows = [
      ['Monthly correlation', `r = ${num(e.r, 2)}, r² = ${num(e.r_squared, 2)}, ${e.months} months`],
      ci ? ['Range the true r could lie in (95 %)', `${num(ci[0], 2)} to ${num(ci[1], 2)}`] : null,
      ['What its factor gives', `${num(e.factor, 3)}: ${num(e.long_term_it_gives, 2)} m/s`],
      o ? ['With one month left out at a time', `r from ${num(o.lowest, 2)} to ${num(o.highest, 2)}; ${monthName(o.month_that_matters_most)} matters most`] : null,
      ok(s.reference_one_month_earlier) ? ['With the reference one month earlier, or later', `r = ${num(s.reference_one_month_earlier, 2)}, or ${ok(s.reference_one_month_later) ? num(s.reference_one_month_later, 2) : '–'}`] : null,
      e.daily ? ['Day by day', `r = ${num(e.daily.r, 2)} over ${num(e.daily.days, 0)} days`] : null,
      e.ground ? ['Ground: the reference\'s cell, and the mast', `${num(e.ground.reference_cell_m, 0)} m, and ${num(e.ground.mast_m, 0)} m`] : null].filter(Boolean);
    const t = table(['What was compared', 'Result'], rows.map(x => x.map(c => `<span style="white-space:normal">${esc(c)}</span>`)));
    const g = (e.guidance || []).length ? `<h3>What to look at</h3>${list(e.guidance)}` : '';
    const f = (r.evidence_other ? `<p class="note"><b>The other reference.</b> ${esc(r.evidence_other.reason)}</p>` : '')
      + (r.evidence_file ? `<div class="links"><a class="btn" href="${fileUrl(r.evidence_file)}">Download every month (CSV)</a>${r.evidence_other_file ? `<a class="btn" href="${fileUrl(r.evidence_other_file)}">The other reference (CSV)</a>` : ''}</div>` : '');
    return card(e.applied ? 'How well the reference fits' : 'Why the reference was not used', `<p class="note">${esc(e.reason)}</p>`
      + (g || !e.applied ? t + g + f : `<details class="more"><summary>Show the comparison</summary>${t}${f}</details>`));
  }
  // Which height the later steps start from, when the record speaks for another one (heights.py): the advice, what it
  // rests on, and one button that takes it. Nothing is switched unasked.
  function heightCard(r) {
    const c = r.height_choice || {};
    if (!c.warning) return '';
    const h = `${+Number(c.recommended_m).toFixed(1)}`, pct = v => (v === null || v === undefined ? '–' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${num(Math.abs(v), 1)}`);
    return card(`${ICON.warn}Check the height before going on`, `<p class="note">${esc(c.warning)}</p>`
      + table(['Height, m', 'Valid, %', 'Months', 'Season, %', 'Faults, %', 'Daily r', 'Gap, days'],
        c.heights.map(x => [`${+Number(x.height_m).toFixed(1)}${x.height_m === c.in_use_m ? ' (in use)' : ''}`, num(x.recovery_pct, 1), `${x.calendar_months} of 12`,
          x.height_m === c.judged_by_m ? '0' : pct(x.season_effect_pct), num(x.lost_to_faults_pct, 1), num(x.daily_r, 2), num(x.longest_gap_days, 1)]), [1, 2, 3, 4, 5, 6])
      + `<p class="hint">Months: calendar months covered. Season: how much windier (+) or calmer (−) the records it kept are than the whole campaign, judged by the ${num(c.judged_by_m, 0)} m wind. Faults: logged, then taken out by the checks. Daily r: how closely it follows another height; 0.90 or more is usual. Gap: the longest one.</p>`
      + (c.agrees ? '' : `<div class="links"><button class="btn primary" type="button" data-act="work-height" data-h="${esc(h)}">Work from ${esc(h)} m</button></div>`
        + '<p class="hint">Runs this step again from that height. The later steps are then out of date until you run them.</p>')
      + (c.not_weighed ? `<p class="hint">${esc(c.not_weighed)}</p>` : ''), 'warnbox');
  }
  function settingsSummary(key) {
    const P = S.project, join = a => a.filter(Boolean).join('; ');
    if (key === 'data') {
      const d = P.data, ch = Object.keys(d.channels || {}).length, ck = (d.clock_corrections || []).length;
      return join([d.folder ? `Logger files in ${shortPath(d.folder, 48)}` : 'No folder chosen yet',
        Number(d.direction_offset_deg) ? `vane turned ${num(d.direction_offset_deg, 0)}°` : '', ok(d.shear_alpha) ? `shear exponent ${num(d.shear_alpha, 2)} entered` : '',
        ok(d.work_height_m) ? `working from ${num(d.work_height_m, 1).replace(/\.0$/, '')} m` : '', d.other_heights === false ? 'check against the other heights switched off' : '', ch ? `${ch} sensor${ch > 1 ? 's' : ''} corrected` : '', ck ? `${ck} clock correction${ck > 1 ? 's' : ''}` : '', (P.intake || {}).watching ? 'daily intake on' : '']);
    }
    if (key === 'longterm') {
      const l = P.longterm;
      return join([l.source === 'file' ? `NASA POWER files of your own: ${fileName(l.monthly_file) || 'none chosen yet'}` : 'NASA POWER download (MERRA-2, 50 m)',
        l.second_file ? `second reference ${fileName(l.second_file)}` + (l.carry === 'best' ? ', the closer one carried' : l.carry === 'second' ? ', carried' : '') : '',
        ok(l.min_r2) && Number(l.min_r2) !== 0.8 ? `factor applied from r² ${num(l.min_r2, 2)}` : '']);
    }
    if (key === 'map') {
      const m = P.map, e = (S.app.engines.find(x => x.key === m.engine) || { name: m.engine }).name;
      return join([e + (m.engine === 'cfd' ? `, ${m.cfd_resolution} cells` : ''), `${num(m.height_m, 0)} m above ground`, `${num(m.half_km, 0)} km each way`, `${num(m.res_m, 0)} m cells`]);
    }
    if (key === 'layout') {
      const L = P.layout, custom = !S.app.turbines.some(t => t.key === L.turbine);
      const size = custom ? `${num(L.rated_kw / 1000, 1)} MW, ${num(L.rotor_m, 0)} m rotor` : L.turbine;
      const given = L.baseline_file ? ['site baseline'].concat(P.buildings ? ['buildings beyond it'] : [])
        : [L.exclusions_file && 'zones', (L.receptors_file || P.buildings) && 'homes', L.boundary_file && 'boundary'].filter(Boolean);
      const wake = (S.app.wake_models.find(w => w.key === L.wake) || { name: L.wake }).name;
      return join([L.positions_file ? `Your turbine positions, ${size}` : `${num(L.n_turbines, 0)} turbines of ${size}`, `hub ${num(L.hub_m, 0)} m`,
        L.baseline_file ? 'buffers by feature' : homesLine(), given.length ? `${given.join(', ')} given` : 'no constraints given', wake,
        ok((L.costs || {}).capex_per_mw) ? 'costs entered' : '']);
    }
    if (key === 'environment') {
      const E = P.environment, modes = (E.noise_modes || []).length;
      const db = v => num(v, Number.isInteger(Number(v)) ? 0 : 1);
      return join([`${db(E.sound_power_dba)} dB(A) a turbine`, `limits ${db(E.noise_limit_dba)} dB(A), ${num(E.flicker_hours_limit, 0)} h a year, ${num(E.flicker_minutes_limit, 0)} min a day`,
        E.sunshine_share != null && E.sunshine_share !== '' ? 'sunshine entered' : '', ok(E.flicker_budget_hours) ? `flicker budget ${num(E.flicker_budget_hours, 0)} h` : '',
        modes ? `${modes} quiet mode${modes > 1 ? 's' : ''}` : '', E.terrain_corrections ? 'IOA terrain corrections' : '', E.terrain_flicker ? 'hills in flicker' : '']);
    }
    return 'Coordinates, GIS files, the constraint record, the screening tables and a summary page';
  }
  function settingsFold(key, st) {
    const open = settingsOpen[key] ?? !st.result, sum = settingsSummary(key);
    return `<details class="settings" data-fold="${key}"${open ? ' open' : ''}><summary><span class="sf-t">${key === 'pack' ? 'What goes in' : 'Settings'}</span>
        <span class="sf-sum" id="settings-sum" title="${esc(sum)}">${esc(sum)}</span><span class="sf-act" aria-hidden="true"></span></summary>
      <div class="settings-grid">${INPUTS[key](st)}${key === 'data' ? intakeCard() : ''}</div></details>`;
  }

  function intakeCard() {
    const d = S.project.data, st = S.project.intake || {};
    const kind = st.state === 'stale' ? 'near' : st.state === 'error' ? 'over' : 'ok';
    const status = st.last_check ? `<p style="margin-top:10px;font-size:13.5px">${state(kind, st.message || 'Checked.')}</p><p class="hint">Last look ${esc(when(st.last_check))}${st.last_record ? `; newest record ${esc(when(st.last_record))}` : ''}.</p>` : '';
    return card('Daily intake', `<label class="check"><input type="checkbox" id="watch-on"${st.watching ? ' checked' : ''}><span>Look in this folder for new logger files and check them as they arrive</span></label>
      <div class="row2"><div class="field"><label for="watch-min">Look every, minutes</label><input id="watch-min" type="number" min="5" max="1440" step="5" value="${d.watch_minutes}"></div>
      <div class="field"><label for="watch-stale">Alert after, hours without data</label><input id="watch-stale" type="number" min="1" step="1" value="${d.stale_hours}"></div></div>
      ${status}<p class="hint">It watches the folder while Bohemian Wind is open. It does not collect files from the logger: point the logger's own software, or a synced folder, at this folder.</p>`);
  }

  // ---------- results per step ----------
  const RESULTS = {
    data(r) {
      if (r.measured === false) {
        const src = r.source || {};
        return `<div class="tiles">
          ${tile('Mean wind speed', `${num(r.mean_ws, 2)} <small>m/s</small>`, `at ${num(r.height_m, 0)} m; not measured`, true)}
          ${tile('Allowance on the wind', `± ${num(src.speed_uncertainty_pct, 0)} <small>%</small>`, 'how far such a source can stand from a mast')}
          ${tile('Weibull shape', num(r.weibull_k, 2), esc(src.weibull_k || ''))}
          ${tile('Shear exponent', r.shear && ok(r.shear.alpha) ? num(r.shear.alpha, 3) : '–', esc((r.shear || {}).basis || ''))}
        </div>
        ${card(`${ICON.warn}No wind was measured at this site`, `<p class="note">The wind comes from ${esc(src.name || 'another source')}. It is an indication for choosing where to measure. The later steps give the energy as a range, with no P90.</p>` + list(src.cautions || []), 'warnbox')}
        <div class="maps2">
          ${card(`Where the wind comes from <small>${num(r.height_m, 0)} m</small>`, /^none/.test(src.rose || '') ? '<p class="note">No wind rose: every direction is given the same wind.</p>' : roseChart(r.rose) + `<p class="hint">${esc(src.rose || '')}</p>`)}
          ${card('Source', `<p class="note">${esc(src.credit || '')}</p>`)}
        </div>`;
      }
      const findings = r.findings.filter(f => f !== r.height_warning && !/^Data-quality screening .*accredited or bankable assessment/.test(f));     // the notice, today's or an earlier version's, is no finding
      const flagCols = ['missing', 'conflict', 'maintenance', 'no_signal', 'range', 'inconsistent', 'stuck', 'spike', 'profile', 'availability', 'other_heights'];
      const used = flagCols.filter(c => (r.flags || []).some(f => f[c] > 0));
      const flags = (r.flags || []).length ? table(['Sensor', 'Valid, %'].concat(used.map(c => c.replace('_', ' '))),
        r.flags.map(f => [esc(f.sensor), num(f['valid_%'], 1)].concat(used.map(c => f[c] ? num(f[c], 0) : ''))), [1].concat(used.map((_, i) => i + 2))) : '';
      const monthly = r.monthly || [];
      return `${(r.warnings || []).length ? card(`${ICON.warn}Part of the data is missing from every result`, list(r.warnings), 'warnbox') : ''}<div class="tiles">
          ${tile('Mean wind speed', `${num(r.mean_ws, 2)} <small>m/s</small>`, `at ${num(r.top_height_m, 0)} m, mean of all valid records` + (ok(r.momm_ws) ? `; ${num(r.momm_ws, 2)} m/s as the mean of monthly means` : ''))}
          ${tile('Valid data', `${num(r.recovery_pct, 1)} <small>%</small>`, `${num(r.records, 0)} records at ${num(r.top_height_m, 0)} m`)}
          ${tile('Period', spanOf(r.period), `${day(r.period[0])} to ${day(r.period[1])}; ${num(r.months_usable, 0)} calendar months with at least 70 % valid data`)}
          ${tile('Shear exponent', ok(r.shear_alpha) ? num(r.shear_alpha, 3) : '–', esc(r.shear_basis || '') + (ok(S.project.data.shear_alpha) ? `; ${num(S.project.data.shear_alpha, 2)} entered is used` : ''))}
          ${tile('Turbulence at 15 m/s', ok(r.ti15) ? num(r.ti15, 3) : '–', 'representative intensity')}
          ${tile('Air density', ok(r.density) ? `${num(r.density, 3)} <small>kg/m³</small>` : '–', 'from temperature and pressure')}
        </div>
        ${heightCard(r)}
        ${r.shear_warning ? card(`${ICON.warn}Unusual shear`, `<p class="note">${esc(r.shear_warning)}</p>`, 'warnbox') : ''}
        ${card(`Findings <small>${findings.length}</small>`, findings.length ? list(findings, 'findings') : '<p class="note">Nothing to report.</p>')}
        <div class="maps2">
          ${card(`Where the wind comes from <small>${num(r.top_height_m, 0)} m, as logged</small>`, r.no_direction ? '<p class="note">No direction was measured.</p>' : roseChart(r.rose)
            + (Number(S.project.data.direction_offset_deg) ? `<p class="hint">The wind map and the layout turn these directions by ${num(S.project.data.direction_offset_deg, 0)}° (the vane correction).</p>` : '')
            + `<details class="more"><summary>Show the numbers</summary>${table(['From', 'Share of time, %', 'Mean, m/s'], r.rose.map(s => [`${Math.round(s.centre)}° ${compass(s.centre)}`, num(100 * s.freq, 1), num(s.mean, 2)]), [1, 2])}</details>`)}
          ${card('By height', table(['Height, m', 'Mean of all valid records, m/s', 'Mean of monthly means, m/s', 'Valid, %', 'Weibull A', 'k'],
            r.heights.map(h => [num(h.height_m, 0), num(h.mean_ws, 2), num(h.momm_ws, 2), num(h.recovery_pct, 1), num(h.weibull_A, 2), num(h.weibull_k, 2)]), [0, 1, 2, 3, 4, 5])
            + (r.height_choice && r.height_choice.reason && !r.height_choice.warning ? `<p class="hint">Working from ${num(r.height_choice.in_use_m, 0)} m: ${esc(r.height_choice.reason)}</p>` : '')
            + (monthly.length ? `<details class="more"><summary>Monthly means at ${num(r.top_height_m, 0)} m</summary>${table(['Month', 'Mean, m/s', 'Valid, %'], monthly.map(m => [monthName(m.month), num(m.mean, 2), num(100 * m.share, 0)]), [1, 2])}</details>` : ''))}
        </div>
        ${flags ? card('Records flagged, by sensor', flags + '<p class="hint">A flagged record is left out of the statistics. The full list of periods is in the Excel summary.</p>') : ''}
        ${card('Files of this run', `<div class="links">${r.report ? `<a class="btn" href="${fileUrl(r.report)}" target="_blank" rel="noopener">Open the full report</a>` : ''}${r.excel ? `<a class="btn" href="${fileUrl(r.excel)}">Download the Excel summary</a>` : ''}<button class="btn" type="button" data-act="reveal" data-path="${esc(r.run_dir)}">Open the run folder</button>${outputLinks(r)}</div>
          <p class="hint">${esc(r.format)}. Checks version ${esc(r.version)}.</p>`)}`;
    },
    longterm(r) {
      const rows = r.monthly.map(m => ({ label: monthName(m.month), values: [m.mast, m.reference] }));
      const left = (r.reference_months_left_out || []).map(m => monthName(m.month));
      return `<div class="tiles">
          ${tile('Long-term mean wind speed', `${num(r.long_term, 2)} <small>m/s at ${num(r.height_m, 0)} m</small>`, `measured ${num(r.measured, 2)} m/s over ${r.months} months`, true)}
          ${r.applied === false ? tile('Long-term factor', '<span class="tile-words">not applied</span>', `the reference would give ${num(r.reference_factor, 3)}, and ${num(r.reference_long_term, 2)} m/s`) : tile('Long-term factor', num(r.factor, 3), r.factor < 1 ? 'the campaign was windier than usual' : r.factor > 1 ? 'the campaign was calmer than usual' : 'the campaign was typical')}
          ${tile('Monthly correlation', `r = ${num(r.r, 2)}`, 'mast against reference')}
          ${tile('Reference years', `${r.lt_years[0]} to ${r.lt_years[1]}`, 'the long-term period')}
        </div>
        ${(r.cautions || []).length ? card(`${ICON.warn}${r.indicative ? 'Indicative only' : 'Check before relying on this'}`, list(r.cautions), 'warnbox') : ''}
        ${evidenceCard(r)}
        ${card('Mast and reference, month by month', lineChart(rows, [{ name: `Mast, ${num(r.height_m, 0)} m`, colour: 'var(--series-1)' }, { name: 'Reference, 50 m', colour: 'var(--series-2)' }], 'Monthly mean wind speed, m/s')
          + `<details class="more"><summary>Show the numbers</summary>${table(['Month', 'Mast, m/s', 'Reference, m/s'], r.monthly.map(m => [monthName(m.month), num(m.mast, 2), num(m.reference, 2)]), [1, 2])}</details>`)}
        ${card('How the factor was made', list([`Method: ${r.method}.`, `Reference over the measured months ${num(r.reference_concurrent, 2)} m/s; over ${r.lt_years[0]} to ${r.lt_years[1]} ${num(r.reference_long_term, 2)} m/s.`,
          r.second ? 'Two references and one monthly method. A daily or hourly method would test it: “Long-term methods and references compared”, under Measure.' : 'One reference and one monthly method. A second reference and a daily or hourly method would test it.'].concat(left.length ? [`Reference months left out because they break the usual mast-to-reference ratio: ${left.join(', ')}.`] : [])
          .concat(r.second ? [`Second reference (${r.second.what}): factor ${num(r.second.factor, 3)}, long-term mean ${num(r.second.long_term, 2)} m/s, ${r.second.difference_pct > 0 ? '+' : ''}${num(r.second.difference_pct, 1)} % from the first (monthly correlation r = ${num(r.second.r, 2)}). The ${r.carried === 'second' ? 'second' : 'first'} reference's mean is the one carried forward; the distance between the two sets the reference term of the uncertainty.`] : [])
          .concat(r.vane_check ? [`Vane north check: the wind direction at ${num(r.vane_check.height_m, 0)} m runs ${r.vane_check.median_deg > 0 ? '+' : ''}${num(r.vane_check.median_deg, 0)}° from the reanalysis direction on ${r.vane_check.days} days with ${num(r.vane_check.min_ws, 0)} m/s or more (the middle half of the days: ${num(r.vane_check.q25_deg, 0)}° to ${num(r.vane_check.q75_deg, 0)}°). Terrain turns the wind, so some tens of degrees are normal.`] : []))
          + `<p class="hint">${esc(r.credit || '')}</p>`)}`;
    },
    map(r, st) {
      return `<div class="tiles">
          ${tile('At the mast', `${num(r.mast_mean_ws, 2)} <small>m/s</small>`, `at ${num(r.height_m, 0)} m`)}
          ${tile('Across the area', `${num(r.min_ws, 1)} to ${num(r.max_ws, 1)} <small>m/s</small>`, `${num(r.area_km2, 0)} km² in ${num(r.cell_m, 0)} m cells`)}
          ${tile('Terrain', `${num(r.elev_min, 0)} to ${num(r.elev_max, 0)} <small>m</small>`, `mast at ${num(r.mast_elev, 0)} m`)}
          ${tile('Steep ground', `${num(r.steep_share_pct, 1)} <small>%</small>`, r.steep_share_mast_pct == null ? 'of the area above 30 % slope' : `of the area above 30 % slope; ${num(r.steep_share_mast_pct, 0)} % within 3.5 km of the mast`)}
        </div>
        ${(r.warnings || []).length ? card(`${ICON.warn}Check before relying on this`, list(r.warnings), 'warnbox') : ''}
        ${drawn('The wind map as drawn for print, with its scale', mapPic(r.map, r.map_print, st.result.at, 'Map of mean wind speed around the mast'))}
        ${card('What the map rests on', list(r.notes) + (r.credits.length ? `<p class="hint">${r.credits.map(esc).join(' ')}</p>` : ''))}
        ${card('', `<div class="links"><a class="btn" href="${fileUrl(r.map_print)}" target="_blank" rel="noopener">Open the print version</a>${outputLinks(r)}</div>`)}`;
    },
    layout(r, st) {
      const u = r.uncertainty, t = r.turbine;
      const wrap = t => `<span style="white-space:normal">${esc(t)}</span>`;
      const checks = Object.entries(r.wake_checks).map(([k, v]) => [wrap((S.app.wake_models.find(w => w.key === k) || { name: k }).name), num(v.wake_loss_pct, 1), num(v.p50_gwh, 0)]);
      const short = r.n_placed < r.n_requested;
      return `<div class="tiles">
          ${tile(u ? 'Net energy, P50' : 'Net energy, indication', `${num(r.p50_gwh, 0)} <small>GWh a year</small>`, `${r.n_placed}${(r.beyond_radius || []).length ? ` of ${r.n_placed + r.beyond_radius.length}` : ''} × ${esc(t.name.replace('Generic ', ''))}, ${num(r.capacity_mw, 1)} MW`, true)}
          ${tile('Capacity factor', `${num(100 * r.capacity_factor, 1)} <small>%</small>`, `${num(r.full_load_hours, 0)} full-load hours`)}
          ${tile('Wake loss', `${num(r.wake_loss_pct, 1)} <small>%</small>`, esc(r.wake_model === 'niayifar' ? 'Gaussian wake model' : r.wake_model === 'jensen075' ? 'Jensen wake model' : 'TurbOPark wake model'))}
          ${tile('Other losses', `${num(r.other_loss_pct, 1)} <small>%</small>`, 'availability, electrical, performance')}
          ${u && u.withheld ? tile('P75 and P90', `<span class="tile-words">${esc(u.instead)}</span>`, u.withheld === 'complex' ? `${num((u.by_position || {}).turbines_complex, 0)} of ${r.n_placed} turbines in complex terrain` : 'this result is older than the check for complex terrain')
            + (u.by_position ? tile('Wind uncertainty at the turbines', `${num(u.by_position.horizontal_range_pct_ws[0], 0)} to ${num(u.by_position.horizontal_range_pct_ws[1], 0)} <small>%</small>`, 'of the wind speed: the reason there is no P90') : '')
          : u ? tile('P90, 10-year average', `${num(u.p90_10_year, 0)} <small>GWh</small>`, `P75 ${num(u.p75_10_year, 0)} GWh`)
            + tile('P90, any one year', `${num(u.p90_1_year, 0)} <small>GWh</small>`, `uncertainty ${num(u.sigma_pct['1_year'], 1)} % of energy`)
            : tile('Range', `${num(r.range.low_gwh, 0)} to ${num(r.range.high_gwh, 0)} <small>GWh</small>`, `a sensitivity case: wind ${num(r.range.speed_pct, 0)} % lower and higher. Not a statistical uncertainty and no P90: nobody measured this wind`)}
          ${tile('Gross energy', `${num(r.gross_gwh, 0)} <small>GWh a year</small>`, 'before wakes and losses')}
          ${costTile(st.cost)}
          ${tile('Wind at the turbines', `${num(r.mean_free_ws, 2)} <small>m/s</small>`, `mean at ${num(t.hub_m, 0)} m; ${u ? 'mast' : 'reference point'} ${num(r.mast_mean_ws, 2)} m/s`)}
        </div>
        ${leftOut(r)}
        ${(r.warnings || []).length ? card(`${ICON.warn}Check before relying on this`, list(r.warnings), 'warnbox') : ''}
        ${short ? card(`${ICON.warn}Fewer turbines than asked for`, `<p class="note">${r.n_placed} of ${r.n_requested} fit in the buildable area with this spacing. Loosen a buffer, widen the search, or ask for fewer.</p>`, 'warnbox') : ''}
        ${drawn('The layout as drawn for print, with the buildable area', mapPic(r.map, r.map_print, st.result.at, 'Map of the turbine layout over the wind map, with the buildable area'))}
        ${card(`Buildable area <small>${num(r.constraints.buildable_km2, 1)} km² left</small>`, `<p class="note">What each rule takes, the homes and the zones are in <a href="#" data-go="mod:land">Land and constraints</a>.</p>`)}
        ${energyCard(st.energy)}
        ${groundCard(st.under)}
        ${card('Turbines', `<p class="note">The turbine by turbine table is in the canvas above, under Table: a turbine chosen there is chosen on the map and in the chart too.</p>`
          + ((r.beyond_radius || []).length ? `<p class="note" style="margin-top:12px">${r.beyond_radius.length} position${r.beyond_radius.length > 1 ? 's' : ''} of your file ${r.beyond_radius.length > 1 ? 'lie' : 'lies'} more than ${num(r.rules.radius_km, 0)} km from the mast and ${r.beyond_radius.length > 1 ? 'are' : 'is'} left out: ${r.beyond_radius.slice(0, 12).map(b => esc(b.name)).join(', ')}${r.beyond_radius.length > 12 ? ' and others' : ''}.</p>` : '')
          + `<div class="links" style="margin-top:12px"><a class="btn" href="${fileUrl(r.csv)}">Download the coordinates</a><a class="btn" href="${fileUrl(r.map_print)}" target="_blank" rel="noopener">Open the print map</a>${outputLinks(r)}</div>`)}
        ${hourlyCard(r.hourly, st)}
        <div class="maps2">
          ${!u ? card('How sure is it', `<p class="note">Not sure at all: nobody measured this wind. The range comes from ${esc(r.range.basis)}. A mast, or a lidar, for a year is what turns this into an estimate.</p>`) : u.withheld ? card('How sure is it', `<p class="note">${ICON.warn}<strong>No P75 and no P90: ${esc(u.instead)}.</strong> ${esc(u.why)}</p>` + byPositionHint(u)) : card('How sure is it', table(['Source of uncertainty', 'On energy, %'], Object.entries(u.terms_energy_pct).map(([k, v]) => [`<span style="white-space:normal">${esc(k)}</span>`, num(v, 1)]).concat([['Year-to-year wind, one year', num(u.iav_speed_pct * u.energy_per_speed, 1)]]), [1])
            + `<p class="hint">Combined: ${num(u.sigma_pct.long_term, 1)} % for the long-term average. One per cent more wind gives ${num(u.energy_per_speed, 2)} % more energy here.</p>`
            + byPositionHint(u))}
          ${card('Cross-checks', table(['Wake model', 'Wake loss, %', 'P50, GWh'], [[wrap(r.wake_model_name + ' (used)'), num(r.wake_loss_pct, 1), num(r.p50_gwh, 0)]].concat(checks), [1, 2])
            + `<p class="note" style="margin-top:12px">If no turbine were windier than the mast, P50 would be ${num(r.mast_wind_ceiling.p50_gwh, 0)} GWh (${num(r.mast_wind_ceiling.change_pct, 1)} %). That difference rests on the flow model alone.</p>`
            + (r.refinement.moves.length ? `<p class="note">Fine-tuning moved ${r.refinement.moves.length} turbine${r.refinement.moves.length > 1 ? 's' : ''} for ${num(r.refinement.gain_pct, 2)} % more energy.</p>` : ''))}
        </div>
        ${card('What the estimate rests on', list(r.notes) + `<p class="hint">${esc(r.estimate_note)}</p>`)}`;
    },
    environment(r, st) {
      const nz = r.noise, fl = r.flicker;
      const nRows = nz.receptors.slice(0, 12).map(x => [homeCell(x), num(x.level_dba, 1), num(x.level_plus_uncertainty_dba, 1), esc(x.nearest_turbine), num(x.distance_m, 0),
        x.over_limit ? state('over', 'Over') : x.over_limit_with_uncertainty ? state('near', 'Within, over with allowance') : state('ok', 'Within')]);
      const shown = fl.receptors.filter(x => x.hours_per_year > 0).slice(0, 12);
      const fRows = shown.map(x => [homeCell(x), num(x.hours_per_year, 1), num(x.max_minutes_per_day, 0), x.days_with_flicker, esc(x.turbines.join(', ')), x.over_limit ? state('over', 'Over') : state('ok', 'Within')]);
      const na = r.not_assessed, cautions = r.cautions || [];
      const gaps = (cautions.length ? card(`${ICON.warn}The screening is incomplete`, list(cautions), 'warnbox') : '')
        + (na ? card(`Homes not assessed <small>${num(na.n, 0)} of ${num(na.of, 0)}</small>`,
          `<p class="note">Outside the terrain of the wind map, the nearest ${num(na.nearest_turbine_m / 1000, 1)} km from a turbine. ${na.within_reach
            ? `${num(na.within_reach, 0)} of them ${na.within_reach === 1 ? 'is' : 'are'} near enough for noise over the level used or for shadow flicker.`
            : `All of them are more than ${num(r.reach_m / 1000, 1)} km from every turbine, beyond the reach of noise over the level used and of shadow flicker.`}</p>
           <div class="links" style="margin-top:12px"><a class="btn" href="${fileUrl(na.csv, st.result.at)}">Download the list</a></div>`) : '');
      return `${gaps}<div class="tiles">
          ${tile('Homes over the noise level', `${num(nz.over_limit, 0)} <small>of ${num(nz.n_receptors, 0)}</small>`, `${num(nz.over_limit_with_uncertainty, 0)} with a ${num(nz.uncertainty_db, 0)} dB allowance`)}
          ${tile('Highest noise level', `${num(nz.highest_dba, 1)} <small>dB(A)</small>`, `level used: ${num(nz.limit_dba, 0)} dB(A)`)}
          ${tile('Homes over a flicker limit', `${num(fl.over_limit, 0)} <small>of ${num(fl.n_receptors, 0)}</small>`, `${num(fl.with_any_flicker, 0)} could see any flicker`)}
          ${tile('Most flicker, worst case', `${num(fl.highest_hours, 0)} <small>h a year</small>`, `longest day ${num(fl.highest_minutes_day, 0)} min`)}
          ${tile('Cost of stopping for flicker', `${num(fl.shutdown_upper_bound_pct, 2)} <small>%</small>`, 'of operating time, at most')}
          ${fl.expected ? tile('Most flicker, expected', `${num(fl.expected.highest_hours, 0)} <small>h a year</small>`, fl.expected.sunshine_entered ? 'with the sunshine share entered' : 'no sunshine share entered: sun all day') : ''}
          ${fl.budget ? tile('Keeping to the flicker budget', `${num(fl.budget.shutdown_loss_pct, 2)} <small>% of energy</small>`, `${num(fl.budget.homes_over, 0)} homes over ${num(fl.budget.hours, 0)} h a year`) : ''}
          ${nz.quiet_modes ? tile('Quiet modes', `${num(nz.quiet_modes.energy_loss_pct, 2)} <small>% of energy</small>`, nz.quiet_modes.within_limit ? `${num(nz.quiet_modes.turbines_in_quiet_mode, 0)} turbines run quieter; every home within the level` : `${num(nz.quiet_modes.homes_over_after, 0)} homes stay over the level with these modes`) : ''}
        </div>${homesFrom(r.receptor_origin)}
        ${drawn('Noise contours and shadow flicker as drawn for print', `<div class="maps2">
          ${mapPic(r.noise_map, r.noise_map_print, st.result.at, 'Map of turbine noise with the homes')}
          ${mapPic(r.flicker_map, r.flicker_map_print, st.result.at, 'Map of homes within range of shadow flicker')}
        </div>`)}
        ${card(`Noise at homes <small>the ${nRows.length} highest of ${num(nz.n_receptors, 0)}</small>`, table(['Home', 'Level, dB(A)', 'With allowance', 'Nearest turbine', 'Distance, m', `Against ${num(nz.limit_dba, 0)} dB(A)`], nRows, [1, 2, 4])
          + `<div class="links" style="margin-top:12px"><a class="btn" href="${fileUrl(r.noise_csv)}">Download every home</a></div><p class="hint">${esc(nz.method)}.</p>`)}
        ${card(`Shadow flicker at homes <small>${shown.length ? `the ${shown.length} highest of ${fl.with_any_flicker} affected` : 'none affected'}</small>`, (shown.length ? table(['Home', 'Hours a year', 'Longest day, min', 'Days', 'Turbines', 'Against the limits'], fRows, [1, 2, 3]) : '<p class="note">No home is within range.</p>')
          + `<div class="links" style="margin-top:12px"><a class="btn" href="${fileUrl(r.flicker_csv)}">Download every home</a></div><p class="hint">${esc(fl.method)}.</p>`)}
        ${card('Read these as a screening', list(['The flicker figures are the astronomical worst case: the sun always shines, the rotor always turns and faces the sun, and nothing stands in between. Real flicker is a fraction of it.',
          'The noise figures use one sound power level for every turbine and ignore screening by hills and buildings, which errs on the loud side. There is no background noise survey.',
          'A permit needs the studies the authority asks for, with the chosen turbine’s data.']))}`;
    },
    pack(r) {
      return `${card('The evidence folder', `<div class="links"><a class="btn primary" href="${fileUrl(r.index)}" target="_blank" rel="noopener">Open the summary page</a><button class="btn" type="button" data-act="reveal" data-path="${esc(r.folder)}">Open the pack folder</button></div>
          ${r.incomplete ? `<p class="note">${ICON.warn}<strong>Incomplete pack.</strong> The results point to ${r.missing.length} file${r.missing.length === 1 ? '' : 's'} that could not be included: ${r.missing.map(m => `${esc(m.file)} (${esc(m.why)})`).join('; ')}. Do not send it on as it is: run the steps that made them again, then build the pack again.</p>` : ''}
          ${r.with_environment ? '' : `<p class="hint">Noise and shadow flicker are not in it: ${r.environment_out_of_date ? 'the screening was out of date when it was written. Run it again, then create this evidence again.' : 'the screening had not been run.'}</p>`}`)}
        ${card(`Files <small>${r.files.length + 1}</small>`, table(['File', 'What it holds'], [[`<a href="${fileUrl(r.index)}" target="_blank" rel="noopener">index.html</a>`, 'Summary page to print or send']].concat(
          r.files.map(f => [`<a href="${fileUrl(f.file)}" target="_blank" rel="noopener">${esc(f.file.split('/').pop())}</a>`, `<span style="white-space:normal">${esc(f.what)}</span>`]))))}
        ${card('Before it goes out', list(['Turbine positions are indicative. Say so when you share them.', 'The folder supports a permit application; it does not replace the studies a permit needs.', 'Check the buffers and limits against the rules that apply at the site.']))}`;
    },
  };

  // the uncertainty of carrying the mast's wind to each turbine: wind speed, kept where the energy's is held back
  const byPositionHint = u => u.by_position ? `<p class="hint">Carrying the mast's wind to the turbines depends on where each stands: ${num(u.by_position.rule.base_pct, 0)} % next to the mast, ${num(u.by_position.rule.per_km_pct, 0)} % more per km away, ${num(u.by_position.rule.per_50m_height_pct, 0)} % per 50 m of ground height above or below the mast, and a quarter of the speed-up the wind map gives the position. Here from ${num(u.by_position.horizontal_range_pct_ws[0], 1)} to ${num(u.by_position.horizontal_range_pct_ws[1], 1)} % of the wind speed, ${num(u.by_position.horizontal_pct_ws, 1)} % weighted by energy. Hub at ${num(u.by_position.hub_m, 0)} m, top anemometer at ${num(u.by_position.top_m, 0)} m: ${num(u.by_position.rule.vertical_base_pct, 0)} % plus ${num(u.by_position.rule.vertical_per_10m_pct, 1)} % per 10 m above it${u.by_position.profile_clean === false ? ', the steeper rate for a profile that is not clean' : ''}.${u.by_position.turbines_complex ? ` ${u.by_position.turbines_complex} turbine${u.by_position.turbines_complex > 1 ? 's stand' : ' stands'} in complex terrain (more than ${num(u.by_position.rule.complex_share_pct, 0)} % of the ground within ${num(u.by_position.rule.steep_radius_m / 1000, 1)} km of it or of the mast steeper than ${num(u.by_position.rule.steep_limit_pct, 0)} %): ${u.by_position.turbines_complex > 1 ? 'their figures are' : 'its figure is'} multiplied by ${num(u.by_position.rule.complex_factor, 0)}.` : ''}${u.by_position.long_term_basis ? ` Long-term: ${num(u.by_position.long_term_pct_ws, 0)} % of the wind speed, ${esc(u.by_position.long_term_basis)}${u.by_position.reference_pct_ws ? `, and ${num(u.by_position.reference_pct_ws, 0)} % for relying on one reanalysis` : ''}.` : ''} Developer assumptions, not values from a standard.</p>` : '';
  function baselineResult() {
    const b = S.project.baseline;
    if (!b || !S.project.layout.baseline_file) return '';
    const issues = (b.issues || []).filter(i => i.level === 'warning');
    return card(`Site baseline <small>${esc(b.file)}</small>`,
      `<div class="tiles">${tile('Features', num(b.features, 0))}${tile('Receptors', num(b.receptors, 0), 'one a home or group')}${tile('Project area', b.project_area_km2 == null ? '–' : km2(b.project_area_km2) + ' km²')}${tile('Warnings', num(b.warnings, 0), b.errors ? `${num(b.errors, 0)} errors` : 'no errors')}</div>`
      + (issues.length ? `<details class="more"><summary>What the check found</summary>${list(issues.slice(0, 12).map(i => `${i.code}${i.layer ? ' · ' + i.layer : ''}${i.id ? ' · ' + i.id : ''}: ${i.text}`))}${issues.length > 12 ? `<p class="hint">And ${num(issues.length - 12, 0)} more in the check list.</p>` : ''}</details>` : '')
      + `<div class="links"><button class="btn" type="button" data-act="reveal" data-path="constraints/baseline_check.md">Open the check list</button></div>`
      + `<p class="hint">The default buffers are screening values chosen for Bohemian Wind, not any country's rules: replace them with the setbacks that apply at the site.</p>`);
  }

  // where the homes of a count come from, when that is more than one place (environment.buildings.counted)
  function originWords(o) {
    const parts = o ? [['fetched', 'from the open data'], ['baseline', 'of the site baseline'], ['yours', 'of your own file']].filter(([k]) => o[k]).map(([k, w]) => `${num(o[k], 0)} ${w}`) : [];
    return parts.length < 2 ? '' : `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}` + (o.in_baseline ? `. The other ${num(o.in_baseline, 0)} buildings fetched lie in the study area of the baseline, which counts alone there` : '');
  }
  const homesFrom = o => originWords(o) ? `<p class="hint">${num((o.inside || 0) + (o.outside || 0), 0)} homes in the project: ${esc(originWords(o))}.</p>` : '';
  function buildingsCard(q) {
    const b = S.project.buildings;
    if (!b) return '';
    const from = homesFrom(q && q.receptor_origin);
    const src = b.sources, row = (name, s, n) => [name, s.ok ? num(s.n, 0) : 'not reached', s.ok ? num(n, 0) : '–'];
    const rows = [row('OpenStreetMap', src.osm, b.n_osm), row("Microsoft's footprints", src.microsoft, b.n_added_from_microsoft)];
    return card(`Buildings from open data <small>${num(b.n, 0)} within ${num(b.half_km, 0)} km</small>`,
      table(['Source', 'Buildings it holds', 'Taken into the project'], rows, [1, 2])
      + from
      + `<p class="hint">Every OpenStreetMap building is kept. A Microsoft footprint is added when OpenStreetMap has no building within 30 m of it. Fetched ${esc(day(b.fetched))}.</p>`
      + (b.map ? `<div class="links" style="margin-top:10px"><a class="btn" href="${fileUrl(b.map, b.at)}" target="_blank" rel="noopener">Open the map of buildings by source</a></div>` : '')
      + `<p class="hint">Neither source is a survey: they list buildings of every kind, and the footprints are machine detections. Check against imagery or on site, and put what is missing in a file of your own.</p>`
      + `<p class="hint">${(b.attribution || []).map(esc).join(' ')}</p>`)
      + ((b.warnings || []).length ? card(`${ICON.warn}Where the sources disagree`, list(b.warnings), 'warnbox') : '');
  }

  // what stopped a run stands first on the step's screen, above the canvas and the last completed result
  function alertsFor(key, st) {
    const running = job && job.status === 'running';
    if (running && pageOf(job.current || job.steps[0]) === key) return workingPanel();      // where the user looks: above the settings, however long they are
    if (lastError && pageOf(lastError.step) === key) return errorPanel();
    if (lastError && (st.redo || []).includes(lastError.step))       // an earlier step, run first for this one, did not finish
      return `<section class="card alert"><h2>${ICON.cross}${esc(STEP[lastError.step].title)} did not finish</h2><p class="note">${esc(lastError.message)}</p>
        <p class="hint">It runs before this one, so this one was not run. <a href="#" data-go="${lastError.step}">Open ${esc(STEP[lastError.step].title)}</a> for the working log.</p></section>`;
    return '';
  }
  // turbines that were given and are not in the figures: said before any figure, with the way to have them in
  function leftOut(r) {
    const far = r.beyond_radius || [], n = far.length, one = n === 1;
    if (!n) return '';
    const to = Math.ceil(Math.max(...far.map(b => b.dist_mast_km)) * 10 + 0.5) / 10;
    return `<section class="card warnbox" id="left-out"><h2>${ICON.warn}${n} of the ${n + r.n_placed} turbines ${one ? 'is' : 'are'} not in these figures</h2>
      <p class="note">${far.slice(0, 12).map(b => `${esc(b.name)} (${num(b.dist_mast_km, 1)} km)`).join(', ')}${n > 12 ? ' and others' : ''} ${one ? 'stands' : 'stand'} farther from the mast than the ${num(r.rules.radius_km, 1)} km the layout looks, so ${one ? 'it is' : 'they are'} left out of the energy, the capacity and everything after it.</p>
      ${to <= 30 ? `<div class="links"><button class="btn" type="button" data-act="widen"${job && job.status === 'running' ? ' disabled' : ''}>Take ${one ? 'it' : 'them'} in: look out to ${num(to, 1)} km and run again</button></div><p class="hint">The search radius goes out, and the wind map with it where it is smaller: it then runs first. The wind that far from the mast is less sure.</p>` : ''}</section>`;
  }
  function resultsFor(key, st) {
    const running = job && job.status === 'running';
    const now = running ? (job.current || job.steps[0]) : null;
    let h = '';
    if (running && (pageOf(now) === key && (job.current || job.steps.length === 1))) return '';      // the work itself stands at the top of the page
    if (st.result) h += RESULTS[key](st.result, st);      // out of date: the run bar says so and why
    else if (!(lastError && pageOf(lastError.step) === key) ) {
      const m = STEP[key];
      h += `<div class="empty"><img src="/static/img/${m.photo}" alt=""><div><h2>${m.empty[0]}</h2><p>${m.empty[1]}</p></div></div>`;
    }
    return h;
  }

  function viewStep(key) {
    const st = stepOf(key), m = STEP[key];
    if (CANVAS[key]) return stepStage(key, st);
    return `<div class="page step-page"><header><h1 title="${esc(m.why)}">${m.title}</h1>${st.result ? '' : `<p>${m.why}</p>`}</header>
      <div id="alerts" class="results">${alertsFor(key, st)}</div>${runBar(key, st)}${settingsFold(key, st)}
      <div class="results" id="results">${resultsFor(key, st)}${earlierCard(key)}</div></div>`;
  }
  // What follows a layout is done without leaving its map: its homes are screened, and it is kept under a name
  function afterLayout(st) {
    if (!st.result) return '';
    const e = stepOf('environment'), er = e.result, off = st.status !== 'done' || (job && job.status === 'running') ? ' disabled' : '', now = (S.project.scenarios || {}).current;
    const homes = er && e.status === 'done' ? `<p><b>${num(er.noise.over_limit, 0)}</b> of ${num(er.noise.n_receptors, 0)} homes over ${num(er.noise.limit_dba, 0)} dB(A), <b>${num(er.flicker.over_limit, 0)}</b> over a flicker limit. <a href="#" data-go="environment">Noise and shadow flicker</a></p>`
      : `<p>${er ? 'Noise and shadow flicker are out of date: they were worked out for other turbines or settings.' : 'The homes have not been screened for noise and shadow flicker.'}</p><div class="links"><button class="btn small" type="button" data-run="environment"${off}>Screen the homes</button></div>`;
    const kept = now ? `<p>Kept as <b>${esc(now)}</b>. <a href="#" data-go="scenarios">All layouts side by side</a></p>`
      : `<div class="field"><label for="scn-keep">Keep this layout as</label><div class="with-btn"><input id="scn-keep" type="text" placeholder="${((S.project.scenarios || {}).scenarios || []).length ? 'Layout B' : 'Original layout'}" spellcheck="false" autocomplete="off"><button class="btn" type="button" data-scn="keep"${off}>Keep</button></div></div>`;
    return `<section class="card after-layout">${homes}${kept}</section>`;
  }
  function stepStage(key, st) {
    const m = STEP[key], running = job && job.status === 'running', now = running ? (job.current || job.steps[0]) : null, r = st.result;
    const at = running && pageOf(now) === key && (job.current || job.steps.length === 1);            // the work itself stands at the top of the column
    const P = r && !at ? partsOf(RESULTS[key](r, st)) : null, modes = P ? [...CANVAS[key], 'all'] : ['map'];
    const none = r || at || (lastError && pageOf(lastError.step) === key) ? '' : `<p class="note none-yet"><b>${m.empty[0]}.</b> ${m.empty[1]}</p>`;
    return stage({ key, cls: 'step-page', modes, mode: canvasMode[key], over: key === 'layout' ? draftBar() : '',
      column: `<header><h1 title="${esc(m.why)}">${m.title}</h1>${r ? '' : `<p>${m.why}</p>`}</header>
        <div id="alerts" class="results">${alertsFor(key, st)}</div>${key === 'layout' || (key === 'environment' && !lastError) ? homesNote() : ''}${runBar(key, st)}${none}
        ${key === 'layout' ? '<div id="sm-preview" aria-live="polite"></div>' : ''}${P ? `${brief(key, P.warns)}${P.tiles}${key === 'layout' ? afterLayout(st) : ''}<div class="shared-ev" id="canvas-ev">${evidenceLine(evidenceFor(key))}</div>` : ''}
        ${key === 'layout' ? moveTools(r) : ''}${settingsFold(key, st)}`,
      inside: mode => mode === 'all' ? `<div class="canvas-cards results" id="results">${P.rest}${earlierCard(key)}</div>` : canvasBody(key, r, mode) });
  }
  // what the calculation gave before it was run again: kept in the project, read by nothing
  function earlierCard(key) {
    const rows = (S.project.earlier || []).filter(x => x.step === key);
    if (!rows.length) return '';
    return `<details class="card more earlier"><summary>Earlier results (${rows.length})</summary>
      <p class="note">What this calculation gave before it was run again. They stay in the project folder with their files and settings; no calculation reads them.</p>
      ${table(['Made', 'Result', ''], rows.map(x => [esc(when(x.ran_at)), esc(x.said), `${x.picture ? `<a class="btn quiet" href="${fileUrl(x.picture, x.ran_at)}" target="_blank" rel="noopener">Open the map</a> ` : ''}<button class="btn quiet" type="button" data-act="reveal" data-path="${esc(x.folder)}">Open the folder</button>`]), [])}</details>`;
  }

  // ---------- a page with a map: one column for what is asked and what came out, and the canvas over all the rest of the window ----------
  // The canvas shows the same result as a map, a chart or a table, and all that stands behind it; what is selected in one is selected in all.
  const CANVAS = { map: ['map'], layout: ['map', 'chart', 'table'], environment: ['map', 'chart', 'table'] };
  const MODE_NAME = { map: 'Map', chart: 'Chart', table: 'Table', all: 'All results' };
  const column = () => $('#work') || main;         // what scrolls on the page
  const HOLE = '<div id="sitemap" class="sitemap" role="application" aria-label="Map of the site"></div>';
  // o: { key, cls, column, modes, mode, inside(mode), over, wide }; over: what lies on the canvas while a turbine is moved or an outline drawn
  function stage(o) {
    const modes = o.modes || ['map'], mode = modes.includes(o.mode) ? o.mode : modes[0];
    const seg = modes.length > 1 ? `<div class="canvas-bar"><div class="seg" role="tablist" aria-label="Show as">${modes.map(m => `<button type="button" role="tab" aria-selected="${m === mode}" data-canvas="${m}" title="${MODE_NAME[m]}">${ICON[m] || ICON.doc}<span>${MODE_NAME[m]}</span></button>`).join('')}</div></div>` : '';
    return `<div class="page stage ${o.cls || ''}${o.wide ? ' wide' : ''}${modes.length > 1 ? '' : ' no-modes'}${UI.work ? '' : ' no-work'}" data-stage="${esc(o.key)}"><section class="work" id="work" aria-label="Settings and figures">${o.column}</section>
      <button type="button" class="work-fold" data-act="fold-work" aria-expanded="${UI.work}" aria-controls="work" aria-label="${UI.work ? 'Fold the column away' : 'Show the column'}" title="${UI.work ? 'Fold the column away: the map takes the whole window' : 'Show the settings and figures'}"></button>
      <section class="canvas" id="canvas" data-canvas-of="${esc(o.key)}">${seg}<div class="canvas-body in-${mode}">${mode === 'map' ? HOLE : o.inside(mode)}</div>${o.over || ''}<aside id="chosen" class="chosen" aria-label="What is chosen" hidden></aside></section></div>`;
  }
  // What to check before relying on the figures stands above them, once on the page: the first four points in two lines each, all of them whole at one press
  const READ = {};
  const brief = (key, html) => { const n = (String(html).match(/<li[ >]/g) || []).length; return !html ? '' : `<div class="brief${READ[key] ? ' whole' : ''}" data-brief="${esc(key)}">${html}<button type="button" class="linkish" data-act="read-whole" aria-expanded="${!!READ[key]}">${READ[key] ? 'Shorten' : n > 4 ? `Read all ${n} in full` : 'Read them in full'}</button></div>`; };
  // what a calculation found, in three: the figures, what to check before relying on them, and all the rest
  function partsOf(html) {
    const t = document.createElement('template'); t.innerHTML = html;
    const own = [...t.content.children], tiles = own.find(x => x.classList.contains('tiles')), warns = own.filter(x => x.classList.contains('warnbox'));
    [tiles, ...warns].forEach(x => x && x.remove());
    return { tiles: tiles ? tiles.outerHTML : '', warns: warns.map(x => x.outerHTML).join(''), rest: t.innerHTML.trim() };
  }
  const selRow = (sel, cells, numeric) => `<tr data-sel="${esc(sel)}" tabindex="0" aria-selected="false">${cells.map((c, i) => `<td${numeric.includes(i) ? ' class="num"' : ''}>${c}</td>`).join('')}</tr>`;
  function selTable(head, rows, numeric) {      // rows: [selection, cells]
    return `${filterBox(rows.length)}<div class="tw"><table><thead><tr>${sortHead(head, numeric, rows.length)}</tr></thead><tbody>${rows.map(([sel, cells]) => selRow(sel, cells, numeric)).join('')}</tbody></table></div>`;
  }
  function barChart(items, yLabel, limit) {       // items: [{sel, label, value, tip, over}]
    const W = 760, H = 250, L = 70, T = 12, B = 40, pw = W - L - 14, ph = H - T - B;
    const vals = items.map(i => i.value).filter(ok);
    if (!vals.length) return '<p class="note" style="padding:16px">Nothing to draw.</p>';
    const top = Math.max(...vals, ok(limit) ? limit : 0), lo = Math.min(0, ...vals);
    const raw = (top - lo) / 4 || 1, mag = Math.pow(10, Math.floor(Math.log10(raw))), step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(m => m >= raw);      // round steps on the axis
    const hi = Math.ceil(top / step) * step || 1, y = v => T + ph * (1 - (v - lo) / (hi - lo)), bw = pw / items.length;
    let g = '';
    for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) g += `<line class="grid" x1="${L}" x2="${L + pw}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}"/><text x="${L - 8}" y="${(y(v) + 4).toFixed(1)}" text-anchor="end">${num(v, step < 1 ? 1 : 0)}</text>`;
    const every = Math.ceil(items.length / 16);
    items.forEach((it, i) => {
      if (!ok(it.value)) return;
      const x = L + bw * i + bw * 0.14, w = bw * 0.72, yy = y(it.value);
      g += `<rect class="bar${it.over ? ' over' : ''}" x="${x.toFixed(1)}" y="${Math.min(yy, y(0)).toFixed(1)}" width="${w.toFixed(1)}" height="${Math.max(1, Math.abs(y(0) - yy)).toFixed(1)}" rx="2" tabindex="0" role="button" aria-label="${esc(it.label)}" data-sel="${esc(it.sel)}" data-tip="${esc(it.tip)}"/>`;
      if (i % every === 0) g += `<text x="${(x + w / 2).toFixed(1)}" y="${H - 20}" text-anchor="middle">${esc(it.label.length > 9 ? it.label.slice(0, 8) + '…' : it.label)}</text>`;
    });
    if (ok(limit)) g += `<line x1="${L}" x2="${L + pw}" y1="${y(limit).toFixed(1)}" y2="${y(limit).toFixed(1)}" stroke="var(--critical)" stroke-width="1.5" stroke-dasharray="6 4"/><text class="ink" x="${L + pw}" y="${(y(limit) - 5).toFixed(1)}" text-anchor="end">level used: ${num(limit, 0)}</text>`;
    g += `<text x="${L - 56}" y="${T + ph / 2}" transform="rotate(-90 ${L - 56} ${T + ph / 2})" text-anchor="middle">${esc(yLabel)}</text>`;
    return `<div class="chart"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(yLabel)}">${g}</svg></div>`;
  }
  const homesShown = r => r.noise.receptors.slice(0, 60);       // the highest noise levels first, as the step sorts them
  function canvasBody(key, r, mode) {
    if (key === 'layout') {
      const hub = (r.turbine || {}).hub_m;
      if (mode === 'chart') return barChart(r.positions.map(p => ({ sel: 'turbine:' + p.id, label: p.id, value: p.p50_mwh, tip: `<b>${esc(p.id)}</b><span>${num(p.p50_mwh, 0)} MWh a year net, wake loss ${num(p.wake_loss_pct, 1)} %</span>` })), 'Net energy, MWh a year');
      const held = !!(r.uncertainty && r.uncertainty.withheld);      // complex terrain: the wind's uncertainty, not the energy's
      return selTable(['Turbine', 'Latitude', 'Longitude', 'Ground, m', 'From mast, km', `Wind at ${num(hub, 0)} m, m/s`, 'Wake, %', 'Net, MWh/yr', 'CF, %', held ? 'Wind uncertainty, %' : 'Uncertainty, %'],
        r.positions.map(p => ['turbine:' + p.id, [esc(p.id), num(p.lat, 5), num(p.lon, 5), num(p.ground_elev_m, 0), num(p.dist_mast_km, 1), num(p.free_ws, 2), num(p.wake_loss_pct, 1), num(p.p50_mwh, 0), num(100 * p.capacity_factor, 1),
          held ? (p.horizontal_unc_pct == null ? '' : num(p.horizontal_unc_pct, 1)) : p.sigma_energy_pct == null ? '' : num(p.sigma_energy_pct, 1)]]), [1, 2, 3, 4, 5, 6, 7, 8, 9]);
    }
    const nz = r.noise, hs = homesShown(r);
    if (mode === 'chart') return barChart(hs.slice(0, 30).map(x => ({ sel: 'home:' + x.name, label: x.called || x.name, value: x.level_dba, over: x.over_limit, tip: `<b>${esc(homeCalled(x))}</b>${x.where ? `<span>${esc(homeUnder(x))}</span>` : ''}<span>${num(x.level_dba, 1)} dB(A), nearest ${esc(x.nearest_turbine)} at ${num(x.distance_m, 0)} m</span>` })), 'Noise level, dB(A)', nz.limit_dba);
    return selTable(['Home', 'Noise, dB(A)', 'With allowance', 'Nearest turbine', 'Distance, m', `Against ${num(nz.limit_dba, 0)} dB(A)`],
      hs.map(x => ['home:' + x.name, [homeCell(x), num(x.level_dba, 1), num(x.level_plus_uncertainty_dba, 1), esc(x.nearest_turbine), num(x.distance_m, 0),
        x.over_limit ? state('over', 'Over') : x.over_limit_with_uncertainty ? state('near', 'Within, over with allowance') : state('ok', 'Within')]]), [1, 2, 4]);
  }
  // one selection for the whole window: marked wherever the thing is drawn, and kept when the screen changes
  function select(kind, id, from, about) {       // about: what the map knows of a place that no result lists
    SEL = { kind, id: String(id), about: about || (SEL && SEL.id === String(id) ? SEL.about : null) };
    applySelection(from);
  }
  function applySelection(from) {
    const key = SEL ? SEL.kind + ':' + SEL.id : '';
    document.querySelectorAll('[data-sel]').forEach(el => { const on = !!key && (el.dataset.sel === key || (el.dataset.place !== undefined && el.dataset.place === SEL.id)); el.classList.toggle('sel', on); if (el.tagName === 'TR') el.setAttribute('aria-selected', on); });
    if (SM.m) SM.m.choose(SEL ? SEL.kind : null, SEL ? SEL.id : null, from === 'render' ? 'show' : from !== 'map');
    if (from !== 'table' && from !== 'chart') { const row = document.querySelector('tr[data-sel].sel'); if (row && row.scrollIntoView) row.scrollIntoView({ block: 'nearest' }); }
    renderInspector();
  }

  // A page is drawn again after a run, a saved setting or an answer that came late. The field that has the cursor keeps it, with what is typed
  // in it so far and the place of the cursor: the next key goes on where the last one was.
  const fieldMark = el => el.tagName + '|' + [...el.attributes].filter(a => (a.name === 'id' && !/^f\d+$/.test(a.value)) || ['name', 'type', 'aria-label'].includes(a.name) || a.name.startsWith('data-')).map(a => `${a.name}=${a.value}`).sort().join('|');
  const alike = mark => [...main.querySelectorAll('input, select, textarea')].filter(x => fieldMark(x) === mark);
  let typedOver = null;                          // the field put back with something typed and not saved: leaving it saves it, as leaving a field does
  const unsaved = el => !!el.dataset.s && (DRAFT[view] || {})[draftKey(el)] !== undefined;      // also the value that the field began with, typed back before the page knew of the one between
  function cursorIn() {
    const el = document.activeElement;
    if (!el || !main.contains(el) || !['INPUT', 'SELECT', 'TEXTAREA'].includes(el.tagName) || el.closest('.sitemap')) return null;
    const mark = fieldMark(el), text = el.tagName !== 'SELECT' && !['checkbox', 'radio', 'range'].includes(el.type);
    let from = null, to = null;
    try { from = el.selectionStart; to = el.selectionEnd; } catch (e) { /* a number field does not tell */ }
    const all = text && from === null && !!el.value && String(window.getSelection()) === el.value;      // but the page knows when the whole number is selected, to be typed over
    return { mark, n: alike(mark).indexOf(el), view, folder: S && S.project ? S.project.folder : '', text, value: el.value, typed: text && (el === typedOver || el.value !== el.defaultValue || unsaved(el)), from, to, all };
  }
  function cursorBack(c) {
    if (!c || c.view !== view || c.folder !== (S && S.project ? S.project.folder : '')) return;
    const el = alike(c.mark)[c.n];
    if (!el || el.disabled) return;
    for (let d = el.closest('details'); d; d = d.parentElement && d.parentElement.closest('details')) d.open = true;
    typedOver = null;
    if (c.typed) { if (el.defaultValue !== c.value) typedOver = el; el.value = ''; el.value = c.value; }      // set anew: the cursor of a number field, which cannot be placed, stands at its end then
    el.focus({ preventScroll: true });
    if (!c.text) return;
    if (c.all || (!c.typed && el.value !== c.value)) { el.select(); return; }        // selected, or filled in while the user was about to type: the first key takes its place
    try { if (c.from !== null) el.setSelectionRange(c.from, c.to); } catch (e) { /* a number field has no such place */ }
  }
  let drawing = false;                           // while a page is drawn again nothing is left and nothing is saved: a browser may say "changed" of the field that goes
  document.addEventListener('change', e => { if (drawing) e.stopImmediatePropagation(); else if (e.target === typedOver) typedOver = null; }, true);
  main.addEventListener('focusout', e => { if (!drawing && e.target === typedOver) { const el = typedOver; typedOver = null; el.dispatchEvent(new Event('change', { bubbles: true })); } });

  // What the user has unfolded, or folded, stays so when the same page is drawn again. The numbers in the line that is clicked may have changed meanwhile. A fold
  // that nobody has touched opens or not as the page draws it: some open by themselves once they hold something.
  const foldsOf = () => [...main.querySelectorAll('details.more:not([data-fold])')].map(d => ({ d, name: view + '|' + ((d.querySelector('summary') || {}).textContent || '').replace(/[\d.,\s]+/g, ' ') }));
  function foldsBack(was) {
    foldsOf().forEach(now => {
      const i = was.findIndex(w => w.name === now.name), old = i < 0 ? null : was.splice(i, 1)[0].d;
      now.d.drawnOpen = now.d.open;
      if (old && old.drawnOpen !== undefined && old.open !== old.drawnOpen) now.d.open = old.open;
    });
  }
  function renderMain(keepScroll) {
    const y = column().scrollTop, cursor = keepScroll ? cursorIn() : null, folds = keepScroll ? foldsOf() : [];
    drawing = true;
    try { drawMain(); foldsBack(folds); cursorBack(cursor); } finally { drawing = false; }
    column().scrollTop = keepScroll ? y : 0;
  }
  const pageHtml = () => view === 'toolbox' ? viewToolbox() : view.startsWith('tool:') ? viewTool(view.slice(5)) : view.startsWith('ws:') ? viewWorkspace(view.slice(3)) : view.startsWith('mod:') ? viewModule(view.slice(4)) : !S.project ? viewStart() : view === 'baseline' ? BASE.view() : view === 'home' ? viewHome() : view === 'sitemap' ? viewSiteMap() : view === 'scenarios' ? viewScenarios() : view === 'reports' ? viewReports() : view === 'compare' ? viewCompare() : viewStep(view);
  function drawMain() {
    uid = 0;
    if (SEL && SEL.about && SEL.about.of && SEL.about.of !== view) SEL = null;      // a place of one tool's own files means nothing elsewhere
    // The map of the project is one map: it leaves the page that goes and is put into the one that comes. The map of a tool's own files, and the small
    // one of the overview, belong to their page: they stay only while that page is drawn again round them
    if (LIVE.m && (!S.project || LIVE.folder !== S.project.folder)) dropLive();
    const own = SM.m && SM.m !== LIVE.m && SM.sig && SM.sig === mapSig() ? SM.m : null, at = SM.m && SM.m.el.contains(document.activeElement) ? document.activeElement : null;
    const three = D3.on && view === 'sitemap' ? $('#sm3d') : null;
    if (LIVE.m) LIVE.m.el.remove();
    if (own) own.el.remove(); else if (SM.m && SM.m !== LIVE.m) dropMap();
    if (three) three.remove(); else { if (D3.map) { D3.map.remove(); D3.map = null; } D3.on = false; }
    try { main.innerHTML = pageHtml(); } catch (e) {          // a fault in one page must not leave a window in which nothing can be opened any more
      setTimeout(() => { throw e; }, 0);
      main.innerHTML = `<div class="page"><section class="card warnbox notice" role="alert"><div><h2>${ICON.warn}This page could not be drawn</h2><p class="note">Your project and its results are as they were. Open another page above, or load this one again. If it comes back, please tell us these words: <code>${esc(e.message)}</code></p></div>
        <div class="links"><button class="btn" type="button" data-act="load-again">Load it again</button></div></section></div>`;
    }
    main.classList.toggle('staged', !!main.querySelector(':scope > .stage'));
    const said = leftCard() + heldCard() + goneCard(), top = main.querySelector('.ov-head');      // on the overview under the name of the project, elsewhere first
    if (top) top.insertAdjacentHTML('afterend', said); else column().insertAdjacentHTML('afterbegin', said);
    if (view === 'scenarios') scenarioPreview();
    restoreDrafts();
    const hole = $('#sitemap');
    if (three && $('#sm3d')) $('#sm3d').replaceWith(three);
    if (own && hole) { hole.replaceWith(own.el); applySelection('render'); }
    else { if (own) dropMap(); if (isToolView()) loadToolMap(); else if (hole) loadSiteMap(); else applySelection('render'); }
    if (at && document.body.contains(at)) at.focus({ preventScroll: true });
    smButtons(); drawPreview();
  }
  // what was typed and not yet saved comes back when the screen is drawn again
  const draftKey = el => el.dataset.s ? `[data-s="${el.dataset.s}"][data-k="${el.dataset.k}"]` : el.id && !/^f\d+$/.test(el.id) && !/^(tool-q|sm-|tp-|watch-)/.test(el.id) ? '#' + el.id : null;
  function restoreDrafts() {
    Object.entries(DRAFT[view] || {}).forEach(([sel, v]) => { const el = main.querySelector(sel); if (el && el.value !== v) el.value = v; });
  }
  const wsOf = v => v.startsWith('ws:') ? v.slice(3) : (WAY.taskOf(v) || {}).workspace || (['sitemap', 'toolbox'].includes(v) ? ws : (inModule(v) || {}).workspace || ws);
  let sentView = '';
  // An answer that arrives between the press and the release of a button would draw the page again and take the button away under
  // the finger: the browser then gives no click. So a page waits with that until the button is up again, a second and a half at most.
  // That holds for every drawing that an answer brings, also for the one after a value that was typed: the press itself ends the typing and sends it.
  let pressed = 0, lastPress = 0, keepAll = true;
  const waiting = new Map();
  const released = () => {
    pressed = 0;
    if (waiting.size) setTimeout(() => { const all = waiting.has('page') ? [waiting.get('page')] : [...waiting.values()]; waiting.clear(); all.forEach(draw => draw()); }, 0);      // after the click itself
  };
  function waits(name, draw) {
    if (!pressed || Date.now() - pressed >= 1500) return false;
    if (!waiting.size) setTimeout(() => { if (waiting.size && pressed) released(); }, 1500);
    waiting.set(name, draw);
    return true;
  }
  const mainAgain = () => { if (!waits('main', () => renderMain(true))) renderMain(true); }, sideAgain = () => { if (!waits('side', renderInspector)) renderInspector(); };
  document.addEventListener('pointerdown', () => { pressed = lastPress = Date.now(); }, true);
  document.addEventListener('keydown', () => { lastPress = Date.now(); }, true);
  ['pointerup', 'pointercancel'].forEach(t => window.addEventListener(t, () => { if (pressed) released(); }, true));
  window.addEventListener('blur', e => { if (pressed && e.target === window) released(); });                 // the window itself, not a field in it
  document.addEventListener('pointermove', e => { if (pressed && !e.buttons) released(); }, true);           // let go outside the window
  // The wheel moves the page and never a figure. Over the number field that has the cursor a browser steps its value, and what changes here is
  // saved. For the moment of the turn the field cannot be written: the browser has nothing to step, and the page scrolls as it does anywhere else.
  document.addEventListener('wheel', e => {
    const f = e.target;
    if (!f || f.tagName !== 'INPUT' || f.type !== 'number' || f.readOnly || f !== document.activeElement) return;
    f.readOnly = true; setTimeout(() => { f.readOnly = false; }, 0);
  }, { capture: true, passive: true });
  function render(keepScroll) {
    if (!S) return;                                 // nothing to draw yet: the start draws the page
    if (waits('page', () => { const keep = keepAll; keepAll = true; render(keep); })) { keepAll = keepAll && !!keepScroll; return; }
    if (!S.project && !isToolView() && !view.startsWith('ws:') && !view.startsWith('mod:')) view = 'home';
    ws = wsOf(view);
    // each part by itself: a fault in one of them is told, and the others are there all the same
    [applyUI, renderTop, () => WAY.bar(), renderRail, renderFoot, () => renderMain(keepScroll), renderInspector, renderMenu].forEach(draw => { try { draw(); } catch (e) { setTimeout(() => { throw e; }, 0); } });
    document.title = (S.project ? S.project.name + ' – ' : '') + 'Bohemian Wind';
    const here = S.project && !isToolView() && !view.startsWith('ws:') ? S.project.folder + '|' + view : '';     // remembered, so that the next opening lands here
    if (here && here !== sentView) { sentView = here; api('/api/view', { view }).catch(() => {}); }
  }

  // ---------- the maps: one component (map.js), one list of layers (mapdata.py), on every page ----------
  const SM = { m: null, map: null, sig: '', data: null, stamp: '', moved: false, drawing: null, adding: false, cache: null, cacheFor: '',
    get markers() { return this.m ? this.m.turbines : []; },
    rev: 0, draft: null, preview: null, runRev: null, late: false };      // the draft: turbines dragged and not yet run; rev counts the edits
  // what stands behind the maps on this computer: the choice comes with the state, the address and the rest when a map is drawn
  const BG = { choice: 'terrain', credit_shown: '', read: false };
  async function readBackground() { const v = await api('/api/background'); Object.assign(BG, v, { read: true }); return v; }
  async function setBackground(body) { const v = await api('/api/background', body); Object.assign(BG, v, { read: true }); renderFoot(); return v; }
  // The one map of the open project. It is made once and goes from page to page: where it looks, how close, the layers that the user switched and what
  // is chosen stay. Each page adds the layers it is about, and says what a click and a drag mean on it
  const LIVE = { m: null, folder: '', data: null, page: '' };
  const KEPT = {};           // how each map was left: the layers that were switched and where it looks. One for the project, one for each page with a map of its own
  const keptMap = page => { const k = (S.project ? S.project.folder : '') + '|' + page; return KEPT[k] || (KEPT[k] = {}); };
  const letGo = () => { SM.m = null; SM.map = null; SM.sig = ''; SM.adding = false; if (SM.drawing) SM.drawing.line.remove(); SM.drawing = null; };
  function dropMap() { if (SM.m && SM.m !== LIVE.m) SM.m.remove(); letGo(); }
  function dropLive() { const m = LIVE.m; if (m) { if (SM.m === m) letGo(); m.remove(); } LIVE.m = null; LIVE.data = null; LIVE.page = ''; LIVE.folder = ''; }
  // which map belongs on this page: the page, and the state of the project or the run it shows
  const mapSig = () => view.startsWith('tool:') ? view + '|' + toolMark(view.slice(5)) : view + '|' + smStamp();
  const turbineTip = t => `${esc(t.id)}${ok(t.p50_mwh) ? `: ${num(t.p50_mwh, 0)} MWh a year, wake ${num(t.wake_loss_pct, 1)} %` : ''}`;
  const mapFile = x => x.where === 'made' ? `/mapmade/${TOKEN}/${shownId()}/${x.file}?v=${x.v}` : x.where === 'scratch' ? `/mapfiles/${TOKEN}/${x.file}${x.v ? '?v=' + x.v : ''}` : fileUrl(x.file, SM.stamp);
  const mapSays = () => ({ title: S.project ? S.project.name : 'Map', notice: `${S.app.notice} Bohemian Wind ${S.app.version}, ${new Date().toLocaleDateString('en-GB')}.`, tip: turbineTip, pick: (kind, id, about) => select(kind, id, 'map', about) });
  const mapHow = page => ({ keep: keptMap(page), outward: () => api('/api/sitemap/outward'), url: mapFile, tiles: `/tiles/${TOKEN}/`, bg: BG, setBackground, readBackground, coords: t => { const c = document.getElementById('coords'); if (c) c.textContent = t; } });
  const shows = (m, d) => { SM.m = m; SM.map = m.map; SM.data = d; SM.sig = mapSig(); };
  function drawMap(el, d, page, more) {          // a map that belongs to one page
    if (LIVE.m && el === LIVE.m.el) {            // the project's map stood here until the places of this page were known: it steps aside whole
      LIVE.m.el.querySelectorAll('.map-wait').forEach(w => w.remove());
      const box = document.createElement('div'); box.innerHTML = HOLE;
      el.replaceWith(box.firstElementChild); el = $('#sitemap');
    }
    dropMap();
    const m = BWMap.create(el, d, { ...mapHow(page), ...mapSays(), ...more });
    shows(m, d);
    return m;
  }
  const left = page => { if (LIVE.page.startsWith('baseline|') && page.split('|')[0] !== 'baseline') BASE.mapLeft(); };      // what a page drew on the map itself goes with it
  // the project's map in this page; page: which page and state of it the map was turned to last
  function putLive(d, page, more) {
    const hole = $('#sitemap');
    if (LIVE.m && hole !== LIVE.m.el) hole.replaceWith(LIVE.m.el);
    const was = SM.m === LIVE.m && LIVE.page === page && LIVE.data === d;
    if (!was) {
      const n = SM.m; if (n && n !== LIVE.m) dropMap(); else letGo();
      left(page);
      if (LIVE.m) LIVE.m.turn(d, { ...mapSays(), ...more }); else { LIVE.m = BWMap.create(hole, d, { ...mapHow(''), ...mapSays(), ...more }); LIVE.folder = S.project.folder; }
    }
    LIVE.m.el.querySelectorAll('.map-wait').forEach(w => w.remove());
    LIVE.data = d; LIVE.page = page; LIVE.on = more.on; LIVE.m.list($('#sm-layers')); shows(LIVE.m, d);
    return !was;
  }
  // the map as it was a moment ago stands there until the one of now is ready: no turbine is moved or added on it
  function holdLive(more) {
    const hole = $('#sitemap');
    if (!LIVE.m || !hole) return;
    if (hole !== LIVE.m.el) hole.replaceWith(LIVE.m.el);
    if (SM.m !== LIVE.m) { if (SM.m) dropMap(); SM.m = LIVE.m; SM.map = LIVE.m.map; SM.data = LIVE.data; }
    if (more && LIVE.page !== view + '|earlier') { left(view); LIVE.m.turn(LIVE.data, { ...mapSays(), ...more }); LIVE.page = view + '|earlier'; if (view === 'layout' && SM.draft) pulled(); }
    SM.sig = 'earlier'; LIVE.m.list($('#sm-layers'));
    if (!LIVE.m.el.querySelector('.map-wait')) LIVE.m.el.insertAdjacentHTML('beforeend', '<p class="map-wait" role="status">Bringing the map up to date ...</p>');
  }
  const smStamp = () => S.project ? S.project.folder + '|' + S.project.map_mark : '';
  // the project may have changed without its mark saying so: its map is asked for again, and the one of a moment ago stays until then
  const smAgain = () => { SM.cacheFor += '|earlier'; };
  // the open project's map data: asked for once, for all pages, until the project changes. null: the project has moved on while
  // the answer was on its way, so that it is no longer the map of what the page shows
  async function mapData() {
    const stamp = smStamp();
    if (SM.cacheFor !== stamp || !SM.cache) {              // two drawings that ask at the same moment wait for one answer
      if (!SM.asking || SM.asking.stamp !== stamp) SM.asking = { stamp, answer: api('/api/sitemap') };
      const mine = SM.asking;
      let got;
      try { got = await mine.answer; } finally { if (SM.asking === mine) SM.asking = null; }
      if (smStamp() !== stamp) return null;
      SM.cache = got; SM.cacheFor = stamp;
    }
    if (!BG.read) await readBackground();
    SM.stamp = stamp;
    return SM.cache;
  }
  // the site map: everything that has a place, on the same map
  function viewSiteMap() {
    return stage({ key: 'sitemap', cls: 'sitemap-page', over: outlineBar() + `<div id="sm3d" class="sitemap" ${D3.on ? '' : 'hidden '}role="img" aria-label="The site in 3D: terrain, wind map, boundary, zones, homes and turbines"></div>`,
      column: `<header><h1>Site map</h1><p>Everything the project holds that has a place. It is the same map as on every page: where you look, what is chosen and the layers you switch stay.</p></header>
        <div class="smbar"><div class="links"><button class="btn small" type="button" data-go="layout">Move turbines</button>${outlineButton()}
          <button class="btn quiet small" type="button" data-sm="3d" aria-pressed="${D3.on}" title="Optional: the terrain in 3D, with the wind map and the turbines draped over it. Off by default; the 2D map stays as it is.">${D3.on ? 'Back to 2D' : '3D terrain'}</button></div></div>
        <p class="hint" id="sm3d-note"${D3.on ? '' : ' hidden'}>3D view: drag to pan, right-drag or Ctrl-drag to turn and tilt. Heights from the project's own terrain (raised 1.5 times to read the shape). For looking only.</p>
        <p class="note" id="sm-note"></p>
        <div id="sm-layers" class="sm-layers"></div>
        <p class="hint">Positions on this map are for screening. For full GIS work, open the project's files in QGIS.</p>` });
  }
  // a boundary drawn on the map: on the site map and with the land
  const outlineButton = () => '<button class="btn small" type="button" data-sm="draw">Draw a site boundary</button>';
  const outlineBar = () => `<div class="overline" id="sm-outline" hidden><p>Click the corners of the boundary on the map.</p><div class="links"><button class="btn primary small" type="button" data-sm="finish">Finish the boundary</button><button class="btn quiet small" type="button" data-sm="cancel">Cancel</button></div></div>`;
  // turbines are moved here, on the map of the layout: the line over the map says at once what a move does
  const moveTools = r => `<div class="smbar"><p class="note">${r ? 'Drag a turbine on the map to move it: an estimate shows at once, and only a run replaces the result.' : 'Turbines can be moved on the map once they are placed.'}</p>
      <div class="links"><button class="btn small" type="button" data-sm="add">Add a turbine</button>${S.project.layout.positions_file ? '<button class="btn small" type="button" data-lay="design" title="The turbines stand where you or a draft put them. The program places them again, by the wind, the wakes and your rules">Let the program place them again</button>' : ''}</div></div>`;
  const draftBar = () => `<div class="overline" id="sm-draft" hidden><p class="smline" id="sm-line" role="status"></p><div class="links"><button class="btn primary small" type="button" data-sm="save">Run updated layout</button><button class="btn small" type="button" data-sm="undo">Return to original</button><button class="btn small stop" type="button" data-act="halt" hidden>Stop</button></div></div>`;
  // ---------- optional 3D terrain (U9): MapLibre GL JS, loaded only when switched on; the 2D map is untouched ----------
  const D3 = { on: false, map: null, loading: null };
  function load3dLib() {
    if (window.maplibregl) return Promise.resolve();
    if (D3.loading) return D3.loading;
    D3.loading = new Promise((ok, bad) => {
      const css = document.createElement('link'); css.rel = 'stylesheet'; css.href = '/static/vendor/maplibre/maplibre-gl.css'; document.head.appendChild(css);
      const sc = document.createElement('script'); sc.src = '/static/vendor/maplibre/maplibre-gl-csp.js';
      sc.onload = () => { try { maplibregl.setWorkerUrl('/static/vendor/maplibre/maplibre-gl-csp-worker.js'); ok(); } catch (e) { bad(e); } };
      sc.onerror = () => bad(new Error('The 3D library could not be loaded.')); document.head.appendChild(sc);
    });
    return D3.loading;
  }
  const webgl = () => { try { const c = document.createElement('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')); } catch (e) { return false; } };
  async function toggle3d() {
    const el = $('#sm3d'), flat = $('#sitemap'), note = $('#sm3d-note'), btn = $('[data-sm="3d"]');
    if (D3.on) {
      D3.on = false; if (D3.map) { D3.map.remove(); D3.map = null; }
      el.hidden = true; note.hidden = true; flat.hidden = false; btn.setAttribute('aria-pressed', 'false'); btn.textContent = '3D terrain';
      if (SM.m) SM.m.resized(); return;
    }
    if (!webgl()) { toast('3D needs WebGL, which this computer or browser does not offer. The 2D map is unchanged.', true); btn.disabled = true; btn.title = '3D is not available here: this browser has no WebGL.'; return; }
    const d = SM.data;
    if (!d || !d.bounds) { toast('3D needs the project\'s terrain: run the wind map first.', true); return; }
    try { await load3dLib(); } catch (e) { toast(e.message, true); return; }
    D3.on = true; el.hidden = false; note.hidden = false; flat.hidden = true; btn.setAttribute('aria-pressed', 'true'); btn.textContent = 'Back to 2D';
    const [[s0, w0], [n0, e0]] = d.bounds, corner = b => [[b[0][1], b[1][0]], [b[1][1], b[1][0]], [b[1][1], b[0][0]], [b[0][1], b[0][0]]];
    const style = { version: 8, sources: { dem: { type: 'raster-dem', tiles: ['/terrain3d/' + TOKEN + '/' + shownId() + '/{z}/{x}/{y}.png'], tileSize: 256, encoding: 'mapbox', maxzoom: 15 } },
      layers: [{ id: 'bg', type: 'background', paint: { 'background-color': '#dfe3e0' } }, { id: 'shade', type: 'hillshade', source: 'dem', paint: { 'hillshade-exaggeration': 0.5 } }],
      terrain: { source: 'dem', exaggeration: 1.5 } };
    const at = k => (d.layers || []).find(x => x.key === k), fc = f => ({ type: 'FeatureCollection', features: f });
    ['relief', 'wind'].map(at).filter(Boolean).forEach((o, i) => { style.sources['ov' + i] = { type: 'image', url: mapFile(o), coordinates: corner(o.bounds) }; style.layers.push({ id: 'ov' + i, type: 'raster', source: 'ov' + i, paint: { 'raster-opacity': o.key === 'relief' ? 0.85 : 0.75 } }); });
    const zones = (at('zones') || at('no_turbine') || {}).features || [], outline = (at('boundary') || {}).features || [], homes = ((at('homes') || {}).points || []).map(q => ({ type: 'Feature', properties: { name: q[2] }, geometry: { type: 'Point', coordinates: [q[1], q[0]] } }));
    if (zones.length) { style.sources.zones = { type: 'geojson', data: fc(zones) }; style.layers.push({ id: 'zones', type: 'fill', source: 'zones', paint: { 'fill-color': '#a33a2a', 'fill-opacity': 0.25 } }); }
    if (outline.length) { style.sources.boundary = { type: 'geojson', data: fc(outline) }; style.layers.push({ id: 'boundary', type: 'line', source: 'boundary', paint: { 'line-color': '#111', 'line-width': 2.5 } }); }
    if (homes.length) { style.sources.homes = { type: 'geojson', data: fc(homes) }; style.layers.push({ id: 'homes', type: 'circle', source: 'homes', paint: { 'circle-radius': 3, 'circle-color': '#1f5fbf' } }); }
    const tf = { type: 'FeatureCollection', features: (d.turbines || []).map(t => ({ type: 'Feature', properties: { id: t.id }, geometry: { type: 'Point', coordinates: [t.lon, t.lat] } })) };
    style.sources.turbines = { type: 'geojson', data: tf };
    style.layers.push({ id: 'turbines', type: 'circle', source: 'turbines', paint: { 'circle-radius': 6, 'circle-color': '#0b1f3a', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } });
    // Framed on the turbines and the boundary, looked at across the line of turbines so their labels stand apart.
    const pts = (d.turbines || []).map(t => [t.lon, t.lat]);
    outline.forEach(f => JSON.stringify(f.geometry.coordinates).match(/-?\d+\.?\d*,-?\d+\.?\d*/g).forEach(c => pts.push(c.split(',').map(Number))));
    let frame = [[w0, s0], [e0, n0]], bearing = -20;
    if (pts.length) {
      const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
      frame = [[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]];
      const T = (d.turbines || []);
      if (T.length > 1) {
        const k = Math.cos((T[0].lat * Math.PI) / 180), mx = T.reduce((a, t) => a + t.lon, 0) / T.length, my = T.reduce((a, t) => a + t.lat, 0) / T.length;
        let sxx = 0, syy = 0, sxy = 0;
        T.forEach(t => { const x = (t.lon - mx) * k, y = t.lat - my; sxx += x * x; syy += y * y; sxy += x * y; });
        const axis = (Math.atan2(2 * sxy, sxx - syy) / 2) * 180 / Math.PI;      // line of turbines, degrees from east
        bearing = Math.round(((90 - axis) + 90 + 360) % 180);                   // look across it
      }
    }
    const m = D3.map = new maplibregl.Map({ container: el, style, bounds: frame, fitBoundsOptions: { padding: 70, bearing }, bearing, pitch: 0, maxPitch: 80, attributionControl: false });
    m.once('load', () => { m.fitBounds(frame, { padding: 70, bearing, duration: 0, maxZoom: 15 }); m.setPitch(55); });
    m.addControl(new maplibregl.NavigationControl({ visualizePitch: true }));
    (d.turbines || []).forEach(t => { const lab = document.createElement('div'); lab.className = 'sm3d-label'; lab.textContent = t.id; new maplibregl.Marker({ element: lab, anchor: 'bottom', offset: [0, -8] }).setLngLat([t.lon, t.lat]).addTo(m); });
    m.on('error', e => { if (e && e.error) console.warn('3D view:', e.error.message); });
  }

  const MAP_OF = { map: 'flow', layout: 'turbines', environment: 'environment', home: 'overview', sitemap: 'sitemap', baseline: 'baseline' };      // the module whose layers a page starts with
  // earlier: on the map of a moment ago a place can be chosen for the site baseline, because a place is the same on both; no turbine is moved or added
  function pageOn(d, earlier) {
    const module = view.startsWith('mod:') ? view.slice(4) : MAP_OF[view] || (inModule(view) || {}).key || 'overview';
    return { on: (d.defaults || {})[module] || [], drag: view === 'layout' && !earlier ? one => { smDragged(); select('turbine', one.id, 'map', { layer: 'Turbine', lat: one.marker.getLatLng().lat, lon: one.marker.getLatLng().lng }); } : null, press: view === 'baseline' ? BASE.press : earlier ? null : smPress };
  }
  async function loadSiteMap() {
    const forView = view, stamp = smStamp();
    if (!$('#sitemap') || !window.L) return;
    if (view !== 'home') {
      // what the page is about shows there, also where it was switched off on another page
      if (view === 'map' && LIVE.page.split('|')[0] !== 'map' && keptMap('').on) delete keptMap('').on.wind;
      if (LIVE.m && !(SM.cacheFor === stamp && SM.cache)) { holdLive(pageOn(LIVE.data, true)); if (view === 'baseline') BASE.mapDrawn(); smButtons(); }
    }
    SM.stamp = stamp;
    let d;
    try { d = await mapData(); } catch (e) {
      const box = $('#sitemap');
      if (box) box.querySelectorAll('.map-wait').forEach(w => w.remove());
      if (box && view === forView && !box.children.length) box.innerHTML = `<p class="note">The map could not be drawn. ${esc(e.message)}</p>`;
      toast(e.message, true); return;
    }
    const el = $('#sitemap');
    if (!el || view !== forView || isToolView()) return;
    if (!d) { loadSiteMap(); return; }                                     // ask for the map of now, or wait with the one who has
    if (view === 'home') {
      if (!(SM.m && SM.m.el === el && SM.sig === mapSig())) drawMap(el, d, 'home', { on: (d.defaults || {}).overview || [], small: true, open: () => { view = 'sitemap'; render(); } });
      applySelection('render'); return;
    }
    const turned = putLive(d, view + '|' + stamp, pageOn(d));
    if (turned && view === 'baseline') BASE.mapDrawn();
    if (turned && view === 'layout') draftBack();
    const note = $('#sm-note');
    if (note) note.textContent = (d.notes || []).join(' ') + (d.layout_stale ? ' The layout is out of date: its turbines are shown where they last stood.' : '') + (!(d.turbines || []).length ? ' No turbines yet: run Layout and energy to place them.' : '');
    smButtons(); drawPreview();
    applySelection('render');
  }
  // the turbines that were pulled stand where the user put them, also on the map of a moment ago: a run of some minutes must not look as if the move was lost
  const pulled = () => SM.markers.filter(mk => { const q = SM.draft.pos[mk.id]; if (!q || (Math.abs(q[0] - mk.lat) <= 1e-7 && Math.abs(q[1] - mk.lon) <= 1e-7)) return false; mk.marker.setLatLng(q); if (mk.circle) mk.circle.setLatLng(q); const e = mk.marker.getElement(); if (e) e.classList.add('moved'); return true; }).length > 0;
  // A draft outlives the map being drawn again, and stands only on the map of the layout: every other page shows the turbines of the completed run.
  // A run that finishes clears it only when it was run for these very positions: after a later drag, the finished result is for the earlier edit
  // and the newer one stays a draft.
  function draftBack() {
    const ran = SM.runRev; SM.runRev = null; SM.moved = false;
    if (SM.draft && (ran === null || SM.draft.rev > ran || (stepOf('layout') || {}).status !== 'done')) {
      SM.late = ran !== null && SM.draft.rev > ran;
      SM.moved = pulled();
      (SM.draft.added || []).forEach(a => { smAddMarker(a.id, a.lat, a.lon); SM.moved = true; });      // turbines added on the map stay a draft too
      if (SM.moved) { if (SM.preview && SM.previewOf === SM.stamp + SM.rev) markPreview(); else previewNow(); } else { SM.draft = null; SM.preview = null; SM.late = false; }
    } else { SM.draft = null; SM.preview = null; SM.late = false; }
  }
  // a click on the site map while a turbine is being added or a boundary drawn; false when it means nothing special
  function smPress(q) {
    if (SM.adding) { smAddHere(q); return true; }
    if (!SM.drawing) return false;
    SM.drawing.pts.push([q.lat, q.lng]); SM.drawing.line.setLatLngs(SM.drawing.pts); smButtons();
    return true;
  }
  const smPositions = () => SM.markers.map(m => Object.assign({ id: m.id, lat: m.marker.getLatLng().lat, lon: m.marker.getLatLng().lng }, m.added ? { new: true } : {}));
  function smAddMarker(id, lat, lon) {       // a turbine added on the map: a draft until the updated layout is run
    const one = SM.m.add({ id, lat, lon });
    one.tip = `${id}: added on the map, not yet run`; one.marker.setTooltipContent(one.tip);
  }
  function smAddHere(ll) {
    SM.adding = false; SM.map.getContainer().classList.remove('adding');
    SM.added = (SM.added || 0) + 1;
    smAddMarker(`New ${SM.added}`, ll.lat, ll.lng);
    smDragged();
  }
  function smDragged() {
    SM.moved = true; SM.rev += 1;
    SM.draft = { rev: SM.rev, pos: Object.fromEntries(SM.markers.filter(m => !m.added).map(m => [m.id, [m.marker.getLatLng().lat, m.marker.getLatLng().lng]])),
                 added: SM.markers.filter(m => m.added).map(m => ({ id: m.id, lat: m.marker.getLatLng().lat, lon: m.marker.getLatLng().lng })) };
    if (lastError && lastError.kind === 'cancelled') lastError = null;
    smButtons(); previewNow();
  }
  async function previewNow() {
    const rev = SM.rev, t0 = performance.now();
    let r;
    if (!SM.preview) drawPreview();                       // the first estimate of a run takes a few seconds: the line says so
    try { r = await api('/api/preview', { turbines: smPositions(), rev }); } catch (e) { if (rev === SM.rev) { SM.preview = { error: e.message }; drawPreview(); } return; }
    if (r.rev !== SM.rev || !SM.draft) return;          // an answer to an earlier edit never replaces a newer one
    r.shown_ms = Math.round(performance.now() - t0);
    SM.preview = r; SM.previewOf = SM.stamp + SM.rev;
    markPreview(); drawPreview(); if (SEL && SEL.kind === 'turbine') sideAgain();
  }
  function markPreview() {                       // what the estimate says of each turbine, on the map
    const r = SM.preview;
    if (r.error || view !== 'layout') return;
    SM.markers.forEach(m => {
      const q = r.turbines.find(x => x.id === m.id), off = (r.ruled_out || []).includes(m.id), el = m.marker.getElement();
      if (el) el.classList.toggle('ruled', off);
      if (q && q.added) m.marker.setTooltipContent(`${m.id}: added, preliminary ${q.preliminary_mwh === null ? 'not available' : num(q.preliminary_mwh, 0) + ' MWh a year'}${off ? '. On land the last run\'s siting rules leave out' : ''}`);
      else if (q && q.moved_m >= 1) m.marker.setTooltipContent(`${m.id}: preliminary ${q.preliminary_mwh === null ? 'not available' : num(q.preliminary_mwh, 0) + ' MWh a year'} (completed run: ${num(q.completed_mwh, 0)})${off ? '. On land the last run\'s siting rules leave out' : ''}`);
    });
  }
  function drawPreview() {
    const el = document.getElementById('sm-preview');
    if (!el) return;
    const busy = !!(job && job.status === 'running'), P = SM.preview;
    let h = '';
    if (lastError && lastError.kind === 'cancelled' && !busy) {
      const had = !!((stepOf('layout') || {}).result);
      h += `<section class="card alert recover" role="alert"><h2>${ICON.warn}This run didn’t finish.</h2>
        <p class="note">You cancelled it, and what it had written was put back. ${had ? 'Your last completed result and its files are as they were, and are still what every screen, export and report uses.' : ''} The turbines stay where you dragged them, as a draft. The layout is marked out of date for the positions you sent, until you retry or return to the original.</p>
        <div class="links"><button class="btn primary" type="button" data-sm="save">Retry</button><button class="btn" type="button" data-sm="undo">Return to original</button></div></section>`;
    }
    if (P && P.error) h += `<section class="card alert" role="alert"><p class="note">No preview: ${esc(P.error)}</p></section>`;
    else if (P && SM.moved) {
      const moved = P.turbines.filter(t => t.moved_m >= 1 || t.added);
      const sign = v => (v > 0 ? '+' : v < 0 ? '−' : '±') + num(Math.abs(v), Math.abs(v) < 10 ? 2 : 1);
      h += `<section class="card smpreview"><h2><span class="chip prelim">Preliminary</span> Draft: ${moved.length} turbine${moved.length === 1 ? '' : 's'} moved, not yet calculated</h2>
        <p class="note">${P.total_gwh === null ? 'No estimate: a turbine is off the wind map. ' : ''}The completed run of ${esc(when(P.based_on_run) || 'the last run')}, ${num(P.completed_gwh, 1)} GWh a year, is still the result in use.${(P.added || []).length || (P.removed || []).length ? ` The draft has ${P.turbines_left} turbines and ${num(P.capacity_mw, 1)} MW: ${[(P.added || []).length ? (P.added.length + ' added') : '', (P.removed || []).length ? (P.removed.length + ' removed') : ''].filter(Boolean).join(', ')}.` : ''}</p>
        ${SM.late ? '<p class="note warn"><b>The run that just finished was for your earlier positions.</b> Its result is kept as the completed run. These later moves are still a draft.</p>' : ''}
        ${busy ? '<p class="note">A run is going on for the positions you sent. Moves made since then stay a draft and will not be replaced by its result. It can be cancelled at any point: what it has written is put back.</p>' : ''}
        ${table(['Turbine', 'Moved, m', 'MWh a year', 'Change'], moved.map(t => [esc(t.id), t.added ? 'added' : num(t.moved_m, 0), t.preliminary_mwh === null ? 'not available' : num(t.preliminary_mwh, 0), t.change_mwh === null ? '' : sign(t.change_mwh)]), [1, 2, 3])}
        ${(P.warnings || []).length ? `<ul class="plain warn">${P.warnings.map(w => `<li>${esc(w)}</li>`).join('')}</ul>` : ''}
        <p class="note"><b>Out of date for this draft:</b> ${P.out_of_date_for_draft.map(esc).join(', ')}. They show the completed run until you run the updated layout; noise and shadow flicker then need their own run.</p>
        <p class="hint">A preview is a screening aid, never a result: it is not saved, and no export, report or decision record reads it. ${esc(P.not_checked)} ${esc(P.method)} Shown in ${num(P.shown_ms, 0)} ms.</p></section>`;
    }
    el.innerHTML = h;
    const line = document.getElementById('sm-line');       // over the map, where the turbine was moved
    if (line) line.innerHTML = lastError && lastError.kind === 'cancelled' && !busy ? '<b class="warn">The run was cancelled: nothing was replaced.</b>'
      : P && !P.error && SM.moved ? `<span class="chip prelim">Preliminary</span> ${P.total_gwh === null ? 'No estimate: a turbine is off the wind map.' : `about <b>${num(P.total_gwh, 1)} GWh a year</b>, ${P.change_gwh > 0 ? '+' : P.change_gwh < 0 ? '−' : '±'}${num(Math.abs(P.change_gwh), 2)} against the completed run.`}${SM.late ? ' The run that just finished was for your earlier positions.' : ''}`
      : P && P.error && SM.moved ? `No estimate: ${esc(P.error)}` : SM.moved && !P ? 'Working out the estimate ...' : '';
  }
  function smButtons() {
    const set = (k, f) => main.querySelectorAll(`[data-sm="${k}"]`).forEach(f), bar = (id, on) => { const x = document.getElementById(id); if (x) x.hidden = !on; };
    const busy = !!(job && job.status === 'running'), soon = !SM.map || SM.sig === 'earlier';      // nothing starts from the map of a moment ago
    bar('sm-draft', SM.moved || !!(lastError && lastError.kind === 'cancelled' && !busy)); bar('sm-outline', !!SM.drawing);
    set('save', b => { b.disabled = busy || soon || !SM.moved; }); set('undo', b => { b.disabled = busy || soon || !SM.moved; });
    freshStops();
    set('draw', b => { b.disabled = soon || !!SM.drawing; }); set('finish', b => { b.disabled = !SM.drawing || SM.drawing.pts.length < 3; });
    set('add', b => { b.disabled = busy || soon || !SM.markers.length; b.textContent = SM.adding ? 'Click on the map ...' : 'Add a turbine'; });
  }
  async function smAct(act) {
    if (act === 'add') { SM.adding = !SM.adding; SM.map.getContainer().classList.toggle('adding', SM.adding); if (SM.adding) toast('Click on the map where the new turbine should stand.'); smButtons(); return; }
    if (act === 'undo') {      // back to the completed run: the draft goes, and a move already saved for a run is taken back
      SM.markers.filter(m => m.added).forEach(m => SM.m.drop(m)); SM.added = 0;
      SM.markers.forEach(m => { m.marker.setLatLng([m.lat, m.lon]); if (m.circle) m.circle.setLatLng([m.lat, m.lon]); m.marker.getElement().classList.remove('moved'); m.marker.setTooltipContent(m.tip || m.id); });
      SM.moved = false; SM.draft = null; SM.preview = null; SM.late = false; SM.rev += 1;
      if (lastError && lastError.kind === 'cancelled') lastError = null;
      try { const r = await api('/api/sitemap', { action: 'restore' }); S = r.state || S; toast('Back to the original positions: the completed result is up to date again.'); render(true); }
      catch (e) { smButtons(); drawPreview(); }       // nothing had been saved: only the draft was put back
      return;
    }
    if (act === 'draw') { SM.drawing = { pts: [], line: L.polygon([], { color: '#b7791f', weight: 2, dashArray: '6 4' }).addTo(SM.map) }; SM.map.getContainer().classList.add('drawing'); toast('Click the corners of the boundary on the map, then finish.'); smButtons(); return; }
    if (act === 'cancel') { SM.drawing.line.remove(); SM.drawing = null; SM.map.getContainer().classList.remove('drawing'); smButtons(); return; }
    try {
      if (act === 'finish') {
        const r = await api('/api/sitemap', { action: 'boundary', ring: SM.drawing.pts });
        S = r.state || S; SM.drawing = null; SM.stamp = '';
        toast(`Boundary of ${r.saved.corners} corners saved as the site boundary. Run Layout and energy to place turbines inside it.`);
        render(true);
      } else if (act === 'save') {
        const at = smPositions();
        let r = await api('/api/sitemap', { action: 'turbines', turbines: at });
        if (r.saved.ask) {                              // one of them would be left out: nothing is saved before the user has said what is to happen
          const q = r.saved.ask, one = q.far.length === 1, they = one ? 'it' : 'them', names = q.far.slice(0, 6).map(t => `${t.id} (${num(t.km, 1)} km)`).join(', ') + (q.far.length > 6 ? ' and others' : '');
          const { answer } = await askFirst(one ? `${q.far[0].id} stands too far from the mast` : `${q.far.length} turbines stand too far from the mast`,
            `<p>${esc(names)}. The layout looks ${num(q.reach_km, 1)} km round the mast, because the wind measured there does not stand for the wind much farther out. Left as it is, the layout would hold ${q.of - q.far.length} of ${q.of} turbines.</p>
             ${q.wider ? `<p class="note">To keep ${they}, the search ${q.wider.map ? 'and the wind map go' : 'goes'} out to ${num(q.wider.to_km, 1)} km${q.wider.map ? `. The wind map runs again first${q.engine === 'cfd' ? ', and a CFD map takes hours' : ''}, and may need the terrain of the wider area from the internet` : ''}. The wind out there is less sure: the uncertainty by distance says how much.</p>` : `<p class="note">The program looks 30 km at most, so ${they} cannot be kept.</p>`}`,
            [...(q.wider ? [['keep', one ? 'Keep the turbine' : 'Keep the turbines']] : []), ['leave', `Run without ${they}`], ['back', 'Go back to the map']]);
          if (answer === 'back') { smButtons(); return; }
          r = await api('/api/sitemap', { action: 'turbines', turbines: at, far: answer });
        }
        S = r.state || S; SM.runRev = SM.rev; lastError = null;
        const nAdd = (r.saved.added || []).length;
        if (!r.saved.moved.length && !nAdd) { toast('No turbine was moved.'); SM.moved = false; SM.draft = null; SM.preview = null; SM.runRev = null; smButtons(); drawPreview(); return; }
        toast(`${[r.saved.moved.length ? `${r.saved.moved.length} turbine${r.saved.moved.length > 1 ? 's' : ''} moved` : '', nAdd ? `${nAdd} added (${r.saved.added.map(a => a.id).join(', ')})` : ''].filter(Boolean).join(', ')}. Running the full calculation ...`);
        runSteps([...(stepOf('layout').redo || []), 'layout']);
      }
    } catch (e) { toast(e.message, true); }
  }

  // ---------- the toolbox: every tool on its own, with or without a project ----------
  let TB = null;             // the tools with their inputs: there in a moment
  let TM = null;             // the models with what is on this computer, and the latest runs: filled in afterwards
  let toolResult = null;     // the record of the run shown
  let toolError = null;
  let toolQuery = '';
  const toolValues = {};     // what was typed into each tool's form, kept while moving about
  const isToolView = () => view === 'toolbox' || view.startsWith('tool:');
  async function loadToolbox() { try { TB = await api('/api/tools'); } catch (e) { toast(e.message, true); view = 'home'; } render(); }
  async function loadMore() { try { TM = await api('/api/tools/more'); if (view === 'toolbox') { const el = $('#tb-more'); if (el) el.innerHTML = toolboxMore(); } else if (isToolView() || S.project) render(true); } catch (e) { /* asked again after the next run */ } }
  // under the twelve modules: the latest runs and the models, which take a moment longer to find out
  function toolboxMore() {
    if (!TM) return '<p class="hint" role="status">The latest runs and the list of models are being read ...</p>';
    const q = toolQuery.trim().toLowerCase(), all = TM.models.filter(m => !q || [m.name, m.key, m.family_name, m.method, m.assumptions, m.conditions].join(' ').toLowerCase().includes(q));
    if (!all.length) return '';
    const fams = [...new Set(all.map(m => m.family_name))];
    const models = fams.map(f => `<h3 class="fam">${esc(f)}</h3>` + table(['Model', 'Tested how far', 'Licence', 'Version', 'On this computer'],
      all.filter(m => m.family_name === f).map(m => [`<span style="white-space:normal"><b>${esc(m.name)}</b>${m.default ? ' <small>(default)</small>' : m.file ? ` <small>(added with ${esc(m.file)})</small>` : ''}<br><small>${esc(m.method)} ${esc(m.assumptions)}</small></span>`,
        `<span style="white-space:normal">${labelChip(m.label)}<br><small>${esc(m.evidence || 'No evidence recorded yet.')} Independent review: ${esc(m.independent_review || 'none on record')}.${m.evidence_ref ? ' See ' + esc(m.evidence_ref) + '.' : ''}${m.conditions ? ' For: ' + esc(m.conditions) + '.' : ''}</small></span>`, `<span style="white-space:normal">${esc(m.licence)}</span>`, esc(m.version || ''), m.available ? 'ready' : `<span style="white-space:normal">${esc(m.not_available_because || 'not installed')}</span>`]))).join('');
    const recent = !q && (TM.recent || []).length ? card('Latest runs', table(['When', 'Tool', 'Result', ''], TM.recent.map(r => [esc(when(r.at)), esc(r.title || stepTitle('tool:' + r.tool)), `<span style="white-space:normal">${esc(r.headline)}</span>`, `<button class="btn quiet" type="button" data-toolrun="${esc(r.folder)}" data-tool="${esc(r.tool)}">Open</button>`]))) : '';
    return `${recent}
      <details class="settings models-cat"${q ? ' open' : ''}><summary><b>Every model</b><small>${q ? `${all.length} of ${TM.models.length} models` : `${all.length} models`}, each with its licence and how far it has been tested</small></summary><div class="card">${(TM.refused_models || []).map(x => `<p class="note warn"><b>${esc(x.file)}</b> could not be taken in: ${esc(x.why)}</p>`).join('')}${models}<p class="hint">The labels say how far a model has been tested. They never limit who may use it: every model is free to every user. A model that is added never replaces a default.</p></div></details>`;
  }
  const LABEL_TIP = { 'Experimental': 'Experimental: integrated and working, with documented assumptions and limits. Not yet checked against known answers.', 'Calculation-verified': 'Calculation-verified: checked against analytical solutions, published examples or independently calculated values. That proves the calculation, not that the method fits a given site.', 'Measurement-validated': 'Measurement-validated: tested against independent real measurements the model did not see, under the conditions named.', 'Recommended': 'Recommended for a defined application: enough evidence for use within the range of conditions named.' };
  const labelChip = l => l ? `<span class="chip ${l === 'Experimental' ? 'exp' : l === 'Calculation-verified' ? 'calc' : l === 'Measurement-validated' ? 'meas' : l === 'Recommended' ? 'rec' : ''}" data-tip="${esc(LABEL_TIP[l] || l)} A label says how far something has been tested; it never limits who may use it.">${esc(l)}</span>` : '';
  function viewToolbox() {
    const q = toolQuery.trim().toLowerCase();
    const hit = i => !q || (i.title + ' ' + i.text + ' ' + i.key + ' ' + (i.gives || '') + ' ' + (i.needs || '')).toLowerCase().includes(q);
    let found = 0;
    const groups = modSets(w => MODS().filter(m => m.workspace === w).map(m => {
      const whole = q && (m.title + ' ' + m.question).toLowerCase().includes(q);
      return !q ? modCard(m, i => S.project ? true : i.kind === 'tool' || !m.items.some(x => x.kind === 'tool')) : whole ? modCard(m, () => true) : m.items.some(hit) ? modCard(m, hit) : '';
    }).filter(x => x && ++found));
    const tools = new Set(MODS().flatMap(m => m.items.filter(i => i.kind === 'tool').map(i => i.key))).size, more = toolboxMore();
    return `<div class="page toolbox-page modpage"><header><h1>Expert toolbox</h1><p>All ${tools} tools, every calculation and every model, under the twelve modules. Each opens by itself, on this project or on files of its own.</p></header>
      <div class="field toolsearch"><label for="tool-q">Find a tool, a module or a model</label><input id="tool-q" type="search" value="${esc(toolQuery)}" placeholder="For example: noise, mast, battery, Jensen" autocomplete="off"></div>
      ${found ? groups : more ? '' : '<p class="note">Nothing matches that.</p>'}
      <div id="tb-more">${more}</div></div>`;
  }
  const inWords = (p, v) => (p.words || {})[v] || v;       // what a choice is called, where its code alone says too little
  function toolField(t, p, vals) {
    const id = 'tp-' + p.key, v = vals[p.key] ?? (p.default ?? '');
    const why = v === '' && (NOT_FILLED[t.key] || {})[p.key], of = (FROM[t.key] || {})[p.key],
      help = (why ? `<p class="note warn">${esc(why)}</p>` : '') + (of && of.value === String(v) ? `<small class="from-run">${esc(of.text)}. </small>` : '') + (p.help ? `<small>${esc(p.help)}</small>` : '');
    const lab = `<label for="${id}">${esc(p.label)}${p.unit ? ', ' + esc(p.unit) : ''}${p.required ? '' : ' <small>optional</small>'}</label>`;
    if (p.kind === 'bool') return `<div class="field check"><label><input id="${id}" type="checkbox" data-tp="${esc(p.key)}"${v === true || v === 'true' ? ' checked' : ''}> ${esc(p.label)}</label>${help}</div>`;
    if (p.kind === 'choice') return `<div class="field">${lab}<select id="${id}" data-tp="${esc(p.key)}">${p.choices.map(c => `<option value="${esc(c)}"${String(v) === String(c) ? ' selected' : ''}>${esc(inWords(p, c))}</option>`).join('')}</select>${help}</div>`;
    if (p.kind === 'file' || p.kind === 'folder') return `<div class="field">${lab}<div class="with-btn"><input id="${id}" type="text" spellcheck="false" autocomplete="off" data-tp="${esc(p.key)}" value="${esc(v)}"><button class="btn" type="button" data-pick="${p.kind}" data-for="${id}" data-title="${esc(p.label)}">${p.or_file ? 'Choose folder' : 'Browse'}</button>${p.or_file ? `<button class="btn" type="button" data-pick="file" data-for="${id}" data-title="${esc(p.label)}">Choose file</button>` : ''}</div>${help}</div>`;
    const numeric = p.kind === 'number' || p.kind === 'integer';
    return `<div class="field">${lab}<input id="${id}" type="${numeric ? 'number' : 'text'}"${numeric ? ' step="any"' : ''}${p.low != null ? ` min="${p.low}"` : ''}${p.high != null ? ` max="${p.high}"` : ''} data-tp="${esc(p.key)}" value="${esc(v)}" autocomplete="off">${help}</div>`;
  }
  function toolFileUrl(rec, f) { return '/toolfiles/' + TOKEN + '/' + encodeURIComponent(rec.folder.split(/[\\/]/).pop()) + '/' + String(f).split('/').map(encodeURIComponent).join('/'); }
  const toolTable = tb => {
    const names = TMAP.names || new Set();
    const rows = tb.rows.map(row => { const id = String(row[0] ?? '').trim(), at = names.has(id); return `<tr${at ? ` data-sel="place:${esc(id)}" data-place="${esc(id)}" tabindex="0" aria-selected="false"` : ''}>${row.map((c, i) => `<td${i ? ' class="num"' : ''}><span style="white-space:normal">${esc(c ?? '')}</span></td>`).join('')}</tr>`; });
    const some = rows.some(x => x.includes('data-place'));
    return card(esc(tb.title || ''), (some ? `${filterBox(rows.length)}<div class="tw"><table><thead><tr>${sortHead(tb.head.map(esc), tb.head.map((_, i) => i).slice(1), rows.length)}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`
      : table(tb.head.map(esc), tb.rows.map(row => row.map(c => `<span style="white-space:normal">${esc(c ?? '')}</span>`)), tb.head.map((_, i) => i).slice(1))) + (tb.note ? `<p class="hint">${esc(tb.note)}</p>` : ''));
  };
  const toolImages = (rec, r) => (r.images || []).map(im => `<figure class="card mapcard"><a href="${toolFileUrl(rec, im.file)}" target="_blank" rel="noopener"><img src="${toolFileUrl(rec, im.file)}" alt="${esc(im.alt || '')}" loading="lazy"></a></figure>`).join('');
  // what a run of a tool gave, in two: the figures with what to check before relying on them, and what stands behind them
  function toolParts(rec, mapped) {
    const r = rec.result || {}, old = standingOf(rec);
    const drafts = rec.example ? [] : (((r.data || {}).drafts || []).filter(n => ((S.project || {}).scenarios || { drafts: [] }).drafts.some(d => d.name === n && !d.in_use)));
    const take = drafts.length ? card('Kept as drafts', `<p class="note">Its turbines become the layout of the project, and its energy, wakes and homes are worked out in full. The layout of now stays under Scenarios if it was kept there.</p><div class="links">${drafts.map(n => `<button class="btn" type="button" data-lay="use" data-name="${esc(n)}" data-then="run"${job && job.status === 'running' ? ' disabled' : ''}>Work out “${esc(n)}”</button>`).join('')}</div>`) : '';
    const head = (old.kind === 'stale' ? `<section class="card warnbox old-run"><h2>${ICON.warn}This result is out of date</h2><p class="note">${esc(old.why.join(' '))}</p><div class="links"><button class="btn" type="button" data-act="tool-again" data-tool="${esc(rec.tool)}"${job && job.status === 'running' ? ' disabled' : ''}>Run it again with the project as it stands</button></div></section>` : '')
      + (rec.example ? '<p class="note"><span class="chip">Invented data</span> An example run, to show what the tool gives. It is not part of any project.</p>' : '')
      + (r.headline ? `<p class="headline" role="status">${esc(r.headline)}</p>` : '')
      + brief('tool:' + rec.tool, (r.cautions || []).length ? card(`${ICON.warn}Check before relying on this`, list(r.cautions), 'warnbox') : '')
      + ((r.tiles || []).length ? `<div class="tiles">${r.tiles.map((t, i) => tile(esc(t.k), esc(t.v), esc(t.s || ''), i === 0)).join('')}</div>` : '') + take + ownTerms(rec);
    const more = ((r.findings || []).length ? card('What the checks found', list(r.findings)) : '') + (mapped ? '' : toolImages(rec, r) + (r.tables || []).map(toolTable).join(''))
      + ((r.notes || []).length ? card('What this rests on', list(r.notes)) : '')
      + ((r.files || []).length ? card('Files', `<div class="links">${r.files.map(f => `<a class="btn" href="${toolFileUrl(rec, f.file)}" target="_blank" rel="noopener">${esc(f.what)}</a>`).join('')}</div>
      <p class="hint">Saved in ${esc(rec.folder)} with a record of this run (run.json): the inputs, a mark of every input file, and the versions used (Bohemian Wind ${esc((rec.versions || {}).bohemian_wind || '')}). <button class="btn quiet" type="button" data-act="reveal-tool" data-folder="${esc(rec.folder)}">Open the folder</button></p>`) : '');
    return { head, more };
  }
  // ---------- the map of a tool: the places in its files before it runs, and what it found after ----------
  const TMAP = { mark: '', data: null, names: null };
  const toolTask = key => toolResult && toolResult.tool === key && !(job && job.status === 'running' && job.tool === key) && !(toolError && toolError.tool === key) ? { folder: toolResult.folder } : { key, values: toolValues[key] || {} };
  const toolMark = key => JSON.stringify(toolTask(key)) + smStamp();
  const placesOf = key => !!((TB && TB.tools.find(t => t.key === key)) || {}).places;
  // a run has a map unless it is known that nothing in it has a place
  function mayHaveMap(rec) {
    if (TMAP.data && TMAP.mark === toolMark(rec.tool)) return TMAP.data.layers.length > 0;
    return placesOf(rec.tool) || ((rec.result || {}).files || []).some(f => /\.geojson$/.test(f.file));
  }
  // A tool stands on the stage when something in it has a place: in a project at once, with files of its own as soon as they hold one
  const onStage = (key, rec) => rec ? mayHaveMap(rec) || !!(S.project && placesOf(key)) : placesOf(key) && (!!S.project || !!(TMAP.data && TMAP.mark === toolMark(key) && TMAP.data.layers.length));
  async function loadToolMap() {
    if (!view.startsWith('tool:') || !TB || !window.L) return;
    const key = view.slice(5), task = toolTask(key), mark = toolMark(key), of = view, box = $('#tool-places');
    if (!$('#sitemap') && !box) { applySelection('render'); return; }
    if (TMAP.mark !== mark || !TMAP.data) {
      if (S.project && LIVE.m) holdLive({ on: LIVE.on || [] });                // the project's map as it was left, until the places of this page are known
      TMAP.mark = mark; TMAP.data = null; TMAP.names = null;
      let d;
      try { d = await api('/api/map/tool', task); if (!BG.read) await readBackground(); } catch (e) { d = { layers: [], turbines: [] }; }
      if (TMAP.mark !== mark || view !== of) return;
      TMAP.data = d; TMAP.names = new Set([...(d.turbines || []).map(t => String(t.id)), ...d.layers.flatMap(x => (x.points || []).map(q => String(q[2])))].filter(Boolean));
      if (box ? d.layers.length : task.folder && !d.layers.length) { render(true); return; }              // places are there now, or nothing in this run has one: the page is laid out for it
    }
    const d = TMAP.data, el = $('#sitemap'), t = TB.tools.find(x => x.key === key);
    if (!el) { applySelection('render'); return; }
    const more = { on: d.on, title: t.title, pick: (kind, id, about) => select(d.own ? kind : 'place', id, 'map', { ...about, of }) };
    if (S.project && d.own !== undefined) putLive(d, mapSig(), more);
    else if (S.project && !d.layers.length) {                                  // nothing chosen yet that has a place: the project as it is
      const base = await mapData();
      if (!base || view !== of || !$('#sitemap')) return;
      putLive(base, mapSig(), pageOn(base));
    } else if (!(SM.m && SM.m !== LIVE.m && SM.m.el === el && SM.sig === mapSig())) drawMap(el, d, of + (task.folder ? '|' + task.folder : ''), more);
    applySelection('render');
  }

  // A tool opened from a project starts with the project's files filled in: its folder, turbines, homes, hourly
  // output, time series, boundary, position and settings. Only what exists, and never over what was typed.
  // What another tool of this project was given before (the line, the costs, the tariff) comes from its newest run, and the form says from which.
  // A value that still stands as it was filled in follows the project: another data folder, a newer run, another project. One that was typed stays.
  const PREFILLED = {}, FILLED = {}, NOT_FILLED = {}, FROM = {}, EMPTIED = new Set();      // for which state each form was filled; with what; what a project could not give, with the reason; what came from an earlier run; what the user has emptied
  const emptied = (key, k) => [(S.project || {}).folder || '', key, k].join('|');
  const FILLING = {};                            // the forms that are being filled: a run asked for meanwhile waits for what the project gives
  function prefillTool(key) {
    const all = FILLING[key] = Promise.all([FILLING[key], fillTool(key)]).catch(() => {}).then(() => { if (FILLING[key] === all) delete FILLING[key]; });
  }
  async function fillTool(key) {
    const p = S.project, mark = p ? [p.folder, p.map_mark].join('|') : '';      // asked again once the project has more to give: a step or a tool has run since
    if (PREFILLED[key] === mark || (!p && !FILLED[key])) return;
    PREFILLED[key] = mark;
    let r = {};
    if (p) { try { r = await api('/api/prefill?tool=' + encodeURIComponent(key)); } catch (e) { return; } }
    if (PREFILLED[key] !== mark) return;                                         // another project was opened meanwhile
    const vals = toolValues[key] || (toolValues[key] = {}), was = FILLED[key] || {}, now = r.values || {}, from = r.from || {}, filled = {};
    let n = 0, gone = 0;
    Object.keys(was).forEach(k => {
      if (String(vals[k] ?? '') !== was[k]) return;                               // the user has changed it since
      if (String(now[k] ?? '') === was[k]) filled[k] = was[k]; else { delete vals[k]; gone++; }
    });
    Object.entries(now).forEach(([k, v]) => { if ((vals[k] === undefined || vals[k] === '') && !EMPTIED.has(emptied(key, k))) { vals[k] = v; filled[k] = String(v); n++; } });
    FILLED[key] = filled;
    FROM[key] = Object.fromEntries(Object.entries(from).filter(([k]) => String(vals[k] ?? '') === String(now[k])).map(([k, text]) => [k, { text, value: String(now[k]) }]));
    NOT_FILLED[key] = r.why_not || {};
    if (view !== 'tool:' + key) return;
    if (n || gone || Object.keys(NOT_FILLED[key]).length || Object.keys(FROM[key]).length) render(true);
  }
  // A tool that has run in this project opens with the run that counts there and with what it ran with: nothing has to be run again to be seen
  const OPENING = { key: '', failed: new Set() }, GIVEN = {};      // GIVEN: what came into a form from the run that it shows. That is not typed: a newer run brings its own
  const ranOf = key => Object.values((S.project || {}).modules || {}).map(m => (m.ran || {})[key]).find(Boolean);
  async function newestRun(key) {
    const ran = ranOf(key), shown = () => (toolResult && toolResult.tool === key) || (toolError && toolError.tool === key) || (job && job.status === 'running' && job.tool === key);
    if (!ran || shown() || OPENING.key === key || OPENING.failed.has(ran.folder)) return;
    OPENING.key = key;
    try {
      const rec = await api('/api/toolrun', { folder: ran.folder }), typed = Object.keys(toolValues[key] || {}).some(k => { const v = String(toolValues[key][k] ?? ''); return v !== ((FILLED[key] || {})[k] ?? '') && v !== String((GIVEN[key] || {})[k] ?? ''); });
      const a = typed ? null : await api('/api/again?tool=' + encodeURIComponent(key)).catch(() => null);
      if (view !== 'tool:' + key || shown()) return;
      if (a) { toolValues[key] = { ...a.values }; GIVEN[key] = { ...a.values }; }
      toolResult = rec; render(true);
    } catch (e) { OPENING.failed.add(ran.folder); } finally { OPENING.key = ''; }
  }
  function viewTool(key) {
    if (!TB) { const i = itemOf('tool:' + key); return `<div class="page step-page tool-page"><header><h1>${esc(i ? i.title : 'Tool')}</h1><p>${esc(i ? i.text : '')}</p></header><p class="loading">Opening its form ...</p></div>`; }
    const t = TB.tools.find(x => x.key === key);
    if (!t) return '<div class="page"><p class="note">That tool is not in this version.</p></div>';
    setTimeout(() => { newestRun(key); prefillTool(key); }, 0);
    const vals = toolValues[key] || (toolValues[key] = {});
    const running = !!(job && job.status === 'running' && job.tool === key), busy = !!(job && job.status === 'running');
    const basic = t.params.filter(p => !p.advanced), adv = t.params.filter(p => p.advanced);
    const shown = !!(toolResult && toolResult.tool === key) && !running && !(toolError && toolError.tool === key), fold = 'tool:' + key;
    const given = shown ? toolResult.example ? 'the invented data of the example' : t.params.filter(p => !['', null, undefined, false].includes(toolResult.inputs[p.key])).slice(0, 4).map(p => ['file', 'folder', 'project'].includes(p.kind) ? fileName(String(toolResult.inputs[p.key])) : p.kind === 'bool' ? `${p.label}: yes` : `${p.label} ${inWords(p, toolResult.inputs[p.key])}${p.unit ? ' ' + p.unit : ''}`).join('; ') : '';
    const own = Object.keys(FILLED[key] || {}).filter(k => String(vals[k] ?? '') === FILLED[key][k]).length;
    const fields = `<section class="card toolform" data-toolform="${esc(key)}">${own && !shown ? `<p class="hint from-run">Filled in from ${esc((S.project || {}).name || 'the project')}: ${own} input${own > 1 ? 's' : ''}. Change any of them before running.</p>` : ''}${basic.map(p => toolField(t, p, vals)).join('')}
      ${further('tool:' + key, adv.map(p => toolField(t, p, vals)).join(''), 'More settings', adv.some(p => changed(p, vals[p.key])))}
      <div class="links" style="margin-top:14px"><button class="btn primary" type="button" data-act="tool-run" data-tool="${esc(key)}"${busy ? ' disabled' : ''}>${running ? 'Working ...' : 'Run'}</button>
      ${t.has_example ? `<button class="btn" type="button" data-act="tool-example" data-tool="${esc(key)}"${busy ? ' disabled' : ''}>Try it with invented data</button>` : ''}</div></section>`;
    // once it has run, the result comes first and what it ran with folds to one line
    const form = shown ? `<details class="settings" data-fold="${esc(fold)}"${settingsOpen[fold] ? ' open' : ''}><summary><span class="sf-t">Ran with</span><span class="sf-sum">${esc(given)}</span><span class="sf-act" aria-hidden="true"></span></summary>${fields}</details>` : fields;
    const err = !(toolError && toolError.tool === key) ? '' : toolError.kind === 'import'
      ? `<section class="card alert recover" role="alert"><h2>${ICON.warn}We couldn’t read this file. Check the supported formats or choose another file.</h2><p class="note"><b>Tried:</b> ${esc(vals.data || 'no folder chosen')}</p><p class="note">${esc(toolError.message)}</p>
          <p class="note">Nothing was changed: earlier runs of this tool are still under Latest runs in the toolbox.</p><div class="links"><button class="btn primary" type="button" data-act="tool-choose" data-tool="${esc(key)}">Choose another file</button><button class="btn" type="button" data-act="tool-example" data-tool="${esc(key)}">Try demo data</button></div></section>`
      : `<section class="card alert recover" role="alert"><h2>${toolError.kind === 'cancelled' ? ICON.ring + 'You stopped this run.' : ICON.warn + 'This run didn’t finish.'}</h2><p class="note">${esc(toolError.message)}</p><p class="note">What you entered is kept.</p>
          <div class="links"><button class="btn primary" type="button" data-act="tool-run" data-tool="${esc(key)}">${toolError.kind === 'cancelled' ? 'Run again' : 'Retry'}</button><button class="btn quiet" type="button" data-act="tool-dismiss">Dismiss</button></div></section>`;
    const blank = key === 'mast' && !running && !err && !(toolResult && toolResult.tool === key) ? `<div class="blank"><h2>Add a mast file to see wind speed and data quality.</h2>
        <p>One file, or a folder with the files of one mast. Nothing leaves this computer, and no project is needed.</p><div class="links"><button class="btn primary" type="button" data-act="tool-choose" data-tool="mast">Choose file</button><button class="btn" type="button" data-act="tool-choose" data-want="folder" data-tool="mast">Choose folder</button><button class="btn" type="button" data-act="tool-example" data-tool="mast">Try demo data</button></div></div>` : '';
    const work = running ? workingPanel() : '', rec = toolResult && toolResult.tool === key && !running ? toolResult : null, on = onStage(key, rec), P = rec ? toolParts(rec, on) : null;
    const head = `<header><h1 title="${esc(t.summary)}">${esc(t.title)} ${labelChip(t.label)}</h1>${rec ? '' : `<p>${esc(t.summary)}</p>${t.gives ? `<p class="gives">You get: ${esc(t.gives)}</p>` : ''}`}</header>`;
    if (!on) return `<div class="page step-page tool-page">${head}${S.project || rec ? '' : noProject()}
      ${err}${work}${form}${placesOf(key) && !rec ? '<div id="tool-places" hidden></div>' : ''}<div class="results" id="results">${blank}${P ? P.head + P.more : ''}</div></div>`;
    const r = rec ? rec.result || {} : {}, modes = ['map', ...((r.tables || []).length ? ['table'] : []), ...((r.images || []).length ? ['chart'] : []), ...(P && P.more ? ['all'] : [])];
    return stage({ key: 'tool:' + key, cls: 'step-page tool-page', modes, mode: canvasMode['tool:' + key], column: `${head}${err}${work}${P ? `<div class="results" id="results">${P.head}</div>` : ''}${form}`,
      inside: mode => `<div class="canvas-cards">${mode === 'table' ? r.tables.map(toolTable).join('') : mode === 'chart' ? toolImages(rec, r) : P.more}</div>` });
  }
  // a setting the user changed: the starting values of a form are no reason to spring open what was folded away
  const changed = (p, v) => !['', null, undefined].includes(v) && String(v) !== String(p.default ?? (p.kind === 'bool' ? false : ''));
  function readToolForm(key) {
    const vals = toolValues[key] || (toolValues[key] = {});
    document.querySelectorAll('[data-toolform] [data-tp]').forEach(el => { vals[el.dataset.tp] = el.type === 'checkbox' ? el.checked : el.value.trim(); });
    return vals;
  }
  async function runTool(key, example) {
    const values = example ? {} : readToolForm(key);
    toolError = null; delete settingsOpen['tool:' + key];
    try { await begin(async () => { if (!example) await FILLING[key]; return api('/api/tool', { key, values, example }); }, ['tool:' + key], key); } catch (e) { toolError = { tool: key, message: e.message }; render(true); }
  }

  // Once more with the inputs of its newest run in this project: the project's own as they stand now, the files where they are now.
  async function toolAgain(key) {
    let got;
    try { got = await api('/api/again?tool=' + encodeURIComponent(key)); } catch (e) { toast(e.message, true); return; }
    if (!TB) await loadToolbox();
    toolValues[key] = { ...got.values }; GIVEN[key] = { ...got.values }; toolError = null; toolResult = null; delete settingsOpen['tool:' + key];
    view = 'tool:' + key;
    try { await begin(() => api('/api/tool', { key, values: got.values }), ['tool:' + key], key); } catch (e) { toolError = { tool: key, message: e.message }; render(true); }
  }

  // ---------- runs ----------
  // A run shows at the click. The program answers when it has read the inputs and what the calculation needs, and on a busy computer that took
  // half a minute in which the page stood still. "Stop" pressed before the answer is passed on with it.
  const painted = () => new Promise(done => { const t = setTimeout(done, 80); requestAnimationFrame(() => setTimeout(() => { clearTimeout(t); done(); }, 0)); });
  async function begin(ask, steps, tool = null) {
    const mine = job = { id: '', starting: true, status: 'running', steps, titles: null, tool, current: null, done: [], log: [] };
    SM.cancelAsked = false;                                                          // a stop was for the run before
    logLines = []; heard = Date.now(); freshStops(); render(true); column().scrollTop = 0;       // the work goes on at the top of the page
    await painted();
    let got;
    try { const no = saving ? await saving : refused.at >= lastPress ? refused.said : ''; if (no) throw new Error(no); got = await ask(); } catch (e) { if (job === mine) job = null; SM.cancelAsked = false; freshStops(); quietBar(); render(true); throw e; }
    if (job !== mine) return;                                                        // the program ended meanwhile
    job = got;
    if (tool) toolResult = null;
    if (mine.stopping) { job.stopping = true; api('/api/stop', {}).catch(() => {}); }
    poll(); render(true); column().scrollTop = 0;
  }
  // Turbines are about to be placed and no home is known: ask once for each project, before the run and not after it.
  const homesAsked = new Set();
  function homesFirst(go) {
    const p = S.project;
    if (!p || homesGiven() || noneMapped() || homesAsked.has(p.id)) return false;
    const box = $('#other');
    box.dataset.folder = '';
    box.innerHTML = `<div class="other-card" role="alertdialog" aria-modal="true" aria-labelledby="other-h"><h2 id="other-h">No homes are loaded</h2>
      <p>The turbines would be placed without keeping a distance from any home. “Get buildings” asks OpenStreetMap and Microsoft for the buildings of this area, so the area is sent with the question. It takes a few minutes.</p>
      <div class="links"><button type="button" class="btn primary" data-homes="get">Get buildings, then run</button><button type="button" class="btn" data-homes="none">Run without homes</button><button type="button" class="btn quiet" data-homes="no">Do not run</button></div></div>`;
    box.hidden = false; $('#app').inert = true; box.querySelector('button').focus();
    homesFirst.go = w => { box.hidden = true; box.innerHTML = ''; $('#app').inert = false; if (w === 'no') return; if (w === 'none') homesAsked.add(p.id); go(w === 'get'); };
    return true;
  }
  async function runSteps(steps) {
    if (steps.includes('layout') && !steps.includes('buildings') && homesFirst(get => runSteps(get ? ['buildings', ...steps] : steps))) return;
    lastError = null;
    try { await begin(() => api('/api/run', { steps }), steps); } catch (e) { toast(e.message, true); }
  }

  // Follows one run to its end. Another one may have been started before the last answer about this one is here: that one has its own follower, and is left alone.
  let follower = 0;
  async function poll(me = ++follower) {
    const asked = job, again = ms => setTimeout(() => poll(me), ms);
    if (!asked || !asked.id || me !== follower) return;
    let j;
    try { j = await api(`/api/job?id=${job.id}&since=${logLines.length}`, undefined, 15000); } catch (e) {
      if (!e.other) again(3000);                               // a computer at full work can leave a question unanswered: ask again (one that has ended: whoIsThere)
      return;
    }
    if (job !== asked || me !== follower) return;              // the program ended meanwhile, or another run has begun
    if (j.status === 'gone') { job = null; S = await api('/api/state'); render(true); return; }
    logLines.push(...j.log);
    const moved = j.current !== job.current || j.done.length !== job.done.length;
    if (job.stopping && j.status === 'running') j.stopping = true;
    job = j; freshStops();
    if (j.status === 'running') {
      try {
        if (moved) { try { S = await api('/api/state'); } catch (e) { /* keep going */ } render(true); }
        else {
          const box = $('#w-log');
          if (box) { box.innerHTML = logLines.slice(-60).map(l => `<div>${esc(l)}</div>`).join(''); box.scrollTop = box.scrollHeight; }
        }
      } finally { again(600); }
      return;
    }
    try { S = await api('/api/state'); } catch (e) { if (!e.other) again(3000); return; }       // it has ended, and the window has to hear how
    if (REP) REP.stamp = '';                        // a run can make a report possible (a site check, a model comparison): read the list again
    if (job !== j) { if (j.status === 'error' && j.kind !== 'cancelled') toast(j.error, true); if (j.tool) loadMore(); render(true); return; }      // another run was started while that answer was on its way
    if (j.tool) {
      if (j.status === 'error') { toolError = { tool: j.tool, message: j.error, kind: j.kind || '', log: logLines.slice(-14) }; toast(j.kind === 'cancelled' ? 'Stopped. Earlier runs are as they were.' : 'The tool did not finish.', j.kind !== 'cancelled'); }
      else { toolResult = j.result; toolError = null; toast(`${j.result.title} finished in ${num(j.seconds, 0)} s.${j.kept ? ' ' + j.kept : ''}`); loadMore(); }
      job = null; SM.cancelAsked = false; quietBar(); render(true);
      if (view === 'tool:' + j.tool) column().scrollTop = 0;      // the result stands at the top now
      return;
    }
    if (j.update) {
      behindSaid = j.status === 'error' ? j.error : ''; behindAlso.clear();
      toast(j.kind === 'cancelled' ? 'Stopped. What had finished is kept.' : j.status === 'error' ? 'Not everything could be brought up to date.' : `${new Set(j.steps).size} result${new Set(j.steps).size === 1 ? '' : 's'} brought up to date in ${num(j.seconds, 0)} s.`, j.status === 'error' && j.kind !== 'cancelled');
      if (toolResult) {
        const now = ranOf(toolResult.tool);
        if (counted === toolResult.tool && now && fileName(String(now.folder)) !== fileName(String(toolResult.folder || ''))) toolResult = null;      // its page opens the run that the update has made, and its form with it
        else { try { toolResult = await api('/api/toolrun', { folder: toolResult.folder }); } catch (e) { /* the page keeps the run it shows */ } }
      }
      counted = '';
      if (job === j) job = null;
      SM.cancelAsked = false; quietBar(); render(true);
      return;
    }
    if (j.status === 'error') {
      const failed = j.steps[j.done.length] || j.steps[0];
      lastError = { step: failed, steps: j.steps.slice(j.done.length), message: j.error, kind: j.kind || '', log: logLines.slice(-14) };
      toast(j.kind === 'cancelled' ? 'Stopped. Your last completed result is unchanged.' : `${stepTitle(failed)} did not finish.`, j.kind !== 'cancelled');
    } else toast(SM.cancelAsked ? 'Too late to stop: it had already finished. Its result is the completed one now.' : j.steps.length > 1 ? `${j.steps.length} calculations finished in ${num(j.seconds, 0)} s.` : `${stepTitle(j.steps[0])} finished.`, !!SM.cancelAsked);
    SM.cancelAsked = false;
    job = null; quietBar();
    render(true);
  }

  // ---------- events ----------
  async function act(fn) { try { await fn(); } catch (e) { if (!e.other) toast(e.message, true); } }

  // A setting can put this step and the later ones out of date. The fields are left alone, so typing is not
  // interrupted; the status, the run button and the results are drawn again.
  function refreshStatus() {
    if (waits('status', refreshStatus)) return;
    const at = document.activeElement, named = at && at.closest('#topbar, #taskbar, #rail') && ['data-top', 'data-item', 'data-level', 'data-go'].find(k => at.hasAttribute(k));
    renderRail(); renderTop(); WAY.bar(); renderFoot(); renderInspector();
    if (named && !document.contains(at)) { const b = document.querySelector(`#topbar [${named}="${CSS.escape(at.getAttribute(named))}"], #taskbar [${named}="${CSS.escape(at.getAttribute(named))}"], #rail [${named}="${CSS.escape(at.getAttribute(named))}"]`); if (b) b.focus({ preventScroll: true }); }
    const cev = $('#canvas-ev'); if (cev && $('#canvas')) cev.innerHTML = evidenceLine(evidenceFor($('#canvas').dataset.canvasOf));
    if (S.project && view.startsWith('mod:')) { renderMain(true); return; }      // the land left, the map and the cost follow at once; what is being typed stays
    if (!S.project || !STEP[view] || view === 'buildings' || view === 'home') return;
    const st = stepOf(view), bar = $('#runbar'), sum = $('#settings-sum'), res = $('#results');
    if (bar) {      // the status line is updated in place, so that a screen reader announces the change
      const b = runBarParts(view, st);
      bar.className = 'runbar ' + b.kind;
      bar.querySelector('.rb-text').innerHTML = b.text;
      bar.querySelector('.rb-act').innerHTML = b.button;
    }
    if (sum) { const t = settingsSummary(view); sum.textContent = t; sum.title = t; }
    if (res && !(job && job.status === 'running')) {      // the canvas stays as it is: its map is not drawn again for a changed setting
      [...res.children].forEach(c => { if (c.id !== 'canvas' && c.id !== 'alerts') c.remove(); });
      const al = $('#alerts'); if (al) al.innerHTML = alertsFor(view, st);
      res.insertAdjacentHTML('beforeend', resultsFor(view, st)); applySelection('render');
    }
  }

  // the settings as they stood before a change, in the shape the change was sent in: what Undo sends back
  function before(section, values) {
    if (section === 'name') return { name: S.project.name };
    const out = {}, src = S.project[section] || {};
    Object.keys(values).forEach(k => {
      const nested = (k === 'rules' || k === 'costs') && values[k] && typeof values[k] === 'object';
      if (nested) { out[k] = {}; Object.keys(values[k]).forEach(j => { const v = (src[k] || {})[j]; out[k][j] = v === undefined ? null : v; }); }
      else out[k] = src[k] === undefined ? null : JSON.parse(JSON.stringify(src[k]));
    });
    return out;
  }
  // what was typed into the fields of these settings is saved now (or refused): nothing of it is left to keep. What stands typed in other fields stays
  function saved(section, values) {
    const paths = Object.keys(values).flatMap(k => values[k] && typeof values[k] === 'object' && !Array.isArray(values[k]) ? [k, ...Object.keys(values[k]).map(j => `${k}.${j}`)] : [k]), d = DRAFT[view] || {};
    return paths.map(k => { const sel = `[data-s="${section}"][data-k="${k}"]`; delete d[sel]; return sel; });
  }
  // A value that was typed is sent by the press on the next button. A run that this button starts waits for it, and does not start with the old value when it is refused.
  let saving = null, refused = { at: -1, said: '' };
  async function saveSettings(section, values, redraw, undoing) {
    const mine = saving = Promise.all([saving, putSettings(section, values, redraw, undoing)]).then(said => said.find(x => x) || '');
    try { await mine; } finally { if (saving === mine) saving = null; }
  }
  async function putSettings(section, values, redraw, undoing) {
    const was = S.project && !undoing ? before(section, values) : null;
    try { S = await api('/api/settings', { section, values }); }
    catch (e) {                                                       // the field shows what is stored again
      saved(section, values).forEach(sel => { const el = document.activeElement; if (el && el.matches && el.matches(sel)) el.value = el.defaultValue; });
      refused = { at: Date.now(), said: e.message };
      toast(e.message, true); render(true); return e.message;
    }
    saved(section, values);
    if (was && JSON.stringify(was) !== JSON.stringify(values)) { UNDO.push({ folder: S.project.folder, section, values: was }); if (UNDO.length > 40) UNDO.shift(); }
    if (redraw) render(true); else refreshStatus();
  }
  async function undo() {
    const u = UNDO[UNDO.length - 1];
    if (!u || !S.project || u.folder !== S.project.folder) return;
    UNDO.pop();
    await saveSettings(u.section, u.values, true, true);
    toast('Undone: the setting is back as it was.');
  }

  document.addEventListener('submit', e => {
    const f = e.target.closest('[data-ask-form]');
    if (!f) return;
    e.preventDefault();
    const inp = f.querySelector('input'); const q = inp.value.trim(); inp.value = ''; askNow(q);
  });
  document.addEventListener('submit', e => {
    const f = e.target.closest('[data-asm-path]');
    if (!f) return;
    e.preventDefault();
    const body = { path: f.dataset.asmPath, kind: f.querySelector('select').value, source: f.querySelector('input').value.trim() };
    act(async () => {
      const r = await api('/api/assumption', body);
      S = r.state; OV.data = null; ASM.rows = (ASM.rows || []).map(x => x.path === body.path ? r.row : x);
      toast(`${r.row.label}: ${r.row.kind}${r.row.kind === 'engineering assumption' ? '' : ' (' + r.row.source + ')'}. No number changed.`);
      const box = document.querySelector('[data-asm] .asm-body'); if (box) box.innerHTML = assumptionTable();
      await loadOverview();
    });
  });
  document.addEventListener('toggle', e => {
    if (e.target.classList && e.target.classList.contains('ask')) ASK.open = e.target.open;
    if (e.target.classList && e.target.classList.contains('ask-kinds')) ASK.kinds = e.target.open;
    if (e.target.matches && e.target.matches('[data-asm]')) { ASM.open = e.target.open; if (e.target.open) { const box = e.target.querySelector('.asm-body'); if (ASM.rows) box.innerHTML = assumptionTable(); else loadAssumptions(box); } }
  }, true);
  document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('[data-other]'); if (b) leaveOther(b.dataset.other);
    const h = e.target.closest && e.target.closest('[data-homes]'); if (h && homesFirst.go) homesFirst.go(h.dataset.homes); });
  document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('.th-sort'); if (b) { e.preventDefault(); sortTable(b); } });
  document.addEventListener('input', e => { if (e.target.classList && e.target.classList.contains('tw-filter')) filterTable(e.target); });
  document.addEventListener('input', e => { if (e.target.id === 'ask-in') ASK.typed = e.target.value; });
  document.addEventListener('input', e => { if (e.target.id === 'np-name' || e.target.id === 'np-folder') newProjectGoes(); });
  document.addEventListener('input', e => { if (e.target.dataset && e.target.dataset.rd) { DET.draft = { ...(DET.draft || {}), [e.target.dataset.rd]: e.target.value }; DET.open = true; } });
  document.addEventListener('toggle', e => { if (e.target.id === 'rep-by') DET.open = e.target.open; }, true);
  document.addEventListener('click', e => {
    if (WAY.click(e)) return;
    // the settings fold keeps the user's choice; untouched, it is open until the step has run and folds after
    const fold = e.target.closest('details[data-fold] > summary');
    if (fold) { settingsOpen[fold.parentElement.dataset.fold] = !fold.parentElement.open; return; }
    const sm = e.target.closest('[data-sm]');
    if (sm) { if (sm.dataset.sm === '3d') { toggle3d(); return; } smAct(sm.dataset.sm); return; }
    // the top bar and its menus
    const tb = e.target.closest('[data-top]');
    if (!tb && menuOpen && !e.target.closest('#menu')) { menuOpen = null; renderMenu(); renderTop(); }
    const nb = e.target.closest('[data-notice]');
    if (nb) { noticeOpen = !noticeOpen; renderFoot(); const f = noticeOpen ? $('#notice .btn') : $('#foot [data-notice]'); if (f) f.focus(); return; }
    if (noticeOpen && !e.target.closest('#notice')) { noticeOpen = false; renderFoot(); }
    const bb = e.target.closest('[data-behind]');
    if (bb) { behindOpen = !behindOpen; renderFoot(); const f = behindOpen ? $('#behind .btn') : $('#foot [data-behind]'); if (f) f.focus(); return; }
    const ba = e.target.closest('[data-behind-also]');
    if (ba) { if (ba.checked) behindAlso.add(ba.dataset.behindAlso); else behindAlso.delete(ba.dataset.behindAlso); renderBehind(); const f = $(`#behind [data-behind-also="${ba.dataset.behindAlso}"]`); if (f) f.focus(); return; }
    if (behindOpen && (!e.target.closest('#behind') || e.target.closest('[data-go]'))) { behindOpen = false; renderFoot(); }
    const tab = e.target.closest('[data-tab]');
    if (tab) { UI.tab = tab.dataset.tab === 'guide' ? 'guide' : 'inspect'; keepUI(); renderInspector(); renderTop(); const t = side.querySelector(`[data-tab="${UI.tab}"]`); if (t) t.focus(); return; }
    if (tb) {
      const what = tb.dataset.top;
      if (what === 'undo') { act(undo); return; }
      if (what.startsWith('ws:')) { menuOpen = menuOpen === what ? null : what; renderTop(); renderMenu(); if (menuOpen) { const f = menu.querySelector('button.mi'); if (f) f.focus(); } return; }
      if (what === 'theme') { UI.theme = UI.theme === 'auto' ? (isDark() ? 'light' : 'dark') : UI.theme === 'light' ? 'dark' : 'auto'; applyTheme(); keepUI(); render(true); return; }
      if (what === 'export' || what === 'settings') { menuOpen = menuOpen === what ? null : what; renderTop(); renderMenu(); if (menuOpen) { const f = menu.querySelector('a, button'); if (f) f.focus(); } return; }
      if (what === 'ask-model') { act(async () => { const r = await api('/api/assistant', { url: $('#ask-url').value.trim(), name: $('#ask-model').value.trim() }); S.app.assistant_model = r.assistant_model; toast(r.assistant_model ? 'Ask Bohemian will use the local model to recognise questions. Every figure still comes from the project.' : 'No local model: questions are recognised by their words.'); renderMenu(); }); return; }
      if (what === 'left' || what === 'right' || what === 'ask') { UI[what] = !UI[what]; if (what === 'ask') renderInspector(); }
      if (what === 'reset-ui') { UI.left = UI.right = false; UI.work = true; UI.lw = UI.rw = 0; }
      keepUI(); applyUI(); renderTop(); WAY.bar(); renderMenu(); if (SM.m) SM.m.resized();
      return;
    }
    const wsb = e.target.closest('[data-ws]');
    if (wsb) { view = 'ws:' + wsb.dataset.ws; menuOpen = null; render(); main.focus({ preventScroll: true }); return; }
    // one selection, from the table, the chart or the right panel
    const pickSel = e.target.closest('[data-pick-sel]');
    if (pickSel) { const [k, ...id] = pickSel.dataset.pickSel.split(':'); select(k, id.join(':'), 'panel'); return; }
    const selEl = e.target.closest('[data-sel]');
    if (selEl && !e.target.closest('a, button, input, select')) { const [k, ...id] = selEl.dataset.sel.split(':'); select(k, id.join(':'), selEl.tagName === 'TR' ? 'table' : 'chart'); return; }
    const gl = e.target.closest('.gw-list > summary');
    if (gl) { gwList = !gl.parentElement.open; return; }
    const gm = e.target.closest('.gm > summary');
    if (gm) { const k = S.project.workflow.key, d = gm.parentElement; (GWO[k] = GWO[k] || {})[d.dataset.gm] = !d.open; return; }
    const cv = e.target.closest('[data-canvas]');
    if (cv) { canvasMode[$('#canvas').dataset.canvasOf] = cv.dataset.canvas; render(true); return; }
    const show = e.target.closest('[data-show]');
    if (show) {
      if (show.dataset.show === 'clear') { SEL = null; applySelection('panel'); return; }
      const [step, mode] = show.dataset.show.split(':');
      canvasMode[step] = mode; view = step; render(view === step);
      const c = $('#canvas'); if (c) c.scrollIntoView({ block: 'nearest' });
      return;
    }
    const go = e.target.closest('[data-go]');
    if (go) {
      e.preventDefault();
      if (go.getAttribute('aria-disabled') === 'true') { toast('Open or create a project first.'); return; }
      view = go.dataset.go; menuOpen = null;
      if (view === 'baseline') BASE.state.part = go.dataset.part || 'there';
      if (view.startsWith('tool:') && !TB) { render(); loadToolbox(); return; }
      if (view.startsWith('tool:')) toolResult = (toolResult && toolResult.tool === view.slice(5)) ? toolResult : null;
      render();
      main.focus({ preventScroll: true });
      if (go.dataset.then) { const id = go.dataset.then; let n = 0; const seek = () => { const c = document.getElementById(id); if (c) c.scrollIntoView({ block: 'start' }); else if (n++ < 20) setTimeout(seek, 150); }; seek(); }
      return;
    }
    const tr = e.target.closest('[data-toolrun]');
    if (tr) { act(async () => { toolResult = await api('/api/toolrun', { folder: tr.dataset.toolrun }); toolError = null; view = 'tool:' + tr.dataset.tool; render(); }); return; }
    const ta = e.target.closest('[data-act="tool-run"], [data-act="tool-example"]');
    if (ta) { runTool(ta.dataset.tool, ta.dataset.act === 'tool-example'); return; }
    const tk = e.target.closest('[data-act="terms-keep"]');
    if (tk) { saveSettings('economics', JSON.parse(tk.dataset.values), true).then(() => toast('Every tool of this project now takes it. What rests on it is named as out of date.')); return; }
    const tg = e.target.closest('[data-act="tool-again"]');
    if (tg) { if (!tg.disabled) toolAgain(tg.dataset.tool); return; }
    const tc = e.target.closest('[data-act="tool-choose"]');
    if (tc) { const b = (tc.dataset.want ? null : main.querySelector('[data-toolform] [data-pick="file"]')) || main.querySelector('[data-toolform] [data-pick]'); if (b) b.click(); return; }
    if (e.target.closest('[data-act="tool-dismiss"]')) { toolError = null; render(true); return; }
    const rv = e.target.closest('[data-act="reveal-tool"]');
    if (rv) { act(async () => { const r = await api('/api/reveal', { tool_folder: rv.dataset.folder }); if (r && r.error) toast(r.error, true); }); return; }
    const run = e.target.closest('[data-run]');
    if (run) { runSteps((run.dataset.first ? run.dataset.first.split(',') : []).concat(run.dataset.run)); return; }
    const pick = e.target.closest('[data-pick]');
    if (pick) {
      act(async () => {
        const input = document.getElementById(pick.dataset.for);
        const r = await api('/api/pick', { kind: pick.dataset.pick, title: pick.dataset.title || 'Choose' });
        if (r.error) { toast(r.error, true); input.focus(); return; }
        if (!r.path) return;
        input.value = r.path;
        if (pick.dataset.attach) { S = await api('/api/attach', { kind: pick.dataset.attach, path: r.path }); render(true); }
        else { input.dispatchEvent(new Event('input', { bubbles: true })); input.dispatchEvent(new Event('change', { bubbles: true })); }
      });
      return;
    }
    const two = e.target.closest('[data-ask-kind]');          // "Did you mean …?": the same question, with the kind that was meant
    if (two) { const x = ASK.items[Number(two.dataset.askKind)]; if (x && !ASK.busy) { x.chosen = true; askNow(x.q, two.dataset.kind); } return; }
    const ap = e.target.closest('[data-ask-approve]');
    if (ap) {
      const x = ASK.items[Number(ap.dataset.askApprove)], pr = x && x.r && x.r.proposal;
      if (!pr) return;
      act(async () => { S = await api('/api/layout', { action: pr.action, new: pr.new, remove: pr.remove }); x.done = true; toast(`${pr.new} made. The original stays as it was; run the updated layout to get its result.`); view = 'scenarios'; render(true); });
      return;
    }
    const rp = e.target.closest('[data-rep]');
    if (rp) {
      if (rp.disabled) return;
      askReport(rp.dataset.rep);
      return;
    }
    const ro = e.target.closest('[data-rep-open]');
    if (ro) { repOpen = repOpen === ro.dataset.repOpen ? null : ro.dataset.repOpen; renderMain(true); return; }
    const sc = e.target.closest('[data-scn]');
    if (sc) {
      const what = sc.dataset.scn, val = id => { const x = $('#' + id); return x ? x.value.trim() : ''; };
      if (what === 'rename-open') { SC.rename = SC.rename === sc.dataset.name ? null : sc.dataset.name; renderMain(true); return; }
      if (what === 'run') { runSteps(['layout', 'environment']); return; }
      if (what === 'restore') { act(() => restoreScenario(sc.dataset.name)); return; }
      if (what === 'delete') { act(() => deleteScenario(sc.dataset.name, !!sc.dataset.draft)); return; }
      if (what === 'choose') { const on = sc.getAttribute('aria-pressed') !== 'true'; act(async () => { S = await api('/api/layout', { action: 'choose', name: sc.dataset.name, on }); toast(on ? `${sc.dataset.name} is marked as chosen by you. No figure changes.` : 'The mark is off.'); render(true); }); return; }
      const body = what === 'keep' ? { action: 'save', name: val('scn-keep') || ((S.project.scenarios || {}).scenarios.length ? 'Layout B' : 'Original layout') }
        : what === 'rename' ? { action: 'rename', name: sc.dataset.name, new: val('scn-rename') }
        : what === 'remove-selected' ? { action: 'keep_and_remove', new: `Without ${sc.dataset.id}`, remove: [sc.dataset.id] }
        : { action: 'new', base: val('scn-base'), new: val('scn-new') || 'Reduced impact', remove: [...main.querySelectorAll('[data-scn-rm]:checked')].map(x => x.dataset.scnRm) };
      act(async () => {
        S = await api('/api/layout', body);
        SC.rename = null; SC.preview = null; SC.for = '';
        toast(what === 'keep' ? `Kept as ${body.name}.` : what === 'rename' ? `Renamed to ${body.new}.`
          : `${body.new} made${body.remove.length ? ' without ' + body.remove.join(', ') : ''}. Its parent stays as it was. Run the updated layout to replace the preliminary figures.`);
        if (what === 'remove-selected') { view = 'scenarios'; }
        render(true);
      });
      return;
    }
    const ly = e.target.closest('[data-lay]');
    if (ly) {
      const val = id => { const x = $('#' + id); return x ? x.value.trim() : ''; };
      const what = ly.dataset.lay;
      const body = what === 'duplicate' ? { action: 'duplicate', name: val('ly-from'), new: val('ly-new') || 'Layout B' }
        : what === 'move' ? { action: 'move', name: val('ly-set'), turbine: val('ly-turbine'), east: Number(val('ly-east') || 0), north: Number(val('ly-north') || 0) }
        : what === 'use' ? { action: 'use', name: ly.dataset.name }
        : what === 'use-set' ? { action: 'use', name: val('ly-set') }
        : what === 'design' ? { action: 'design' }
        : { action: 'compare', a: val('ly-a'), b: val('ly-b') };
      act(async () => {
        S = await api('/api/layout', body);
        if (ly.dataset.then === 'run') { view = 'layout'; render(); runSteps(['layout', 'environment']); return; }      // a draft of a tool, worked out where it is seen
        if (what === 'duplicate') laySet = (S.project.layouts.sets.find(x => x.name === body.new || x.key === body.new.replace(/[^A-Za-z0-9_-]+/g, '-')) || {}).key || laySet;
        toast(what === 'duplicate' ? `Copied as ${body.new}. Move its turbines, then use its positions for the layout.` : what === 'move' ? `${body.turbine} moved. Use these positions for the layout, then run Layout and energy, then Noise and shadow flicker.` : what === 'compare' ? 'Compared.' : what === 'design' ? 'The program places the turbines itself again. Run Layout and energy, then Noise and shadow flicker.' : 'The layout takes these positions as given. Run Layout and energy, then Noise and shadow flicker.');
        render(true);
      });
      return;
    }
    const bs = e.target.closest('[data-base]');
    if (bs) { if (!bs.disabled) BASE.click(bs.dataset.base, bs); return; }
    const bl = e.target.closest('[data-bl]');
    if (bl) {
      act(async () => {
        S = await api('/api/baseline', { action: bl.dataset.bl });
        render(true);
        if (S.made) {
          toast(bl.dataset.bl === 'example' ? `The demo site's example baseline is in ${S.made}.` : `An empty baseline is in ${S.made}: open it in QGIS, draw the site, and zip it again under its new name.`);
          await api('/api/reveal', { path: S.made.split('/').slice(0, -1).join('/') });
        }
      });
      return;
    }
    const a = e.target.closest('[data-act]');
    if (!a) return;
    const what = a.dataset.act;
    const land = d => { SEL = null; return d; };
    if (what === 'demos-open') { demoPicker = !demoPicker; startPanel = null; if (S.project) { view = 'home'; } render(true); const d = $('#demos'); if (d) d.scrollIntoView({ block: 'nearest' }); }
    else if (what === 'demo') act(async () => { a.disabled = true; toast('Preparing the demonstration: copying its public records.'); S = await api('/api/project', { action: 'demo', site: a.dataset.site || '' }); demoPicker = false; view = land('home'); lastError = null; if (isToolView() && !TB) { render(); loadToolbox(); return; } render(); });
    else if (what === 'retry') { const steps = lastError ? lastError.steps || [lastError.step] : []; if (steps.length) runSteps(steps); }
    else if (what === 'lineup') act(() => begin(() => api('/api/tool', { key: 'model_lineup', values: { project: S.project.folder } }), ['tool:model_lineup'], 'model_lineup'));
    else if (what === 'work-height') act(async () => { await saveSettings('data', { work_height_m: Number(a.dataset.h) }); runSteps(['data']); });
    else if (what === 'dismiss-error') { lastError = null; render(true); }
    else if (what === 'choose-data') act(async () => {
      const r = await api('/api/pick', { kind: 'folder', title: 'Folder with the logger files' });
      if (r.error) { toast(r.error, true); return; }
      if (r.path) { await saveSettings('data', { folder: r.path }, true); toast('Folder chosen. Check the mast data when you are ready.'); }
    });
    else if (what === 'report-details' || what === 'report-logo-off') act(async () => {
      const values = {};
      if (what === 'report-logo-off') values.logo = '';
      else {
        main.querySelectorAll('[data-rd]').forEach(x => { if (x.dataset.rd !== 'logo') values[x.dataset.rd] = x.value; else if (x.value.trim()) values.logo = x.value.trim(); });
      }
      const d = await api('/api/report-details', values);
      S = d.state; REP.by = d.details; DET.draft = null; DET.open = what === 'report-logo-off';
      toast(what === 'report-logo-off' ? 'Logo removed.' : 'Report details saved. The next report you create carries them.'); render(true);
    });
    else if (what === 'load-terrain') act(async () => {
      const r = await api('/api/pick', { kind: 'file', title: 'SRTM terrain tile (.hgt)' });
      if (r.error) { toast(r.error, true); return; }
      if (!r.path) return;
      const got = await api('/api/terrain', { path: r.path });
      S = got.state || S; toast(`Terrain tile ${got.tile} is in the project. Retry: tiles that are here are not downloaded.`); render(true);
    });
    else if (what === 'review-noise') {
      if (view !== 'environment') { view = 'environment'; }
      settingsOpen.environment = true; render(true);
      const f = main.querySelector('[data-s="environment"][data-k="sound_power_dba"]'); if (f) { f.scrollIntoView({ block: 'center' }); f.focus({ preventScroll: true }); }
    }
    else if (what === 'new') act(async () => { startPanel = null;
      S = await api('/api/project', { action: 'new', name: $('#np-name').value, into: $('#np-folder').value, lat: $('#np-lat').value, lon: $('#np-lon').value, elevation_m: $('#np-elev').value });
      view = land('data'); lastError = null; render();
    });
    else if (what === 'open') act(async () => {
      S = await api('/api/project', { action: 'open', folder: $('#op-folder').value });
      const r = (S.recent || []).find(x => S.project && x.folder === S.project.folder);
      view = land('home'); startPanel = null; lastError = null; render();      // a project reopens on its overview (doc 47, 2a)
    });
    else if (what === 'open-recent' || what === 'resume') act(async () => {
      S = await api('/api/project', { action: 'open', folder: a.dataset.folder });
      view = land('home'); startPanel = null; lastError = null; render();
    });
    else if (what === 'to-start') { view = 'home'; demoPicker = a.dataset.panel === 'demos'; startPanel = demoPicker ? null : a.dataset.panel; render(); const d = $(demoPicker ? '#demos' : '.start-form'); if (d) d.scrollIntoView({ block: 'nearest' }); }
    else if (what === 'start-panel') {
      startPanel = startPanel === a.dataset.panel ? null : (a.dataset.panel || null); render(true);
      const form = $('.start-form'), first = $(startPanel === 'new' ? '#np-name' : '#op-folder');
      if (form) form.scrollIntoView({ block: 'nearest' });
      if (first) { first.focus({ preventScroll: true }); first.select(); }      // a folder that stands there from before is replaced by what is typed
    }
    else if (what === 'close') act(async () => { S = await api('/api/project', { action: 'close' }); view = 'home'; startPanel = null; lastError = null; SEL = null; render(); });
    else if (what === 'runall') runSteps(ORDER);
    else if (what === 'update-all') updateAll();
    else if (what === 'load-again') location.reload();
    else if (what === 'run-workflow' || what === 'run-workflow-again') {
      const go = buildings => act(() => {
        const W = S.project.workflow, again = what === 'run-workflow-again', todo = again || !W.todo.length ? W.items.filter(i => i.kind === 'calc').map(i => i.key) : W.todo;
        lastError = null;
        return begin(() => api('/api/run', { workflow: W.key, again, buildings }), buildings ? ['buildings', ...todo] : todo.length ? todo : ['data']);
      });
      const places = S.project.workflow.items.some(i => i.key === 'layout');
      if (!(places && homesFirst(go))) go(false);
    }
    else if (what === 'show-file') act(() => showFile(a.dataset.path, a.dataset.kind));
    else if (what === 'gone-later') { S.project.missing.forEach(m => AWAY.add(m.path)); render(true); }
    else if (what === 'homes-then-all') runSteps(['buildings', 'layout', 'environment']);
    else if (what === 'widen') act(async () => { const r = await api('/api/sitemap', { action: 'widen' }); S = r.state || S; toast(`Looking out to ${num(r.saved.widened_to_km, 1)} km from the mast now.`); runSteps([...(stepOf('layout').redo || []), 'layout']); });
    else if (what === 'create-report') { view = 'reports'; menuOpen = null; render(); const g = S.project && S.project.workflow; setTimeout(() => { const r = g && g.report && document.getElementById('rep-' + g.report.key); if (r) r.scrollIntoView({ block: 'nearest' }); }, 60); }
    else if (what === 'open-points') { const c = $('#still-open'); if (c) c.scrollIntoView({ block: 'start', behavior: 'smooth' }); }
    else if (what === 'halt') act(async () => {
      if (!job || job.stopping) return;
      job.stopping = true; SM.cancelAsked = true; freshStops();
      if (job.starting) return;                       // begin() passes it on with the answer
      try { await api('/api/stop', {}); } catch (e) { if (job) { job.stopping = false; freshStops(); } throw e; }
    });
    else if (what === 'adopt-turbine') act(async () => { S = await api('/api/turbine', {}); toast('The turbine is in the library on this computer too.'); render(true); });
    else if (what === 'fill-hours') act(async () => {
      const on = !!a.dataset.fill; a.disabled = true; a.textContent = 'Working ...';
      try { S = await api('/api/hours', { fill: on }); toast(on ? 'Filled from the long-term reference, and marked as filled. There is a typical year now.' : 'The filled hours are out again.'); }
      finally { render(true); }
    });
    else if (what === 'read-whole') { const k = a.closest('[data-brief]').dataset.brief; READ[k] = !READ[k]; render(true); }
    else if (what === 'fold-work') { UI.work = !UI.work; keepUI(); render(true); }
    else if (what === 'left-seen') act(async () => { await api('/api/left', {}); S.left = []; render(true); });
    else if (what === 'reveal') act(() => api('/api/reveal', { path: a.dataset.path }));
    else if (what === 'detach') act(async () => { S = await api('/api/settings', { section: 'layout', values: { [a.dataset.kind + '_file']: '' } }); render(true); });
  });

  // the guided workflow: choose it, tick what is in your own, or move on to another one. Nothing is run and nothing goes out of date.
  document.addEventListener('change', e => {
    const el = e.target;
    if (el.id === 'gw-pick') act(async () => { S = await api('/api/workflow', { workflow: el.value }); render(true); });
    else if (el.dataset && el.dataset.own !== undefined) act(async () => {
      const steps = [...document.querySelectorAll('[data-own]:checked')].map(x => x.dataset.own);
      S = await api('/api/workflow', { workflow: 'own', steps }); render(true);
    });
  });
  document.addEventListener('click', e => {
    const b = e.target.closest && e.target.closest('[data-wf]');
    if (b) act(async () => { S = await api('/api/workflow', { workflow: b.dataset.wf }); UI.right = true; UI.tab = 'guide'; keepUI(); render(true); });
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && menuOpen) { const was = menuOpen; menuOpen = null; renderMenu(); renderTop(); const b = topbar.querySelector(`[data-top="${was}"]`); if (b) b.focus(); return; }
    if (e.key === 'Escape' && behindOpen) { behindOpen = false; renderFoot(); const b = $('#foot [data-behind]'); if (b) b.focus(); return; }
    if (e.key === 'Escape' && noticeOpen) { noticeOpen = false; renderFoot(); const b = $('#foot [data-notice]'); if (b) b.focus(); return; }
    const selEl = (e.key === 'Enter' || e.key === ' ') && e.target.closest && e.target.closest('[data-sel]');
    if (selEl && e.target === selEl) { e.preventDefault(); const [k, ...id] = selEl.dataset.sel.split(':'); select(k, id.join(':'), selEl.tagName === 'TR' ? 'table' : 'chart'); }
  });
  main.addEventListener('keydown', e => {
    if (e.key !== 'Enter') return;
    if (/^at-\w+$/.test(e.target.id || '')) e.target.blur();                 // leaving the field takes the file in
    if (e.target.id === 'op-folder') $('[data-act="open"]').click();
    if (/^np-/.test(e.target.id) && e.target.tagName === 'INPUT') $('[data-act="new"]').click();
  });

  main.addEventListener('change', e => {
    const el = e.target;
    if (el.closest('.sitemap')) return;          // the map's own controls (map.js)
    if (el.dataset.tp && view.startsWith('tool:')) { EMPTIED[el.type !== 'checkbox' && !el.value.trim() ? 'add' : 'delete'](emptied(view.slice(5), el.dataset.tp)); (toolValues[view.slice(5)] = toolValues[view.slice(5)] || {})[el.dataset.tp] = el.type === 'checkbox' ? el.checked : el.value.trim(); if ($('#tool-places') || ($('#sitemap') && !(toolResult && toolResult.tool === view.slice(5)))) loadToolMap(); }
    if (el.id === 'watch-on' || el.id === 'watch-min' || el.id === 'watch-stale') {
      act(async () => {
        try { S = await api('/api/watch', { on: $('#watch-on').checked, minutes: $('#watch-min').value, stale_hours: $('#watch-stale').value }); }
        finally { render(true); }
        if ($('#watch-on') && $('#watch-on').checked) toast('Daily intake is on: the folder is being watched.');
      });
      return;
    }
    if (el.dataset.basec) { BASE.change(el.dataset.basec, el); return; }
    const at = /^at-(\w+)$/.exec(el.id || '');
    if (at) { if (el.value.trim()) act(async () => { S = await api('/api/attach', { kind: at[1], path: el.value.trim() }); render(true); }); return; }      // a path that was typed, not picked
    if (el.dataset.blbuf) {
      act(async () => { S = await api('/api/baseline', { action: 'buffer', key: el.dataset.blbuf, value: el.value.trim() }); render(true); });
      return;
    }
    if (el.dataset.ch) {
      const channels = {};
      main.querySelectorAll('.chrow').forEach(row => {
        const port = row.querySelector('[data-ch="port"]').value.trim().toUpperCase();
        const h = row.querySelector('[data-ch="height"]').value, o = row.querySelector('[data-ch="offset"]').value;
        if (port && (h !== '' || o !== '')) channels[port] = { height_m: h === '' ? null : Number(h), direction_offset_deg: o === '' ? null : Number(o) };
      });
      saveSettings('data', { channels }, true);
      return;
    }
    if (el.dataset.ck) {
      const rows = [...main.querySelectorAll('.clkrow')].map(row => {
        const g = k => row.querySelector(`[data-ck="${k}"]`).value.trim();
        return { from: g('from'), to: g('to'), minutes: g('minutes'), program: g('program'), note: g('note') };
      });
      const state = r => (!r.from && !r.to) ? 'empty' : (r.from && r.to && r.minutes !== '') ? 'full' : 'part';
      if (rows.some(r => state(r) === 'part')) return;            // a period half written in: wait for the rest
      saveSettings('data', { clock_corrections: rows.filter(r => state(r) === 'full').map(r => ({ ...r, minutes: Number(r.minutes) })) }, true);
      return;
    }
    if (el.dataset.laySet) { laySet = el.value; render(true); return; }
    if (el.id === 'side-base') { SIDE.base = el.value; askSide(); return; }
    if (el.id && el.id.startsWith('ly-')) return;
    if (el.dataset.sun) {
      const parts = el.value.split(/[,;\s]+/).filter(x => x !== '').map(Number);
      if (parts.some(x => !isFinite(x) || x < 0 || x > 1) || ![0, 1, 12].includes(parts.length)) { toast('The sunshine share is one value from 0 to 1, or twelve of them, January first.', true); return; }
      saveSettings('environment', { sunshine_share: parts.length === 0 ? null : parts.length === 1 ? parts[0] : parts }, true);
      return;
    }
    if (el.dataset.mode !== undefined) {
      const rows = [...main.querySelectorAll('[data-mode]')].reduce((acc, x) => { (acc[x.dataset.mode] = acc[x.dataset.mode] || {})[x.dataset.mk] = x.value; return acc; }, {});
      const modes = Object.values(rows).filter(r => r.sound_power_dba !== '' && r.energy_pct !== '').map((r, i) => ({ name: r.name || `Mode ${i + 1}`, sound_power_dba: Number(r.sound_power_dba), energy_pct: Number(r.energy_pct) }));
      const part = Object.values(rows).some(r => (r.sound_power_dba !== '') !== (r.energy_pct !== ''));
      if (!part) saveSettings('environment', { noise_modes: modes }, true);
      return;
    }
    if (el.dataset.loss !== undefined) {
      delete (DRAFT[view] || {})['#' + el.id];       // sent now: when it is refused or undone, the field shows what is stored
      const losses = (S.project.layout.losses || []).map((x, i) => i === Number(el.dataset.loss) ? { ...x, pct: el.value === '' ? 0 : Number(el.value) } : x);
      saveSettings('layout', { losses }, true);
      return;
    }
    if (!el.dataset.s) return;
    let v = el.type === 'checkbox' ? el.checked : el.value;
    if (el.dataset.t === 'num') v = el.value === '' ? null : Number(el.value);
    const values = setPath({}, el.dataset.k, v);
    if (el.dataset.s === 'layout' && el.dataset.k === 'turbine') {
      const t = S.app.turbines.find(x => x.key === v);
      if (t) Object.assign(values, { rated_kw: t.rated_kw, rotor_m: t.rotor_m, hub_m: t.hub_m });
    }
    saveSettings(el.dataset.s, values, !!el.dataset.rerender);
  });

  document.addEventListener('input', e => {
    if (e.target.closest && e.target.closest('.sitemap')) return;       // the map's own controls (map.js)
    const t = e.target;
    if (t.dataset && t.dataset.tp && view.startsWith('tool:')) { (toolValues[view.slice(5)] = toolValues[view.slice(5)] || {})[t.dataset.tp] = t.type === 'checkbox' ? t.checked : t.value.trim(); return; }
    if (main.contains(t) && t.type !== 'checkbox' && t.type !== 'radio' && t.type !== 'range' && t.id !== 'tool-q') { const k = draftKey(t); if (k) (DRAFT[view] = DRAFT[view] || {})[k] = t.value; }
    if (e.target.id !== 'tool-q') return;
    toolQuery = e.target.value; const at = e.target.selectionStart;
    renderMain(true); const box = $('#tool-q'); if (box) { box.focus(); box.setSelectionRange(at, at); }
  });
  // the line between two panels can be dragged; the widths are kept for the next start
  document.addEventListener('pointerdown', e => {
    const sp = e.target.closest && e.target.closest('.split');
    if (!sp) return;
    e.preventDefault(); sp.classList.add('drag');
    const left = sp.dataset.split === 'left', box = shell.getBoundingClientRect();
    const move = ev => { const w = Math.round(Math.max(200, Math.min(420, left ? ev.clientX - box.left : box.right - ev.clientX))); if (left) UI.lw = w; else UI.rw = w; applyUI(); };
    const up = () => { sp.classList.remove('drag'); document.removeEventListener('pointermove', move); document.removeEventListener('pointerup', up); keepUI(); if (SM.m) SM.m.resized(); };
    document.addEventListener('pointermove', move); document.addEventListener('pointerup', up);
  });
  // tooltips: hover and keyboard focus show the same thing
  function showTip(el, x, y) {
    tip.innerHTML = el.dataset.tip;      // built by this file from escaped values
    tip.hidden = false;
    const w = tip.offsetWidth, h = tip.offsetHeight;
    tip.style.left = Math.max(8, Math.min(window.innerWidth - w - 8, x + 14)) + 'px';
    tip.style.top = Math.max(8, Math.min(window.innerHeight - h - 8, y - h - 12)) + 'px';
  }
  document.addEventListener('mousemove', e => { const el = e.target.closest && e.target.closest('[data-tip]'); if (el) showTip(el, e.clientX, e.clientY); else tip.hidden = true; });
  document.addEventListener('focusin', e => { const el = e.target.closest && e.target.closest('[data-tip]'); if (el) { const b = el.getBoundingClientRect(); showTip(el, b.left + b.width / 2, b.top + 8); } });
  document.addEventListener('focusout', () => { tip.hidden = true; });

  // a project run from QGIS or the command line while this window is open: the window takes the file as it now is
  let reloadedSeen = null;
  // A look in the background. What was asked before a change and answered after it is old news: it is dropped (null), and the next look asks again.
  async function glance() { const was = S, r = await api('/api/state'); return S === was && !job ? r : null; }
  async function freshen() {
    if (job || !S || !S.project || document.hidden) return;
    if (document.activeElement && ['INPUT', 'SELECT', 'TEXTAREA'].includes(document.activeElement.tagName)) return;
    try {
      const r = await glance();
      if (!r) return;
      const at = (r.app || {}).reloaded_at;
      S = r;
      if (at && at !== reloadedSeen) { reloadedSeen = at; OV.data = null; smAgain(); render(true); toast('This project was changed by another program (a run from QGIS or the command line). The window now shows it as it is.'); }
    } catch (e) { /* the next look tries again */ }
  }
  // While another program holds the project file, the program asks for it again with every look (server.refresh_from_disk): look until it is free.
  setInterval(async () => {
    if (job || !S || !S.project || !S.project.held) return;
    try {
      const r = await glance();
      if (!r) return;
      S = r;
      if (!S.project || !S.project.held) { const c = $('#held'); if (c) c.remove(); toast('The project file is free again: everything is saved.'); }
    } catch (e) { /* the next look tries again */ }
  }, 3000);
  window.addEventListener('focus', freshen);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) freshen(); });
  setInterval(freshen, 15000);

  // keep the daily-intake status fresh while idle
  setInterval(async () => {
    if (job || !S || !S.project || document.hidden || !(S.project.intake || {}).watching) return;
    if (document.activeElement && ['INPUT', 'SELECT'].includes(document.activeElement.tagName)) return;
    try { const r = await glance(); if (r) { S = r; render(true); } } catch (e) { /* the next tick tries again */ }
  }, 30000);

  // Started from the Start menu, the application stops a few seconds after its last window is closed: tell it.
  // (A reload says goodbye too, and is back before the application has stopped.)
  window.addEventListener('pagehide', () => {
    try { navigator.sendBeacon('/api/bye', new Blob([JSON.stringify({ token: TOKEN, page: PAGE })], { type: 'application/json' })); } catch (e) { /* nothing to tell */ }
  });

  if (DARK_Q && DARK_Q.addEventListener) DARK_Q.addEventListener('change', () => { if (UI.theme === 'auto' && S) render(true); });
  window.addEventListener('resize', () => { fitTop(); if (menuOpen) placeMenu(); });

  // ---------- start ----------
  whoIsThere();
  (async () => {
    try { S = await api('/api/state'); } catch (e) { main.innerHTML = `<p class="loading">${esc(e.message)}</p>`; return; }
    reloadedSeen = (S.app || {}).reloaded_at || null;
    if (S.job) { job = S.job; logLines = []; poll(); }       // first: whatever happens to the drawing of a page, the window follows the run
    render();
    try { if (Date.now() - Number(sessionStorage.getItem('bw-anew')) < 15000) toast('Bohemian Wind was started again. This window shows the copy that runs now.'); } catch (e) { /* the page may keep nothing */ }
    try { if (!TB) { TB = await api('/api/tools'); if (view.startsWith('tool:') || view.startsWith('mod:')) render(true); } } catch (e) { /* a tool's page asks again when it is opened */ }
    loadMore();
  })();
})();
