/* Environmental and social screening in its seven parts, one page of the program, drawn with the helpers of app.js (kit). This file holds
   the page's frame and its first part, what is there; the other six parts are in parts.js.
   Everything it shows is worked out by the program (environment/baseline_study.py): this file lays it out and sends what the user enters.
   Nothing is asked of the internet here: "Ask OpenStreetMap" starts a run of the program, at the user's request. */
window.BWBaseline = (kit => {
  'use strict';
  const { esc, num, km2, ok, card, tile, state, ICON, day, api, toast, labelChip } = kit;
  const B = { data: null, stamp: '', asking: '', trouble: '', edit: null, say: null, out: null, draw: null, geo: null, layer: null, freed: null, adding: false, feats: null, find: { text: '', status: '', start: 0 }, marks: {}, files: null, record: null, writing: '',
    part: 'there', trial: null, rule: null, typed: null, works: [], settle: null, reword: '', regfiles: null };
  const PAGE = 10;           // features on one page of the list
  const S = () => kit.S(), L_ = () => S().project.layout, busy = () => { const j = kit.job(); return !!(j && j.status === 'running'); };
  // the state of the project the figures belong to: every scenario is checked against the stated distances, so they count too
  const stamp = () => { const p = S().project; return p ? `${p.folder}|${p.map_mark}|${JSON.stringify((p.layouts || {}).sets || [])}` : ''; };
  const low = t => /^[A-Z][a-z]/.test(t) ? t[0].toLowerCase() + t.slice(1) : t;
  const val = id => { const x = document.getElementById(id); return x ? (x.type === 'checkbox' ? x.checked : x.value.trim()) : ''; };
  const far = m => m >= 1000 ? `${num(m / 1000, m % 1000 ? 1 : 0)} km` : `${num(m, 0)} m`;
  const beside = (m, kept) => m !== kept && num(m / 1000, 1) === num(kept / 1000, 1) ? `${num(m, 0)} m` : far(m);       // in metres where the two would read the same
  const n_ = (n, one, many) => `${num(n, 0)} ${n === 1 ? one : many || one + 's'}`;
  // a feature is called by its name, or else by what it is. Where it is and its ID stand under that in small print
  const called = f => f.name || f.label, place = f => [called(f), f.where].filter(Boolean).join(', ');
  const feature = f => `<b>${esc(called(f))}</b><small class="called">${[f.name ? f.label : '', f.where, f.id].filter(Boolean).map(esc).join(' · ')}</small>`;
  const KNOWN = { 'confirmed present': 'ok', 'confirmed absent': 'ok', 'none mapped': 'near', 'known in part': 'near', 'conflicting': 'over', 'unknown': 'near' };
  // a tick only for what somebody has seen or ruled out; what a map shows carries a ring
  const known = (s, sure) => s === 'confirmed present' && !sure ? `<span class="state info">${ICON.ring}Confirmed present</span>` : state(KNOWN[s] || 'near', s[0].toUpperCase() + s.slice(1));
  const opt = (v, t, cur) => `<option value="${esc(v)}"${String(cur ?? '') === String(v) ? ' selected' : ''}>${esc(t)}</option>`;
  const field = (id, label, inner, help) => `<div class="field"><label for="${id}">${label}</label>${inner}${help ? `<small>${help}</small>` : ''}</div>`;
  const input = (id, o = {}) => `<input id="${id}" type="${o.type || 'text'}"${o.min !== undefined ? ` min="${o.min}"` : ''}${o.max !== undefined ? ` max="${o.max}"` : ''}${o.type === 'number' ? ' step="any"' : ' spellcheck="false" autocomplete="off"'} value="${esc(o.value ?? '')}" placeholder="${esc(o.placeholder || '')}"${o.list ? ` list="${o.list}"` : ''}>`;
  const fold = (name, more) => `data-fold="${name}"${more || kit.open(name) ? ' open' : ''}`;
  const cap = t => t ? t[0].toUpperCase() + t.slice(1) : '';
  const pickFile = (id, title, what) => `<div class="with-btn"><input id="${id}" type="text" spellcheck="false" autocomplete="off" placeholder="${esc(what)}"><button class="btn small" type="button" data-pick="file" data-for="${id}" data-title="${esc(title)}">Browse</button></div>`;

  async function load() {
    const at = stamp();
    if (B.asking === at) return;
    B.asking = at;
    const folder = S().project.folder;
    try { const d = await api('/api/study'); if (at === stamp()) { B.data = d; B.folder = folder; B.stamp = at; B.trouble = d.why || ''; B.out = null; B.trial = null; free(); } }
    catch (e) { if (at === stamp()) { B.data = null; B.stamp = at; B.trouble = e.message; } }
    finally { B.asking = ''; }
    if (kit.view() === 'baseline' && at === stamp()) { kit.render(true); if (B.show) { see(document.querySelector(`tr[data-rule="${CSS.escape(B.show)}"]`)); B.show = ''; } }      // the entry just kept, not what stood below the form
  }

  // ---------- the page ----------
  const LISTS = ['ask', 'studies', 'rules', 'stops', 'standards'];      // the parts whose matter is a list
  function view() {
    const fresh = B.stamp === stamp();
    if (!fresh) load();
    const D = B.data && B.folder === S().project.folder ? B.data : null, A = D && D.assessment, E = kit.lastError();      // after a change the last figures stay, dimmed, until the new ones are there
    if (!D && B.folder !== S().project.folder) Object.assign(B, { out: null, draw: null, geo: null, marks: {}, files: null, record: null, edit: null, say: null, trial: null, rule: null, typed: null, works: [], settle: null, reword: '', regfiles: null });
    const parts = A && D.page ? D.page.parts : null, now = parts && (parts.find(p => p.key === B.part) || parts[0]);
    const head = `<header><h1>Environmental and social screening ${labelChip('Experimental')}</h1><p>What is there, what it rules out, who said so and on which paper, and the land that is left.</p></header>`;
    const work = busy() && kit.job().steps.includes('desk') ? kit.workingPanel() : E && E.step === 'desk' ? kit.errorPanel() : '';
    // the map takes the canvas, and the lists of a part stand on it too. A part that is a list opens with it. A drawing is made on the map, and what was open comes back after it
    const at = 'baseline' + (now ? ':' + now.key : ''), first = B.draw ? 'map' : kit.mode(at) || (now && LISTS.includes(now.key) ? 'table' : 'map');
    const page = (column, wide) => kit.stage({ key: at, wide: true, cls: `modpage basepage${now ? ' part-' + now.key : ''}${fresh ? '' : ' late'}`, modes: wide ? ['map', 'table'] : ['map'], mode: first,
      over: B.draw ? `<div class="overline">${drawing(B.draw)}</div>` : '', column: head + column, inside: () => `<div class="canvas-cards mwide">${wide}</div>` });
    if (!D) return page(`${work}${B.trouble && fresh ? card('The baseline could not be read', `<p class="note">${esc(B.trouble)}</p>`, 'warnbox') : `<p class="note" role="status">${ICON.ring}Working out the land ...</p>`}`);
    if (!A) return page(`${work}${B.trouble ? card('The baseline could not be read', `<p class="note">${esc(B.trouble)}</p>`, 'warnbox') : ''}${ways(D, null)}${foot()}`);
    const tabs = `<nav class="bparts" aria-label="The seven parts of this page">${parts.map(p => `<button type="button" data-base="part" data-key="${p.key}"${p.key === now.key ? ' aria-current="page"' : ''}>${esc(p.title)}</button>`).join('')}</nav><p class="partline">${esc(now.text)}${fresh ? '' : ' <span class="latenote" role="status">Working out the land with the change ...</span>'}</p>`;
    const P = now.key === 'there' ? { side: `${costly(A)}${ways(D, A)}`, wide: `${byCategory(D, A)}${openPoints(A)}${homes(D, A)}${tenure(D, A)}${absent(D, A)}` } : PARTS[now.key](D, A);
    return page(`${tabs}${work}${standing(A)}${['there', 'layout'].includes(now.key) ? findings(A) : ''}${now.key === 'there' ? tiles(A) : ''}<div class="mside">${without()}${PARTS.trial()}${P.side}</div>${foot()}`, `${P.wide}${files(D, A)}`);
  }
  const foot = () => '<p class="hint outside"><b>What this is:</b> a screening record prepared by you. It is not an environmental impact assessment, and it does not say that anything the law asks for has been done. The distances are provisional working values: local law comes first.</p>';

  function standing(A) {
    const nm = A.name || {}, when = nm.date ? day(`${nm.date.slice(0, 4)}-${nm.date.slice(4, 6)}-${nm.date.slice(6, 8)}`) : '', v = A.visit;
    const rev = `revision ${nm.rev ?? '?'}${when ? ', ' + when : ''}`;
    if (A.stage === 'desk') return `<p class="basestate">${ICON.warn}<span><b>Desk baseline, ${esc(rev)}: nobody has checked it on the ground.</b> ${A.about && A.about.source ? `Made from ${esc(A.about.source)}${A.about.asked_at && A.about.credit ? ', asked ' + esc(day(A.about.asked_at)) : ''}.` : ''}${A.joined ? ` ${A.about && A.about.source ? 'With' : 'It holds'} ${esc(A.joined)} that the project held already.` : ''}</span></p>`;
    return `<p class="basestate">${ICON.check}<span><b>Field baseline, ${esc(rev)}.</b> ${v ? `${n_(v.confirmed + v.changed + v.new, 'feature')} seen on the ground, ${num(v.not_visited, 0)} not visited, ${num(v.gone, 0)} gone.` : ''}</span></p>`;
  }

  function findings(A) {
    if (!A.findings.length) return '';
    const W = { act: ['over', ICON.cross], look: ['near', ICON.warn], know: ['info', ICON.ring], fine: ['ok', ICON.check] }, T = A.turbines_stand || [];
    return `<section class="card basefind" aria-labelledby="bf-h"><h2 id="bf-h">First to look at</h2><ol>${A.findings.map(f => `<li class="${f.level}" data-finding="${esc(f.key)}"><span class="state ${W[f.level][0]}">${W[f.level][1]}</span><span>${esc(f.text)}</span></li>`).join('')}</ol>${T.length ? `<details class="more" ${fold('base-turbines')}><summary>Turbine by turbine</summary>${kit.table(['Turbine', 'Where it stands'], T.map(t => [esc(t.turbine), `${esc(t.text)}${t.features.length ? `<small class="called">${esc(t.features.join(', '))}</small>` : ''}`]))}</details>` : ''}</section>`;
  }

  function tiles(A) {
    const r = A.receptors;
    return `<div class="tiles basetiles">${tile('Land left', `${num(A.left_km2, 1)} <small>km²</small>`, `${num(A.left_pct, 0)} % of the project area, before slope, wind and the search radius${A.not_known.n ? `. ${esc(A.not_known.text)}` : ''}`)}
      ${tile('No-turbine area', `${num(A.no_turbine_km2, 1)} <small>km²</small>`, 'the features and the distance kept from each')}
      ${tile('No-build area', `${num(A.no_build_km2, 1)} <small>km²</small>`, 'nothing may be built here, not even a road')}
      ${tile('Project area', `${km2(A.area_km2)} <small>km²</small>`, `the rotor is kept ${num(A.rotor_m / 2, 0)} m inside its edge`)}
      ${tile('Homes', r.possible_homes ? `${num(r.homes, 0)} <small>and ${num(r.possible_homes, 0)} possible</small>` : num(r.homes, 0), r.possible_homes ? 'a building is not a home until somebody has looked' : 'said to be homes; one receptor each')}</div>`;
  }

  function costly(A) {
    const c = A.costs_most, f = (A.features_alone || [])[0];
    if (!c) return card('What costs the most', '<p class="note">No constraint takes land that another does not take as well.</p>');
    return card('What costs the most', `<p class="note"><b>${esc(c.label)}</b> ${c.alone_km2 ? `costs ${num(c.alone_km2, 2)} km² that come back when it alone is taken out.` : ''}</p>${f ? `<p class="note" data-costly="${esc(f.id)}">The single feature that costs the most: ${feature(f)}${num(f.alone_km2, 2)} km² come back when it alone is taken out.</p>` : ''}
      <div class="links"><button class="btn small" type="button" data-base="out" data-key="${esc(c.key)}">Take ${esc(low(c.label))} out and see</button>${f ? `<button class="btn quiet small" type="button" data-base="out" data-key="feature:${esc(f.id)}" aria-label="Take out only ${esc(place(f))}">${f.name ? `Only ${esc(f.name)}` : 'Only that one feature'}</button>` : ''}</div>`);
  }

  // one constraint taken out: the land on the map, and the energy when it is asked for
  function without() {
    const o = B.out;
    if (!o) return '';
    const e = o.energy, sign = v => (v > 0 ? '+' : v < 0 ? '−' : '±') + num(Math.abs(v), Math.abs(v) < 10 ? 2 : 1);
    return `<section class="card basewithout" aria-live="polite"><h2>Without: ${esc(low(o.label))}</h2>
      <div class="tiles">${tile('Land it frees', `${num(o.freed_km2, 2)} <small>km²</small>`, `only this one: land left goes from ${num(o.left_km2, 1)} to ${num(o.left_without_km2, 1)} km²${o.by_itself_km2 === undefined ? '' : `. By itself it takes ${num(o.by_itself_km2, 2)} km²${o.by_itself_mw ? `, about ${num(o.by_itself_mw, 0)} MW` : ''}`}`)}
        ${o.busy ? tile('Energy', '<span class="tile-words">Working it out ...</span>', 'the turbines are placed twice, by the same rules')
        : e === undefined ? tile('Energy', '<span class="tile-words">Not worked out yet</span>', 'it takes from a few seconds to a minute')
        : e === null || !e.with || !e.without ? tile('Energy', '<span class="tile-words">Not known</span>', esc(o.why || ''))
        : tile('Only this one', `${sign(e.gwh)} <small>GWh a year</small>`, `${num(e.without.turbines, 0)} turbines: ${num(e.with.gwh, 1)} with it, ${num(e.without.gwh, 1)} without`)}
        ${e && e.by_itself_gwh !== undefined ? tile('By itself', `${num(e.by_itself_gwh, 1)} <small>GWh a year</small>`, `${e.by_itself_pct === null ? '' : `${num(e.by_itself_pct, 1)} % of a layout that no constraint holds, `}${num(e.by_itself_turbines, 0)} turbines fewer`) : ''}
        ${e && e.freed_gwh ? tile('What the freed land could hold', `about ${num(e.freed_gwh, 0)} <small>GWh a year</small>`, `${num(o.freed_mw, 0)} MW at ${num(o.density_mw_km2, 0)} MW per km², a rule of thumb`) : ''}</div>
      <p class="hint">The land that comes free is green on the map. Nothing in the project has changed.${e && e.with ? ' Rough figures, each the difference between two quick layouts without fine-tuning: they say whether a constraint is worth a conversation, not what a layout yields.' : ''}</p>
      <div class="links">${e === undefined && !o.busy ? '<button class="btn small" type="button" data-base="energy">Work out the energy</button>' : ''}<button class="btn quiet small" type="button" data-base="out-close">Put it back</button></div></section>`;
  }

  // ---------- three ways in ----------
  function ways(D, A) {
    const off = busy() ? ' disabled' : '', has = !!A || D.boundary, demo = S().project.demo, km = (D.kept && D.kept.study_km) || (A && A.study_km) || 2, asked = A && A.about && A.about.asked_at;
    const desk = `<div class="way"><h3>${asked ? 'Ask the open map again' : A ? 'Ask the open map as well' : 'Start a desk baseline from open data'}</h3>
      <p class="note">${asked ? 'The features from the map are renewed. What you added and what somebody has seen on the ground stays.' : A ? 'What OpenStreetMap holds round the project area joins what is here already. What you added and what somebody has seen on the ground stays.' : 'Everything OpenStreetMap holds round the project area: buildings, roads, lines, water, protected places and more. Each feature keeps its source and date.'}</p>
      ${field('bs-km', 'Study area, km round the project area', `<div class="with-btn">${input('bs-km', { type: 'number', min: 0.2, max: 20, value: km })}<button class="btn${A ? '' : ' primary'}" type="button" data-base="desk"${has ? off : ' disabled'}>${demo ? 'Ask the invented map' : 'Ask OpenStreetMap'}</button></div>`)}
      <p class="hint">${demo ? 'This is the invented demonstration: an invented map answers, and nothing is sent. In a project of your own the corners of the study area go to a public server of OpenStreetMap.' : has ? 'The corners of the study area are sent to a public server of OpenStreetMap, and nothing else. © OpenStreetMap contributors, ODbL.' : 'First the project area: draw it on the map, or give a boundary file.'}</p></div>`;
    const file = `<div class="way"><h3>Bring a baseline file</h3><p class="note">A zip of shapefiles, a GeoPackage or a KMZ, named like 20260610_CODE_Baseline1A_Rev01.zip. It is checked, copied into the project, and never written to.</p>
      <div class="field"><div class="with-btn"><input id="at-baseline" type="text" spellcheck="false" placeholder="zip, gpkg, kmz" aria-label="Baseline file"><button class="btn" type="button" data-pick="file" data-for="at-baseline" data-attach="baseline" data-title="Site baseline"${off}>Browse</button></div></div></div>`;
    const g = B.geo && B.geo.for === 'area' ? B.geo : null, d = B.draw && B.draw.for === 'area' ? B.draw : null;
    const area = has && !A ? '' : `<div class="way"><h3>${A ? 'Add an outline to the project area' : 'The project area'}</h3><p class="note">${A ? 'Land that joins the project. It makes the next revision.' : 'The land the project can use. Everything else is measured from it.'}</p>
      ${g ? `${field('ba-ring', 'Its corners', `<input id="ba-ring" type="text" spellcheck="false" autocomplete="off" value="${esc(places(g.pts))}">`, 'Latitude, longitude; the next corner after a semicolon.')}
      <div class="links"><button class="btn primary small" type="button" data-base="area-save"${off}>Save the project area</button><button class="btn quiet small" type="button" data-base="draw-cancel">Cancel</button></div>`
      : `<div class="links"><button class="btn small${d ? ' on' : ''}" type="button" data-base="draw" data-kind="area"${off}>Draw it on the map</button></div>`}
      ${A ? '' : `${field('at-boundary', 'Or a boundary file', `<div class="with-btn"><input id="at-boundary" type="text" spellcheck="false" placeholder="GeoJSON, KML, KMZ or shapefile"><button class="btn" type="button" data-pick="file" data-for="at-boundary" data-attach="boundary" data-title="Site boundary"${off}>Browse</button></div>`)}`}</div>`;
    const refused = S().project.baseline_refused, bad = refused && !A ? `<div class="note warnbox" role="alert"><p><b>${esc(refused.file)} was not taken: ${n_(refused.errors, 'error')}.</b></p><ul class="plain">${refused.first.slice(0, 4).map(e => `<li>${esc(e.code)}${e.id ? ' · ' + esc(e.id) : ''}: ${esc(e.text)}</li>`).join('')}</ul></div>` : '';
    if (!A) return `<section class="card baseways"><h2>${has ? 'Three ways to begin' : 'First the project area'}</h2>${bad}${has ? '' : area}${desk}${file}${has ? addForm(D, A) : ''}</section>`;
    return `<details class="card baseways" ${fold('base-add', drawing_('add') || drawing_('area'))}><summary><h2>Add to the baseline</h2></summary>${addForm(D, A)}${desk}${file}${area}</details>`;
  }

  const ASK = 'not known: ask';
  // the land left by the baseline is not yet the land of a layout: beside it stands what is still to be taken off, and what the last layout had
  const leftSays = (A, more) => { const Y = A.layout || {}; return `${more ? more + ', b' : 'B'}efore slope, wind and the search radius${Y.turbines && Y.left_km2 !== null && Y.left_km2 !== undefined ? ` (${num(Y.left_km2, 1)} km² after them, in the ${Y.stale ? 'last' : 'present'} layout)` : ''}${A.not_known.n ? `. ${esc(A.not_known.text)}` : ''}`; };
  const KIND = { point: 'P', line: 'L', polygon: 'A' }, SHAPE = { point: 'Point', line: 'Line', polygon: 'Area' };
  function addForm(D) {
    const g = B.geo && B.geo.for === 'add' ? B.geo : null, d = B.draw && B.draw.for === 'add' ? B.draw : null, off = busy() ? ' disabled' : '';
    const pick = `<div class="links">${['point', 'line', 'polygon'].map(k => `<button class="btn small${(d || g || {}).kind === k ? ' on' : ''}" type="button" data-base="draw" data-kind="${k}"${off}>${SHAPE[k]}</button>`).join('')}</div>`;
    if (!g) return `<div class="way"><h3>Add on the map</h3><p class="note">A point, a line or an area, with what it is and where you know it from. Each addition makes the next revision of the baseline.</p>${pick}</div>`;
    const cats = D.categories.filter(c => c.kinds.includes(KIND[g.kind])), cur = g.category || '', C = cats.find(c => c.key === cur), nest = cur === 'biodiversity';
    const groups = [...new Set(cats.map(c => c.group))];
    return `<div class="way baseadd"><h3>Add on the map</h3>${pick}
      <p class="note">${SHAPE[g.kind]} of ${n_(g.pts.length, 'point')} drawn. <button class="btn quiet small" type="button" data-base="draw-again">Draw it again</button></p>
      ${field('ba-coords', 'Where', `<input id="ba-coords" type="text" spellcheck="false" autocomplete="off" value="${esc(places(g.pts))}">`, 'Latitude, longitude; the next point after a semicolon.')}
      ${field('ba-cat', 'What it is', `<select id="ba-cat" data-basec="add-category">${opt('', 'Choose ...', cur)}${groups.map(q => `<optgroup label="${esc(q)}">${cats.filter(c => c.group === q).map(c => opt(c.key, c.label, cur)).join('')}</optgroup>`).join('')}</select>`, C ? `${esc(C.note || '')}${C.note ? ' ' : ''}${C.default === ASK ? `Distance ${ASK}${C.ask ? ` ${esc(C.ask)}` : ''}. Until somebody has answered, only its own ground is ruled out.` : `Distance kept if you give none: ${esc(C.default)}.`}` : '')}
      <div class="row2">${field('ba-name', 'Name', input('ba-name', { placeholder: 'as people call it' }))}${field('ba-dist', 'Distance kept, m', input('ba-dist', { type: 'number', min: 0, max: 20000, placeholder: C ? C.default : '' }))}</div>
      ${nest ? `<div class="row2">${field('ba-species', 'Species', input('ba-species', { placeholder: 'for a nest, roost or colony' }))}${field('ba-expert', 'Expert who gave the distance', input('ba-expert', { placeholder: 'name' }))}</div><p class="hint">A distance given by a named expert is also kept as a stated distance, and always holds.</p>` : ''}
      <div class="row2">${field('ba-source', 'Known from', `<select id="ba-source">${opt('', 'Choose ...', '')}${D.sources.map(s => opt(s, s, '')).join('')}${opt('Other', 'Something else', '')}</select>`)}${field('ba-date', 'Date of the picture or visit', input('ba-date', { placeholder: '2026-12-24' }))}</div>
      ${field('ba-notes', 'Notes', input('ba-notes', { placeholder: 'the rule behind a distance' }))}
      <label class="check"><input id="ba-visit" type="checkbox"><span>Found on a visit: it goes into the field baseline as new</span></label>
      <details class="more"><summary>Photo, land and who must agree</summary>${field('ba-photo', 'Photo', pickFile('ba-photo', 'Photo of the feature', 'JPG or PNG. A copy goes into the project.'))}
        <div class="row2">${field('ba-tenure', 'Whose land', `<select id="ba-tenure">${opt('', 'Not known', '')}${D.tenure.map(t => opt(t, t, '')).join('')}</select>`)}${field('ba-agree', 'Who must agree', input('ba-agree', { placeholder: 'an office, not a private name' }))}</div></details>
      <div class="links" style="margin-top:10px"><button class="btn primary small" type="button" data-base="add"${off}>Add it: next revision</button><button class="btn quiet small" type="button" data-base="draw-cancel">Cancel</button></div></div>`;
  }
  const NEED = { point: 1, line: 2, polygon: 3 };
  const drawing_ = what => (B.draw || B.geo || {}).for === what;
  const places = pts => pts.map(p => `${p[0].toFixed(6)}, ${p[1].toFixed(6)}`).join('; ');
  const drawing = d => `<div class="note basedraw" role="status"><p>${d.kind === 'point' ? 'Click on the map where it is.' : `Click the ${d.kind === 'line' ? 'points of the line' : 'corners of the area'} on the map, then Finish or a double click. ${n_(d.pts.length, 'point')} so far.`}</p>
    <div class="links">${d.kind === 'point' ? '' : `<button class="btn small" type="button" data-base="draw-finish"${d.pts.length >= NEED[d.kind] ? '' : ' disabled'}>Finish</button>${d.pts.length ? '<button class="btn quiet small" type="button" data-base="draw-back">Take the last point back</button>' : ''}`}<button class="btn quiet small" type="button" data-base="draw-cancel">Cancel</button>
    <button class="btn quiet small" type="button" data-base="draw-type">Type the coordinates</button></div></div>`;

  // ---------- by category ----------
  const why = r => r.distance_from === 'not known' ? 'only its own ground is ruled out' : r.distance_from === 'kept' || (r.distance_from === 'default' && r.ask_first && B.data.assessment.format === 1) ? 'working value of the earlier format' : r.distance_from === 'default' ? 'starting value, provisional' : r.distance_from === 'yours' ? `yours: ${esc(r.distance_kind)}` : r.distance_from === 'file' ? 'given in the baseline' : 'some given, some starting values';
  const PLAIN = 'In the baseline, and nobody has checked it on the ground.';
  function byCategory(D, A) {
    const one = r => {
      const d = r.distances_m, used = r.not_known === r.n ? 'not known: ask' : r.not_known ? `${d.length ? `${num(d[0], 0)} m` : 'none'}; not known for ${num(r.not_known, 0)}` : !d.length || (d.length === 1 && !d[0]) ? 'none' : d.length === 1 ? `${num(d[0], 0)} m` : `${num(d[0], 0)}–${num(d[d.length - 1], 0)} m`;
      const row = `<tr data-cat="${esc(r.key)}"><td><b>${esc(r.label)}</b><br><small>${n_(r.n, 'feature')}</small></td><td>${known(r.state, r.confidence === 'High')}${r.note && r.note !== PLAIN ? `<br><small>${esc(r.note)}</small>` : A.stage === 'desk' ? '<br><small>on the map or in the file only</small>' : '<br><small>nobody has seen it yet</small>'}</td>
        <td class="num" data-th="Distance kept">${used}<br><small title="${esc(r.distance_source)}">${why(r)}</small></td><td class="num" data-th="By itself, km²">${num(r.takes_km2, 2)}</td><td class="num" data-th="Only this one, km²">${num(r.alone_km2, 2)}</td>
        <td data-th="Asked"><select data-basec="asked" data-key="${esc(r.key)}" aria-label="Asked about ${esc(r.label)}">${D.asked.map(a => opt(a, a[0].toUpperCase() + a.slice(1), r.asked)).join('')}</select>${r.ask ? `<small>${esc(r.asked_who || r.ask)}</small>` : ''}</td>
        <td class="acts"><button class="btn quiet small" type="button" data-base="edit" data-key="${esc(r.key)}" aria-expanded="${B.edit === r.key}" title="Change the distance kept from ${esc(low(r.label))}">Change</button>${r.takes_km2 ? `<button class="btn quiet small" type="button" data-base="out" data-key="${esc(r.key)}" title="Take ${esc(low(r.label))} out and see what it frees">Without it</button>` : ''}</td></tr>`;
      return row + (B.edit === r.key ? editRow(D, r) : '');
    };
    // the fifteen domains are the order of the table: under each its categories, and how many entries of the register belong to it
    const doms = D.page.domains, sum = Object.fromEntries((A.domains || []).map(d => [d.key, d])), placed = new Set(doms.flatMap(d => d.categories));
    const rows = [...doms, { key: '', label: 'No domain given', categories: A.categories.map(r => r.key).filter(k => !placed.has(k)) }].map(d => {
      const mine = A.categories.filter(r => d.categories.includes(r.key)), q = sum[d.key] || {}, n = (q.restrictions || []).length;
      return mine.length || n ? `<tr class="domrow" data-domain="${esc(d.key)}"><td colspan="3"><b>${esc(d.key)} ${esc(d.label)}</b>${n ? ` <small>and ${n_(n, 'restriction')} in the register</small>` : ''}</td><td class="num" data-th="By itself, km²">${num(q.takes_km2 || 0, 2)}</td><td class="num" data-th="Only this one, km²">${num(q.alone_km2 || 0, 2)}</td><td colspan="2" class="acts">${n ? '<button class="btn quiet small" type="button" data-base="part" data-key="rules">See them</button>' : ''}</td></tr>${mine.map(one).join('')}` : '';
    }).join('');
    const edge = `<tr><td><b>Edge of the project area</b><br><small>the rotor stays inside</small></td><td></td><td class="num" data-th="Distance kept">${num(A.rotor_m / 2, 0)} m<br><small>half the rotor</small></td><td class="num" data-th="By itself, km²">${num(A.edge_km2, 2)}</td><td class="num" data-th="Only this one, km²">${num(A.edge_alone_km2, 2)}</td><td></td><td></td></tr>`;
    const P = D.profiles.filter(p => p.n);
    return card(`What takes the land <small>${num(A.left_km2, 1)} km² left${A.not_known.n ? `; ${esc(A.not_known.text)}` : ''}</small>`, `<div class="tw"><table class="basetab cats"><colgroup><col style="width:18%"><col style="width:17%"><col style="width:14%"><col style="width:8%"><col style="width:8%"><col style="width:21%"><col style="width:14%"></colgroup><thead><tr><th>What is there</th><th>Known</th><th class="num">Distance kept</th><th class="num">By itself, km²</th><th class="num">Only this one, km²</th><th>Asked</th><th></th></tr></thead><tbody>${rows}${edge}</tbody></table></div>
      <p class="hint">${esc(A.why_three)} A distance is measured from the feature itself for a turbine of ${num(A.tip_m, 0)} m tip height and ${num(A.rotor_m, 0)} m rotor. The starting values are provisional engineering assumptions, not any country's rules. Counted on cells of ${num(A.cell_m, 0)} m.</p>
      <details class="more" ${fold('base-profile')}><summary>Distances from a screening profile</summary><div class="row2">
        <div>${P.length ? field('bp-use', 'Use the distances of', `<select id="bp-use">${P.map(p => opt(p.key, `${p.name}${p.country ? ', ' + p.country : ''} (${p.n})`, '')).join('')}</select>`) + '<button class="btn small" type="button" data-base="profile">Use them here</button>' : '<p class="note">No profile on this computer holds distances yet.</p>'}</div>
        <div>${field('bp-name', 'Keep your own distances as a profile', input('bp-name', { placeholder: 'a county and a year' }))}<button class="btn small" type="button" data-base="profile-keep">Keep them</button></div></div></details>`);
  }
  function editRow(D, r) {
    const k = r.distance_from === 'yours' ? r.distance_kind : 'user-defined';
    return `<tr class="editrow"><td colspan="7"><div class="row3">${field('bd-m', `Distance kept from ${esc(low(r.label))}, m`, input('bd-m', { type: 'number', min: 0, max: 20000, value: r.yours ?? '', placeholder: `empty: ${r.default}` }))}
      ${field('bd-kind', 'What kind of value it is', `<select id="bd-kind">${D.kinds.map(x => opt(x, x, k)).join('')}</select>`)}${field('bd-src', 'Where it is written', input('bd-src', { value: r.distance_from === 'yours' && !/^set in this project$/.test(r.distance_source) ? r.distance_source : '', placeholder: 'the clause, or your reason' }))}</div>
      <p class="hint">Your value applies to every feature of the category, also where the baseline gives a feature a distance of its own: the program then names each larger one it replaces.</p>
      ${B.part === 'there' && (D.page.values[r.key] || []).length ? `<div class="field published"><label for="pv-${esc(r.key)}">What has been published</label>${PARTS.published(r)}</div>` : ''}
      <div class="links"><button class="btn primary small" type="button" data-base="distance" data-key="${esc(r.key)}">Save</button>${r.yours == null ? '' : `<button class="btn small" type="button" data-base="distance-clear" data-key="${esc(r.key)}">Take my value out</button>`}<button class="btn quiet small" type="button" data-base="edit" data-key="${esc(r.key)}">Cancel</button></div></td></tr>`;
  }

  // ---------- stated distances ----------
  // what was chosen from the list or typed: the ID at its end, or the one feature of that name
  function chosen(t) {
    const L = (B.data || {}).places || [], id = /·\s*([^·]+)$/.exec(t), same = L.filter(f => (f.name || '').toLowerCase() === t.toLowerCase());
    return id ? id[1].trim() : !L.some(f => f.id === t) && same.length === 1 ? same[0].id : t;
  }
  function statedForm(D, g, d) {
    const off = busy() ? ' disabled' : '', named = (D.places || []);
    return `
      ${field('bt-feature', 'The place it was stated for', input('bt-feature', { list: 'bt-list', placeholder: g ? 'a point on the map' : 'its name or what it is' }), `Or <button class="btn quiet small" type="button" data-base="draw" data-kind="point" data-for="stated"${off}>choose a point on the map</button>`)}
      ${g ? field('bt-at', 'Where', `<input id="bt-at" type="text" spellcheck="false" autocomplete="off" value="${esc(places(g.pts))}">`, 'Latitude, longitude.') : ''}
      <datalist id="bt-list">${named.map(f => `<option value="${esc([called(f), f.where, f.id].filter(Boolean).join(' · '))}"></option>`).join('')}</datalist>
      <div class="row3">${field('bt-place', 'Its name', input('bt-place', { placeholder: 'if it has one' }), g ? '' : 'Empty: its name in the baseline.')}${field('bt-m', 'Distance, m', input('bt-m', { type: 'number', min: 1, max: 50000 }))}${field('bt-role', 'Stated by', `<select id="bt-role">${Object.entries(D.roles).map(([k, v]) => opt(k, v, '')).join('')}</select>`)}</div>
      <div class="row3">${field('bt-who', 'Who', input('bt-who', { placeholder: 'office or firm' }))}${field('bt-date', 'When', input('bt-date', { placeholder: '2026-12-24' }))}${field('bt-doc', 'In which document', input('bt-doc', { placeholder: 'letter, page 3' }))}</div>
      ${field('bt-species', 'Species, for birds and bats', input('bt-species', {}))}
      <div class="links"><button class="btn primary small" type="button" data-base="stated"${off}>Add it</button></div>`;
  }

  // the two long lists of what is not in the baseline stand in their own card below
  const openPoints = A => {
    const own = A.open.filter(o => !['none_mapped', 'unknown'].includes(o.key)), n = k => A.empty.filter(r => r.state === k).length;
    return card('Open points', `<ul class="plain baseopen">${own.map(o => `<li data-open="${esc(o.key)}">${esc(o.text)}</li>`).join('')}<li data-open="absent">${n_(n('none mapped'), 'kind')} of feature none mapped, which is not the same as none there, and ${num(n('unknown'), 0)} unknown: see “Not in this baseline” below.</li></ul>`);
  };

  // ---------- desk, then field ----------
  const IS = [['', '–'], ['confirmed', 'Seen: as it is here'], ['changed', 'Seen: something differs'], ['gone', 'Gone'], ['home', 'Somebody lives here'], ['not a home', 'Nobody lives here'], ['not visited', 'Not visited']];
  function homes(D, A) {
    const v = A.visit, off = busy() ? ' disabled' : '';
    const change = v ? `<div class="tiles">${tile('Land left, desk to field', `${num(v.left_desk_km2, 1)} → ${num(v.left_field_km2, 1)} <small>km²</small>`, `${v.change_km2 >= 0 ? '+' : '−'}${num(Math.abs(v.change_km2), 2)} km² from the visit`)}
        ${tile('Homes, desk to field', `${num(v.receptors_desk.homes, 0)} → ${num(v.receptors_field.homes, 0)}`, `possible homes: ${num(v.receptors_desk.possible_homes, 0)} → ${num(v.receptors_field.possible_homes, 0)}`)}
        ${tile('Seen on the ground', num(v.confirmed + v.changed + v.new, 0), `${num(v.confirmed, 0)} as they were, ${num(v.changed, 0)} changed, ${num(v.new, 0)} new, ${num(v.gone, 0)} gone`)}</div>
        ${v.rows.length ? `<details class="more" ${fold('base-visit')}><summary>What the visit changed, feature by feature</summary>${kit.table(['Feature', 'Change', 'Effect on the land, km²'], v.rows.slice(0, 60).map(r => [feature(r), esc(r.change), num(r.land_effect_km2, 3)]), [2])}${v.rows_all > 60 ? `<p class="hint">${num(v.rows_all - 60, 0)} more.</p>` : ''}</details>` : ''}` : '';
    const F = B.feats, f = B.find, marked = Object.values(B.marks).filter(m => m.is).length;
    if (!F || F.stamp !== stamp()) features();
    const rows = F ? F.rows.map(r => { const m = B.marks[r.id] || {};
      return `<tr data-feature="${esc(r.id)}"><td>${feature(r)}</td><td data-th="On the ground">${esc(r.status || 'Not visited')}<br><small>${esc([r.source, r.date].filter(Boolean).join(', '))}</small></td>
        <td data-th="What was seen"><select data-basec="is" data-id="${esc(r.id)}" aria-label="What was seen: ${esc(place(r))}">${IS.map(([k, t]) => opt(k, t, m.is || '')).join('')}</select>${m.is && m.is !== 'not visited' ? `<input type="text" data-basec="note" data-id="${esc(r.id)}" value="${esc(m.note || '')}" placeholder="note" aria-label="Note on ${esc(place(r))}" spellcheck="false"><div class="with-btn"><input id="bph-${esc(r.id)}" type="text" data-basec="photo" data-id="${esc(r.id)}" value="${esc(m.photo || '')}" placeholder="photo" aria-label="Photo of ${esc(place(r))}" spellcheck="false"><button class="btn small" type="button" data-pick="file" data-for="bph-${esc(r.id)}" data-title="Photo">Browse</button></div>` : r.photo ? `<br><small>photo: ${esc(r.photo)}</small>` : ''}</td></tr>`; }).join('') : '';
    return card('Desk, then field <small>what somebody has seen</small>', `${change}${A.stage === 'desk' && !v ? `<p class="note">Before anybody goes to the site, every feature is only what a map or a picture shows. Mark what was seen, with a photo and a word: it becomes the field baseline, and the desk baseline stays beside it.</p>` : ''}
      ${A.not_found.length ? `<p class="note">${n_(A.not_found.length, 'feature')} marked as not found still take land. <button class="btn small" type="button" data-base="not-found-out"${off}>Take them out</button></p>` : ''}
      <div class="row3 basefilter">${field('bf-text', 'Find a feature', `<input id="bf-text" type="text" data-basec="find-text" value="${esc(f.text)}" placeholder="name, ID or what it is" spellcheck="false" autocomplete="off">`)}
        ${field('bf-status', 'On the ground', `<select id="bf-status" data-basec="find-status">${opt('', 'All', f.status)}${['Not visited', 'Verified', 'Changed', 'New', 'Not found'].map(s => opt(s, s, f.status)).join('')}</select>`)}
        ${field('bf-all', 'Set all shown to', `<select id="bf-all" data-basec="all">${IS.map(([k, t]) => opt(k, t, '')).join('')}</select>`)}</div>
      ${F ? `<div class="tw"><table class="basetab feats"><colgroup><col style="width:32%"><col style="width:26%"><col></colgroup><thead><tr><th>Feature</th><th>On the ground</th><th>What was seen</th></tr></thead><tbody>${rows}</tbody></table></div>
        <p class="hint">${num(F.n ? F.start + 1 : 0, 0)} to ${num(F.start + F.rows.length, 0)} of ${num(F.n, 0)}. ${F.start ? '<button class="btn quiet small" type="button" data-base="page" data-by="-1">Before</button>' : ''}${F.start + F.rows.length < F.n ? '<button class="btn quiet small" type="button" data-base="page" data-by="1">Next</button>' : ''}</p>` : '<p class="note">Reading the features ...</p>'}
      ${marked ? `<div class="row2">${field('bm-by', 'Seen by', input('bm-by', { placeholder: 'role or initials' }))}${field('bm-date', 'On', input('bm-date', { placeholder: 'empty: today' }))}</div><div class="links"><button class="btn primary small" type="button" data-base="mark"${off}>Save ${n_(marked, 'feature')}: next revision</button><button class="btn quiet small" type="button" data-base="mark-clear">Clear</button></div>` : ''}`);
  }
  const again = () => { if (B.feats) B.feats.stamp = ''; kit.render(true); };       // another page or filter: the rows shown stay until the new ones are there
  async function features() {
    const at = stamp(), f = B.find, ask = JSON.stringify([at, f]);
    if (B.askingFeats === ask) return;
    B.askingFeats = ask;
    try { const r = await api('/api/study/look', { what: 'features', text: f.text, status: f.status, start: f.start, most: PAGE }); if (B.askingFeats === ask) { B.feats = { ...r, stamp: at }; B.askingFeats = ''; if (kit.view() === 'baseline') kit.render(true); } }
    catch (e) { B.askingFeats = ''; }
  }

  // ---------- whose land, who looks at the site ----------
  function tenure(D, A) {
    return card('Whose land it is, and who must agree', `<div class="tw"><table class="basetab land"><thead><tr><th>Outline</th><th class="num">km²</th><th>Land</th><th>Who must agree</th><th>Asked</th></tr></thead><tbody>${A.areas.map(r => `<tr data-area="${esc(r.id)}"><td>${esc(r.called)}${r.notes || A.areas.length > 1 ? `<br><small>${esc([A.areas.length > 1 ? r.id : '', r.notes].filter(Boolean).join(' · '))}</small>` : ''}</td><td class="num" data-th="km²">${km2(r.km2)}</td>
      <td data-th="Land"><select data-basec="tenure" data-id="${esc(r.id)}" aria-label="Whose land: ${esc(r.called)}">${opt('', 'Not known', r.tenure)}${D.tenure.map(t => opt(t, t[0].toUpperCase() + t.slice(1), r.tenure)).join('')}</select></td>
      <td data-th="Who must agree"><input type="text" data-basec="agree" data-id="${esc(r.id)}" value="${esc(r.agree)}" placeholder="an office" aria-label="Who must agree: ${esc(r.called)}" spellcheck="false"></td>
      <td data-th="Asked"><select data-basec="area-asked" data-id="${esc(r.id)}" aria-label="Asked: ${esc(r.called)}">${D.asked.map(a => opt(a, a[0].toUpperCase() + a.slice(1), r.asked)).join('')}</select></td></tr>`).join('')}${A.areas.length > 1 ? `<tr><td><b>The project area</b></td><td class="num" data-th="km²"><b>${km2(A.area_km2)}</b></td><td colspan="3"></td></tr>` : ''}</tbody></table></div>
      <p class="hint">A record of what you were told, not a title search. Titles and agreements are kept elsewhere.</p>`);
  }
  function views(A) {
    if (!A.views.length) return '';
    return card('Places that look at the site', kit.table(['Place', 'Turbines it sees', 'Nearest turbine, km'], A.views.map(v => [feature(v), v.seen === null ? esc(v.why) : `${num(v.seen, 0)} of ${num(v.of, 0)}`, v.nearest_km === null ? '–' : num(v.nearest_km, 1)]), [2])
      + '<p class="hint">Blade tips in view over the bare ground, from 2 m above it. Trees and buildings may hide some. More in “Where the turbines can be seen”.</p>');
  }

  // ---------- what is not in the baseline ----------
  function absent(D, A) {
    const at = Object.fromEntries((D.page ? D.page.domains : []).flatMap(d => d.categories.map(k => [k, d]))), dom = r => (at[r.key] || { key: '99' }).key, order = A.empty.slice().sort((x, y) => dom(x).localeCompare(dom(y)));
    const rows = order.map((r, i) => `${i && dom(order[i - 1]) === dom(r) ? '' : `<tr class="domrow"><td colspan="4"><b>${esc((at[r.key] || {}).key || '')} ${esc((at[r.key] || { label: 'No domain given' }).label)}</b></td></tr>`}<tr data-empty="${esc(r.key)}"><td>${esc(r.label)}</td><td>${known(r.state)}</td><td><small>${esc(r.note)}${/^confirmed|^conflicting/.test(r.state) && r.from ? ` ${esc(r.from[0].toUpperCase() + r.from.slice(1))}.` : ''}</small></td><td class="acts"><button class="btn quiet small" type="button" data-base="say" data-key="${esc(r.key)}" aria-expanded="${B.say === r.key}">Somebody looked</button></td></tr>${B.say === r.key ? sayRow(D, r) : ''}`).join('');
    const nm = A.empty.filter(r => r.state === 'none mapped').length, un = A.empty.filter(r => r.state === 'unknown').length;
    return `<details class="card" ${fold('base-absent', B.say)}><summary><h2>Not in this baseline <small>${num(nm, 0)} none mapped, ${num(un, 0)} unknown</small></h2></summary><div class="tw"><table class="basetab none"><colgroup><col style="width:24%"><col style="width:17%"><col><col style="width:138px"></colgroup><thead><tr><th>What</th><th>Known</th><th></th><th></th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="hint">“None mapped” means that the map was asked and holds none. That is not the same as none there. “Unknown” means that nobody has looked.</p></details>`;
  }
  function sayRow(D, r) {
    const s = (D.kept.said || {})[r.key] || {};
    return `<tr class="editrow"><td colspan="4"><div class="row3">${field('by-state', 'What was found', `<select id="by-state">${opt('absent', 'Confirmed: none there', s.state)}${opt('present', 'Confirmed: it is there', s.state)}</select>`)}${field('by-by', 'By whom', input('by-by', { value: s.by, placeholder: 'the person or the office' }))}${field('by-date', 'When', input('by-date', { value: s.date, placeholder: '2026-12-24' }))}</div>
      ${field('by-note', 'How', input('by-note', { value: s.note, placeholder: 'walked the site' }))}<div class="links"><button class="btn primary small" type="button" data-base="say-save" data-key="${esc(r.key)}">Save</button>${s.state ? `<button class="btn small" type="button" data-base="say-clear" data-key="${esc(r.key)}">Take it back</button>` : ''}<button class="btn quiet small" type="button" data-base="say" data-key="${esc(r.key)}">Cancel</button></div></td></tr>`;
  }

  // ---------- files ----------
  function files(D, A) {
    const off = busy() || B.writing ? ' disabled' : '', F = B.files && B.files.stamp === stamp() ? B.files : null, R = B.record && B.record.stamp === stamp() ? B.record : null;
    const row = (file, what, at) => `<li><a href="${kit.fileUrl(file, at)}" target="_blank" rel="noopener">${esc(file.split('/').pop())}</a><small>${esc(what)}</small></li>`;
    return card('Take it with you', `<div class="links">${Object.entries(RECORDS).map(([k, t]) => `<button class="btn small" type="button" data-base="record" data-key="${k}"${off}>${B.writing === k ? 'Writing ...' : `Create the ${t} (Word)`}</button>`).join('')}<button class="btn small" type="button" data-base="write"${off}>Save as map files and a table</button></div>
      ${D.page && D.page.secret.said ? `<p class="note" style="margin-top:10px">What is written out says: “${esc(D.page.secret.said)}”</p>` : ''}
      ${F || R ? `<ul class="basefiles">${R ? Object.keys(RECORDS).filter(k => R[k]).map(k => R[k].files.map(f => row(f, k === 'site_baseline' ? 'Site baseline record: the map, the tables and the photos' : 'Restrictions record: every entry with its paper, by domain', R[k].at)).join('')).join('') : ''}${F ? F.files.map(f => row(F.folder + '/' + f.file, f.what, F.at)).join('') : ''}</ul>` : ''}
      ${F ? '' : '<p class="hint">The map files open in QGIS and Google Earth with every category, distance, source and date. They hold data of OpenStreetMap where the baseline does, under its licence.</p>'}<p class="hint">${esc(D.page ? D.page.secret.folder : '')}</p>
      <details class="more" ${fold('base-history')}><summary>${n_(D.history.length, 'revision')} in this project</summary>${kit.table(['File', 'Baseline', 'Revision', ''], D.history.slice().reverse().map(h => [esc(h.name), h.n === 2 ? 'Field' : 'Desk', num(h.rev, 0), h.now ? state('ok', 'In use') : '']), [2])}</details>`);
  }

  // ---------- drawing on the map ----------
  const map = () => (kit.map() || {}).map;
  function sketch() {
    if (B.layer) { B.layer.remove(); B.layer = null; }
    const m = map(), g = B.draw || B.geo;
    if (!m || !g || !g.pts.length) return;
    const look = { color: '#b7791f', weight: 3, dashArray: '6 4', fillOpacity: 0.12, interactive: false };
    B.layer = (g.kind === 'point' ? L.circleMarker(g.pts[0], { ...look, radius: 8, dashArray: null, fillOpacity: 0.5 }) : g.kind === 'line' || g.pts.length < 3 ? L.polyline(g.pts, look) : L.polygon(g.pts, look)).addTo(m);
  }
  function free() {
    if (B.freed) { B.freed.remove(); B.freed = null; }
    const m = map();
    const o = B.out || B.trial, ink = B.out ? { color: '#146c2e', fillColor: '#4cc26b' } : { color: '#7a4b00', fillColor: '#e0a030' };      // green comes free, amber would be taken
    if (!m || !o || !(o.shape || []).length) return;
    B.freed = L.layerGroup(o.shape.map(r => L.polygon(r, { ...ink, weight: 1.6, fillOpacity: 0.6, interactive: false }))).addTo(m);
  }
  function pen(on) {
    const m = map();
    if (!m) return;
    m.getContainer().classList.toggle('drawing', on);
    if (on) m.doubleClickZoom.disable();                         // while drawing, a double click ends the outline; the map's own zoom comes back once that click is over
    else setTimeout(() => { if (!B.draw && m.getContainer().isConnected) m.doubleClickZoom.enable(); }, 400);
  }
  const wipe = () => { [B.layer, B.freed].forEach(l => { if (l) l.remove(); }); B.layer = null; B.freed = null; };
  function mapDrawn() { wipe(); pen(!!B.draw); sketch(); free(); }
  function mapLeft() { wipe(); if (B.draw) pen(false); }                     // the map goes on to another page: what this one drew on it stays behind
  function press(q) {
    if (!B.draw) return false;
    const pts = B.draw.pts, last = pts[pts.length - 1], m = map(), now = performance.now(), quick = now - (B.at || 0) < 500;
    B.at = now;
    if (last && quick && m && m.latLngToContainerPoint(last).distanceTo(m.latLngToContainerPoint(q)) < 6) { if (pts.length >= NEED[B.draw.kind]) finish(); return true; }
    pts.push([q.lat, q.lng]);
    if (B.draw.kind === 'point') finish(); else { sketch(); kit.render(true); }
    return true;
  }
  // what the user is asked to use next comes into view when it is not wholly there: the map to click on, then the form again
  function see(el) {
    if (!el) return;
    const m = document.getElementById('main').getBoundingClientRect(), r = el.getBoundingClientRect();
    if (r.top < m.top || r.bottom > m.bottom) el.scrollIntoView({ block: 'center' });
  }
  function finish() {
    const d = B.draw;
    B.draw = null; pen(false);
    if (d.for === 'area') { send('area', { ring: d.pts }, 'The project area is saved.').then(done => { if (!done) { B.geo = { for: 'area', kind: 'polygon', pts: d.pts }; sketch(); kit.render(true); } }); return; }       // refused: the corners stay, to be mended
    B.geo = { for: d.for, kind: d.kind, pts: d.pts };
    sketch(); kit.render(true);
    const next = document.getElementById({ stated: 'bt-place', rule: 'rr-name' }[d.for] || 'ba-cat');      // back to the form, where it goes on
    see(next); if (next) next.focus({ preventScroll: true });
  }
  function start(kind, for_) {
    B.geo = null; B.draw = { for: kind === 'area' ? 'area' : for_ || 'add', kind: kind === 'area' ? 'polygon' : kind, pts: [] };
    B.at = 0; pen(true); ['ba-coords', 'ba-ring', 'bt-at', 'rr-at'].forEach(k => kit.forget(k));         // a new drawing, not the numbers typed for the last one
    sketch(); kit.render(true);
    see(document.getElementById('sitemap'));                               // in a narrow window the map stands above the column
  }
  const typed = text => text.split(';').map(p => p.split(',').map(v => Number(v.trim()))).filter(p => p.length === 2 && p.every(v => Number.isFinite(v)));

  // ---------- what the user does ----------
  async function send(action, values, said, after) {
    try {
      const r = await api('/api/study', { action, values });
      kit.setState(r.state);
      if (after) after(r.did);
      if (said) toast(typeof said === 'function' ? said(r.did) : said);
      kit.render(true);
      return { did: r.did };
    } catch (e) { if (!e.other) toast(e.message, true); return null; }
  }
  async function look(what, values, then) {
    try { const r = await api('/api/study/look', { what, ...values }); then(r); } catch (e) { if (!e.other) toast(e.message, true); return; }
    free(); kit.render(true);
    const el = document.querySelector('.basewithout'); if (el) el.scrollIntoView({ block: 'nearest' });
  }
  const clean = () => { B.geo = null; B.draw = null; kit.forget(); };
  function click(what, el) {
    const key = el.dataset.key;
    if (PARTS.click(what, el)) return;
    if (what === 'desk') {
      send('study-km', { km: val('bs-km') }, '').then(done => { if (done) kit.run(['desk']); });
      return;
    }
    if (what === 'draw') { start(el.dataset.kind, el.dataset.for); return; }
    if (what === 'draw-again') { start(B.geo.kind, B.geo.for); return; }
    if (what === 'draw-cancel') { clean(); pen(false); sketch(); kit.render(true); return; }
    if (what === 'draw-back') { B.draw.pts.pop(); sketch(); kit.render(true); return; }
    if (what === 'draw-finish') { finish(); return; }
    if (what === 'draw-type') { const d = B.draw; B.draw = null; pen(false); B.geo = { for: d.for, kind: d.kind, pts: d.pts }; kit.render(true); const x = document.getElementById({ area: 'ba-ring', stated: 'bt-at', rule: 'rr-at' }[d.for] || 'ba-coords'); if (x) x.focus(); return; }
    if (what === 'area-save') { send('area', { ring: typed(val('ba-ring')) }, 'The project area is saved.', clean); return; }
    if (what === 'add') {
      const pts = typed(val('ba-coords'));
      const v = { kind: B.geo.kind, coords: pts.length ? pts : B.geo.pts, category: val('ba-cat'), name: val('ba-name'), distance_m: val('ba-dist'), source: val('ba-source'), date: val('ba-date'), notes: val('ba-notes'), visit: val('ba-visit'),
        photo: val('ba-photo'), tenure: val('ba-tenure'), agree: val('ba-agree'), species: val('ba-species'), expert: val('ba-expert') };
      send('add', v, d => `Added as ${d.id}: ${d.file.split('/').pop()} is the baseline now.`, clean);
      return;
    }
    if (what === 'edit') { B.edit = B.edit === key ? null : key; kit.forget('bd-'); kit.render(true); return; }
    if (what === 'distance') { send('distance', { key, value: val('bd-m'), kind: val('bd-kind'), source: val('bd-src') }, 'Saved. The layout is out of date until it runs again.', () => { B.edit = null; kit.forget('bd-'); }); return; }
    if (what === 'distance-clear') { send('distance', { key, value: '' }, 'Your value is out.', () => { B.edit = null; kit.forget('bd-'); }); return; }
    if (what === 'profile') { send('profile', { key: val('bp-use') }, d => `${n_(d.values, 'distance')} of “${d.profile}” in use here.`); return; }
    if (what === 'profile-keep') { send('profile-keep', { name: val('bp-name') }, d => `${n_(d.values, 'distance')} kept in the profile “${d.profile}” on this computer.`, () => { B.stamp = ''; kit.forget('bp-'); }); return; }
    if (what === 'out') { takeOut(key); return; }
    if (what === 'out-close') { B.out = null; free(); kit.render(true); return; }
    if (what === 'energy') { energy(); return; }
    if (what === 'stated') {
      const g = B.geo && B.geo.for === 'stated' ? B.geo : null, v = { feature: g ? '' : chosen(val('bt-feature')), place: val('bt-place'), distance_m: val('bt-m'), role: val('bt-role'), who: val('bt-who'), date: val('bt-date'), document: val('bt-doc'), species: val('bt-species') };
      if (g) { const at = typed(val('bt-at')); Object.assign(v, { kind: 'point', coords: at.length ? at : g.pts }); }
      send('stated', v, d => `Kept: ${far(d.distance_m)} from ${d.place}. Every layout is checked against it.`, clean);
      return;
    }
    if (what === 'stated-drop') { send('stated-drop', { id: el.dataset.id }, 'The stated distance is out.'); return; }
    if (what === 'say') { B.say = B.say === key ? null : key; kit.forget('by-'); kit.render(true); return; }
    if (what === 'say-save') { send('say', { key, state: val('by-state'), by: val('by-by'), date: val('by-date'), note: val('by-note') }, 'Kept, with who said it.', () => { B.say = null; kit.forget('by-'); }); return; }
    if (what === 'say-clear') { send('say', { key, state: '' }, 'Taken back.', () => { B.say = null; kit.forget('by-'); }); return; }
    if (what === 'mark') {
      const marks = Object.entries(B.marks).filter(([, m]) => m.is).map(([id, m]) => ({ id, is: m.is, note: m.note || '', photo: m.photo || '' }));
      send('mark', { marks, by: val('bm-by'), date: val('bm-date') }, d => `${d.file.split('/').pop()} is the field baseline now.`, () => { B.marks = {}; kit.forget('bm-'); });
      return;
    }
    if (what === 'mark-clear') { B.marks = {}; kit.render(true); return; }
    if (what === 'not-found-out') { send('not-found-out', {}, 'Taken out of the map. They stay in the record.'); return; }
    if (what === 'page') { B.find.start = Math.max(0, B.find.start + PAGE * Number(el.dataset.by)); again(); return; }
    if (what === 'write') { send('write', {}, 'Saved in the project, under constraints/assessment.').then(r => { if (r) { B.files = { ...r.did, stamp: stamp(), at: S().project.map_mark }; kit.render(true); } }); return; }
    if (what === 'record') record(key || 'site_baseline');
  }
  const RECORDS = { site_baseline: 'Site baseline record', restrictions_record: 'Restrictions record' };
  async function record(key) {
    B.writing = key; kit.render(true);
    try { const d = await api('/api/report', { key }); kit.setState(d.state); B.record = { ...(B.record && B.record.stamp === stamp() ? B.record : {}), [key]: d.made, stamp: stamp() }; toast(`${RECORDS[key]} written.`); }
    catch (e) { if (!e.other) toast(e.message, true); }
    B.writing = ''; kit.render(true);
  }
  async function takeOut(key) {
    await look('take-out', { key }, r => { B.out = r; B.trial = null; });
  }
  async function energy() {
    const o = B.out; o.busy = true; kit.render(true);
    try { const r = await api('/api/study/look', { what: 'energy', key: o.key }); if (B.out === o) { delete o.busy; Object.assign(o, { energy: r.energy, why: r.why, freed_mw: r.freed_mw }); } }
    catch (e) { delete o.busy; toast(e.message, true); }
    kit.render(true);
  }
  function change(what, el) {
    const id = el.dataset.id, key = el.dataset.key;
    if (PARTS.change(what, el)) return;
    if (what === 'add-category') { B.geo.category = el.value; kit.render(true); }
    else if (what === 'asked') { const r = B.data.assessment.categories.find(c => c.key === key) || {}; send('ask', { key, state: el.value, who: r.asked_who || '', note: r.asked_note || '' }, ''); }
    else if (what === 'is' || what === 'note' || what === 'photo') { (B.marks[id] = B.marks[id] || {})[what] = el.value.trim(); if (what === 'is') kit.render(true); }
    else if (what === 'all') { if (el.value) { (B.feats ? B.feats.rows : []).forEach(r => { (B.marks[r.id] = B.marks[r.id] || {}).is = el.value; }); kit.forget('bf-all'); kit.render(true); } }
    else if (what === 'find-text') { B.find = { ...B.find, text: el.value.trim(), start: 0 }; again(); }
    else if (what === 'find-status') { B.find = { ...B.find, status: el.value, start: 0 }; again(); }
    else if (what === 'tenure' || what === 'agree' || what === 'area-asked') {
      const row = el.closest('tr'), g = k => row.querySelector(`[data-basec="${k}"]`).value.trim();
      send('tenure', { id, tenure: g('tenure'), agree: g('agree'), asked: g('area-asked') }, '');
    }
  }
  const PARTS = window.BWParts(kit, B, { val, opt, field, input, fold, pickFile, far, beside, n_, low, cap, called, places, drawing, typed, send, busy, statedForm, editRow, openPoints, views, costly, look, free, stamp, clean, sketch, chosen, leftSays });
  return { view, click, change, press, mapDrawn, mapLeft, state: B };
});
