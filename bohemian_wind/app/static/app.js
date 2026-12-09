/* Bohemian Wind: the interface. Plain JavaScript, no libraries.
   One step per screen: where the step stands and its run button stay in view at the top, the settings are folded
   into one line once the step has run, and what it found fills the page. */
(() => {
  'use strict';

  const TOKEN = document.querySelector('meta[name="bw-token"]').content;
  const PAGE = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : String(Math.random()).slice(2) + Date.now();   // this window
  const $ = (s, el = document) => el.querySelector(s);
  const main = $('#main'), rail = $('#rail'), tip = $('#tip');

  let S = null;            // state from the application
  let view = 'home';       // 'home' or a step key
  let job = null;          // the run in progress
  let logLines = [];
  let lastError = null;    // {step, message, log}

  const STEP = {
    data: { n: 1, title: 'Mast data', verb: 'Check the mast data', short: 'Quality checks and statistics', photo: 'mast.jpg',
      why: 'Reads the logger files, flags the records that cannot be trusted and describes the wind that was measured.',
      empty: ['No data checked yet', 'Choose the folder that holds the logger files, then check the mast data.'] },
    longterm: { n: 2, title: 'Long-term correction', verb: 'Correct to the long term', short: 'Scale to 20 years', photo: 'land.jpg',
      why: 'Sets the measured months against 20 years of reference data, so a windy or a calm campaign is put in proportion.',
      empty: ['Not corrected yet', 'Without this step the measured period is used as it is.'] },
    map: { n: 3, title: 'Wind map', verb: 'Draw the wind map', short: 'Wind across the site', photo: 'hero.jpg',
      why: 'Carries the wind from the mast across the terrain around it.',
      empty: ['No wind map yet', 'The terrain is downloaded once for the area around the mast, then the wind is computed over it.'] },
    layout: { n: 4, title: 'Layout and energy', verb: 'Place turbines and estimate energy', short: 'Constraints, turbines, P50 and P90', photo: 'hero.jpg',
      why: 'Applies your exclusion zones and buffers, places turbines where the wind is best, and estimates wakes, losses and yearly energy.',
      empty: ['No layout yet', 'Add your exclusion zones and homes if you have them, choose a turbine size and a number, then place the turbines.'] },
    environment: { n: 5, title: 'Noise and shadow flicker', verb: 'Check noise and shadow flicker', short: 'Screening at homes', photo: 'land.jpg',
      why: 'Screens every home for turbine noise and for worst-case shadow flicker, against the limits you set.',
      empty: ['Not screened yet', 'This step needs a layout and the homes round the site: get the buildings from open data in step 4, or give a file of your own.'] },
    pack: { n: 6, title: 'Permitting pack', verb: 'Build the permitting pack', short: 'Tables, maps and GIS files', photo: 'mast.jpg',
      why: 'Collects coordinates, maps and tables into one folder to start the conversation with authorities and consultants.',
      empty: ['No pack built yet', 'The pack holds turbine coordinates with tip heights, GIS files, the constraint record, the screening tables and a summary page.'] },
  };
  const ORDER = ['data', 'longterm', 'map', 'layout', 'environment', 'pack'];
  // fetching the buildings for step 4 runs like a step and shows on that step's page, but is not one of the six
  STEP.buildings = { n: 4, title: 'Buildings from open data', verb: 'Get buildings', short: '', photo: 'hero.jpg', why: '', empty: ['', ''] };
  const pageOf = k => k === 'buildings' ? 'layout' : k;

  const ICON = {
    check: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="8" cy="8" r="6.5"/><path d="M5 8.2l2 2 4-4.2"/></svg>',
    warn: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 2l6.5 11.5h-13z"/><path d="M8 6.5v3.2M8 11.6v.1"/></svg>',
    cross: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="8" cy="8" r="6.5"/><path d="M5.7 5.7l4.6 4.6M10.3 5.7l-4.6 4.6"/></svg>',
    ring: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="8" cy="8" r="6.5"/></svg>',
    cups: '<svg class="cups" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="16" cy="16" r="2.2" fill="currentColor" stroke="none"/><path d="M16 16V6.5M16 16l8.2 4.8M16 16l-8.2 4.8"/><circle cx="16" cy="4.6" r="2.8"/><circle cx="26.2" cy="22" r="2.8"/><circle cx="5.8" cy="22" r="2.8"/></svg>',
  };

  // ---------- small helpers ----------
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const ok = v => v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v));
  const num = (v, d = 1) => ok(v) ? Number(v).toLocaleString('en-GB', { minimumFractionDigits: d, maximumFractionDigits: d }) : '–';
  const get = (o, path) => path.split('.').reduce((a, k) => (a == null ? a : a[k]), o);
  let laySet = null;
  const setPath = (o, path, v) => { const ks = path.split('.'); let a = o; ks.slice(0, -1).forEach(k => { a = a[k] = a[k] || {}; }); a[ks[ks.length - 1]] = v; return o; };
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const day = s => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(s || '')); return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}` : '–'; };
  const when = s => { const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}:\d{2})/.exec(String(s || '')); return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]}, ${m[4]}` : ''; };
  const monthName = s => { const m = /^(\d{4})-(\d{2})/.exec(String(s)); return m ? `${MONTHS[Number(m[2]) - 1]} ${m[1]}` : String(s); };
  const fileUrl = (rel, v) => '/files/' + TOKEN + '/' + String(rel).split('/').map(encodeURIComponent).join('/') + (v ? '?v=' + encodeURIComponent(v) : '');
  const stepOf = key => S.project.steps.find(s => s.key === key);
  const compass = deg => ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW'][Math.round(((deg % 360) + 360) % 360 / 22.5) % 16];

  async function api(path, body) {
    const opt = { headers: { 'X-BW-Token': TOKEN, 'X-BW-Page': PAGE } };
    if (body !== undefined) { opt.method = 'POST'; opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    let r;
    try { r = await fetch(path, opt); } catch (e) { throw new Error('Bohemian Wind is not running. Start it again, then reload this page.'); }
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || `The request failed (${r.status}).`);
    return data;
  }

  function toast(msg, bad) {
    const d = document.createElement('div');
    if (bad) d.className = 'bad';
    d.textContent = msg;
    $('#toast').appendChild(d);
    setTimeout(() => d.remove(), bad ? 11000 : 5500);
  }

  // ---------- building blocks ----------
  const tile = (k, v, s, lead) => `<div class="tile${lead ? ' lead' : ''}"><div class="k">${k}</div><div class="v">${v}</div>${s ? `<div class="s">${s}</div>` : ''}</div>`;
  const card = (title, body, cls = '') => `<section class="card ${cls}">${title ? `<h2>${title}</h2>` : ''}${body}</section>`;
  const list = (items, cls = '') => `<ul class="plain ${cls}">${items.map(x => `<li>${esc(x)}</li>`).join('')}</ul>`;
  const state = (kind, text) => `<span class="state ${kind}">${kind === 'ok' ? ICON.check : kind === 'over' ? ICON.cross : ICON.warn}${esc(text)}</span>`;

  function table(head, rows, numeric = []) {
    const th = head.map((h, i) => `<th${numeric.includes(i) ? ' class="num"' : ''}>${h}</th>`).join('');
    const tr = rows.map(r => '<tr>' + r.map((c, i) => `<td${numeric.includes(i) ? ' class="num"' : ''}>${c}</td>`).join('') + '</tr>').join('');
    return `<div class="tw"><table><thead><tr>${th}</tr></thead><tbody>${tr}</tbody></table></div>`;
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
    const body = o.pick ? `<div class="with-btn">${input}<button class="btn" type="button" data-pick="${o.pick}" data-for="${id}" data-title="${esc(o.title || label)}">Browse</button></div>` : input;
    return `<div class="field"><label for="${id}">${label}</label>${body}${o.help ? `<small>${o.help}</small>` : ''}</div>`;
  }
  function fSelect(section, key, label, options, o = {}) {
    const v = get(S.project[section], key), id = 'f' + (++uid);
    return `<div class="field"><label for="${id}">${label}</label><select id="${id}" data-s="${section}" data-k="${key}"${o.rerender ? ' data-rerender="1"' : ''}>${options.map(([val, text]) => `<option value="${esc(val)}"${String(val) === String(v) ? ' selected' : ''}>${esc(text)}</option>`).join('')}</select>${o.help ? `<small>${o.help}</small>` : ''}</div>`;
  }

  function layoutsCard() {
    const LY = S.project.layouts || { kept: [], sets: [], compare: null }, L = S.project.layout;
    const lay = stepOf('layout'), done = lay && lay.status === 'done';
    const used = LY.sets.find(x => x.in_use);
    const opt = (list, sel) => list.map(x => `<option value="${esc(x.key || x.name)}"${(x.key || x.name) === sel ? ' selected' : ''}>${esc(x.name)}</option>`).join('');
    const drafts = LY.sets;
    const rows = LY.kept.map(k => [`${esc(k.name)}${k.screened ? '' : ' <small>(kept without step 5)</small>'}<br><button class="btn" type="button" data-lay="use" data-name="${esc(k.name)}">Use its positions</button>`, num(k.turbines, 0), num(k.p50_gwh, 1)]);
    const c = LY.compare;
    const cmp = c ? `<div class="compare"><p class="note"><strong>${esc(c.headline)}</strong></p>
        ${(c.warnings || []).map(w => `<p class="note">${ICON.warn}${esc(w)}</p>`).join('')}
        ${table(['', esc(c.a), esc(c.b), 'Change', 'Change, %'], Object.entries(c.rows).map(([k, r]) => [esc(k), num(r.a, 2), num(r.b, 2), r.change == null ? '–' : (r.change > 0 ? '+' : '') + num(r.change, 2), r.change_pct == null ? '–' : (r.change_pct > 0 ? '+' : '') + num(r.change_pct, 2)]), [1, 2, 3, 4])}
        ${table(['Turbine', 'Moved, m', `Wake loss, %: ${esc(c.a)}`, esc(c.b), `Net, MWh: ${esc(c.a)}`, esc(c.b), 'Change, MWh'], c.turbines.map(t => [esc(t.id), t.in !== 'both' ? esc(t.in) : (t.moved ? num(t.moved_m, 0) : '–'), num(t.wake_loss_pct.a, 2), num(t.wake_loss_pct.b, 2), num(t.p50_mwh.a, 0), num(t.p50_mwh.b, 0), t.p50_mwh.change == null ? '–' : (t.p50_mwh.change > 0 ? '+' : '') + num(t.p50_mwh.change, 0)]), [1, 2, 3, 4, 5, 6])}
        <div class="links" style="margin-top:12px">${(c.files || []).map(f => `<a class="btn" href="${fileUrl(f)}">${f.endsWith('.csv') ? 'Download the table' : 'Download the one-page comparison'}</a>`).join('')}</div></div>` : '';
    return card('Alternative layouts', `<p class="hint">Keep the layout you have, copy it, move turbines, run steps 4 and 5 again and set the two side by side. The earlier layout stays as it was.</p>
      ${used ? `<p class="note">Step 4 now takes the positions of <strong>${esc(used.name)}</strong> as given. <button class="btn" type="button" data-lay="design">Let step 4 place the turbines again</button></p>` : ''}
      <div class="field"><label for="ly-name">Name</label><div class="with-btn"><input id="ly-name" type="text" placeholder="Layout A" spellcheck="false" autocomplete="off"><button class="btn" type="button" data-lay="save"${done ? '' : ' disabled'}>Keep this layout</button></div>
        <small>${done ? 'Keeps the positions and the results of steps 4 and 5 as they stand now.' : 'Run step 4 first: there is no up-to-date layout to keep.'}</small></div>
      ${LY.kept.length ? table(['Kept layout', 'Turbines', 'Net P50, GWh'], rows, [1, 2]) : ''}
      ${drafts.length ? `<details class="more"${drafts.some(x => !x.kept) ? ' open' : ''}><summary>Copy a layout and move turbines</summary>
        <div class="row2"><div class="field"><label for="ly-from">Copy</label><select id="ly-from">${opt(drafts)}</select></div>
          <div class="field"><label for="ly-new">as</label><div class="with-btn"><input id="ly-new" type="text" placeholder="Layout B" spellcheck="false" autocomplete="off"><button class="btn" type="button" data-lay="duplicate">Copy</button></div></div></div>
        <div class="row2"><div class="field"><label for="ly-set">Move a turbine of</label><select id="ly-set" data-lay-set="1">${opt(drafts, laySet)}</select></div>
          <div class="field"><label for="ly-turbine">Turbine</label><select id="ly-turbine">${((drafts.find(x => x.key === laySet) || drafts[0]).turbines).map(t => `<option>${esc(t)}</option>`).join('')}</select></div></div>
        <div class="row2"><div class="field"><label for="ly-east">To the east, m</label><input id="ly-east" type="number" step="any" placeholder="0"><small>Negative is to the west.</small></div>
          <div class="field"><label for="ly-north">To the north, m</label><input id="ly-north" type="number" step="any" placeholder="0"><small>Negative is to the south.</small></div></div>
        <div class="links"><button class="btn" type="button" data-lay="move">Move it</button><button class="btn" type="button" data-lay="use-set">Use these positions in step 4</button></div>
        <small>The positions are a GeoJSON file of points in the project's layouts folder: a GIS program can move them too.</small></details>` : ''}
      ${LY.kept.length >= 2 ? `<div class="row2"><div class="field"><label for="ly-a">Compare</label><select id="ly-a">${opt(LY.kept, LY.kept[0].name)}</select></div>
          <div class="field"><label for="ly-b">with</label><select id="ly-b">${opt(LY.kept, LY.kept[LY.kept.length - 1].name)}</select></div></div>
        <div class="links"><button class="btn" type="button" data-lay="compare">Compare the two</button></div>` : ''}
      ${cmp}`);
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
    return card('Quiet operating modes <small>optional</small>', `<p class="hint">Enter the turbine's quiet modes as its manufacturer gives them. Step 5 then finds which turbines to run quieter so that every home is within the noise level, and what that costs in energy. Nothing entered here leaves your computer.</p>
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

  // ---------- rail ----------
  function renderRail() {
    const p = S.project, working = !!(job && job.status === 'running');
    let h = `<a class="brand" href="#" data-go="home"><picture><source media="(prefers-color-scheme: dark)" srcset="/static/img/bohemian-logo-white.png"><img src="/static/img/bohemian-logo.png" alt="Bohemian Renewables"></picture><span>Bohemian Wind ${esc(S.app.version)}</span></a>`;
    h += `<div class="mast${working ? ' busy' : ''}">${ICON.cups}<ol>`;
    h += `<li class="${view === 'home' ? 'current ' : ''}${p ? 'done' : 'ready'}"><button type="button" data-go="home"><span class="node"></span><span class="label"><b>Overview</b><small>${p ? 'Where the project stands' : 'Start here'}</small></span></button></li>`;
    ORDER.forEach(key => {
      const m = STEP[key], st = p ? stepOf(key) : { status: 'blocked' };
      const running = working && job.current === key;
      h += `<li class="${view === key ? 'current ' : ''}${running ? 'running' : st.status}"><button type="button" data-go="${key}"${p ? '' : ' aria-disabled="true"'}><span class="node"></span><span class="label"><b>${m.n}. ${m.title}</b><small>${m.short}</small></span></button></li>`;
    });
    h += '</ol></div>';
    if (p) h += `<div class="project"><b title="${esc(p.name)}">${esc(p.name)}</b><small title="${esc(p.folder)}">${esc(p.folder.length > 34 ? '…' + p.folder.slice(-33) : p.folder)}</small><div class="proj-acts"><button class="btn quiet" type="button" data-go="${(stepOf('layout') || {}).status === 'done' || (stepOf('layout') || {}).status === 'stale' ? 'layout' : 'map'}" title="The site map: the layout over the wind map, or the wind map">Site map</button><button class="btn quiet" type="button" data-act="close">Switch project</button></div></div>`;
    rail.innerHTML = h;
  }

  function renderFoot() {
    $('#foot').innerHTML = `<b>Not for financing decisions</b><span>${esc(S.app.notice)}</span>`;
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
  const viewName = v => v === 'home' ? 'Overview' : `${STEP[v].n}. ${STEP[v].title}`;
  function startPanelHtml() {
    if (startPanel === 'new') return '<div class="start-form">' + card('Create project', `
        <div class="field"><label for="np-name">Project name</label><input id="np-name" type="text" placeholder="For example: Example Hill" autocomplete="off"></div>
        <div class="field"><label for="np-folder">Save in</label><div class="with-btn"><input id="np-folder" type="text" spellcheck="false" placeholder="${esc(S.app.projects_home)}" title="${esc(S.app.projects_home)}"><button class="btn" type="button" data-pick="folder" data-for="np-folder" data-title="Folder for the new project">Browse</button></div><small>Leave empty to save it in your Bohemian Wind projects folder.</small></div>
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
  const startButtons = demoToo => `<button class="btn" type="button" data-act="start-panel" data-panel="new" aria-expanded="${startPanel === 'new'}">Create project</button>
      <button class="btn" type="button" data-act="start-panel" data-panel="open" aria-expanded="${startPanel === 'open'}">Open project</button>
      ${demoToo ? '<button class="btn quiet" type="button" data-act="demo">Try the demo project</button>' : ''}`;
  function viewStart() {
    const R = S.recent || [];
    if (!R.length) return `<div class="hero"><img src="/static/img/hero.jpg" alt=""><div class="in"><h1>From mast data to a permitting pack</h1>
      <p>Free wind-project software that runs on your own laptop, offline: check a mast, carry its wind to the long term, map it over the site, place turbines, screen the homes and build a pack for the authorities.</p>
      <div class="acts"><button class="btn primary" type="button" data-act="demo">Try the demo project</button>${startButtons(false)}</div>
      <p class="demo-line">The demo is an invented site, ready in a minute: find five faults planted in its mast data, see the wind map, then move three turbines and compare. No data or internet needed.</p></div></div>
      <div class="page">${startPanelHtml()}<p class="photo-credit">Field photograph supplied by Bohemian Renewables.</p></div>`;
    const last = R[0], others = R.slice(1);
    const pic = last.preview ? `<img src="/preview/${TOKEN}/0?v=${encodeURIComponent(last.opened || '')}" alt="Map of ${esc(last.name)}">` : '<img src="/static/img/hero.jpg" alt="">';
    return `<div class="page start-page">
      <section class="resume${last.preview ? ' has-map' : ''}"><div class="resume-pic">${pic}</div>
        <div class="resume-in"><p class="when">${last.opened ? 'Last opened ' + esc(opened(last.opened)) : 'Last opened'}</p>
          <h1 title="${esc(last.name)}">${esc(last.name)}</h1>
          <p class="path" title="${esc(last.folder)}">${esc(shortPath(last.folder, 46))}</p>
          <p class="where">${last.steps_done} of 6 steps done. Opens at ${esc(viewName(last.last_view))}.</p>
          <button class="btn primary" type="button" data-act="resume" data-folder="${esc(last.folder)}" data-view="${esc(last.last_view)}">Resume project</button></div></section>
      <div class="start-acts">${startButtons(true)}</div>
      ${startPanelHtml()}
      ${others.length ? `<h2 class="start-h">Other recent projects</h2><div class="recent">${others.map(r => `<button type="button" data-act="open-recent" data-folder="${esc(r.folder)}" data-view="${esc(r.last_view)}"><b>${esc(r.name)}</b><small title="${esc(r.folder)}">${esc(shortPath(r.folder, 90))}</small><span class="meta">${r.steps_done} of 6 steps${r.opened ? ', opened ' + esc(opened(r.opened)) : ''}</span></button>`).join('')}</div>` : ''}
      ${last.preview ? '' : '<p class="photo-credit">Field photograph supplied by Bohemian Renewables.</p>'}
      </div>`;
  }

  // ---------- overview ----------
  function sumLine(key, r) {
    if (!r) return STEP[key].short;
    if (key === 'data') return `${num(r.mean_ws, 2)} m/s at ${num(r.top_height_m, 0)} m, ${num(r.recovery_pct, 1)} % valid, ${day(r.period[0])} to ${day(r.period[1])}`;
    if (key === 'longterm') return `Factor ${num(r.factor, 3)}: long-term mean ${num(r.long_term, 2)} m/s at ${num(r.height_m, 0)} m`;
    if (key === 'map') return `${num(r.min_ws, 1)} to ${num(r.max_ws, 1)} m/s at ${num(r.height_m, 0)} m over ${num(r.area_km2, 0)} km²`;
    if (key === 'layout') return `${r.n_placed} turbines, ${num(r.capacity_mw, 1)} MW, P50 ${num(r.p50_gwh, 0)} GWh a year`;
    if (key === 'environment') return `${num(r.noise.over_limit, 0)} of ${num(r.noise.n_receptors, 0)} homes over the noise level, ${num(r.flicker.over_limit, 0)} over a flicker limit`;
    return `${r.files.length + 1} files in ${r.folder}`;
  }

  function workingPanel() {
    const cur = job.current || job.steps[Math.min(job.done.length, job.steps.length - 1)];
    const many = job.steps.length > 1 ? ` (step ${Math.min(job.done.length + 1, job.steps.length)} of ${job.steps.length} in this run)` : '';
    return `<section class="card"><div class="working">${ICON.cups}<div><h2 id="w-title">Working: ${esc(STEP[cur].title.toLowerCase())}${many}</h2>
      <p class="note">${S.project && S.project.map.engine === 'cfd' && ['map', 'layout', 'environment', 'pack'].includes(cur) ? 'A CFD run takes from an hour to several. You can close this window: the run goes on, and starting Bohemian Wind again brings you back to it.' : 'This can take from a few seconds to a few minutes.'} You can look at the other steps meanwhile.</p>
      ${S.project && S.project.map.engine === 'cfd' && cur === 'map' ? '<button class="btn" type="button" data-act="halt">Stop the CFD run</button>' : ''}
      <div class="logbox" id="w-log">${logLines.slice(-60).map(l => `<div>${esc(l)}</div>`).join('')}</div></div></div></section>`;
  }

  function errorPanel() {
    return `<section class="card alert"><h2>${ICON.cross}${esc(STEP[lastError.step].title)} did not finish</h2><p class="note">${esc(lastError.message)}</p>
      ${lastError.log.length ? `<details class="more"><summary>Show the working log</summary><div class="logbox" style="font-size:13px;color:var(--ink-2);display:grid;gap:3px">${lastError.log.map(l => `<div style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(l)}</div>`).join('')}</div></details>` : ''}</section>`;
  }

  function viewHome() {
    const p = S.project, d = stepOf('data').result;
    const pos = ok(p.site.lat) && ok(p.site.lon) ? `${num(p.site.lat, 4)}, ${num(p.site.lon, 4)}` : d && ok(d.lat) ? `${num(d.lat, 4)}, ${num(d.lon, 4)}` : 'position not set yet';
    const done = p.steps.filter(s => s.status === 'done').length;
    const running = job && job.status === 'running';
    let h = `<div class="hero"><img src="/static/img/hero.jpg" alt=""><div class="in"><h1>${esc(p.name)}</h1>
      <p>Mast at ${esc(pos)}. ${done} of 6 steps done${p.steps.some(s => s.status === 'stale') ? ', some out of date' : ''}.</p>
      <div class="acts"><button class="btn primary" type="button" data-act="runall"${running ? ' disabled' : ''}>Run all six steps</button>
      <button class="btn" type="button" data-act="reveal" data-path="">Open the project folder</button></div></div></div><div class="page">`;
    if (running) h += workingPanel() + '<div style="height:18px"></div>';
    else if (lastError) h += errorPanel() + '<div style="height:18px"></div>';
    if (p.demo) {
      const doneAll = ['data', 'longterm', 'map', 'layout', 'environment'].every(k => (stepOf(k) || {}).status === 'done');
      const kept = ((p.layouts || {}).kept || []).length;
      h += card('Start here: ten minutes with the demo', `<p class="note">This is the demo project. Every number in it is invented: the mast records, the terrain, the reference, the homes and the zones. No result says anything about a real site. It runs without the internet.</p>
        <ol class="steps">
          <li><strong>${doneAll ? '✓ ' : ''}Run all six steps</strong> with the button above. It takes a few minutes.</li>
          <li><strong>Find the planted faults.</strong> Open <a href="#" data-go="data">1. Mast data</a>: five faults were put into the records: three days with no records, a vane stuck for 30 hours, a cup dead for 20 hours, an impossible gust and an impossible standard deviation. The checks should name each with its dates.</li>
          <li><strong>Look at the wind map and the layout.</strong> <a href="#" data-go="map">3. Wind map</a> shows where the wind is; <a href="#" data-go="layout">4. Layout and energy</a> places ten turbines and gives the energy with its uncertainty.</li>
          <li><strong>Change the layout and see what it costs.</strong> In step 4, under Alternative layouts, the layout is kept as “Baseline” and a copy, “Try a change”, has three turbines moved. Use its positions, run steps 4 and 5, keep the result and compare the two${kept >= 2 ? ' (you have kept ' + kept + ' layouts)' : ''}.</li>
          <li><strong>Open a report.</strong> Each step writes Word reports; the buttons are under the results of step 4.</li>
        </ol>`) + '<div style="height:18px"></div>';
    }
    h += '<div class="ladder">' + ORDER.map(key => {
      const st = stepOf(key), m = STEP[key];
      return `<button type="button" class="${st.status}" data-go="${key}"><span class="n">${st.status === 'done' ? '✓' : m.n}</span><span><b>${m.title}</b><span class="sum">${esc(sumLine(key, st.result))}</span></span>${pill(st)}</button>`;
    }).join('') + '</div>';
    h += '<p class="photo-credit">Field photographs supplied by Bohemian Renewables.</p></div>';
    return h;
  }

  // ---------- inputs per step ----------
  const INPUTS = {
    data() {
      return card('What to check', fText('data', 'folder', 'Folder with the logger files', { pick: 'folder', help: 'One mast per folder. NRG SymphoniePRO (.rld or .txt), NRG Symphonie text exports (.txt from Symphonie Data Retriever), Campbell TOA5 (.dat), a Nomad2 export or a WindPRO time series export. ZIP, RAR, 7z and tar archives of these files are opened as they are: nothing needs unpacking first.' })
        + fText('name', 'name', 'Name on the report')
        + `<details class="more"${ok(S.project.site.lat) || ok(S.project.site.elevation_m) || Number(S.project.data.direction_offset_deg) || ok(S.project.data.shear_alpha) ? ' open' : ''}><summary>Mast position, elevation, vane and shear</summary>
           <div class="row2">${fNum('site', 'lat', 'Latitude', { placeholder: 'from the logger' })}${fNum('site', 'lon', 'Longitude', { placeholder: 'from the logger' })}</div>
           ${fNum('site', 'elevation_m', 'Ground elevation, m', { placeholder: 'from the logger', help: 'Fill these in only to replace what the logger files say, or when they say nothing.' })}
           <div class="row2">${fNum('data', 'direction_offset_deg', 'Vane correction, degrees', { min: -360, max: 360 })}${fNum('data', 'shear_alpha', 'Shear exponent to use', { min: -0.2, max: 0.8, placeholder: 'measured' })}</div>
           <p class="hint">The vane correction is added to every wind direction from the wind map onwards, for a vane mounted off north. Leave the shear exponent empty to use the measured one.</p></details>`
        + channelsEditor() + clockEditor());
    },
    longterm() {
      const src = S.project.longterm.source;
      return card('Reference data', `<div class="choice" role="radiogroup" aria-label="Where the reference comes from">
          <label><input type="radio" name="lt-src" value="power" data-s="longterm" data-k="source" data-rerender="1"${src !== 'file' ? ' checked' : ''}><span><b>Download from NASA POWER</b><br><small style="color:var(--muted)">MERRA-2 wind speed at 50 m for the mast's position. Needs the internet.</small></span></label>
          <label><input type="radio" name="lt-src" value="file" data-s="longterm" data-k="source" data-rerender="1"${src === 'file' ? ' checked' : ''}><span><b>Use files I already have</b><br><small style="color:var(--muted)">NASA POWER point files in JSON.</small></span></label></div>
          ${src === 'file' ? fText('longterm', 'monthly_file', 'Monthly file', { pick: 'file' }) + fText('longterm', 'daily_file', 'Daily file for the current year', { pick: 'file', help: 'Optional.' }) : ''}
          ${fText('longterm', 'second_file', 'Second reference, to set beside the first', { pick: 'file', help: 'Optional. A point time series of another reanalysis as CSV, for example the ERA5 hourly time series of the Copernicus Climate Data Store with the 100 m wind components (its zip is read as it comes). The step then shows both long-term means, and the uncertainty uses how far apart they are.', rerender: true })}
          ${S.project.longterm.second_file ? fSelect('longterm', 'carry', 'Reference carried forward', [['best', 'The one that follows the mast more closely'], ['first', 'Always the first'], ['second', 'Always the second (the file)']]) : ''}
          ${fNum('longterm', 'min_r2', 'Least monthly r² for a reference to correct the mast', { min: 0, max: 1, step: 0.05, placeholder: '0.8', help: 'Below this, the reference\'s long-term factor is shown but not applied, and the measured mean of monthly means stands for the long term.' })}`);
    },
    map() {
      const m = S.project.map;
      return card('How to map the wind', fSelect('map', 'engine', 'Method', S.app.engines.map(e => [e.key, e.name]), { rerender: true })
        + (m.engine === 'atlas' ? fText('map', 'gwa_dir', 'Folder with the Global Wind Atlas files', { pick: 'folder', help: 'GeoTIFF wind speed layers for the area, from globalwindatlas.info.' }) : '')
        + (m.engine === 'cfd' ? fSelect('map', 'cfd_resolution', 'CFD cells over the map', (S.app.cfd.resolutions || []).map(r => [r.key, `${r.key[0].toUpperCase() + r.key.slice(1)}: ${num(r.cell_m, 0)} m`]),
            { help: S.app.cfd.available ? 'On a 16-thread laptop a quick run over 8 km each way takes about 2 to 3½ hours for 12 wind directions; standard about four times as long, fine about sixteen. The log gives the estimate for this computer when the run starts, and where it is every five minutes. The run is kept: changing the height or the turbines does not repeat it. Steady RANS with OpenFOAM, a screening model: a lender will still want an independent flow study.' : 'OpenFOAM was not found on this computer. The Windows setup program installs it with Bohemian Wind; on Linux install the openfoam package.' }) : '')
        + `<div class="row2">${fNum('map', 'height_m', 'Height above ground, m', { min: 10, max: 300 })}${fNum('map', 'half_km', 'Distance from the mast, km', { min: 2, max: 30, help: 'Each way.' })}</div>
           <details class="more"><summary>Grid and roughness</summary><div class="row2">${fNum('map', 'res_m', 'Cell size, m', { min: 30, max: 500, help: '50 for narrow ridges, 100 for open ground.' })}${fNum('map', 'z0_m', 'Roughness length, m', { min: 0.0002, max: 2, help: '0.03 grass, 0.05 farmland, 0.3 bush.' })}</div></details>`);
    },
    layout() {
      const L = S.project.layout, custom = !S.app.turbines.some(t => t.key === L.turbine);
      const opts = S.app.turbines.map(t => [t.key, t.key]).concat([['custom', 'Another size']]);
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
          ? `${num(BL ? BL.features : 0, 0)} features and ${num(BL ? BL.receptors : 0, 0)} receptors${BL && BL.project_area_km2 ? `; project area ${num(BL.project_area_km2, 1)} km²` : ''}${BL && BL.warnings ? `; ${num(BL.warnings, 0)} warning${BL.warnings === 1 ? '' : 's'} in its check list` : ''}. Each feature keeps its own buffer, the turbines stay a rotor radius inside the project area, and steps 4 and 5 use its receptors.`
          : 'Optional. The project area, the study area round it and every feature of the site, each with its category and buffer, in one file: a zip of shapefiles, a GeoPackage or a KMZ, named like 20260610_CODE_Baseline1_Rev01.zip. It is checked when chosen, and takes the place of the zones, homes and boundary files.',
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
      return card('Turbines', fSelect('layout', 'turbine', 'Turbine size', opts, { rerender: true, help: 'Generic turbines of each size. No manufacturer data is used.' })
          + (custom ? `<div class="row2">${fNum('layout', 'rated_kw', 'Rated power, kW', { min: 500 })}${fNum('layout', 'rotor_m', 'Rotor diameter, m', { min: 40 })}</div>` : '')
          + `<div class="row2">${fNum('layout', 'hub_m', 'Hub height, m', { min: 40, max: 250 })}${fNum('layout', 'n_turbines', 'Number of turbines', { min: 1, max: 150, step: 1 })}</div>`
          + fileRow('positions', 'Turbine positions of your own', L.positions_file ? 'The layout is taken as given: the number of turbines, the spacing and the fine-tuning are not used. Remove the file to have a layout designed.' : 'Optional. One point per turbine, to work out the energy of a layout you already have.'))
        + baselineCard
        + card(withBL ? 'Other constraints' : 'Your constraints', (withBL
            ? `<p class="hint">The site baseline takes the place of the zones, homes and boundary files. Buildings from open data count only beyond its study area.</p>`
            : fileRow('exclusions', 'Exclusion zones, roads and lines', 'Polygons are kept clear; lines get a buffer each side.'))
          + buildingsRow
          + (withBL ? '' : fileRow('receptors', B ? 'Homes of your own, on top' : 'Homes and other receptors', B ? 'One point per home, for example placemarks from Google Earth. Each counts, and stands for a fetched building within 30 m. A point or an outline named "not a home" takes fetched buildings out.' : 'One point per home. Also used for noise and shadow flicker.')
            + fileRow('boundary', 'Site boundary', 'Turbines stay inside it.'))
          + `<details class="more" open><summary>Buffers and limits</summary>
             <div class="row2">${fNum('layout', 'rules.receptor_setback_m', withBL ? 'Setback from fetched buildings, m' : 'Setback from homes, m', { min: 0 })}${withBL ? '' : fNum('layout', 'rules.exclusion_buffer_m', 'Buffer round zones, m', { min: 0 })}</div>
             <div class="row2">${withBL ? '' : fNum('layout', 'rules.line_buffer_m', 'Buffer along lines, m', { min: 0 })}${fNum('layout', 'rules.slope_max_pct', 'Steepest ground, %', { min: 1, max: 60 })}</div>
             <div class="row2">${fNum('layout', 'rules.radius_km', 'Search within, km of mast', { min: 1, max: 30 })}${fNum('layout', 'rules.min_mean_ws', 'Lowest wind speed, m/s', { placeholder: 'no limit', min: 0 })}</div></details>`)
        + card('Cost of energy <small>optional</small>', `<p class="hint">A first figure for comparing layouts, from costs you enter. It is not a financial model: no tax, debt, inflation or grid charges.</p>
            <div class="row2">${fNum('layout', 'costs.capex_per_mw', 'Capital cost, per MW installed', { min: 0, placeholder: 'not entered: no cost of energy' })}${fNum('layout', 'costs.opex_per_mw_year', 'Running cost, per MW and year', { min: 0, placeholder: '0' })}</div>
            <div class="row2">${fNum('layout', 'costs.link_per_m', 'Cables and roads, per metre', { min: 0, placeholder: '0', help: 'Costed along the shortest route linking the turbines.' })}${fText('layout', 'costs.currency', 'Currency', { placeholder: 'USD' })}</div>
            <div class="row2">${fNum('layout', 'costs.years', 'Life, years', { min: 1, max: 60, placeholder: '25' })}${fNum('layout', 'costs.discount_pct', 'Discount rate, %', { min: 0, max: 40, placeholder: '8' })}</div>
            ${fSelect('layout', 'objective', 'Fine-tuning aims at', [['energy', 'Most energy'], ['cost', 'Lowest cost of energy (needs the capital cost)']])}`)
        + card('Spacing, wakes and losses', `<div class="row2">${fNum('layout', 'cross_d', 'Across the wind, rotors', { min: 1.5, max: 15 })}${fNum('layout', 'along_d', 'Along the wind, rotors', { min: 1.5, max: 20 })}</div>
            ${fNum('layout', 'link_m', 'Keep every turbine within, m of another', { placeholder: 'no limit', min: 0, help: 'Keeps the wind farm in one piece for roads and cables.' })}
            ${fSelect('layout', 'wake', 'Wake model', S.app.wake_models.map(w => [w.key, w.name]))}
            <label class="check"><input type="checkbox" data-s="layout" data-k="refine"${L.refine ? ' checked' : ''}><span>Fine-tune positions against wakes (slower)</span></label>
            <details class="more"><summary>Losses other than wakes: ${num(lossSum, 1)} %</summary>${losses.map((x, i) => `<div class="field"><label for="loss${i}">${esc(x.item)}, %</label><input id="loss${i}" type="number" step="any" min="0" max="99" value="${x.pct}" data-loss="${i}"><small>${esc(x.basis)}</small></div>`).join('')}</details>`);
    },
    environment() {
      return card('Limits to screen against', `<div class="row2">${fNum('environment', 'sound_power_dba', 'Sound power per turbine, dB(A)', { min: 85, max: 120 })}${fNum('environment', 'noise_limit_dba', 'Noise level at homes, dB(A)', { min: 20, max: 80 })}</div>
        <div class="row2">${fNum('environment', 'flicker_hours_limit', 'Flicker, hours a year', { min: 0 })}${fNum('environment', 'flicker_minutes_limit', 'Flicker, minutes a day', { min: 0 })}</div>
        ${fNum('environment', 'year', 'Year for the sun positions', { min: 1950, max: 2099, step: 1 })}
        <label class="check"><input type="checkbox" data-s="environment" data-k="terrain_corrections"${S.project.environment.terrain_corrections ? ' checked' : ''}><span>Terrain corrections for noise, after the IOA Good Practice Guide: +3 dB across valleys, −2 dB where the ground hides the blade tips</span></label>
        <p class="hint">Set the limits to what applies at the site. The defaults are common screening values, not a statement of any country's rules.</p>`)
        + expectedCard() + modesCard();
    },
    pack() {
      const env = stepOf('environment');
      return card('What goes in', list(['Turbine coordinates in latitude and longitude and in UTM, with ground elevation and blade tip height', 'The layout as GeoJSON and as KML for Google Earth, and the turbines as a shapefile in UTM',
        'The record of siting rules and the area each removed'].concat(S.project.layout.baseline_file ? ['The site baseline as the layout used it: shapefiles with each buffer, one point per receptor, the exclusion and buffer areas, a KMZ and its check list'] : []).concat([ env.status === 'done' ? 'Noise and shadow flicker tables and maps' : 'Noise and shadow flicker are left out until step 5 is done and up to date',
        'A summary page to print or send'])));
    },
  };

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
  function mapPic(dark, light, at, alt) {
    const d = fileUrl(dark, at), l = light ? fileUrl(light, at) : d;
    return `<a href="${l}" target="_blank" rel="noopener"><picture>${light ? `<source media="(prefers-color-scheme: dark)" srcset="${d}">` : ''}<img class="map" src="${l}" alt="${alt}"></picture></a>`;
  }
  function runBarParts(key, st) {
    const m = STEP[key], running = job && job.status === 'running';
    const now = running ? (job.current || job.steps[0]) : null;
    const blocked = st.status === 'blocked';
    const first = blocked ? [] : (st.redo || []);
    const ns = first.map(k => STEP[k].n);      // the steps' names hold "and" themselves: several are named by number
    const before = first.length === 1 ? `Runs step ${ns[0]} (${esc(STEP[first[0]].title.toLowerCase())}) again first: it is out of date.`
      : first.length ? `Runs steps ${ns.slice(0, -1).join(', ')} and ${ns[ns.length - 1]} again first: they are out of date.` : '';
    let kind, icon, head, detail;
    if (running && pageOf(now) === key) {
      kind = 'busy'; icon = ICON.cups; head = 'Working';
      detail = job.steps.length > 1 ? `Step ${Math.min(job.done.length + 1, job.steps.length)} of ${job.steps.length} in this run. The working log is below.` : 'The working log is below.';
    } else if (running) {
      kind = 'busy'; icon = ICON.cups; head = 'Working on another step';
      detail = `${STEP[now].n}. ${esc(STEP[now].title)}. This step can run once it has finished.`;
    } else if (blocked) {
      kind = 'wait'; icon = ICON.ring; head = 'Waiting for an earlier step';
      detail = `Run first: ${esc(st.needs.join(', ').toLowerCase())}.`;
    } else if (st.status === 'stale') {
      kind = 'stale'; icon = ICON.warn; head = 'Out of date';
      detail = `${esc(st.why || 'Something this step works from changed after it ran.')}${st.result ? ` The results below are from ${esc(when(st.result.at))}.` : ''} ${before}`;
    } else if (st.status === 'done') {
      kind = 'done'; icon = ICON.check; head = 'Up to date';
      detail = `Last run ${esc(when(st.result.at))}.`;
    } else {
      kind = 'new'; icon = ICON.ring; head = 'Not run yet';
      detail = before || (key === 'data' && !S.project.data.folder ? 'Choose the folder with the logger files in the settings below, then check the mast data.' : 'Check the settings, then run the step.');
    }
    const button = `<button class="btn${kind === 'done' ? '' : ' primary'}" type="button" data-run="${key}"${first.length ? ` data-first="${first.join(',')}"` : ''}${blocked || running ? ' disabled' : ''}>${m.verb}</button>`;
    return { kind, text: `${icon}<p><b>${head}</b><span>${detail}</span></p>`, button };
  }
  function runBar(key, st) {
    const b = runBarParts(key, st);
    return `<section class="runbar ${b.kind}" id="runbar" aria-label="Where this step stands"><div class="rb"><div class="rb-text" role="status">${b.text}</div><div class="rb-act">${b.button}</div></div></section>`;
  }

  // The settings of a step fold into one line once it has run: that line says what the results were made with.
  const settingsOpen = {};      // the user's choice, per step, for as long as the window is open
  const fileName = p => String(p || '').split(/[\\/]/).pop();
  function settingsSummary(key) {
    const P = S.project, join = a => a.filter(Boolean).join('; ');
    if (key === 'data') {
      const d = P.data, ch = Object.keys(d.channels || {}).length, ck = (d.clock_corrections || []).length;
      return join([d.folder ? `Logger files in ${shortPath(d.folder, 48)}` : 'No folder chosen yet',
        Number(d.direction_offset_deg) ? `vane turned ${num(d.direction_offset_deg, 0)}°` : '', ok(d.shear_alpha) ? `shear exponent ${num(d.shear_alpha, 2)} entered` : '',
        ch ? `${ch} sensor${ch > 1 ? 's' : ''} corrected` : '', ck ? `${ck} clock correction${ck > 1 ? 's' : ''}` : '', (P.intake || {}).watching ? 'daily intake on' : '']);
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
        L.baseline_file ? 'buffers by feature' : `${num(L.rules.receptor_setback_m, 0)} m from homes`, given.length ? `${given.join(', ')} given` : 'no constraints given', wake,
        ok((L.costs || {}).capex_per_mw) ? 'costs entered' : '']);
    }
    if (key === 'environment') {
      const E = P.environment, modes = (E.noise_modes || []).length;
      const db = v => num(v, Number.isInteger(Number(v)) ? 0 : 1);
      return join([`${db(E.sound_power_dba)} dB(A) a turbine`, `limits ${db(E.noise_limit_dba)} dB(A), ${num(E.flicker_hours_limit, 0)} h a year, ${num(E.flicker_minutes_limit, 0)} min a day`,
        E.sunshine_share != null && E.sunshine_share !== '' ? 'sunshine entered' : '', ok(E.flicker_budget_hours) ? `flicker budget ${num(E.flicker_budget_hours, 0)} h` : '',
        modes ? `${modes} quiet mode${modes > 1 ? 's' : ''}` : '', E.terrain_corrections ? 'IOA terrain corrections' : '']);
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
      const findings = r.findings.filter(f => f !== S.app.disclaimer);
      const flagCols = ['missing', 'conflict', 'maintenance', 'no_signal', 'range', 'inconsistent', 'stuck', 'spike'];
      const used = flagCols.filter(c => (r.flags || []).some(f => f[c] > 0));
      const flags = (r.flags || []).length ? table(['Sensor', 'Valid, %'].concat(used.map(c => c.replace('_', ' '))),
        r.flags.map(f => [esc(f.sensor), num(f['valid_%'], 1)].concat(used.map(c => f[c] ? num(f[c], 0) : ''))), [1].concat(used.map((_, i) => i + 2))) : '';
      const monthly = r.monthly || [];
      return `<div class="tiles">
          ${tile('Mean wind speed', `${num(r.mean_ws, 2)} <small>m/s</small>`, `at ${num(r.top_height_m, 0)} m, all valid records`)}
          ${tile('Valid data', `${num(r.recovery_pct, 1)} <small>%</small>`, `${num(r.records, 0)} records at the top height`)}
          ${tile('Period', `${num(r.months_usable, 0)} <small>months</small>`, `${day(r.period[0])} to ${day(r.period[1])}`)}
          ${tile('Shear exponent', ok(r.shear_alpha) ? num(r.shear_alpha, 3) : '–', esc(r.shear_basis || '') + (ok(S.project.data.shear_alpha) ? `; ${num(S.project.data.shear_alpha, 2)} entered is used` : ''))}
          ${tile('Turbulence at 15 m/s', ok(r.ti15) ? num(r.ti15, 3) : '–', 'representative intensity')}
          ${tile('Air density', ok(r.density) ? `${num(r.density, 3)} <small>kg/m³</small>` : '–', 'from temperature and pressure')}
        </div>
        ${r.shear_warning ? card(`${ICON.warn}Unusual shear`, `<p class="note">${esc(r.shear_warning)}</p>`, 'warnbox') : ''}
        ${card(`Findings <small>${findings.length}</small>`, findings.length ? list(findings, 'findings') : '<p class="note">Nothing to report.</p>')}
        <div class="maps2">
          ${card(`Where the wind comes from <small>${num(r.top_height_m, 0)} m, as logged</small>`, r.no_direction ? '<p class="note">No direction was measured.</p>' : roseChart(r.rose)
            + (Number(S.project.data.direction_offset_deg) ? `<p class="hint">The wind map and the layout turn these directions by ${num(S.project.data.direction_offset_deg, 0)}° (the vane correction).</p>` : '')
            + `<details class="more"><summary>Show the numbers</summary>${table(['From', 'Share of time, %', 'Mean, m/s'], r.rose.map(s => [`${Math.round(s.centre)}° ${compass(s.centre)}`, num(100 * s.freq, 1), num(s.mean, 2)]), [1, 2])}</details>`)}
          ${card('By height', table(['Height, m', 'Mean, m/s', 'Mean of monthly means, m/s', 'Valid, %', 'Weibull A', 'k'],
            r.heights.map(h => [num(h.height_m, 0), num(h.mean_ws, 2), num(h.momm_ws, 2), num(h.recovery_pct, 1), num(h.weibull_A, 2), num(h.weibull_k, 2)]), [0, 1, 2, 3, 4, 5])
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
          ${tile('Long-term factor', num(r.factor, 3), r.factor < 1 ? 'the campaign was windier than usual' : r.factor > 1 ? 'the campaign was calmer than usual' : 'the campaign was typical')}
          ${tile('Monthly correlation', `r = ${num(r.r, 2)}`, 'mast against reference')}
          ${tile('Reference years', `${r.lt_years[0]} to ${r.lt_years[1]}`, 'the long-term period')}
        </div>
        ${(r.cautions || []).length ? card(`${ICON.warn}${r.indicative ? 'Indicative only' : 'Check before relying on this'}`, list(r.cautions), 'warnbox') : ''}
        ${card('Mast and reference, month by month', lineChart(rows, [{ name: `Mast, ${num(r.height_m, 0)} m`, colour: 'var(--series-1)' }, { name: 'Reference, 50 m', colour: 'var(--series-2)' }], 'Monthly mean wind speed, m/s')
          + `<details class="more"><summary>Show the numbers</summary>${table(['Month', 'Mast, m/s', 'Reference, m/s'], r.monthly.map(m => [monthName(m.month), num(m.mast, 2), num(m.reference, 2)]), [1, 2])}</details>`)}
        ${card('How the factor was made', list([`Method: ${r.method}.`, `Reference over the measured months ${num(r.reference_concurrent, 2)} m/s; over ${r.lt_years[0]} to ${r.lt_years[1]} ${num(r.reference_long_term, 2)} m/s.`,
          'One reference and one monthly method. A second reference and a daily or hourly method would test it.'].concat(left.length ? [`Reference months left out because they break the usual mast-to-reference ratio: ${left.join(', ')}.`] : [])
          .concat(r.second ? [`Second reference (${r.second.what}): factor ${num(r.second.factor, 3)}, long-term mean ${num(r.second.long_term, 2)} m/s, ${r.second.difference_pct > 0 ? '+' : ''}${num(r.second.difference_pct, 1)} % from the first (monthly correlation r = ${num(r.second.r, 2)}). The first reference's mean is the one carried forward; the distance between the two sets the reference term of the uncertainty.`] : [])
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
        ${mapPic(r.map, r.map_print, st.result.at, 'Map of mean wind speed around the mast')}
        ${card('What the map rests on', list(r.notes) + (r.credits.length ? `<p class="hint">${r.credits.map(esc).join(' ')}</p>` : ''))}
        ${card('', `<div class="links"><a class="btn" href="${fileUrl(r.map_print)}" target="_blank" rel="noopener">Open the print version</a>${outputLinks(r)}</div>`)}`;
    },
    layout(r, st) {
      const u = r.uncertainty, t = r.turbine;
      const wrap = t => `<span style="white-space:normal">${esc(t)}</span>`;
      const checks = Object.entries(r.wake_checks).map(([k, v]) => [wrap((S.app.wake_models.find(w => w.key === k) || { name: k }).name), num(v.wake_loss_pct, 1), num(v.p50_gwh, 0)]);
      const short = r.n_placed < r.n_requested;
      return `<div class="tiles">
          ${tile('Net energy, P50', `${num(r.p50_gwh, 0)} <small>GWh a year</small>`, `${r.n_placed} × ${esc(t.name.replace('Generic ', ''))}, ${num(r.capacity_mw, 1)} MW`, true)}
          ${tile('Capacity factor', `${num(100 * r.capacity_factor, 1)} <small>%</small>`, `${num(r.full_load_hours, 0)} full-load hours`)}
          ${tile('Wake loss', `${num(r.wake_loss_pct, 1)} <small>%</small>`, esc(r.wake_model === 'niayifar' ? 'Gaussian wake model' : r.wake_model === 'jensen075' ? 'Jensen wake model' : 'TurbOPark wake model'))}
          ${tile('Other losses', `${num(r.other_loss_pct, 1)} <small>%</small>`, 'availability, electrical, performance')}
          ${tile('P90, 10-year average', `${num(u.p90_10_year, 0)} <small>GWh</small>`, `P75 ${num(u.p75_10_year, 0)} GWh`)}
          ${tile('P90, any one year', `${num(u.p90_1_year, 0)} <small>GWh</small>`, `uncertainty ${num(u.sigma_pct['1_year'], 1)} % of energy`)}
          ${tile('Gross energy', `${num(r.gross_gwh, 0)} <small>GWh a year</small>`, 'before wakes and losses')}
          ${r.cost && r.cost.cost_of_energy_per_mwh ? tile('Cost of energy, first figure', `${num(r.cost.cost_of_energy_per_mwh, 1)} <small>${esc(r.cost.currency)} per MWh</small>`, `${num(r.cost.link_m / 1000, 1)} km of cables and roads; not a financial model`) : ''}
          ${tile('Wind at the turbines', `${num(r.mean_free_ws, 2)} <small>m/s</small>`, `mean at ${num(t.hub_m, 0)} m; mast ${num(r.mast_mean_ws, 2)} m/s`)}
        </div>
        ${(r.warnings || []).length ? card(`${ICON.warn}Check before relying on this`, list(r.warnings), 'warnbox') : ''}
        ${short ? card(`${ICON.warn}Fewer turbines than asked for`, `<p class="note">${r.n_placed} of ${r.n_requested} fit in the buildable area with this spacing. Loosen a buffer, widen the search, or ask for fewer.</p>`, 'warnbox') : ''}
        ${mapPic(r.map, r.map_print, st.result.at, 'Map of the turbine layout over the wind map, with the buildable area')}
        ${card(`Buildable area <small>${num(r.constraints.buildable_km2, 1)} km² left</small>`, table(['Rule', 'Removed, km²', 'Left, km²'], r.constraints.steps.map(s => [esc(s.rule), num(s.removed_km2, 2), num(s.left_km2, 2)]), [1, 2]))}
        ${card('Turbines', table(['', 'Latitude', 'Longitude', 'Ground, m', 'From mast, km', 'Wind, m/s', 'Wake, %', 'Net, MWh/yr', 'CF, %', 'Uncertainty, %'],
          r.positions.map(p => [esc(p.id), num(p.lat, 5), num(p.lon, 5), num(p.ground_elev_m, 0), num(p.dist_mast_km, 1), num(p.free_ws, 2), num(p.wake_loss_pct, 1), num(p.p50_mwh, 0), num(100 * p.capacity_factor, 1), p.sigma_energy_pct == null ? '' : num(p.sigma_energy_pct, 1)]), [1, 2, 3, 4, 5, 6, 7, 8, 9])
          + ((r.beyond_radius || []).length ? `<p class="note" style="margin-top:12px">${r.beyond_radius.length} position${r.beyond_radius.length > 1 ? 's' : ''} of your file ${r.beyond_radius.length > 1 ? 'lie' : 'lies'} more than ${num(r.rules.radius_km, 0)} km from the mast and ${r.beyond_radius.length > 1 ? 'are' : 'is'} left out: ${r.beyond_radius.slice(0, 12).map(b => esc(b.name)).join(', ')}${r.beyond_radius.length > 12 ? ' and others' : ''}.</p>` : '')
          + `<div class="links" style="margin-top:12px"><a class="btn" href="${fileUrl(r.csv)}">Download the coordinates</a><a class="btn" href="${fileUrl(r.map_print)}" target="_blank" rel="noopener">Open the print map</a>${outputLinks(r)}</div>`)}
        <div class="maps2">
          ${card('How sure is it', table(['Source of uncertainty', 'On energy, %'], Object.entries(u.terms_energy_pct).map(([k, v]) => [`<span style="white-space:normal">${esc(k)}</span>`, num(v, 1)]).concat([['Year-to-year wind, one year', num(u.iav_speed_pct * u.energy_per_speed, 1)]]), [1])
            + `<p class="hint">Combined: ${num(u.sigma_pct.long_term, 1)} % for the long-term average. One per cent more wind gives ${num(u.energy_per_speed, 2)} % more energy here.</p>`
            + (u.by_position ? `<p class="hint">Carrying the mast's wind to the turbines depends on where each stands: ${num(u.by_position.rule.base_pct, 0)} % next to the mast, ${num(u.by_position.rule.per_km_pct, 0)} % more per km away, ${num(u.by_position.rule.per_50m_height_pct, 0)} % per 50 m of ground height above or below the mast, and a quarter of the speed-up the wind map gives the position. Here from ${num(u.by_position.horizontal_range_pct_ws[0], 1)} to ${num(u.by_position.horizontal_range_pct_ws[1], 1)} % of the wind speed, ${num(u.by_position.horizontal_pct_ws, 1)} % weighted by energy. Hub at ${num(u.by_position.hub_m, 0)} m, top anemometer at ${num(u.by_position.top_m, 0)} m: ${num(u.by_position.rule.vertical_base_pct, 0)} % plus ${num(u.by_position.rule.vertical_per_10m_pct, 1)} % per 10 m above it${u.by_position.profile_clean === false ? ', the steeper rate for a profile that is not clean' : ''}.${u.by_position.turbines_complex ? ` ${u.by_position.turbines_complex} turbine${u.by_position.turbines_complex > 1 ? 's stand' : ' stands'} in complex terrain (more than ${num(u.by_position.rule.complex_share_pct, 0)} % of the ground within ${num(u.by_position.rule.steep_radius_m / 1000, 1)} km of it or of the mast steeper than ${num(u.by_position.rule.steep_limit_pct, 0)} %): ${u.by_position.turbines_complex > 1 ? 'their figures are' : 'its figure is'} multiplied by ${num(u.by_position.rule.complex_factor, 0)}.` : ''}${u.by_position.long_term_basis ? ` Long-term: ${num(u.by_position.long_term_pct_ws, 0)} % of the wind speed, ${esc(u.by_position.long_term_basis)}${u.by_position.reference_pct_ws ? `, and ${num(u.by_position.reference_pct_ws, 0)} % for relying on one reanalysis` : ''}.` : ''} Developer assumptions, not values from a standard.</p>` : ''))}
          ${card('Cross-checks', table(['Wake model', 'Wake loss, %', 'P50, GWh'], [[wrap(r.wake_model_name + ' (used)'), num(r.wake_loss_pct, 1), num(r.p50_gwh, 0)]].concat(checks), [1, 2])
            + `<p class="note" style="margin-top:12px">If no turbine were windier than the mast, P50 would be ${num(r.mast_wind_ceiling.p50_gwh, 0)} GWh (${num(r.mast_wind_ceiling.change_pct, 1)} %). That difference rests on the flow model alone.</p>`
            + (r.refinement.moves.length ? `<p class="note">Fine-tuning moved ${r.refinement.moves.length} turbine${r.refinement.moves.length > 1 ? 's' : ''} for ${num(r.refinement.gain_pct, 2)} % more energy.</p>` : ''))}
        </div>
        ${card('What the estimate rests on', list(r.notes) + `<p class="hint">${esc(r.estimate_note)}</p>`)}`;
    },
    environment(r, st) {
      const nz = r.noise, fl = r.flicker;
      const nRows = nz.receptors.slice(0, 12).map(x => [esc(x.name), num(x.level_dba, 1), num(x.level_plus_uncertainty_dba, 1), esc(x.nearest_turbine), num(x.distance_m, 0),
        x.over_limit ? state('over', 'Over') : x.over_limit_with_uncertainty ? state('near', 'Within, over with allowance') : state('ok', 'Within')]);
      const shown = fl.receptors.filter(x => x.hours_per_year > 0).slice(0, 12);
      const fRows = shown.map(x => [esc(x.name), num(x.hours_per_year, 1), num(x.max_minutes_per_day, 0), x.days_with_flicker, esc(x.turbines.join(', ')), x.over_limit ? state('over', 'Over') : state('ok', 'Within')]);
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
        </div>
        <div class="maps2">
          ${mapPic(r.noise_map, r.noise_map_print, st.result.at, 'Map of turbine noise with the homes')}
          ${mapPic(r.flicker_map, r.flicker_map_print, st.result.at, 'Map of homes within range of shadow flicker')}
        </div>
        ${card(`Noise at homes <small>the ${nRows.length} highest of ${num(nz.n_receptors, 0)}</small>`, table(['Home', 'Level, dB(A)', 'With allowance', 'Nearest turbine', 'Distance, m', `Against ${num(nz.limit_dba, 0)} dB(A)`], nRows, [1, 2, 4])
          + `<div class="links" style="margin-top:12px"><a class="btn" href="${fileUrl(r.noise_csv)}">Download every home</a></div><p class="hint">${esc(nz.method)}.</p>`)}
        ${card(`Shadow flicker at homes <small>${shown.length ? `the ${shown.length} highest of ${fl.with_any_flicker} affected` : 'none affected'}</small>`, (shown.length ? table(['Home', 'Hours a year', 'Longest day, min', 'Days', 'Turbines', 'Against the limits'], fRows, [1, 2, 3]) : '<p class="note">No home is within range.</p>')
          + `<div class="links" style="margin-top:12px"><a class="btn" href="${fileUrl(r.flicker_csv)}">Download every home</a></div><p class="hint">${esc(fl.method)}.</p>`)}
        ${card('Read these as a screening', list(['The flicker figures are the astronomical worst case: the sun always shines, the rotor always turns and faces the sun, and nothing stands in between. Real flicker is a fraction of it.',
          'The noise figures use one sound power level for every turbine and ignore screening by hills and buildings, which errs on the loud side. There is no background noise survey.',
          'A permit needs the studies the authority asks for, with the chosen turbine’s data.']))}`;
    },
    pack(r) {
      return `${card('The pack is ready', `<div class="links"><a class="btn primary" href="${fileUrl(r.index)}" target="_blank" rel="noopener">Open the summary page</a><button class="btn" type="button" data-act="reveal" data-path="${esc(r.folder)}">Open the pack folder</button></div>
          ${r.incomplete ? `<p class="note">${ICON.warn}<strong>Incomplete pack.</strong> The results point to ${r.missing.length} file${r.missing.length === 1 ? '' : 's'} that could not be included: ${r.missing.map(m => `${esc(m.file)} (${esc(m.why)})`).join('; ')}. Do not send it on as it is: run the steps that made them again, then build the pack again.</p>` : ''}
          ${r.with_environment ? '' : `<p class="hint">Noise and shadow flicker are not in this pack: ${r.environment_out_of_date ? 'step 5 was out of date when it was built. Run step 5 again, then build the pack again.' : 'step 5 was not done.'}</p>`}`)}
        ${card(`Files <small>${r.files.length + 1}</small>`, table(['File', 'What it holds'], [[`<a href="${fileUrl(r.index)}" target="_blank" rel="noopener">index.html</a>`, 'Summary page to print or send']].concat(
          r.files.map(f => [`<a href="${fileUrl(f.file)}" target="_blank" rel="noopener">${esc(f.file.split('/').pop())}</a>`, `<span style="white-space:normal">${esc(f.what)}</span>`]))))}
        ${card('Before it goes out', list(['Turbine positions are indicative. Say so when you share them.', 'The pack supports a permit application; it does not replace the studies a permit needs.', 'Check the buffers and limits against the rules that apply at the site.']))}`;
    },
  };

  function baselineResult() {
    const b = S.project.baseline;
    if (!b || !S.project.layout.baseline_file) return '';
    const issues = (b.issues || []).filter(i => i.level === 'warning');
    return card(`Site baseline <small>${esc(b.file)}</small>`,
      `<div class="tiles">${tile('Features', num(b.features, 0))}${tile('Receptors', num(b.receptors, 0), 'one a home or group')}${tile('Project area', b.project_area_km2 == null ? '–' : num(b.project_area_km2, 1) + ' km²')}${tile('Warnings', num(b.warnings, 0), b.errors ? `${num(b.errors, 0)} errors` : 'no errors')}</div>`
      + (issues.length ? `<details class="more"><summary>What the check found</summary>${list(issues.slice(0, 12).map(i => `${i.code}${i.layer ? ' · ' + i.layer : ''}${i.id ? ' · ' + i.id : ''}: ${i.text}`))}${issues.length > 12 ? `<p class="hint">And ${num(issues.length - 12, 0)} more in the check list.</p>` : ''}</details>` : '')
      + `<div class="links"><button class="btn" type="button" data-act="reveal" data-path="constraints/baseline_check.md">Open the check list</button></div>`
      + `<p class="hint">The default buffers are screening values chosen for Bohemian Wind, not any country's rules: replace them with the setbacks that apply at the site.</p>`);
  }

  function buildingsCard() {
    const b = S.project.buildings;
    if (!b) return '';
    const src = b.sources, row = (name, s, n) => [name, s.ok ? num(s.n, 0) : 'not reached', s.ok ? num(n, 0) : '–'];
    const rows = [row('OpenStreetMap', src.osm, b.n_osm), row("Microsoft's footprints", src.microsoft, b.n_added_from_microsoft)];
    return card(`Buildings from open data <small>${num(b.n, 0)} within ${num(b.half_km, 0)} km</small>`,
      table(['Source', 'Buildings it holds', 'Taken into the project'], rows, [1, 2])
      + `<p class="hint">Every OpenStreetMap building is kept. A Microsoft footprint is added when OpenStreetMap has no building within 30 m of it. Fetched ${esc(day(b.fetched))}.</p>`
      + (b.map ? `<a href="${fileUrl(b.map, b.at)}" target="_blank" rel="noopener"><img class="map" style="margin-top:12px" src="${fileUrl(b.map, b.at)}" alt="Map of the buildings by source: OpenStreetMap, Microsoft's footprints only, and your own file"></a>` : '')
      + `<p class="hint">Neither source is a survey: they list buildings of every kind, and the footprints are machine detections. Check against imagery or on site, and put what is missing in a file of your own.</p>`
      + `<p class="hint">${(b.attribution || []).map(esc).join(' ')}</p>`)
      + ((b.warnings || []).length ? card(`${ICON.warn}Where the sources disagree`, list(b.warnings), 'warnbox') : '');
  }

  function resultsFor(key, st) {
    const running = job && job.status === 'running';
    const now = running ? (job.current || job.steps[0]) : null;
    let h = '';
    if (running && (pageOf(now) === key && (job.current || job.steps.length === 1))) return workingPanel();
    if (lastError && pageOf(lastError.step) === key) h += errorPanel();
    else if (lastError && (st.redo || []).includes(lastError.step)) {      // an earlier step, run first for this one, did not finish
      h += `<section class="card alert"><h2>${ICON.cross}${esc(STEP[lastError.step].title)} did not finish</h2><p class="note">${esc(lastError.message)}</p>
        <p class="hint">It is run before this step, so this step was not run. <a href="#" data-go="${lastError.step}">Open step ${STEP[lastError.step].n}</a> for the working log.</p></section>`;
    }
    if (key === 'layout') h += baselineResult() + buildingsCard();
    if (st.result) h += RESULTS[key](st.result, st);      // out of date: the run bar says so and why
    else if (!(lastError && pageOf(lastError.step) === key) && !(key === 'layout' && S.project.buildings)) {
      const m = STEP[key];
      h += `<div class="empty"><img src="/static/img/${m.photo}" alt=""><div><h2>${m.empty[0]}</h2><p>${m.empty[1]}</p></div></div>`;
    }
    if (key === 'layout') h += layoutsCard();
    return h;
  }

  function viewStep(key) {
    const st = stepOf(key), m = STEP[key];
    return `<div class="page step-page"><header><div class="step">Step ${m.n} of 6</div><h1>${m.title}</h1><p>${m.why}</p></header>
      ${runBar(key, st)}${settingsFold(key, st)}
      <div class="results" id="results">${resultsFor(key, st)}</div></div>`;
  }

  function renderMain(keepScroll) {
    const y = window.scrollY;
    uid = 0;
    main.innerHTML = !S.project ? viewStart() : view === 'home' ? viewHome() : viewStep(view);
    if (keepScroll) window.scrollTo(0, y); else window.scrollTo(0, 0);
  }
  let sentView = '';
  function render(keepScroll) {
    renderRail(); renderFoot(); renderMain(keepScroll); document.title = (S.project ? S.project.name + ' – ' : '') + 'Bohemian Wind';
    const here = S.project ? S.project.folder + '|' + view : '';     // remembered, so that the next opening lands here
    if (here && here !== sentView) { sentView = here; api('/api/view', { view }).catch(() => {}); }
  }

  // ---------- runs ----------
  async function runSteps(steps) {
    lastError = null;
    try { job = await api('/api/run', { steps }); } catch (e) { toast(e.message, true); return; }
    logLines = [];
    render(true);
    poll();
  }

  async function poll() {
    if (!job) return;
    let j;
    try { j = await api(`/api/job?id=${job.id}&since=${logLines.length}`); } catch (e) { toast(e.message, true); return; }
    if (j.status === 'gone') { job = null; S = await api('/api/state'); render(true); return; }
    logLines.push(...j.log);
    const moved = j.current !== job.current || j.done.length !== job.done.length;
    job = j;
    if (j.status === 'running') {
      if (moved) { try { S = await api('/api/state'); } catch (e) { /* keep going */ } render(true); }
      else {
        const box = $('#w-log');
        if (box) { box.innerHTML = logLines.slice(-60).map(l => `<div>${esc(l)}</div>`).join(''); box.scrollTop = box.scrollHeight; }
      }
      setTimeout(poll, 600);
      return;
    }
    S = await api('/api/state');
    if (j.status === 'error') {
      const failed = j.steps[j.done.length] || j.steps[0];
      lastError = { step: failed, message: j.error, log: logLines.slice(-14) };
      toast(`${STEP[failed].title} did not finish.`, true);
    } else toast(j.steps.length > 1 ? `All ${j.steps.length} steps finished in ${num(j.seconds, 0)} s.` : `${STEP[j.steps[0]].title} finished.`);
    job = null;
    render(true);
  }

  // ---------- events ----------
  async function act(fn) { try { await fn(); } catch (e) { toast(e.message, true); } }

  // A setting can put this step and the later ones out of date. The fields are left alone, so typing is not
  // interrupted; the status, the run button and the results are drawn again.
  function refreshStatus() {
    renderRail();
    if (!S.project || !STEP[view] || view === 'buildings' || view === 'home') return;
    const st = stepOf(view), bar = $('#runbar'), sum = $('#settings-sum'), res = $('#results');
    if (bar) {      // the status line is updated in place, so that a screen reader announces the change
      const b = runBarParts(view, st);
      bar.className = 'runbar ' + b.kind;
      bar.querySelector('.rb-text').innerHTML = b.text;
      bar.querySelector('.rb-act').innerHTML = b.button;
    }
    if (sum) { const t = settingsSummary(view); sum.textContent = t; sum.title = t; }
    if (res && !(job && job.status === 'running')) res.innerHTML = resultsFor(view, st);
  }

  async function saveSettings(section, values, redraw) {
    try { S = await api('/api/settings', { section, values }); }
    catch (e) { toast(e.message, true); render(true); return; }      // the field shows what is stored again
    if (redraw) render(true); else refreshStatus();
  }

  document.addEventListener('click', e => {
    // the settings fold keeps the user's choice; untouched, it is open until the step has run and folds after
    const fold = e.target.closest('details.settings > summary');
    if (fold) { settingsOpen[fold.parentElement.dataset.fold] = !fold.parentElement.open; return; }
    const go = e.target.closest('[data-go]');
    if (go) {
      e.preventDefault();
      if (go.getAttribute('aria-disabled') === 'true') { toast('Open or create a project first.'); return; }
      view = go.dataset.go; render();
      main.focus({ preventScroll: true });
      return;
    }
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
        else input.dispatchEvent(new Event('change', { bubbles: true }));
      });
      return;
    }
    const ly = e.target.closest('[data-lay]');
    if (ly) {
      const val = id => { const x = $('#' + id); return x ? x.value.trim() : ''; };
      const what = ly.dataset.lay;
      const body = what === 'save' ? { action: 'save', name: val('ly-name') || 'Layout A' }
        : what === 'duplicate' ? { action: 'duplicate', name: val('ly-from'), new: val('ly-new') || 'Layout B' }
        : what === 'move' ? { action: 'move', name: val('ly-set'), turbine: val('ly-turbine'), east: Number(val('ly-east') || 0), north: Number(val('ly-north') || 0) }
        : what === 'use' ? { action: 'use', name: ly.dataset.name }
        : what === 'use-set' ? { action: 'use', name: val('ly-set') }
        : what === 'design' ? { action: 'design' }
        : { action: 'compare', a: val('ly-a'), b: val('ly-b') };
      act(async () => {
        S = await api('/api/layout', body);
        if (what === 'duplicate') laySet = (S.project.layouts.sets.find(x => x.name === body.new || x.key === body.new.replace(/[^A-Za-z0-9_-]+/g, '-')) || {}).key || laySet;
        toast(what === 'save' ? `Kept as ${body.name}.` : what === 'duplicate' ? `Copied as ${body.new}. Move its turbines, then use its positions in step 4.` : what === 'move' ? `${body.turbine} moved. Use these positions in step 4, then run steps 4 and 5.` : what === 'compare' ? 'Compared.' : what === 'design' ? 'Step 4 places the turbines itself again. Run steps 4 and 5.' : 'Step 4 takes these positions as given. Run steps 4 and 5.');
        render(true);
      });
      return;
    }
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
    if (what === 'demo') act(async () => { a.disabled = true; toast('Preparing the demo project.'); S = await api('/api/project', { action: 'demo' }); view = 'home'; lastError = null; render(); });
    else if (what === 'new') act(async () => { startPanel = null;
      S = await api('/api/project', { action: 'new', name: $('#np-name').value, folder: $('#np-folder').value, lat: $('#np-lat').value, lon: $('#np-lon').value, elevation_m: $('#np-elev').value });
      view = 'data'; lastError = null; render();
    });
    else if (what === 'open') act(async () => {
      S = await api('/api/project', { action: 'open', folder: $('#op-folder').value });
      const r = (S.recent || []).find(x => S.project && x.folder === S.project.folder);
      view = r ? r.last_view : 'home'; startPanel = null; lastError = null; render();
    });
    else if (what === 'open-recent' || what === 'resume') act(async () => {
      S = await api('/api/project', { action: 'open', folder: a.dataset.folder });
      view = STEP[a.dataset.view] ? a.dataset.view : 'home'; startPanel = null; lastError = null; render();
    });
    else if (what === 'start-panel') {
      startPanel = startPanel === a.dataset.panel ? null : (a.dataset.panel || null); render(true);
      const form = $('.start-form'), first = $(startPanel === 'new' ? '#np-name' : '#op-folder');
      if (form) form.scrollIntoView({ block: 'nearest' });
      if (first) first.focus({ preventScroll: true });
    }
    else if (what === 'close') act(async () => { S = await api('/api/project', { action: 'close' }); view = 'home'; startPanel = null; lastError = null; render(); });
    else if (what === 'runall') runSteps(ORDER);
    else if (what === 'halt') act(async () => { a.disabled = true; await api('/api/stop', {}); toast('Stopping the CFD run.'); });
    else if (what === 'reveal') act(() => api('/api/reveal', { path: a.dataset.path }));
    else if (what === 'detach') act(async () => { S = await api('/api/settings', { section: 'layout', values: { [a.dataset.kind + '_file']: '' } }); render(true); });
  });

  main.addEventListener('keydown', e => {
    if (e.key !== 'Enter') return;
    const m = /^at-(\w+)$/.exec(e.target.id || '');
    if (m && e.target.value.trim()) act(async () => { S = await api('/api/attach', { kind: m[1], path: e.target.value.trim() }); render(true); });
    if (e.target.id === 'op-folder') $('[data-act="open"]').click();
  });

  main.addEventListener('change', e => {
    const el = e.target;
    if (el.id === 'watch-on' || el.id === 'watch-min' || el.id === 'watch-stale') {
      act(async () => {
        try { S = await api('/api/watch', { on: $('#watch-on').checked, minutes: $('#watch-min').value, stale_hours: $('#watch-stale').value }); }
        finally { render(true); }
        if ($('#watch-on') && $('#watch-on').checked) toast('Daily intake is on: the folder is being watched.');
      });
      return;
    }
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

  // keep the daily-intake status fresh while idle
  setInterval(async () => {
    if (job || !S || !S.project || document.hidden || !(S.project.intake || {}).watching) return;
    if (document.activeElement && ['INPUT', 'SELECT'].includes(document.activeElement.tagName)) return;
    try { S = await api('/api/state'); render(true); } catch (e) { /* the next tick tries again */ }
  }, 30000);

  // Started from the Start menu, the application stops a few seconds after its last window is closed: tell it.
  // (A reload says goodbye too, and is back before the application has stopped.)
  window.addEventListener('pagehide', () => {
    try { navigator.sendBeacon('/api/bye', new Blob([JSON.stringify({ token: TOKEN, page: PAGE })], { type: 'application/json' })); } catch (e) { /* nothing to tell */ }
  });

  // ---------- start ----------
  (async () => {
    try { S = await api('/api/state'); } catch (e) { main.innerHTML = `<p class="loading">${esc(e.message)}</p>`; return; }
    if (S.job) { job = S.job; logLines = []; }
    render();
    if (job) poll();
  })();
})();
