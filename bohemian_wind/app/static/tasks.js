/* The way into the program: the sixteen tasks (tasks.py), on every screen the same.

   The task bar stands under the top bar. It says in which task you are, holds the pages of that task as tabs, and the switch between the levels:
   guided, advanced and the expert toolbox. A task is a door and no step: it opens where you left it, or with its starting method. A level hides
   nothing: what belongs to another level stands under "More", with its name. The menus of the four workspaces, the panel at the left, the
   overview and the first page list the same sixteen tasks. Drawn with the helpers of app.js (kit). */
window.BWTasks = kit => {
  'use strict';
  const { esc, ICON, UI, goOf, shortName, stepState, STATUS_WORD } = kit;
  const S = () => kit.S(), view = () => kit.view(), P = () => S().project;
  const list = () => (S() && S().app.tasks) || [], get = k => list().find(t => t.key === k);
  const LEVELS = [['guided', 'Guided'], ['advanced', 'Advanced'], ['expert', 'Expert toolbox']], RANK = { guided: 0, advanced: 1, expert: 2 };
  const left = {};             // the page each task was left on, for as long as the window is open
  let now = '', moreOpen = false;
  const page = i => goOf(i.key);
  const holds = (t, v) => t.items.some(i => page(i) === v && i.key !== 'still_open') || (t.key === 'reports' && v === 'pack');
  // The task of a page. The site map belongs to every task and the toolbox to none: they leave the task as it was
  function follow() {
    const v = view(), t = list().find(x => holds(x, v));
    if (t) { now = t.key; left[t.key] = v; } else if (!['sitemap', 'toolbox'].includes(v)) now = '';
    return t ? t.key : now;
  }
  const start = t => goOf(P() ? t.first : t.alone);
  const opens = t => P() && left[t.key] && holds(t, left[t.key]) ? left[t.key] : start(t);
  // inside a project a tool that repeats a calculation on files of its own stands under "More"
  const usable = i => P() || i.kind === 'tool', aside = i => !!(P() && i.alone);
  const stateOf = t => ((P() || {}).tasks || {})[t.key] || { state: 'none', text: '', line: '', ran: {} };
  const dotOf = t => kit.running(t.items.map(i => i.key)) ? 'running' : { part: 'ready' }[stateOf(t).state] || stateOf(t).state;
  // where one page of a task stands: a calculation by its state, a tool by whether it has run here
  function dot(i, t) {
    if (!P()) return '';
    const s = i.kind === 'calc' ? stepState(i.key) : kit.running([i.key]) ? 'running' : ((stateOf(t).ran || {})[i.key.slice(5)] || {}).why ? (stateOf(t).ran[i.key.slice(5)].why.length ? 'stale' : 'done') : 'none';
    return s === 'none' || s === 'blocked' ? '' : `<span class="dot ${s}" aria-hidden="true"></span><span class="sr">${esc(STATUS_WORD[s] || '')}</span>`;
  }
  const link = i => i.key === 'still_open' ? 'data-go="home" data-then="still-open"' : `data-go="${esc(page(i))}"`;

  // ---------- the bar ----------
  function bar() {
    const el = document.getElementById('taskbar'), v = view(), p = P();
    const bare = !p && v === 'home';
    document.getElementById('app').classList.toggle('no-bar', bare);
    if (bare) { el.innerHTML = ''; return; }
    const key = follow(), t = get(key), lv = v === 'toolbox' ? 'expert' : UI.level;
    const here = i => page(i) === v && i.key !== 'still_open';
    const tabs = !t ? [] : t.items.filter(i => usable(i) && (here(i) || (RANK[i.level] <= RANK[UI.level] && !aside(i))));
    const where = t ? `<a href="#" class="tk-ws" data-ws="${esc(t.workspace)}">${esc(t.workspace)}</a><span aria-hidden="true">›</span><b title="${esc(t.title)}">${esc(t.short)}</b>`
      : `<b>${v === 'toolbox' ? 'Expert toolbox' : v === 'sitemap' ? 'Site map' : v === 'home' ? 'Overview' : v.startsWith('ws:') ? esc(v.slice(3)) : esc(kit.nameOf(v))}</b>`;
    el.innerHTML = `${p ? `<button type="button" class="tk-list" data-top="left" aria-pressed="${UI.left}" title="${UI.left ? 'Fold the list of tasks away' : 'The sixteen tasks and your scenarios'}" aria-label="List of tasks">${ICON.panelL}</button>` : ''}
      <div class="tk-where">${where}</div>
      <nav class="tk-tabs" aria-label="${t ? esc(t.title) : 'Pages'}">${tabs.map(i => `<button type="button" ${link(i)} data-item="${esc(i.key)}"${here(i) ? ' aria-current="page"' : ''} title="${esc(i.title)}${i.text ? ': ' + esc(i.text) : ''}">${dot(i, t)}<span>${esc(shortName(i))}</span></button>`).join('')}
        ${t ? `<button type="button" class="tk-more" data-task-more aria-haspopup="true" aria-expanded="${moreOpen}">More</button>` : ''}</nav>
      <div class="tk-level seg" role="group" aria-label="How much is shown">${LEVELS.map(([k, n]) => `<button type="button" data-level="${k}" aria-pressed="${lv === k}" title="${esc((S().app.levels || {})[k] || '')}">${n}</button>`).join('')}</div>
      ${p ? `<button type="button" class="tk-map" data-go="${v === 'sitemap' ? esc(back()) : 'sitemap'}" aria-pressed="${v === 'sitemap'}" title="${v === 'sitemap' ? 'Back to the task' : 'Everything that has a place, on the whole window'}">${ICON.map}<span>Site map</span></button>` : ''}`;
    fit(); more();
  }
  const back = () => { const t = get(now); return t ? opens(t) : 'home'; };
  // the tabs that have no room go under "More", from the right; the page that is open always stays
  function fit() {
    const box = document.querySelector('#taskbar .tk-tabs');
    if (!box) return;
    const all = [...box.querySelectorAll('[data-item]')], m = box.querySelector('.tk-more');
    all.forEach(b => { b.hidden = false; });
    const over = () => box.scrollWidth > box.clientWidth + 1;
    for (const b of all.slice().reverse()) { if (!over()) break; if (!b.hasAttribute('aria-current')) b.hidden = true; }
    const t = get(now), rest = t ? t.items.filter(i => usable(i) && !all.some(b => !b.hidden && b.dataset.item === i.key)) : [];
    if (m) m.hidden = !rest.length;
  }
  // what the task holds beside its tabs, by level, and what each does
  function more() {
    const el = document.getElementById('taskmore'), b = document.querySelector('#taskbar .tk-more'), t = get(now);
    if (!b || !t || b.hidden) moreOpen = false;
    el.hidden = !moreOpen;
    if (!moreOpen) { el.innerHTML = ''; return; }
    const shown = new Set([...document.querySelectorAll('#taskbar [data-item]')].filter(x => !x.hidden).map(x => x.dataset.item));
    const rest = t.items.filter(i => usable(i) && !shown.has(i.key));
    const sets = [...LEVELS.map(([k, n]) => [n, rest.filter(i => i.level === k && !aside(i))]), ['With files of your own', rest.filter(aside)]].filter(x => x[1].length);
    el.innerHTML = sets.map(([n, its]) => `<h3>${n}</h3>${its.map(i => `<button class="mi" type="button" ${link(i)}><span><b>${esc(i.title)}</b><small>${esc(i.text || '')}</small></span></button>`).join('')}`).join('');
    const r = b.getBoundingClientRect(), w = Math.min(380, innerWidth - 20);
    el.style.width = w + 'px'; el.style.left = Math.max(10, Math.min(r.left, innerWidth - w - 10)) + 'px';
  }
  const shut = () => { if (moreOpen) { moreOpen = false; more(); const b = document.querySelector('#taskbar .tk-more'); if (b) b.setAttribute('aria-expanded', 'false'); } };
  // true: the click was for the bar
  function click(e) {
    const lv = e.target.closest('[data-level]');
    if (lv) {
      const k = lv.dataset.level;
      if (k === 'expert') { kit.open('toolbox'); return true; }
      UI.level = k; kit.keepUI(); kit.leveled();
      if (view() === 'toolbox') kit.open(P() ? back() : 'home'); else kit.render(true);
      return true;
    }
    if (e.target.closest('[data-task-more]')) { moreOpen = !moreOpen; bar(); if (moreOpen) { const f = document.querySelector('#taskmore .mi'); if (f) f.focus(); } return true; }
    if (jobClick(e)) return true;
    if (moreOpen && (!e.target.closest('#taskmore') || e.target.closest('[data-go]'))) shut();
    return false;
  }
  addEventListener('resize', () => { if (document.querySelector('#taskbar .tk-tabs')) { fit(); more(); } });

  // ---------- the same tasks in the menus, the panel at the left, the overview and on the first page ----------
  const door = (t, cls, inner) => `<button type="button" class="${cls}" data-door="${t.key}" data-go="${esc(opens(t))}"${now === t.key && view() !== 'home' ? ' aria-current="true"' : ''} title="${esc(t.title)}. ${esc(t.why)}">${inner}</button>`;
  // every page of the level is one click away from every other: under its task in the menu of the workspace
  const pagesOf = t => { const its = t.items.filter(i => usable(i) && RANK[i.level] <= RANK[UI.level] && !aside(i)); return its.length < 2 ? '' : `<div class="mpages">${its.map(i => `<button type="button" class="mi mp" ${link(i)} title="${esc(i.title)}${i.text ? ': ' + esc(i.text) : ''}"${page(i) === view() ? ' aria-current="page"' : ''}>${esc(shortName(i))}</button>`).join('')}</div>`; };
  const menu = w => list().filter(t => t.workspace === w).map(t => `<div class="mtask">${door(t, 'mi mt', `${P() ? `<span class="dot ${dotOf(t)}" aria-hidden="true"></span>` : ''}<span><b>${esc(t.title)}</b><small>${esc(P() ? stateOf(t).line || stateOf(t).text : t.why)}</small></span>`)}${pagesOf(t)}</div>`).join('')
    + `<button class="mi mall" type="button" data-ws="${esc(w)}">All of ${esc(w)}<small>${esc(kit.WS_WHY[w])}</small></button>`;
  const rail = () => kit.WSS.map(w => `<h2 class="ex-sec">${w}</h2><div class="ex">${list().filter(t => t.workspace === w).map(t => door(t, 'mod' + (now === t.key ? ' open' : ''), `<span class="dot ${dotOf(t)}" aria-hidden="true"></span><span class="lbl">${esc(t.short)}</span><span class="sr">, ${esc(stateOf(t).text)}</span>`)).join('')}</div>`).join('');
  const board = () => `<div class="modboard taskboard">${kit.WSS.map(w => `<div><h3>${w}</h3>${list().filter(t => t.workspace === w).map(t => door(t, 'mb', `<b>${esc(t.title)}</b><span>${P() ? `<i class="dot ${dotOf(t)}" aria-hidden="true"></i>${esc(stateOf(t).line || stateOf(t).text)}` : esc(t.why)}</span>`)).join('')}</div>`).join('')}</div>`;
  // one workspace: its tasks one under the other, each with all it holds at every level beside it
  const levelWord = i => aside(i) ? 'Own files' : { advanced: 'Advanced', expert: 'Expert' }[i.level] || '';
  const space = w => `<div class="taskrows">${list().filter(t => t.workspace === w).map(t => `<section class="taskrow"><div class="tr-t"><h2>${door(t, 'th', esc(t.title))}</h2><p>${esc(t.why)}</p>${P() ? `<p class="tr-s ${stateOf(t).state}">${esc(stateOf(t).text)}</p>` : ''}</div>
      <ul>${t.items.filter(usable).map(i => `<li><button type="button" ${link(i)} title="${esc(i.text || '')}">${esc(i.title)}</button>${levelWord(i) ? `<small>${levelWord(i)}</small>` : ''}</li>`).join('')}</ul></section>`).join('')}</div>`;

  // ---------- the four jobs of the first page: none needs a project first, and none asks for another step before it ----------
  const JOB = { open: null, given: { wind: 'mast' }, busy: false, trouble: '' };
  const JOB_ICON = { mast: 'measure', noise: 'impact', windmap: 'flow', existing: 'farm' };
  const jobs = () => (S().app.jobs || []);
  function field(k, label, inner, help) { return `<div class="field"><label for="jb-${k}">${label}</label>${inner}${help ? `<small>${help}</small>` : ''}</div>`; }
  const box = (k, o = {}) => `<input id="jb-${k}" data-job="${k}" type="${o.type || 'text'}"${o.type === 'number' ? ' step="any"' : ' spellcheck="false" autocomplete="off"'} value="${esc(JOB.given[k] ?? '')}" placeholder="${esc(o.placeholder || '')}">`;
  const path = (k, kinds, title) => `<div class="with-btn">${box(k)}${kinds.map(([kind, n]) => `<button class="btn" type="button" data-pick="${kind}" data-for="jb-${k}" data-title="${esc(title)}">${n}</button>`).join('')}</div>`;
  function windFields() {
    const w = JOB.given.wind, place = `<div class="row2">${field('lat', 'Latitude', box('lat', { type: 'number' }))}${field('lon', 'Longitude', box('lon', { type: 'number' }))}</div>`;
    return field('wind', 'Where the wind comes from', `<select id="jb-wind" data-job="wind">${[['mast', 'A met mast (logger files)'], ['table', 'A table of sectors'], ['atlas', 'Global Wind Atlas files']].map(([k, n]) => `<option value="${k}"${w === k ? ' selected' : ''}>${n}</option>`).join('')}</select>`)
      + (w === 'mast' ? field('source', 'Logger files', path('source', [['folder', 'Folder'], ['file', 'One file']], 'The logger files of the mast'), 'A folder with the files of one mast, or one file. The place of the mast is read from them where they say it.')
        : w === 'table' ? field('source', 'Table of sectors (CSV)', path('source', [['file', 'Browse']], 'The table of sectors'), 'One row per direction: centre_deg, frequency, and A and k, or mean_ws.') + place
        : field('source', 'Folder with the Global Wind Atlas files', path('source', [['folder', 'Browse']], 'Global Wind Atlas files'), 'GeoTIFF layers of the area. Such a wind was measured by nobody, and the result says so.') + place);
  }
  function jobForm(j) {
    const old = j.key === 'existing', T = (S().app.turbines || []).concat(S().app.reference_turbines || []);
    return `<section class="card jobform" id="jobform" aria-labelledby="job-h"><h2 id="job-h">${esc(j.title)}</h2>
      ${old ? field('positions', 'Turbine positions', path('positions', [['file', 'Browse']], 'Turbine positions'), 'GeoJSON, KML, CSV, Excel, shapefile or GeoPackage, one point for each turbine.')
        + field('turbine', 'Turbine', `<select id="jb-turbine" data-job="turbine">${T.map(t => `<option value="${esc(t.key)}"${(JOB.given.turbine || (T[0] || {}).key) === t.key ? ' selected' : ''}>${esc(t.name || t.key)}</option>`).join('')}</select>`, 'A generic one of its size, or one of your library. Every value can be changed afterwards.') : ''}
      ${windFields()}
      <details class="more"><summary>Name it</summary>${field('name', 'Name', box('name', { placeholder: 'By its date' }))}</details>
      ${JOB.trouble ? `<p class="note warn" role="alert">${esc(JOB.trouble)}</p>` : ''}
      <div class="links"><button class="btn primary" type="button" data-job-go="${j.key}"${JOB.busy ? ' disabled' : ''}>${JOB.busy ? 'Starting ...' : old ? 'Work out wakes and energy' : 'Make the wind map'}</button><button class="btn quiet" type="button" data-job-open="">Cancel</button></div>
      <p class="hint">The program keeps the result in a small project of its own, which can grow into a full one. The terrain of the area is asked for from the internet once.</p></section>`;
  }
  const first = () => { const open = jobs().find(j => j.key === JOB.open);
    return `<div class="taskgrid jobs">${jobs().map(j => `<button type="button" class="task" ${j.opens ? `data-go="${esc(j.opens)}"` : `data-job-open="${j.key}" aria-expanded="${JOB.open === j.key}"`} data-start="${j.key}"><span class="tic">${ICON[JOB_ICON[j.key]]}</span><b>${esc(j.title)}</b><span>${esc(j.text)}</span></button>`).join('')}</div>${open ? jobForm(open) : ''}`; };
  async function jobGo(key) {
    JOB.busy = true; JOB.trouble = ''; kit.render(true);
    try { const r = await kit.api('/api/project', { action: 'job', job: key, given: JOB.given }); JOB.busy = false; JOB.open = null; JOB.given = { wind: 'mast' }; kit.begun(r); }
    catch (e) { JOB.busy = false; JOB.trouble = e.message; kit.render(true); }
  }
  function jobClick(e) {
    const o = e.target.closest('[data-job-open]'), g = e.target.closest('[data-job-go]');
    if (o) { JOB.open = JOB.open === o.dataset.jobOpen ? null : o.dataset.jobOpen || null; JOB.trouble = ''; kit.render(true); const f = document.getElementById('jobform'); if (f) { f.scrollIntoView({ block: 'nearest' }); f.querySelector('input, select').focus({ preventScroll: true }); } return true; }
    if (g) { jobGo(g.dataset.jobGo); return true; }
    return false;
  }
  document.addEventListener('input', e => { const k = e.target.dataset && e.target.dataset.job; if (k) JOB.given[k] = e.target.value; });
  document.addEventListener('change', e => { const k = e.target.dataset && e.target.dataset.job; if (k) { JOB.given[k] = e.target.value; if (k === 'wind') { JOB.given.source = ''; kit.render(true); } } });
  const taskOf = v => list().find(t => holds(t, v));
  return { first, taskOf, bar, fit, menu, rail, board, space, click, shut, get, opens, now: () => now, advanced: () => UI.level === 'advanced' };
};
