/* The map of Bohemian Wind: one component, the same on every page.

   What it shows comes from the program (mapdata.py): one list of layers, each with a name, a group and its shapes. This
   file draws them on Leaflet, with the list of layers and the legend in one panel, a scale, north, the place under the
   pointer, a ruler and a picture to keep. It works with no connection. The street map of OpenStreetMap, or a source of the
   user's own, stands behind it only when the user switches it on, and the program fetches it: this page asks no other server. */
(function () {
  'use strict';
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const num = (v, d = 0) => v === null || v === undefined || !isFinite(v) ? '–' : Number(v).toLocaleString('en-GB', { minimumFractionDigits: d, maximumFractionDigits: d });
  const cap = s => s.charAt(0).toUpperCase() + s.slice(1);

  // ---------- where a place is ----------
  const A = 6378137, F = 1 / 298.257223563;
  function utm(lat, lon) {                       // the Krüger series, as terrain.utm in the program
    const zone = Math.floor((lon + 180) / 6) % 60 + 1, lonC = (zone * 6 - 183) * Math.PI / 180, n = F / (2 - F), R = A / (1 + n) * (1 + n ** 2 / 4 + n ** 4 / 64);
    const al = [n / 2 - 2 * n ** 2 / 3 + 5 * n ** 3 / 16, 13 * n ** 2 / 48 - 3 * n ** 3 / 5, 61 * n ** 3 / 240];
    const phi = lat * Math.PI / 180, lam = lon * Math.PI / 180 - lonC, c = 2 * Math.sqrt(n) / (1 + n);
    const t = Math.sinh(Math.atanh(Math.sin(phi)) - c * Math.atanh(c * Math.sin(phi)));
    const xi = Math.atan2(t, Math.cos(lam)), eta = Math.atanh(Math.sin(lam) / Math.sqrt(1 + t * t));
    let e = eta, nn = xi;
    al.forEach((a, i) => { const j = i + 1; e += a * Math.cos(2 * j * xi) * Math.sinh(2 * j * eta); nn += a * Math.sin(2 * j * xi) * Math.cosh(2 * j * eta); });
    return { zone, south: lat < 0, easting: 500000 + 0.9996 * R * e, northing: (lat < 0 ? 1e7 : 0) + 0.9996 * R * nn };
  }
  const three = v => String(Math.round(v)).replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  function placeWords(lat, lon) {
    const u = utm(lat, lon);
    return `${Math.abs(lat).toFixed(5)}° ${lat < 0 ? 'S' : 'N'}, ${Math.abs(lon).toFixed(5)}° ${lon < 0 ? 'W' : 'E'} · UTM ${u.zone} ${u.south ? 'south' : 'north'}: ${three(u.easting)} E, ${three(u.northing)} N`;
  }
  function perDegree(lat) {                      // metres in a degree of longitude and of latitude, on the WGS84 ellipsoid
    const e2 = F * (2 - F), s = Math.sin(lat * Math.PI / 180), w = Math.sqrt(1 - e2 * s * s);
    return [A / w * Math.cos(lat * Math.PI / 180) * Math.PI / 180, A * (1 - e2) / w ** 3 * Math.PI / 180];
  }
  function metres(a, b) { const [mx, my] = perDegree((a[0] + b[0]) / 2); return Math.hypot((b[1] - a[1]) * mx, (b[0] - a[0]) * my); }
  function bearing(a, b) { const [mx, my] = perDegree((a[0] + b[0]) / 2); return (Math.atan2((b[1] - a[1]) * mx, (b[0] - a[0]) * my) * 180 / Math.PI + 360) % 360; }
  const far = m => m >= 10000 ? `${num(m / 1000, 1)} km` : m >= 1000 ? `${num(m / 1000, 2)} km` : `${num(m, 0)} m`;

  // ---------- how each layer looks: on the map, in the legend and in the picture alike ----------
  const INK = '#16202A';
  const LOOK = {
    contours: { line: '#7d6a55', width: 0.8, alpha: 0.7 }, boundary: { line: '#111111', width: 2.6 }, study_area: { line: '#111111', width: 1.3, dash: [7, 5] },
    zones: { line: '#a33a2a', width: 1.6, fill: 0.16 }, clear: { line: '#a33a2a', width: 1.6, fill: 0.16 }, earlier: { line: '#6b7280', width: 1.6, fill: 0.12 }, later: { line: '#7a3db8', width: 1.6, fill: 0.12 },
    no_turbine: { line: '#c2700f', width: 1, fill: 0.2 }, no_build: { line: '#8b1e1e', width: 1, fill: 0.3 }, hard: { line: '#6b7280', width: 1, fill: 0.25 },
    land_free: { line: '#007a74', width: 0.8, fill: 0.3 }, land_freed: { line: '#146c2e', width: 1.6, fill: 0.55 },
    stated: { line: '#8a1f7a', width: 2, dash: [9, 5], fill: 0.02 }, stated_not_kept: { line: '#b3261e', width: 3, dash: [9, 4], fill: 0.05 },
    restrictions: { line: '#8a1f7a', width: 1.6, fill: 0.14 }, restrictions_not_kept: { line: '#b3261e', width: 2.4, fill: 0.14 }, restrictions_open: { line: '#8a1f7a', width: 1.8, dash: [3, 4], fill: 0.04, dot: '#8a1f7a', r: 6, shape: 'diamond', hollow: true },
    parcels: { line: '#4b5563', width: 1.2, fill: 0.1 }, streams: { line: '#1d6fb8', width: 1.6 }, roads: { line: '#7a4a1e', width: 2.6 }, roads_given: { line: '#7a4a1e', width: 1.8 },
    cables: { line: '#6d28d9', width: 2, dash: [6, 4] }, line: { line: '#111111', width: 2, dash: [10, 4, 2, 4] }, flicker_reach: { line: '#7a3db8', width: 1.6, dash: [5, 5] },
    homes: { dot: '#1f5fbf', r: 3.2 }, candidates: { dot: '#c2410c', r: 7, shape: 'triangle', hollow: true, names: true }, masts: { dot: '#c2410c', r: 7, shape: 'triangle', names: true },
    neighbours: { dot: '#6b7280', r: 6, names: true }, viewpoints: { dot: '#0f766e', r: 6, shape: 'diamond', names: true }, place: { dot: '#c2410c', r: 7, shape: 'triangle' }, mast: { dot: '#c2410c', r: 8, shape: 'triangle' },
    turbines: { dot: '#0F2742', r: 7 }, substation: { line: '#111111', width: 2.4, dash: [10, 4, 2, 4], dot: '#111111', r: 7, shape: 'square' },
  };
  const OTHER = ['#b45309', '#7c3aed', '#0f766e', '#be185d', '#1d4ed8', '#4d7c0f'];            // the rings of the layouts that are not in use
  const FAMILY = { 'People': '#1f5fbf', 'Structures': '#5b4bb3', 'Roads and lines': '#5b4636', 'Water': '#1779b5', 'Nature and land': '#2f7d4f', 'Other': '#6b7280' };
  const WAY = { highway: [3.4], main_road: [2.6], minor_road: [1.8], track: [1.2, [5, 4]], railway: [2.6, [2, 4]], transmission_line: [2, [10, 4, 2, 4]], distribution_line: [1.4, [6, 3, 1, 3]], telecom_line: [1.2, [2, 3]],
    fuel_pipeline: [2, [8, 3]], water_pipeline: [1.4, [8, 3]], fence: [1, [1, 3]], river: [2.4], stream: [1.5], drainage: [1, [4, 3]], canal: [1.6, [8, 2]] };
  const RESULT = ['#6d28d9', '#b45309', '#0f766e', '#be185d', '#1d4ed8', '#4d7c0f', '#7c2d12'];
  const STATE = [{ c: '#2d7d46', shape: 'circle' }, { c: '#c98a0b', shape: 'diamond' }, { c: '#b3261e', shape: 'square' }];
  const stateWords = (i, x) => { const at = x.limit != null ? ` ${num(x.limit, 0)} ${x.unit}` : ' the level used'; return [`Within${at}`, `Within${at}, over it with the allowance`, `Over${at}`][i]; };
  const AGREED = { 'signed': '#2f7d4f', 'in negotiation': '#c98a0b', 'refused': '#b3261e', 'none': '#8a94a0', 'unknown': '#c3cad2' };
  const agreedColour = s => AGREED[s] || (/sign/.test(s) ? AGREED.signed : /talk|negoti/.test(s) ? AGREED['in negotiation'] : /refus/.test(s) ? AGREED.refused : /no|none/.test(s) ? AGREED.none : AGREED.unknown);
  const level = (v, limit) => { const t = Math.max(0, Math.min(1, (v - 30) / 25)), mix = (a, b) => Math.round(a + (b - a) * t); return { line: `rgb(${mix(214, 122)},${mix(142, 30)},${mix(70, 20)})`, width: v === limit ? 2.8 : 1.5 }; };
  function lookOf(x) {
    if (LOOK[x.key]) return LOOK[x.key];
    if (x.kind === 'baseline') { const c = FAMILY[x.family] || FAMILY.Other, w = WAY[x.key.slice(9)] || [1.6]; return { line: c, width: w[0], dash: w[1], fill: 0.2, dot: c, r: x.key === 'baseline:house' || x.key === 'baseline:building_unknown' ? 3 : 7, hollow: x.key === 'baseline:building_unknown', code: x.key === 'baseline:house' || x.key === 'baseline:building_unknown' ? '' : x.code, shape: 'square' }; }
    if (x.kind === 'kept') return { dot: OTHER[(x.hue || 0) % OTHER.length], r: 9, hollow: true };
    if (x.kind === 'result') return { line: RESULT[(x.hue || 0) % RESULT.length], width: 2.4, fill: 0.16 };
    if (x.kind === 'marks') return { dot: '#be185d', r: 6, names: true };
    if (x.kind === 'points') return { dot: '#1f5fbf', r: 3.2 };
    return { line: '#4b5563', width: 1.6, fill: 0.14 };
  }
  // one mark on a canvas: the map, the legend and the picture all draw with it
  function mark(c, x, y, r, shape, colour, o = {}) {
    c.beginPath();
    if (shape === 'triangle') { c.moveTo(x, y - r); c.lineTo(x + r, y + r * 0.8); c.lineTo(x - r, y + r * 0.8); c.closePath(); }
    else if (shape === 'square') c.rect(x - r * 0.86, y - r * 0.86, r * 1.72, r * 1.72);
    else if (shape === 'diamond') { c.moveTo(x, y - r * 1.2); c.lineTo(x + r * 1.2, y); c.lineTo(x, y + r * 1.2); c.lineTo(x - r * 1.2, y); c.closePath(); }
    else c.arc(x, y, r, 0, 7);
    c.fillStyle = o.hollow ? '#ffffff' : colour; c.fill();
    c.lineWidth = o.hollow ? 2 : o.ring === undefined ? 1.2 : o.ring; c.strokeStyle = o.hollow ? colour : '#ffffff';
    if (c.lineWidth) c.stroke();
    if (o.code) { c.fillStyle = '#ffffff'; c.font = `700 ${Math.round(r * 1.25)}px "Segoe UI", system-ui, sans-serif`; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillText(o.code, x, y + 0.5); }
  }
  function swatch(c, w, h, x, item) {            // the sign of a layer in the legend; item: one state or class of it
    c.clearRect(0, 0, w, h);
    const m = h / 2, k = lookOf(x);
    if (item && item.fill) { c.fillStyle = item.fill; c.fillRect(1, 2, w - 2, h - 4); return; }
    if (item && item.shape) { mark(c, w / 2, m, 5, item.shape, item.c); return; }
    if (x.key === 'relief') { const g = c.createLinearGradient(0, 0, w, 0); ['#b9c4b4', '#e6e7d6', '#d9d1bd', '#f7f5f0'].forEach((q, i) => g.addColorStop(i / 3, q)); c.fillStyle = g; c.fillRect(1, 2, w - 2, h - 4); return; }
    if (x.key === 'land_left') { c.fillStyle = 'rgba(0,122,116,0.42)'; c.fillRect(1, 2, w - 2, h - 4); return; }
    if (x.key === 'visibility') { const g = c.createLinearGradient(0, 0, w, 0); g.addColorStop(0, '#d9ece9'); g.addColorStop(1, '#005450'); c.fillStyle = g; c.fillRect(1, 2, w - 2, h - 4); return; }
    if (x.classes) { const n = x.classes.length; x.classes.forEach((q, i) => { c.fillStyle = q[1]; c.fillRect(1 + (w - 2) * i / n, 2, (w - 2) / n + 0.5, h - 4); }); return; }
    if (x.kind === 'states') { STATE.forEach((s, i) => mark(c, w * (0.17 + 0.33 * i), m, 3.8, s.shape, s.c, { ring: 0.8 })); return; }
    if (x.kind === 'turbines') { mark(c, w / 2, m, 6, 'circle', '#0F2742', { ring: 1.5 }); return; }
    if (x.kind === 'levels') { [35, 45].forEach((v, i) => { const s = level(v); c.beginPath(); c.moveTo(1, h * (0.32 + 0.36 * i)); c.lineTo(w - 1, h * (0.32 + 0.36 * i)); c.strokeStyle = s.line; c.lineWidth = 1.8; c.stroke(); }); return; }
    const shapes = new Set((x.features || []).map(f => f.geometry.type.replace('Multi', '')));
    if (k.dot && (x.points || x.kind === 'mast' || (shapes.has('Point') && shapes.size === 1))) { mark(c, w / 2, m, Math.min(6, k.r + 1), k.shape || 'circle', k.dot, { hollow: k.hollow, code: k.code }); return; }
    c.save(); c.strokeStyle = k.line; c.lineWidth = Math.min(3, k.width || 1.5); if (k.dash) c.setLineDash(k.dash.map(d => d * 0.7)); c.globalAlpha = k.alpha || 1;
    if (k.fill && !(shapes.size === 1 && shapes.has('LineString'))) { c.globalAlpha = Math.min(1, k.fill * 1.6); c.fillStyle = k.line; c.fillRect(2, 3, w - 4, h - 6); c.globalAlpha = 1; c.strokeRect(2, 3, w - 4, h - 6); }
    else if (x.kind === 'outline') c.strokeRect(2, 3, w - 4, h - 6);
    else { c.beginPath(); c.moveTo(1, m); c.lineTo(w - 1, m); c.stroke(); }
    c.restore();
  }

  // ---------- many points in one path: thousands of buildings cost one drawing and one look-up ----------
  const Dots = L.Path.extend({
    options: { interactive: true, stroke: false },
    initialize(points, draw, options) {          // points: [lat, lon, name, ...]; draw(ctx, x, y, point, chosen); options.id: where a point holds its ID, if not in its name
      L.setOptions(this, options); this._pts = points; this._drawOne = draw; this._sel = -1; this._near = -1;
      const n = points.length; this._m = new Float64Array(2 * n);
      for (let i = 0; i < n; i++) { const s = Math.sin(points[i][0] * Math.PI / 180); this._m[2 * i] = points[i][1] / 360 + 0.5; this._m[2 * i + 1] = 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI); }
      this._llb = L.latLngBounds(points.map(p => [p[0], p[1]]));
    },
    getBounds() { return this._llb; },
    getCenter() { return this._llb.getCenter(); },
    _project() {
      const S = 256 * Math.pow(2, this._map.getZoom()), o = this._map.getPixelOrigin(), n = this._pts.length, xy = this._xy = new Float64Array(2 * n);
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      this._grid = new Map(); const G = 24;
      for (let i = 0; i < n; i++) {
        const x = xy[2 * i] = this._m[2 * i] * S - o.x, y = xy[2 * i + 1] = this._m[2 * i + 1] * S - o.y;
        if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
        const k = Math.floor(x / G) * 100003 + Math.floor(y / G), c = this._grid.get(k); if (c) c.push(i); else this._grid.set(k, [i]);
      }
      const r = (this.options.radius || 5) + 6;
      this._pxBounds = L.bounds([x0 - r, y0 - r], [x1 + r, y1 + r]);
    },
    _update() { if (this._map) this._updatePath(); },
    _updatePath() {
      const R = this._renderer; if (!R._drawing) return;
      const c = R._ctx, b = R._bounds, xy = this._xy, r = (this.options.radius || 5) + 8;
      c.save(); c.setLineDash([]); c.globalAlpha = 1;
      for (let i = 0; i < this._pts.length; i++) { const x = xy[2 * i], y = xy[2 * i + 1]; if (i !== this._sel && x > b.min.x - r && x < b.max.x + r && y > b.min.y - r && y < b.max.y + r) this._drawOne(c, x, y, this._pts[i], false); }
      if (this._sel >= 0) this._drawOne(c, xy[2 * this._sel], xy[2 * this._sel + 1], this._pts[this._sel], true);
      c.restore();
    },
    _containsPoint(p) {
      const G = 24, r = Math.max(6, (this.options.radius || 5) + 2), gx = Math.floor(p.x / G), gy = Math.floor(p.y / G); let best = r * r; this._near = -1;
      for (let a = gx - 1; a <= gx + 1; a++) for (let b = gy - 1; b <= gy + 1; b++) for (const i of this._grid.get(a * 100003 + b) || []) { const d = (this._xy[2 * i] - p.x) ** 2 + (this._xy[2 * i + 1] - p.y) ** 2; if (d <= best) { best = d; this._near = i; } }
      return this._near >= 0;
    },
    near() { return this._near >= 0 ? this._pts[this._near] : null; },
    choose(name) { const i = this.options.id, k = name === null ? -1 : this._pts.findIndex(p => String((i && p[i]) || p[2]) === String(name)); if (k !== this._sel) { this._sel = k; if (this._map) this.redraw(); } return k < 0 ? null : this._pts[k]; },
  });
  // words that stand on the map, with a light edge round them; the ones that would lie over another are left out
  const Words = L.Path.extend({
    options: { interactive: false, stroke: false },
    initialize(items, options) { L.setOptions(this, options); this._items = items; this._llb = L.latLngBounds(items.map(i => [i[0], i[1]])); },
    getBounds() { return this._llb; },
    _project() { this._p = this._items.map(i => this._map.latLngToLayerPoint([i[0], i[1]])); const b = L.bounds(this._p.length ? this._p : [[0, 0]]);      // a map on which nothing has a name
      b.min = b.min.subtract([90, 16]); b.max = b.max.add([90, 16]); this._pxBounds = b; },
    _update() { if (this._map) this._updatePath(); },
    _updatePath() {
      const R = this._renderer; if (!R._drawing || this._map.getZoom() < (this.options.from || 0)) return;
      const c = R._ctx, taken = [], clear = this.options.clear ? this.options.clear() : []; c.save(); c.setLineDash([]); c.globalAlpha = 1; c.font = this.options.font || '600 11.5px "Segoe UI", system-ui, sans-serif'; c.textAlign = 'center'; c.textBaseline = 'middle'; c.lineJoin = 'round';
      this._items.forEach((it, i) => {
        const w = c.measureText(it[2]).width / 2 + 3, x = this._p[i].x, y = this._p[i].y + (this.options.below || 0);
        if (clear.some(t => Math.abs(t.x - x) < 14 + w && Math.abs(t.y - y) < 20) || taken.some(t => Math.abs(t[0] - x) < t[2] + w && Math.abs(t[1] - y) < 14)) return;
        taken.push([x, y, w]); c.strokeStyle = 'rgba(255,255,255,0.9)'; c.lineWidth = 3.2; c.strokeText(it[2], x, y); c.fillStyle = this.options.colour || INK; c.fillText(it[2], x, y);
      });
      c.restore();
    },
    _containsPoint() { return false; },
  });

  const ICONS = {
    whole: '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/>', ruler: '<path d="M3 17 17 3l4 4L7 21zM8 12l2 2M11 9l2 2M14 6l2 2"/>', picture: '<path d="M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4"/><circle cx="15.5" cy="9" r="1.4"/>',
    layers: '<path d="m12 3 9 5-9 5-9-5zM3 12.5l9 5 9-5M3 17l9 5 9-5"/>', big: '<path d="M14 4h6v6M20 4l-8 8M18 14v6H4V6h6"/>',
  };
  const icon = k => `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${ICONS[k]}</svg>`;
  const flat = f => { const g = f.geometry, t = g.type; return t === 'MultiPolygon' ? g.coordinates.map(c => ['Polygon', c]) : t === 'MultiLineString' ? g.coordinates.map(c => ['LineString', c]) : t === 'MultiPoint' ? g.coordinates.map(c => ['Point', c]) : [[t, g.coordinates]]; };
  const ll = c => typeof c[0] === 'number' ? [c[1], c[0]] : c.map(ll);

  // ---------- the map ----------
  // o: { on, keep, url(layer), tiles, bg, setBackground(body), pick(kind, id, about), coords(words), drag(turbine), press(latlng), small, open(), title, notice, tip(turbine) }
  function create(el, d, o) {
    const keep = o.keep || {}, on = keep.on || (keep.on = {});
    let start = new Set(o.on || []), X = d.layers || [];                                     // both change when the same map goes on to another page (M.turn)
    const isOn = x => x.key in on ? on[x.key] : start.has(x.key) || (x.kind === 'baseline' && start.has('baseline') && !x.off);
    el.innerHTML = '';
    el.focus = p => HTMLElement.prototype.focus.call(el, { ...p, preventScroll: true });       // without this the page jumps when the map is first pressed, and the click misses
    const map = L.map(el, { zoomControl: !o.small, attributionControl: true, zoomSnap: 0.25, maxZoom: 19, minZoom: 3, wheelPxPerZoomLevel: 90, dragging: !o.small, scrollWheelZoom: !o.small, doubleClickZoom: !o.small, boxZoom: !o.small, keyboard: !o.small, touchZoom: !o.small });
    map.attributionControl.setPrefix('');
    // The wheel moves the page, also with the pointer over the map. It zooms the map with Ctrl held down, after a click into the map until the
    // pointer leaves it, and where there is nothing to scroll. A wheel that does not zoom says once how it would
    const scrolls = () => { let a = el.parentElement; while (a && !(a.scrollHeight > a.clientHeight + 4 && /auto|scroll/.test(getComputedStyle(a).overflowY))) a = a.parentElement; return !!a; };
    if (!o.small) {
      const word = L.DomUtil.create('div', 'bm-wheel', el); word.hidden = true; word.textContent = 'Click the map, or hold Ctrl, to zoom with the wheel';
      let gone = 0;
      el.addEventListener('pointerdown', () => { keep.hot = true; word.hidden = true; }, true);
      el.addEventListener('pointerleave', () => { keep.hot = false; word.hidden = true; });
      el.addEventListener('wheel', e => {
        if (keep.hot || e.ctrlKey || e.metaKey || !scrolls()) return;
        e.stopImmediatePropagation();                       // the page scrolls, as anywhere else on it
        if (keep.told || e.target.closest('.bm-panel')) return;
        keep.told = true; word.hidden = false; clearTimeout(gone); gone = setTimeout(() => { word.hidden = true; }, 2600);
      }, true);
    }
    map.createPane('bwGround').style.zIndex = 150; map.createPane('bwPictures').style.zIndex = 250;
    ['bwGround', 'bwPictures'].forEach(p => { map.getPane(p).style.pointerEvents = 'none'; });
    const paper = L.canvas({ padding: 0.35, tolerance: 4 }), drawn = {}, M = { map, el, data: d, turbines: [], paper, opt: o, keep };
    // The picture of the ground has a rim, and beside it the map used to show grey bands. Its colour goes on beyond the rim (tone), and the
    // first look goes closer, as long as everything the page is about stays in it, until the picture reaches the edges of the map
    let relief, tone;
    const ground = () => {
      relief = X.find(x => x.key === 'relief'); tone = relief && /^#[0-9a-f]{6}$/i.test(relief.tone || '') ? relief.tone : '';
      const darker = '#' + [1, 3, 5].map(i => Math.round(parseInt(tone.slice(i, i + 2), 16) * 0.86).toString(16).padStart(2, '0')).join('');
      [['--ground', tone], ['--ground-dark', tone && darker]].forEach(([k, v]) => v ? el.style.setProperty(k, v) : el.style.removeProperty(k));
    };
    ground();
    let mine = false;                          // the map moves by itself: only where the user goes is kept
    const go = (c, z) => { mine = true; try { map.setView(c, z, { animate: false }); } finally { mine = false; } keep.at = null; };
    const closest = (about, z0) => {           // the look between z0 and the closest one that still holds everything, with the least ground without a picture
      const R = L.latLngBounds(relief.bounds), S_ = map.getSize(), bar = o.small ? 40 : 56, side = o.small ? 18 : 24, far_ = map.getBoundsZoom(about, false, L.point(2 * side, bar + side));
      let best = null;
      for (let z = z0; z <= Math.max(z0, far_) + 1e-6 && !(best && best.bare < 0.003); z += 0.25) {
        const [r0, r1, a0, a1] = [R.getNorthWest(), R.getSouthEast(), about.getNorthWest(), about.getSouthEast()].map(q => map.project(q, z)), at = a0.add(a1).divideBy(2).subtract([0, (bar - side) / 2]);
        const place = (v, lo, hi, w) => hi - lo >= w ? Math.min(Math.max(v, lo + w / 2), hi - w / 2) : (lo + hi) / 2, p = L.point(place(at.x, r0.x, r1.x, S_.x), place(at.y, r0.y, r1.y, S_.y));
        const f0 = p.subtract(S_.divideBy(2)), f1 = f0.add(S_), holds = a0.x >= f0.x + 14 && a1.x <= f1.x - 14 && a0.y >= f0.y + (o.small ? 14 : 44) && a1.y <= f1.y - 14;
        const bare = 1 - Math.max(0, Math.min(r1.x, f1.x) - Math.max(r0.x, f0.x)) * Math.max(0, Math.min(r1.y, f1.y) - Math.max(r0.y, f0.y)) / (S_.x * S_.y);
        if (holds && (!best || bare < best.bare - 0.004)) best = { c: map.unproject(p, z), z, bare };
      }
      return best;
    };
    // the first look: what the page is about fills the map; nothing smaller than a kilometre and a half across
    const whole = () => {
      let b = d.view ? L.latLngBounds(d.view) : d.bounds ? L.latLngBounds(d.bounds) : null;
      if (!b) { go(d.centre || [0, 20], d.centre ? 12 : 3); return; }
      const about = L.latLngBounds(b.getSouthWest(), b.getNorthEast());
      X.filter(x => x.key === 'study_area' && isOn(x)).forEach(x => (x.features || []).forEach(f => flat(f).forEach(([, c]) => ll(c).flat().forEach(q => about.extend(q)))));
      const c = b.getCenter(), [mx, my] = perDegree(c.lat), dy = 750 / my, dx = 750 / mx;
      b = b.pad(0.14).extend([c.lat - dy, c.lng - dx]).extend([c.lat + dy, c.lng + dx]);
      const z = Math.min(map.getBoundsZoom(b), map.getMaxZoom()), near = relief && isOn(relief) && map.getSize().x && map.getSize().y ? closest(about, z) : null;
      if (near) go(near.c, near.z); else go(b.getCenter(), z);
    };
    if (keep.at) map.setView(keep.at.c, keep.at.z, { animate: false }); else whole();
    map.on('moveend', () => { if (!mine) keep.at = { c: map.getCenter(), z: map.getZoom() }; });

    // one tooltip for whatever lies under the pointer
    const tip = L.tooltip({ sticky: true, className: 'bm-tip', direction: 'top', offset: [0, -8] });
    const say = (words, at) => { if (!words) { tip.remove(); return; } tip.setLatLng(at).setContent(words); if (!map.hasLayer(tip)) tip.addTo(map); };
    const told = (layer, words, click) => {
      layer.on('mousemove mouseover', e => say(words(e), e.latlng)); layer.on('mouseout', () => tip.remove());
      layer.on('click', e => { if (M.busy && M.busy(e.latlng)) { L.DomEvent.stop(e); return; } if (click) { click(e); L.DomEvent.stop(e); } });
    };

    // ---------- drawing a layer ----------
    const spots = () => M.turbines.map(t => map.latLngToLayerPoint(t.marker.getLatLng()));      // where a turbine's number stands: no other words there
    const url = x => o.url(x), about = (x, extra) => ({ layer: x.name, ...extra });
    const dots = (x, pts, k) => {
      const names = k.names && pts.length <= 60, r = k.r, big = pts.length <= 400;
      const p = new Dots(pts, (c, a, b, q, chosen) => { if (chosen) { c.beginPath(); c.arc(a, b, r + 6, 0, 7); c.fillStyle = 'rgba(0,122,116,0.45)'; c.fill(); } mark(c, a, b, chosen ? r + 1.5 : r, k.shape || 'circle', chosen && k.shape !== 'triangle' ? '#007A74' : k.dot, { hollow: k.hollow, code: k.code && map.getZoom() >= 12 ? k.code : '', ring: big ? 1.2 : 0.7 }); }, { renderer: paper, radius: r, id: 4 });
      told(p, () => { const q = p.near(); return q ? `<b>${esc(q[2] || x.name)}</b>${q[3] ? `<br>${esc(q[3])}` : ''}${q[4] ? `<br><small>${esc(q[4])}</small>` : q[2] ? `<br><small>${esc(x.name)}</small>` : ''}` : ''; },
        () => { const q = p.near(); if (q && o.pick) o.pick(x.key === 'homes' ? 'home' : 'place', q[4] || q[2] || x.name, about(x, { lat: q[0], lon: q[1], info: q[3] || '', ...(q[4] ? { name: q[2] } : {}) })); });
      const out = [p];
      if (names) out.push(new Words(pts.filter(q => q[2]).map(q => [q[0], q[1], String(q[2])]), { renderer: paper, below: r + 11, from: 10 }));
      return out;
    };
    const make = {
      picture(x) {
        const pane = x.key === 'relief' ? 'bwGround' : 'bwPictures', im = L.imageOverlay(url(x), x.bounds, { pane, interactive: false, className: 'bm-pic', alt: x.name });
        if (x.key === 'wind') im.on('load', swipe);
        if (x.waits) {                             // worked out at this moment by the program: the map says so until it is there, or why it is not
          const words = `Working out: ${x.name} ...`, late = setTimeout(() => M.said(words), 350), done = () => { clearTimeout(late); if (strip.textContent === words) M.said(''); };
          im.on('load', done);
          im.on('error', async () => { done(); try { const r = await fetch(url(x)), t = await r.text(); let e = ''; try { e = JSON.parse(t).error; } catch (z) { e = ''; } M.said(e || 'This layer could not be drawn.'); } catch (z) { /* the page has gone on */ } });
        }
        return [im];
      },
      lines(x) {                                 // contour lines: fetched when they are first shown
        const g = L.layerGroup(), k = LOOK.contours;
        fetch(url(x)).then(r => r.ok ? r.json() : { lines: [] }).then(c => {
          const each = (c.step_m || 1) * 5, plain = [], main = [], words = [];
          c.lines.forEach(([h, pts]) => { (Math.abs(h % each) < 1e-6 ? main : plain).push(pts); if (pts.length > 14) { const q = pts[Math.floor(pts.length / 2)]; words.push([q[0], q[1], num(h, 0)]); } });
          if (plain.length) g.addLayer(L.polyline(plain, { renderer: paper, color: k.line, weight: k.width, opacity: k.alpha, interactive: false, smoothFactor: 0.6 }));
          if (main.length) g.addLayer(L.polyline(main, { renderer: paper, color: k.line, weight: 1.5, opacity: 0.85, interactive: false, smoothFactor: 0.6 }));
          if (words.length) g.addLayer(new Words(words, { renderer: paper, from: 11.5, clear: spots, colour: '#5d4d3b', font: '500 10.5px "Segoe UI", system-ui, sans-serif' }));
          order();
        }).catch(() => { });
        return [g];
      },
      shapes(x) {
        const k = lookOf(x), out = [], pts = [], words = [];
        (x.features || []).forEach(f => {
          const p = f.properties || {}, name = p.name || p.category || x.name, own = x.kind === 'baseline' && p.id ? String(p.id) : '', s = x.kind === 'levels' ? level(p.level_dba ?? p.level, x.limit) : x.kind === 'states_area' ? { line: '#4b5563', width: 1.2 } : k;
          flat(f).forEach(([t, c]) => {
            if (t === 'Point') { const info = p.status && p.status !== 'Not visited' ? p.status : p.category && p.name ? p.category : ''; pts.push(own ? [c[1], c[0], name, info, own] : [c[1], c[0], p.name || '', info]); return; }
            const st = { renderer: paper, color: s.line, weight: s.width || 1.6, opacity: s.alpha || 1, dashArray: s.dash ? s.dash.join(' ') : null, interactive: x.kind !== 'levels' && x.kind !== 'outline', smoothFactor: 0.6 };
            const g = t === 'Polygon' ? L.polygon(ll(c), { ...st, fill: x.kind !== 'outline', fillColor: x.kind === 'states_area' ? agreedColour(p.state || '') : s.line, fillOpacity: x.kind === 'states_area' ? 0.34 : k.fill || 0.14, fillRule: 'evenodd' }) : L.polyline(ll(c), st);
            if (st.interactive) told(g, () => `<b>${esc(name)}</b>${p.state ? `<br>${esc(cap(p.state))}` : p.category && p.category !== name ? `<br>${esc(p.category)}` : ''}${p.length_m ? `<br>${far(p.length_m)}` : ''}${own ? `<br><small>${esc(own)}</small>` : name !== x.name ? `<br><small>${esc(x.name)}</small>` : ''}`,
              ['area', 'baseline', 'states_area'].includes(x.kind) && o.pick ? e => o.pick('place', own || name, about(x, { lat: e.latlng.lat, lon: e.latlng.lng, info: p.state ? cap(p.state) : p.category || '', status: p.status || '', ...(own ? { name } : {}) })) : null);
            out.push(g);
            if (x.kind === 'levels') { const line = t === 'Polygon' ? c[0] : c; [(a, q) => q[1] < a[1], (a, q) => q[0] < a[0]].forEach(f => { const e = line.reduce((a, q) => f(a, q) ? q : a, line[0]); words.push([e[1], e[0], p.name || String(p.level)]); }); }
          });
        });
        if (pts.length) out.push(...dots(x, pts, k.dot ? k : { ...k, dot: k.line, r: 6 }));
        if (words.length) out.push(new Words(words, { renderer: paper, from: 10, colour: '#7a2a12', clear: spots }));
        return out;
      },
      points(x) { return dots(x, x.points, lookOf(x)); },
      states(x) {                                // homes with a figure: colour and form both say how they stand
        const p = new Dots(x.points, (c, a, b, q, chosen) => { const s = STATE[q[4] || 0], r = q[4] ? 5.5 : 4.2; if (chosen) { c.beginPath(); c.arc(a, b, r + 6, 0, 7); c.fillStyle = 'rgba(0,122,116,0.45)'; c.fill(); } mark(c, a, b, chosen ? r + 1.5 : r, s.shape, s.c); }, { renderer: paper, radius: 6 });
        told(p, () => { const q = p.near(); return q ? `<b>${esc(q[5] || q[2])}</b><br>${num(q[3], 1)} ${esc(x.unit)}<br><small>${esc(stateWords(q[4] || 0, x))}</small>${q[5] ? `<br><small>${esc(q[2])}</small>` : ''}` : ''; }, () => { const q = p.near(); if (q && o.pick) o.pick('home', q[2], about(x, { lat: q[0], lon: q[1], info: `${num(q[3], 1)} ${x.unit}` })); });
        return [p];
      },
      mast() {
        const m = L.marker([d.point.lat, d.point.lon], { icon: L.divIcon({ className: 'sm-mast', html: '<span></span>', iconSize: [16, 16], iconAnchor: [8, 8] }), keyboard: false, zIndexOffset: 200 });
        told(m, () => esc(d.point.label), o.pick ? () => o.pick('place', d.point.label, { layer: 'Measurement', lat: d.point.lat, lon: d.point.lon }) : null);
        return [m];
      },
      turbines() {
        M.turbines = [];
        const rotor = +d.rotor_m || 0, out = [];
        (d.turbines || []).forEach(t => {
          const c = rotor ? L.circle([t.lat, t.lon], { renderer: paper, radius: rotor / 2, color: '#0F2742', weight: 1.2, opacity: 0.8, fillColor: '#ffffff', fillOpacity: 0.35, interactive: false }) : null;
          if (c) out.push(c);
          out.push(M.turbine(t, c));
        });
        return out;
      },
    };
    ['outline', 'area', 'baseline', 'result', 'levels', 'states_area'].forEach(k => { make[k] = make.shapes; }); make.marks = make.points;
    make.kept = x => {                            // a second layout beside the one in use: a ring for every turbine, with its number where there is room
      const c = lookOf(x).dot, p = new Dots(x.points, (g, a, b, q, chosen) => { g.beginPath(); g.arc(a, b, chosen ? 13 : 11, 0, 7); g.lineWidth = chosen ? 4.5 : 3; g.strokeStyle = c; g.stroke(); }, { renderer: paper, radius: 12 });
      told(p, () => { const q = p.near(); return q ? `<b>${esc(q[2])}</b> in ${esc(q[3])}` : ''; }, () => { const q = p.near(); if (q && o.pick) o.pick('place', `${q[2]} · ${q[3]}`, about(x, { lat: q[0], lon: q[1], info: `Turbine ${q[2]} of a kept layout`, name: `${q[2]} in ${q[3]}` })); });
      return [p];
    };
    const titleOf = t => o.drag ? `${t.id}: drag to move` : String(t.id);
    M.turbine = (t, circle) => {                 // one turbine: numbered, chosen with a click, dragged where the page allows it
      const m = L.marker([t.lat, t.lon], { draggable: !!o.drag, title: titleOf(t), icon: L.divIcon({ className: 'sm-turbine' + (t.added ? ' added' : ''), html: `<b>${t.added ? '+' : esc(String(t.id).replace(/^T0?(?=\d)/, '').slice(0, 4))}</b>`, iconSize: [26, 26], iconAnchor: [13, 13] }) });
      const words = o.tip ? o.tip(t) : String(t.id), one = { id: String(t.id), marker: m, lat: t.lat, lon: t.lon, tip: words, circle, added: !!t.added, of: t };
      m.bindTooltip(words, { className: 'bm-tip', direction: 'top', offset: [0, -12] });
      if (circle) m.on('drag', () => circle.setLatLng(m.getLatLng()));
      m.on('dragend', () => { m.getElement().classList.add('moved'); if (o.drag) o.drag(one); });
      m.on('click', e => { if (M.busy && M.busy(m.getLatLng())) { L.DomEvent.stop(e); return; } if (o.pick) o.pick('turbine', one.id, { layer: 'Turbine', lat: m.getLatLng().lat, lon: m.getLatLng().lng }); });
      M.turbines.push(one);
      return m;
    };

    // ---------- on and off, in one order from the ground up ----------
    const RANK = { picture: 0, lines: 1, area: 2, states_area: 2, outline: 6, baseline: 4, shapes: 5, result: 7, levels: 6, points: 8, states: 9, marks: 10, kept: 10.5, turbines: 11, mast: 12 };
    const sorted = () => X.slice().sort((a, b) => (RANK[a.kind] ?? 3) - (RANK[b.kind] ?? 3));
    let stack = sorted();
    const order = () => stack.forEach(x => (drawn[x.key] || []).forEach(l => (l.eachLayer ? l.getLayers() : [l]).forEach(q => { if (q.bringToFront && !(q instanceof L.ImageOverlay)) q.bringToFront(); })));
    function show(x) {
      const want = isOn(x), have = drawn[x.key];
      if (want && !have) { try { drawn[x.key] = make[x.kind] ? make[x.kind](x) : []; } catch (e) { console.warn('Map layer', x.key, e); drawn[x.key] = []; } drawn[x.key].forEach(l => l.addTo(map)); }
      else if (!want && have) { have.forEach(l => l.remove()); delete drawn[x.key]; if (x.kind === 'turbines') M.turbines = []; }
    }
    function credits() {
      map.attributionControl._attributions = {};
      const c = new Set(X.filter(isOn).map(x => x.credit).filter(Boolean));
      if (o.bg.credit_shown) c.add(o.bg.credit_shown);
      map.attributionControl._update();
      const OSM = '© OpenStreetMap contributors', link = `<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">${OSM}</a>`;
      const parts = [...new Set([...c].flatMap(t => t.split('; ')))];
      parts.forEach(t => map.attributionControl.addAttribution(t === OSM ? link + (o.bg.choice === 'streets' ? ' (<a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noopener">report a map issue</a>)' : '') : esc(t)));
      M.credits = parts;
    }
    M.show = (key, want) => { on[key] = want; const x = X.find(q => q.key === key); if (x) show(x); order(); credits(); tiny(); legend(); if (o.after) o.after(); };
    M.isOn = key => { const x = X.find(q => q.key === key); return !!x && isOn(x); };
    // turbines that would lie over each other become small
    function tiny() {
      const t = M.turbines; let least = Infinity;
      for (let i = 0; i < t.length; i++) for (let j = i + 1; j < t.length && t.length <= 160; j++) { const a = map.latLngToLayerPoint(t[i].marker.getLatLng()), b = map.latLngToLayerPoint(t[j].marker.getLatLng()); least = Math.min(least, a.distanceTo(b)); }
      el.classList.toggle('tiny', least < 22 || t.length > 160);
    }
    map.on('zoomend', tiny);
    function swipe() {
      const w = (drawn.wind || [])[0], img = w && w.getElement(), v = keep.swipe ?? 100;
      if (img) img.style.clipPath = v >= 100 ? '' : `inset(0 ${100 - v}% 0 0)`;
    }

    // ---------- the background from the internet ----------
    let behind = null, asked = 0;
    const strip = L.DomUtil.create('div', 'bm-strip', el); strip.hidden = true; strip.setAttribute('role', 'status');
    M.said = words => { strip.hidden = !words; strip.textContent = words || ''; };
    function background() {
      if (behind) { behind.remove(); behind = null; }
      M.said('');
      el.classList.toggle('over-streets', o.bg.choice !== 'terrain');       // the wind and the land let what is behind them through
      if (o.bg.choice !== 'terrain') {
        behind = L.tileLayer(`${o.tiles}${o.bg.choice}/{z}/{x}/{y}?v=${++asked}`, { maxZoom: 19, maxNativeZoom: Math.min(19, o.bg.zoom || 19), updateWhenZooming: false, keepBuffer: 1, className: 'bm-tile' });
        let look = 0;
        behind.on('tileerror', () => { if (look) return; look = setTimeout(async () => { look = 0; try { const v = await o.readBackground(); M.said(v.said); } catch (e) { /* the page has gone on */ } }, 250); });
        behind.addTo(map);
      }
      credits(); tools();
    }
    M.background = () => background();
    async function choose(kind) {
      if (kind === 'streets' && !o.bg.told) {
        ask(`<p>The street pictures come from the server of the OpenStreetMap Foundation (tile.openstreetmap.org): to draw them the program sends it the area you look at, and nothing of your project.</p>`, 'Show the streets', async () => { await o.setBackground({ choice: 'streets' }); background(); });
        return;
      }
      if (kind === 'own') {
        ask(`<label>Address of the tiles<input type="text" name="address" spellcheck="false" autocomplete="off" placeholder="https://…/{z}/{x}/{y}.png" value="${esc(o.bg.address || '')}"></label>
          <label>Credit line it asks for<input type="text" name="credit" autocomplete="off" placeholder="© …" value="${esc(o.bg.credit || '')}"></label>
          <p>XYZ, or the tile address of a WMTS service with {TileMatrix}, {TileCol} and {TileRow}, in web Mercator. The area you look at is sent to that address. Its terms are your matter. It stays in the settings of this computer, never in a project or a report.</p>`, 'Use this source',
          async box => { await o.setBackground({ choice: 'own', address: box.querySelector('[name=address]').value, credit: box.querySelector('[name=credit]').value }); background(); });
        return;
      }
      await o.setBackground({ choice: kind }); background();
    }
    const sheet = L.DomUtil.create('div', 'bm-sheet', el); sheet.hidden = true;
    L.DomEvent.disableClickPropagation(sheet); L.DomEvent.disableScrollPropagation(sheet);
    function ask(html, yes, go) {
      sheet.innerHTML = `<form>${html}<p class="bm-err" role="alert" hidden></p><div class="links"><button class="btn primary small" type="submit">${yes}</button><button class="btn small" type="button" data-no>Stay with the terrain</button></div></form>`;
      sheet.hidden = false; const f = sheet.querySelector('form'); (f.querySelector('input') || f.querySelector('button')).focus();
      const end = () => { sheet.hidden = true; sheet.innerHTML = ''; tools(); };
      f.addEventListener('submit', async e => { e.preventDefault(); try { await go(f); end(); } catch (x) { const p = f.querySelector('.bm-err'); p.hidden = false; p.textContent = x.message; } });
      f.querySelector('[data-no]').addEventListener('click', () => setTimeout(end));
      f.addEventListener('keydown', e => { if (e.key === 'Escape') end(); });
    }

    // ---------- the controls on the map ----------
    const scale = L.DomUtil.create('button', 'bm-scale', el); scale.type = 'button'; scale.dataset.bm = 'layers'; L.DomEvent.disableClickPropagation(scale);
    scale.addEventListener('click', e => act(e));
    // the colours of the wind in one line, and those of the land's agreements, as long as the list with the whole legend is folded
    function colours() {
      const x = X.find(q => q.key === 'wind' && q.classes && isOn(q)), y = X.find(q => q.kind === 'states_area' && (q.features || []).length && isOn(q));
      scale.hidden = o.small || (keep.open && !host) || !(x || y);
      if (scale.hidden) return;
      const has = y ? new Set(y.features.map(f => f.properties.state || 'unknown')) : [], order = Object.keys(AGREED), states = [...has].sort((a, b) => (order.indexOf(a) + 99) % 99 - (order.indexOf(b) + 99) % 99);
      scale.title = `${[x && `${x.name}, m/s`, y && y.name].filter(Boolean).join('. ')}. Press for the whole legend.`;
      scale.innerHTML = (y ? `<div>${states.map(s => `<em style="--c:${agreedColour(s)}">${esc(cap(s))}</em>`).join('')}</div>` : '')
        + (x ? `<div><b>${num(x.low, 1)}</b><span>${x.classes.map(c => `<i style="background:${esc(c[1])};width:${100 / x.classes.length}%"></i>`).join('')}</span><b>${num(x.high, 1)} m/s</b></div>` : '');
    }
    const bar = L.DomUtil.create('div', 'bm-bar', el), panel = L.DomUtil.create('div', 'bm-panel', el), read = L.DomUtil.create('div', 'bm-read', el);
    [bar, panel].forEach(q => { L.DomEvent.disableClickPropagation(q); L.DomEvent.disableScrollPropagation(q); });
    let host = null;
    if (keep.open === undefined) keep.open = false;                                          // the list starts folded: the map is what the page is about
    // short names where the full ones have no room beside the buttons: the credit line names the source on every map
    const tight = () => el.clientWidth < (o.bg.choice === 'own' ? 540 : 480);        // a source of one's own has one button more
    let shorter = tight();
    function tools() {
      shorter = tight();
      if (o.small) { bar.innerHTML = o.open ? `<button type="button" class="bm-btn" data-bm="open">${icon('big')}<span>Open the site map</span></button>` : ''; return; }
      bar.innerHTML = `<label class="bm-bg${o.bg.choice === 'own' ? ' own' : ''}"><span>Background</span><select data-bm="background" aria-label="Background of the map">
          ${[['terrain', 'Terrain only', 'Terrain'], ['streets', 'Streets (OpenStreetMap)', 'Streets'], ['own', 'My own map source', 'My own map']].map(x => [x[0], x[shorter ? 2 : 1]]).map(([k, t]) => `<option value="${k}"${o.bg.choice === k ? ' selected' : ''}>${t}</option>`).join('')}</select></label>
        ${o.bg.choice === 'own' ? '<button type="button" class="bm-btn" data-bm="own" title="Change the address or the credit line of your map source">Change</button>' : ''}
        <button type="button" class="bm-btn" data-bm="whole" title="Whole site" aria-label="Whole site">${icon('whole')}</button>
        <button type="button" class="bm-btn" data-bm="ruler" title="Ruler: measure distances on the map" aria-label="Ruler" aria-pressed="${!!ruler.on}">${icon('ruler')}</button>
        <button type="button" class="bm-btn" data-bm="picture" title="Save the map as a picture, with its legend and credits" aria-label="Save the map as a picture">${icon('picture')}</button>
        <button type="button" class="bm-btn" data-bm="layers" aria-expanded="${!!keep.open}"${host ? ' hidden' : ''}>${icon('layers')}<span>Layers</span></button>`;
    }
    function legend() {
      colours();
      panel.hidden = o.small || !(keep.open || host);
      if (panel.hidden) return;
      const groups = [...new Set(X.map(x => x.group))], y = panel.scrollTop;
      const sub = x => {
        if (!isOn(x)) return '';
        if (x.classes) return `<div class="bm-sub">${x.classes.map((c, i) => `<span><canvas data-sw="${esc(x.key)}" data-i="${i}" width="28" height="14"></canvas>${esc(c[0])}</span>`).join('')}${x.unit ? `<em>${esc(x.unit)}</em>` : ''}</div>${x.key === 'wind' ? `
          <label class="bm-swipe">Swipe over the ground <input type="range" data-bm="swipe" min="0" max="100" value="${keep.swipe ?? 100}"></label>` : ''}`;
        if (x.kind === 'states') return `<div class="bm-sub wide">${STATE.map((s, i) => x.points.some(p => (p[4] || 0) === i) ? `<span><canvas data-sw="${esc(x.key)}" data-i="${i}" width="28" height="14"></canvas>${esc(stateWords(i, x))}</span>` : '').join('')}</div>`;
        if (x.kind === 'states_area') { const n = {}; x.features.forEach(f => { const s = f.properties.state || 'unknown'; n[s] = (n[s] || 0) + 1; }); return `<div class="bm-sub wide">${Object.keys(n).map(s => `<span><canvas data-sw="${esc(x.key)}" data-s="${esc(s)}" width="28" height="14"></canvas>${esc(cap(s))} (${n[s]})</span>`).join('')}</div>`; }
        if (x.key === 'visibility') return `<div class="bm-sub wide"><span>${num(x.low)} (light) to ${num(x.high)} (dark) ${esc(x.unit)}</span></div>`;
        return '';
      };
      panel.innerHTML = `<h3>Layers and legend</h3>${groups.map(g => `<fieldset><legend>${esc(g)}</legend>${X.filter(x => x.group === g).map(x => `<label class="bm-row"><input type="checkbox" data-layer="${esc(x.key)}"${isOn(x) ? ' checked' : ''}><canvas data-sw="${esc(x.key)}" width="28" height="14"></canvas><span>${esc(x.name)}${x.note ? `<small>${esc(x.note)}</small>` : ''}</span></label>${sub(x)}`).join('')}</fieldset>`).join('')}
        ${(d.notes || []).length ? `<p class="bm-note">${d.notes.map(esc).join(' ')}</p>` : ''}
        <p class="bm-note">What is not on the map is not evidence that nothing is there.</p>
        ${o.bg.kept_mb ? `<p class="bm-note">Map pictures kept on this computer: ${num(o.bg.kept_mb, 1)} MB. <button type="button" class="bm-link" data-bm="forget">Remove them</button></p>` : ''}`;
      panel.querySelectorAll('canvas[data-sw]').forEach(c => {
        const x = X.find(q => q.key === c.dataset.sw), i = c.dataset.i, k = window.devicePixelRatio || 1; c.width = 28 * k; c.height = 14 * k; const g = c.getContext('2d'); g.scale(k, k);
        swatch(g, 28, 14, x, c.dataset.s ? { fill: agreedColour(c.dataset.s) } : i === undefined ? null : x.classes ? { fill: x.classes[+i][1] } : STATE[+i]);
      });
      panel.scrollTop = y;
    }
    const act = async e => {
      const b = e.target.closest('[data-bm], [data-layer]'); if (!b) return;
      if (b.dataset.layer) { M.show(b.dataset.layer, b.checked); return; }
      const w = b.dataset.bm;
      try {
        if (w === 'background') { const k = b.value; b.value = o.bg.choice; await choose(k); }
        else if (w === 'own') choose('own');
        else if (w === 'whole') whole();
        else if (w === 'ruler') { ruler.on ? ruler.stop() : ruler.start(); b.setAttribute('aria-pressed', ruler.on); }        // the bar is not drawn again while its own click is still under way: the map would take it for a click of its own
        else if (w === 'layers') { keep.open = !keep.open; legend(); const l = bar.querySelector('[data-bm="layers"]'); if (l) l.setAttribute('aria-expanded', keep.open); }
        else if (w === 'picture') save();
        else if (w === 'open') o.open();
        else if (w === 'swipe') { keep.swipe = +b.value; swipe(); }
        else if (w === 'forget') { await o.setBackground({ forget: true }); legend(); }
      } catch (x) { M.said(x.message); }
    };
    bar.addEventListener('click', e => { if (e.target.tagName !== 'SELECT') act(e); }); bar.addEventListener('change', act);
    panel.addEventListener('change', act); panel.addEventListener('input', e => { if (e.target.dataset.bm === 'swipe') act(e); }); panel.addEventListener('click', e => { if (e.target.closest('button[data-bm]')) act(e); });
    if (!o.small) {
      L.control.scale({ imperial: false, maxWidth: 120 }).addTo(map);
      const n = L.DomUtil.create('div', 'bm-north', el); n.innerHTML = '<svg viewBox="0 0 20 28" aria-hidden="true"><path d="M10 2 16 20 10 16 4 20Z" fill="currentColor"/></svg><b>N</b>'; n.title = 'North is up'; n.setAttribute('aria-label', 'North is up');
      const where = q => { read.textContent = q ? placeWords(q.lat, q.lng) : ''; if (o.coords) o.coords(q ? `${q.lat.toFixed(5)}, ${q.lng.toFixed(5)}` : ''); };
      map.on('mousemove', e => where(e.latlng)); map.on('mouseout', () => where(null)); map.on('move', () => { if (el.contains(document.activeElement) && document.activeElement === el) where(map.getCenter()); });
    } else el.addEventListener('click', e => { if (o.open && !e.target.closest('a')) o.open(); });

    // ---------- the ruler ----------
    const ruler = {
      on: false, pts: [], g: L.layerGroup(),
      start() { this.on = true; this.pts = []; this.g.addTo(map); this.g.clearLayers(); el.classList.add('measuring'); map.doubleClickZoom.disable(); read.classList.add('ruler'); this.words(); },
      stop() { this.on = false; this.g.remove(); el.classList.remove('measuring'); map.doubleClickZoom.enable(); read.classList.remove('ruler'); M.said(''); },
      add(q) { const a = [q.lat, q.lng], l = this.pts[this.pts.length - 1]; if (l && metres(l, a) < 0.5) return; this.pts.push(a); this.draw(); },
      draw() {
        const P = this.pts; this.g.clearLayers();
        if (P.length > 1) this.g.addLayer(L.polyline(P, { renderer: paper, color: '#ffffff', weight: 5, opacity: 0.8, interactive: false })), this.g.addLayer(L.polyline(P, { renderer: paper, color: '#be185d', weight: 2.4, dashArray: '7 5', interactive: false }));
        P.forEach(p => this.g.addLayer(L.circleMarker(p, { renderer: paper, radius: 4, color: '#be185d', weight: 2, fillColor: '#ffffff', fillOpacity: 1, interactive: false })));
        const w = P.slice(1).map((p, i) => [(p[0] + P[i][0]) / 2, (p[1] + P[i][1]) / 2, far(metres(P[i], p))]);
        if (w.length) this.g.addLayer(new Words(w, { renderer: paper, below: -12, colour: '#be185d' }));
        this.words();
      },
      total() { return this.pts.slice(1).reduce((s, p, i) => s + metres(this.pts[i], p), 0); },
      words() { const P = this.pts, n = P.length; M.said(n < 2 ? 'Ruler: click the places to measure between. Press the ruler again to put it away.' : `Ruler: ${far(this.total())}${n > 2 ? ` in ${n - 1} legs, the last ${far(metres(P[n - 2], P[n - 1]))}` : ''}, towards ${num(bearing(P[n - 2], P[n - 1]), 0)}°.`); },
    };
    M.ruler = ruler;
    M.busy = q => { if (ruler.on) { ruler.add(q); return true; } return !!(o.press && o.press(q)); };
    map.on('click', e => { M.busy(e.latlng); });
    el.addEventListener('keydown', e => { if (e.key === 'Escape' && ruler.on) { ruler.stop(); tools(); } });

    // ---------- what is chosen, here and everywhere ----------
    M.choose = (kind, id, move) => {             // move: true goes to it, 'show' only when it is out of sight
      let at = null;
      M.turbines.forEach(t => { const e = t.marker.getElement(), yes = (kind === 'turbine' || kind === 'place') && t.id === String(id); if (e) e.classList.toggle('sel', yes); if (yes) at = t.marker.getLatLng(); });
      Object.keys(drawn).forEach(k => drawn[k].forEach(l => { if (l.choose) { const p = l.choose(kind === 'home' || kind === 'place' ? id : null); if (p) at = at || L.latLng(p[0], p[1]); } }));
      if (at && (move === true || (move === 'show' && !map.getBounds().pad(-0.05).contains(at)))) map.setView(at, Math.max(map.getZoom(), kind === 'home' ? 14 : map.getZoom()), { animate: false });
    };

    // ---------- the map as a picture: what stands on the screen, with its legend, scale, credits and the notice ----------
    async function picture() {
      const k = Math.max(2, window.devicePixelRatio || 1), W = el.clientWidth, H = el.clientHeight, on_ = X.filter(isOn), LW = 270, box = el.getBoundingClientRect();
      const c = document.createElement('canvas'), g = c.getContext('2d'), font = (w, s) => `${w} ${s}px "Segoe UI", system-ui, sans-serif`;
      const wrap = (t, w) => { const out = []; let line = ''; String(t).split(/\s+/).forEach(q => { const n = line ? line + ' ' + q : q; if (g.measureText(n).width > w && line) { out.push(line); line = q; } else line = n; }); if (line) out.push(line); return out; };
      // the legend first: it says how tall the picture has to be
      const rows = [];
      g.font = font(400, 12);
      on_.forEach(x => {
        rows.push({ x, words: wrap(x.name, LW - 62) });
        (x.classes || []).forEach(q => rows.push({ x, item: { fill: q[1] }, words: [q[0]], sub: true }));
        if (x.kind === 'states') STATE.forEach((s, i) => { if (x.points.some(p => (p[4] || 0) === i)) rows.push({ x, item: s, words: wrap(stateWords(i, x), LW - 76), sub: true }); });
        if (x.kind === 'states_area') [...new Set(x.features.map(f => f.properties.state || 'unknown'))].forEach(s => rows.push({ x, item: { fill: agreedColour(s) }, words: [cap(s)], sub: true }));
      });
      const tall = rows.reduce((s, r) => s + r.words.length * 15 + (r.sub ? 1 : 5), 44), head = 46, body = Math.max(H, tall);
      g.font = font(400, 11.5);
      const foot = [...wrap(M.credits.join(' · '), W + LW - 32), ...wrap(o.notice || '', W + LW - 32)], FH = 34 + foot.length * 15;
      c.width = (W + LW) * k; c.height = (head + body + FH) * k; g.scale(k, k);
      g.fillStyle = '#ffffff'; g.fillRect(0, 0, W + LW, head + body + FH);
      g.fillStyle = INK; g.font = font(600, 17); g.textBaseline = 'middle'; g.fillText(o.title || 'Map', 16, 24);
      // the map: ground, background, pictures, shapes, then the turbines
      g.save(); g.beginPath(); g.rect(0, head, W, H); g.clip(); g.translate(0, head); g.fillStyle = tone || '#eceff1'; g.fillRect(0, 0, W, H);
      for (const pane of ['bwGround', 'tilePane', 'bwPictures']) for (const im of map.getPane(pane).querySelectorAll('img')) {
        if (!im.complete || !im.naturalWidth) continue;
        const r = im.getBoundingClientRect(), cut = /inset\(0(?:px)? ([\d.]+)%/.exec(im.style.clipPath || ''), part = cut ? 1 - cut[1] / 100 : 1;
        g.globalAlpha = +getComputedStyle(im).opacity || 1;
        try { if (part > 0) g.drawImage(im, 0, 0, im.naturalWidth * part, im.naturalHeight, r.left - box.left, r.top - box.top, r.width * part, r.height); } catch (e) { /* a picture that cannot be drawn is left out */ }
      }
      g.globalAlpha = 1;
      if (paper._container) { const r = paper._container.getBoundingClientRect(); g.drawImage(paper._container, r.left - box.left, r.top - box.top, r.width, r.height); }
      if (d.point && M.isOn('mast')) { const p = map.latLngToContainerPoint([d.point.lat, d.point.lon]); mark(g, p.x, p.y, 8, 'triangle', '#c2410c'); }
      const small = el.classList.contains('tiny');
      M.turbines.forEach(t => { const p = map.latLngToContainerPoint(t.marker.getLatLng()); mark(g, p.x, p.y, small ? 5 : 12, 'circle', '#0F2742', { ring: 2, code: '' }); if (!small) { g.fillStyle = '#fff'; g.font = font(700, 11); g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(t.added ? '+' : t.id.replace(/^T0?(?=\d)/, '').slice(0, 4), p.x, p.y + 0.5); g.textAlign = 'left'; } });
      // scale and north on the map
      const a = map.containerPointToLatLng([0, H - 30]), b = map.containerPointToLatLng([100, H - 30]), m100 = metres([a.lat, a.lng], [b.lat, b.lng]), nice = [1, 2, 5].flatMap(q => [10, 100, 1000, 10000].map(e => q * e)).sort((p, q) => p - q).filter(v => v <= m100 * 1.4).pop() || 10, len = nice / m100 * 100;
      g.fillStyle = 'rgba(255,255,255,0.85)'; g.fillRect(10, H - 36, len + 20, 26); g.strokeStyle = INK; g.lineWidth = 1.6; g.beginPath(); g.moveTo(20, H - 22); g.lineTo(20, H - 16); g.lineTo(20 + len, H - 16); g.lineTo(20 + len, H - 22); g.stroke();
      g.fillStyle = INK; g.font = font(600, 11); g.textAlign = 'center'; g.fillText(far(nice).replace('.00', '').replace('.0', ''), 20 + len / 2, H - 26); g.textAlign = 'left';
      g.fillStyle = 'rgba(255,255,255,0.85)'; g.fillRect(W - 34, 10, 24, 42); g.fillStyle = INK; g.beginPath(); g.moveTo(W - 22, 14); g.lineTo(W - 16, 32); g.lineTo(W - 22, 28); g.lineTo(W - 28, 32); g.closePath(); g.fill(); g.font = font(700, 11); g.textAlign = 'center'; g.fillText('N', W - 22, 43); g.textAlign = 'left';
      g.restore();
      // the legend and the lines below
      g.fillStyle = INK; g.font = font(600, 13); g.fillText('Legend', W + 18, head + 16);
      let y = head + 36; const s = document.createElement('canvas'); s.width = 28 * k; s.height = 14 * k; const sg = s.getContext('2d'); sg.scale(k, k);
      rows.forEach(r => { swatch(sg, 28, 14, r.x, r.item); const x0 = W + 18 + (r.sub ? 14 : 0); g.drawImage(s, x0, y - 7, 28, 14); g.fillStyle = r.sub ? '#424245' : INK; g.font = font(400, 12); r.words.forEach((t, i) => g.fillText(t, x0 + 36, y + i * 15)); y += r.words.length * 15 + (r.sub ? 1 : 5); });
      y = head + body + 16; g.fillStyle = '#424245'; g.font = font(400, 11.5); foot.forEach(t => { g.fillText(t, 16, y); y += 15; });
      return c;
    }
    M.picture = picture;
    // a picture leaves the program: with a confidential entry in the project it is drawn anew from what may be passed on, off the screen
    async function outward() {
      if (!d.confidential || !o.outward) return picture();
      const q = await o.outward(), own = (d.layers || []).filter(x => x.mine), taken = new Set(own.map(x => x.key)), box = document.createElement('div');
      box.style.cssText = `position:fixed;left:-30000px;top:0;width:${el.clientWidth}px;height:${el.clientHeight}px`; document.body.appendChild(box);
      q.layers = [...q.layers.filter(x => !taken.has(x.key)), ...own]; q.turbines = d.turbines;
      const m = create(box, q, { ...o, keep: { on: { ...on, withheld: true, withheld_cells: true }, at: { c: map.getCenter(), z: map.getZoom() } }, notice: `${o.notice || ''} ${q.said || ''}` });
      try {
        for (let i = 0; i < 80 && [...box.querySelectorAll('img')].some(im => !im.complete); i++) await new Promise(r => setTimeout(r, 50));
        await new Promise(r => setTimeout(r, 120));
        return await m.picture();
      } finally { m.remove(); box.remove(); }
    }
    M.outward = outward;
    async function save() {
      const c = await outward(), blob = await new Promise(r => c.toBlob(r, 'image/png')), a = document.createElement('a');
      a.href = URL.createObjectURL(blob); a.download = `${(o.title || 'Map').replace(/[^\p{L}\p{N} ._-]+/gu, ' ').replace(/\s+/g, ' ').trim()}.png`; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    }

    // ---------- the first drawing ----------
    const plain = () => el.classList.toggle('bm-plain', !X.some(x => x.key === 'relief' && isOn(x)));
    plain(); background(); stack.forEach(show); order(); credits(); tiny(); tools(); legend();

    // The same map goes on to another page, or to a newer state of the project: where it looks, how close, what is chosen and every layer that the
    // user switched stay as they are. The page adds the layers it is about, and says what a click and a drag mean there. It moves only where
    // nothing of what the page is about could be seen.
    M.turn = (now, more) => {
      const other = now !== d;
      Object.assign(o, { on: [], drag: null, press: null, pick: null, tip: null, open: null, title: '', notice: '' }, more);
      start = new Set(o.on || []); tip.remove(); M.said(''); if (ruler.on) ruler.stop();
      if (other) {
        Object.keys(drawn).forEach(k => { drawn[k].forEach(l => l.remove()); delete drawn[k]; });
        M.turbines = []; d = M.data = now; X = now.layers || []; stack = sorted(); ground();
        const b = now.view ? L.latLngBounds(now.view) : now.bounds ? L.latLngBounds(now.bounds) : null;
        if (el.clientWidth && (!b || !map.getBounds().intersects(b))) whole();
      } else {
        M.turbines.filter(t => t.added).forEach(M.drop);                                      // a draft stays with the page it was made on: the turbines stand where they were calculated
        M.turbines.forEach(t => {
          const e = t.marker.getElement();
          t.marker.setLatLng([t.lat, t.lon]); if (t.circle) t.circle.setLatLng([t.lat, t.lon]);
          t.tip = o.tip ? o.tip(t.of) : t.id; t.marker.setTooltipContent(t.tip);
          if (t.marker.dragging) t.marker.dragging[o.drag ? 'enable' : 'disable']();
          if (e) { e.title = titleOf(t); e.classList.remove('moved', 'ruled'); }
        });
      }
      plain(); stack.forEach(show); order(); credits(); tiny(); tools(); legend();
    };
    M.fit = whole;
    // the list of layers in a place of the page (the site map has one), or over the map again
    M.list = place => { host = place || null; panel.classList.toggle('placed', !!host); if (panel.parentElement !== (host || el)) (host || el).appendChild(panel); const l = bar.querySelector('[data-bm="layers"]'); if (l) l.hidden = !!host; legend(); };
    M.add = t => { const m = M.turbine({ ...t, added: true }, null); m.addTo(map); (drawn.turbines = drawn.turbines || []).push(m); return M.turbines[M.turbines.length - 1]; };
    M.drop = one => { one.marker.remove(); M.turbines = M.turbines.filter(t => t !== one); drawn.turbines = (drawn.turbines || []).filter(l => l !== one.marker); };
    M.resized = () => { if (!el.clientWidth) return; if (shorter !== tight()) tools(); mine = true; try { map.invalidateSize({ pan: false }); if (keep.at) map.setView(keep.at.c, keep.at.z, { animate: false }); } finally { mine = false; } if (!keep.at) whole(); };      // the first look fits the new size; where the user has gone stays in the middle
    const watch = window.ResizeObserver ? new ResizeObserver(() => M.resized()) : null;
    const line = map.attributionControl.getContainer(), lineWatch = window.ResizeObserver ? new ResizeObserver(() => el.style.setProperty('--credit', `${line.offsetHeight}px`)) : null;
    if (lineWatch) lineWatch.observe(line);
    if (watch) watch.observe(el);
    // a map that goes in the middle of a zoom: its library would come back to it a quarter of a second later, and it is no longer there
    M.remove = () => { [watch, lineWatch].forEach(w => w && w.disconnect()); map._animatingZoom = false; map.remove(); panel.remove(); el.innerHTML = ''; };
    return M;
  }

  window.BWMap = { create, utm, placeWords, metres, bearing, Dots, Words };
})();
