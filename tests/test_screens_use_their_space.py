"""Every screen in the browser at the widths people have, light and dark: rows that are filled, cards as tall as what
they hold, no page half empty, nothing cut, no name of the program's own on the screen, and the twelve modules there at
once after a fresh start."""
import json
import re
import subprocess
import sys

import pytest

import on_screen
from bohemian_wind import demos, modules
from bohemian_wind.toolbox import listed

pytestmark = pytest.mark.screen
WIDTHS = (1024, 1366, 1536, 1920)
HEIGHT = {1024: 768, 1366: 768, 1536: 864, 1920: 1080}
WS = [f"ws:{w}" for w in modules.WORKSPACES]
MODS = [f"mod:{k}" for k in modules.KEYS]
OF_A_PROJECT = ["home", "sitemap", "data", "longterm", "map", "layout", "environment", "compare", "scenarios", "reports"]
SOME_TOOLS = ["tool:mast_position", "tool:cfd_cell_check", "tool:site_check", "tool:noise_receptors", "tool:layout_search", "tool:mast"]

# what is wrong with the text on the screen: cut by its own box or by one round it, past the edge of the window, or a key
FAULTS = r"""keys => {
  const out = [], W = innerWidth, seen = new Set();
  if (document.scrollingElement.scrollWidth > W + 1) out.push('the page scrolls sideways');
  const m = document.querySelector('#main'); if (m.scrollWidth > m.clientWidth + 1) out.push('the page scrolls sideways inside its frame by ' + (m.scrollWidth - m.clientWidth));
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), R = document.createRange();
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    const el = n.parentElement, t = n.textContent.trim();
    if (!t || !el || el.closest('script, style, svg, [hidden], .sr, .skip, .leaflet-pane, .logbox, option, #toast')) continue;
    if (!el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) continue;
    for (const k of keys) if (t.includes(k)) out.push(`a key on the screen: "${t.slice(0, 60)}"`);
    R.selectNodeContents(n);
    for (const r of R.getClientRects()) {
      if (r.width < 1) continue;
      let why = '', own = false;
      for (let a = el; a && !why && a !== document.body; a = a.parentElement) {
        const c = getComputedStyle(a), b = a.getBoundingClientRect();
        if (['auto', 'scroll'].includes(c.overflowX) && a !== m) { own = true; break; }              // a wide table in a box of its own that scrolls
        if (c.display === 'inline' || c.display === 'contents') continue;
        if (r.right > b.right + 1.5 || r.left < b.left - 1.5) why = 'wider than its box';
        else if (['hidden', 'clip'].includes(c.overflowY) && (r.bottom > b.bottom + 3 || r.top < b.top - 3)) why = 'cut at the bottom';
        if (a === m) break;
      }
      if (!why && !own && (r.right > W + 1 || r.left < -1)) why = 'past the edge of the window';
      if (!why && getComputedStyle(el).textOverflow === 'ellipsis' && el.scrollWidth > el.clientWidth + 1) why = 'cut with dots';
      const say = why && `${why}: "${t.slice(0, 60)}" in ${el.closest('[id]')?.id || ''} .${el.className || el.tagName}`;
      if (say && !seen.has(say)) { seen.add(say); out.push(say); }
    }
  }
  return out;
}"""

# rows of cards: how much of its container each fills; and the height between a card's question and its first tool, in lines
ROWS = r"""() => [...document.querySelectorAll('.modgrid')].filter(g => g.checkVisibility()).flatMap(g => {
  const W = g.getBoundingClientRect().width, rows = {};
  for (const c of g.querySelectorAll('.modcard')) { const r = c.getBoundingClientRect(); (rows[Math.round(r.top)] = rows[Math.round(r.top)] || []).push([r.left, r.right, r.width]); }
  return Object.values(rows).map(a => ({ fill: (Math.max(...a.map(x => x[1])) - Math.min(...a.map(x => x[0]))) / W, n: a.length, widths: a.map(x => Math.round(x[2])) })); })"""
GAPS = r"""() => [...document.querySelectorAll('.modcard')].filter(c => c.checkVisibility()).map(c => {
  const q = c.querySelector('p'), b = c.querySelector('li button'), R = document.createRange(), line = parseFloat(getComputedStyle(q).lineHeight);
  R.selectNodeContents(q); const y0 = Math.max(...[...R.getClientRects()].map(r => r.bottom)); R.selectNodeContents(b); const y1 = R.getClientRects()[0].top;
  return { card: c.querySelector('h3').textContent, lines: (y1 - y0) / line }; })"""
# the share of the main area that shows something: a grid of points, each on a thing or on the bare page
FILLED = r"""() => { const m = document.querySelector('#main'), b = m.getBoundingClientRect(); let on = 0, all = 0;
  const bare = e => !e || e === m || e.matches('.page, .page > header, .msplit, .mside, .mwide, .mapside, .modgrid, .modset, .modsets, .wsplit, .wsalone, .tiles, .links, .settings-grid, .toolgrid, h2, ul');
  for (let i = 0; i < 40; i++) for (let j = 0; j < 40; j++) { const x = b.left + (i + .5) / 40 * m.clientWidth, y = b.top + (j + .5) / 40 * m.clientHeight; all++; if (!bare(document.elementFromPoint(x, y))) on++; }
  return on / all; }"""


@pytest.fixture(scope="module")
def running(tmp_path_factory):
    """The program with a finished demonstration, and once more with no project."""
    home = tmp_path_factory.mktemp("user")
    project = home / "projects" / "sujawal"
    p = demos.create("pakistan-sujawal", project)
    for step in ("data", "longterm", "map", "layout", "environment"):
        p.run(step, log=lambda _: None)
    with on_screen.browser() as b, on_screen.Program(home, project) as with_one, on_screen.Program(tmp_path_factory.mktemp("other"), None) as without:
        yield b, {"project": with_one, "none": without}


def keys() -> list:
    return ["tool:", "mod:", "ws:"] + [t["key"] for t in listed.read() if "_" in t["key"]]


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", WIDTHS)
def test_every_screen_at_every_width(running, width, theme):
    b, programs = running
    wrong = []
    for which, app in programs.items():
        page = on_screen.page_of(b, app.url, width, HEIGHT[width], theme)
        page.wait_for_function("document.querySelector('#rail') !== null")
        for view in ["toolbox", *WS, *MODS, *(OF_A_PROJECT if which == "project" else ["home"]), *SOME_TOOLS]:
            on_screen.go(page, view)
            page.wait_for_function("!/Opening its form|Reading where/.test(document.querySelector('#main').textContent)", timeout=30_000)
            page.wait_for_timeout(120)
            at = f"{view} ({which}, {width} px, {theme})"
            wrong += [f"{at}: {f}" for f in page.evaluate(FAULTS, keys())]
            wrong += [f"{at}: a row of {r['n']} cards fills {100 * r['fill']:.0f} % of its width" for r in page.evaluate(ROWS) if r["fill"] < 0.85]
            wrong += [f"{at}: cards {r['widths']} px wide" for r in page.evaluate(ROWS) if not all(250 <= w <= 460 for w in r["widths"])]
            wrong += [f"{at}: {g['lines']:.1f} empty lines between the question and the first tool of {g['card']}" for g in page.evaluate(GAPS) if g["lines"] > 1.0]
            if which == "project" and view.startswith("mod:"):
                share = page.evaluate(FILLED)
                if share < 0.5:
                    wrong.append(f"{at}: {100 * (1 - share):.0f} % of the page is empty")
        wrong += [f"{which}, {width} px, {theme}: {f}" for f in page.faults]
        page.context.close()
    assert not wrong, f"{len(wrong)} faults:\n" + "\n".join(wrong[:60])


# ---------- a page is not half empty, and a map has no grey bands ----------

SPLITS = r"""() => { const map = document.querySelector('.msplit #sitemap'); if (!map) return null; const split = map.closest('.msplit'), side = [...split.children].find(c => !c.contains(map));
  const things = [...side.children].filter(c => c.getBoundingClientRect().height > 0).map(c => c.getBoundingClientRect()); if (Math.abs(side.getBoundingClientRect().top - map.getBoundingClientRect().top) > 60) return null;      // one under the other
  return (Math.max(...things.map(r => r.bottom)) - side.getBoundingClientRect().top) / map.getBoundingClientRect().height; }"""


@pytest.mark.parametrize("width", WIDTHS[1:])
def test_no_map_stands_beside_an_almost_empty_column(running, width):
    b, programs = running
    page, seen = on_screen.page_of(b, programs["project"].url, width, HEIGHT[width]), {}
    for view in MODS:
        on_screen.go(page, view)
        page.wait_for_function("!/Reading where/.test(document.querySelector('#main').textContent)", timeout=30_000)
        page.wait_for_timeout(150)
        seen[view] = page.evaluate(SPLITS)
    assert seen["mod:campaign"] is not None and sum(v is not None for v in seen.values()) >= 3, seen
    low = {k: round(v, 2) for k, v in seen.items() if v is not None and v < 0.45}
    assert not low, f"{width} px: the column is this much as tall as the map beside it: {low}"
    on_screen.go(page, "mod:campaign")
    page.wait_for_selector("#main .said-list")
    card = page.inner_text("#main .said-list")
    assert "What a mast and its place need" in page.inner_text("#main") and "Land." in card and "Calibration." in card
    page.context.close()


@pytest.mark.parametrize("width", WIDTHS)
def test_a_settings_card_that_stands_alone_uses_the_whole_width(running, width):
    b, programs = running
    page, alone = on_screen.page_of(b, programs["project"].url, width, HEIGHT[width]), []
    for view in ("data", "longterm", "map", "layout", "environment"):
        on_screen.go(page, view)
        page.wait_for_selector("#main details.settings")
        # opened and measured in one go: the page may be drawn again in between, when its map is there
        for r in page.evaluate("""() => { document.querySelectorAll('#main details').forEach(d => { d.open = true; }); return [...document.querySelectorAll('#main .settings-grid')].filter(g => g.checkVisibility()).map(g => { const W = g.getBoundingClientRect().width, cards = [...g.children].filter(c => c.getBoundingClientRect().height);
              const c = cards[0].getBoundingClientRect(), pad = parseFloat(getComputedStyle(cards[0]).paddingLeft), f = [...cards[0].querySelectorAll('input, select, .choice, .with-btn')].filter(e => e.checkVisibility()).map(e => e.getBoundingClientRect());
              return { n: cards.length, card: c.width / W, fields: (Math.max(...f.map(x => x.right)) - Math.min(...f.map(x => x.left))) / (c.width - 2 * pad) }; }); }"""):
            if r["n"] == 1:
                alone.append(view)
                assert r["card"] > 0.98 and r["fields"] > 0.9, (width, view, r)
    assert "map" in alone, alone
    page.context.close()


GROUND = r"""() => { const el = document.querySelector('#sitemap'), m = el.getBoundingClientRect(), im = [...el.querySelectorAll('img.bm-pic')].find(i => /relief/i.test(i.alt)); if (!im || !im.complete) return null; const r = im.getBoundingClientRect();
  const w = Math.max(0, Math.min(r.right, m.right) - Math.max(r.left, m.left)), h = Math.max(0, Math.min(r.bottom, m.bottom) - Math.max(r.top, m.top)), pairs = [], bands = {};
  const free = (x, y) => { const e = document.elementFromPoint(x, y); return e && (e === el || (el.contains(e) && !e.closest('.leaflet-control, .sm-turbine, .sm-mast') && e.tagName !== 'BUTTON' && !e.closest('.bm-bar, .bm-legend, button'))); };      // nothing of the page lies over the map there
  [['left', r.left - m.left, k => [r.left, m.top + m.height * k], [-1, 0]], ['right', m.right - r.right, k => [r.right, m.top + m.height * k], [1, 0]],
   ['top', r.top - m.top, k => [m.left + m.width * k, r.top], [0, -1]], ['bottom', m.bottom - r.bottom, k => [m.left + m.width * k, r.bottom], [0, 1]]].forEach(([side, wide, at, [ux, uy]]) => {
    if (wide <= 24) return; bands[side] = wide;
    for (let i = 1; i < 40; i++) { const [x, y] = at(i / 40), a = [x + 9 * ux, y + 9 * uy], b = [x - 7 * ux, y - 7 * uy]; if (free(...a) && free(...b)) pairs.push([side, a, b]); } });
  const T = [...el.querySelectorAll('.sm-turbine')].map(t => t.getBoundingClientRect());
  return { bare: 1 - w * h / (m.width * m.height), bands, pairs, turbines: T.length, all: T.every(q => q.left >= m.left && q.right <= m.right && q.top >= m.top && q.bottom <= m.bottom) }; }"""


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", (1366, 1920))
def test_no_grey_bands_round_the_ground(running, width, theme):
    """The picture of the terrain reaches the edges of the map wherever the turbines still fit then; elsewhere the ground's own colour goes on."""
    import io
    from statistics import median

    from PIL import Image
    b, programs = running
    page, covered, looked = on_screen.page_of(b, programs["project"].url, width, HEIGHT[width], theme), {}, 0
    for view in ("home", "mod:campaign", "mod:flow", "map", "sitemap", "layout"):
        on_screen.go(page, view)
        page.wait_for_selector("#sitemap .leaflet-map-pane", state="attached", timeout=30_000)
        on_screen.until(lambda: page.evaluate(GROUND), 30, f"no ground on the map of {view}")
        page.evaluate("() => document.querySelector('#sitemap').scrollIntoView({ block: 'center' })")
        page.wait_for_timeout(500)
        g = page.evaluate(GROUND)
        assert g["turbines"] and g["all"], (view, width, "a turbine lies outside the first look")
        covered[view] = g["bare"] < 0.01
        im = Image.open(io.BytesIO(page.screenshot())).convert("RGB")
        for side in g["bands"]:                                         # the colour of the band beside that of the ground's rim, as they stand on the screen
            two = [(im.getpixel((int(a[0]), int(a[1]))), im.getpixel((int(c[0]), int(c[1])))) for s, a, c in g["pairs"] if s == side and 0 <= min(*a, *c) and max(a[0], c[0]) < width and max(a[1], c[1]) < HEIGHT[width]]
            if len(two) < 5:                                            # the page's own buttons lie over it, or it is not in the window
                continue
            looked += 1
            apart = max(abs(median(p[i] for p, _ in two) - median(q[i] for _, q in two)) for i in range(3))
            assert apart <= 8, f"{view}, {width} px, {theme}: the band on the {side} is {apart:.0f} of 255 away from the ground beside it"
    assert covered["mod:campaign"] and (covered["home"] or width < 1920) and looked, (covered, looked)
    page.context.close()


def test_the_top_bar_is_never_cut(running):
    b, programs = running
    page = on_screen.page_of(b, programs["project"].url)
    for width in range(760, 1921, 20):
        page.set_viewport_size({"width": width, "height": 800})
        page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")      # the bar fits itself when the window has changed
        out = page.evaluate("""() => { const out = [], box = s => document.querySelector(s).getBoundingClientRect();
          for (const e of document.querySelectorAll('#topbar *')) { const r = e.getBoundingClientRect(); if (r.width && (r.right > innerWidth + 0.5 || r.left < -0.5)) out.push(e.className || e.tagName); }
          if (box('.brand').right > box('.wsm').left + 0.5 || box('.wsm').right > box('.tb-acts').left + 0.5) out.push('one over the other'); return out; }""")
        assert not out, (width, out)


def test_a_long_list_folds_and_opens(running):
    b, programs = running
    page = on_screen.page_of(b, programs["project"].url)
    on_screen.go(page, "ws:Design")
    card = page.locator(".modcard", has_text="Micrositing and energy")
    assert card.locator("li").count() == 7
    more = card.locator(".mc-more")
    n = int(re.search(r"Show all (\d+)", more.inner_text()).group(1))
    more.click()
    card = page.locator(".modcard", has_text="Micrositing and energy")
    assert card.locator("li").count() == n > 10 and card.locator(".mc-more").inner_text() == "Show fewer"
    card.locator(".mc-more").click()
    assert page.locator(".modcard", has_text="Micrositing and energy").locator("li").count() == 7


def test_the_twelve_modules_and_a_form_are_there_at_once_after_a_fresh_start(running, tmp_path):
    """The marks: the cards within one second and a tool's form within two, the first time they are opened."""
    b = running[0]
    with on_screen.Program(tmp_path) as app:
        page = b.new_context(viewport={"width": 1366, "height": 768}, bypass_csp=True).new_page()
        page.goto(app.url)
        page.wait_for_selector("[data-go=toolbox]", timeout=120_000)
        took = """async ([click, there]) => { const t = performance.now(); document.querySelector(click).click();
            while (!document.querySelector(there)) { if (performance.now() - t > 20000) break; await new Promise(requestAnimationFrame); } return (performance.now() - t) / 1000; }"""
        cards = page.evaluate(took, ["[data-go=toolbox]", "#main .toolbox-page .modcard li button"])
        form = page.evaluate(took, ["#main [data-go='tool:site_check']", "#main .toolform input"])
        print(f"cards {cards:.3f} s, form {form:.3f} s")
        assert cards <= 1.0 and form <= 2.0, (cards, form)
        page.wait_for_function("document.querySelector('#main .toolform') !== null")
        on_screen.go(page, "toolbox")
        page.wait_for_selector("#tb-more .models-cat", timeout=60_000)                          # the models and the runs follow by themselves


# ---------- the list of tools ----------

def test_no_calculation_library_is_loaded_to_draw_a_list():
    code = ("import sys, json; from bohemian_wind import modules, toolbox; n = sum(len(m['items']) for m in modules.listing()); t = [modules.title('tool:mast'), len(toolbox.listing())]; "
            "print(json.dumps([n, t, [m for m in ('numpy', 'pandas', 'scipy', 'matplotlib', 'xarray', 'py_wake') if m in sys.modules], [m for m in sys.modules if m.startswith('bohemian_wind.toolbox.')]]))")
    r = subprocess.run([sys.executable, "-c", code], cwd=on_screen.REPO, capture_output=True, text=True, timeout=120)
    n, t, heavy, tools = json.loads(r.stdout)
    assert n > 60 and t == ["Mast analysis", len(listed.NEEDS)] and heavy == [] and tools == ["bohemian_wind.toolbox.listed"], r.stdout + r.stderr


def test_the_list_made_with_the_program_is_the_one_the_tools_give():
    assert listed.read() == listed.make(), "a tool has changed: run python -m bohemian_wind.toolbox.listed"
    assert set(listed.NEEDS) == {t["key"] for t in listed.read()}
    assert all(t["needs"] and t["gives"] and not t["needs"].endswith(".") for t in listed.read())
    for t in listed.read():                                                                        # the file that is loaded when the tool is run
        assert f'"{t["key"]}"' in listed.FILE.with_name(t["file"] + ".py").read_text(encoding="utf-8"), t["key"]


def test_one_tool_is_loaded_alone(tmp_path):
    code = "import sys; from bohemian_wind import toolbox; t = toolbox.get('screening_profiles'); print(t.title, len([m for m in sys.modules if m.startswith('bohemian_wind.toolbox.')]))"
    r = subprocess.run([sys.executable, "-c", code], cwd=on_screen.REPO, capture_output=True, text=True, timeout=120)
    title, n = r.stdout.rsplit(" ", 1)
    assert title == "Screening profiles" and int(n) < 12, r.stdout + r.stderr


def test_a_trial_build_says_so_in_its_foot_line_at_every_width(running):
    """The program as a trial setup would answer: the foot line names the commit, and nothing beside it is cut."""
    b, programs = running

    def as_trial(route):
        got = route.fetch()
        body = got.json()
        body["app"]["trial"] = "1a2b3c4"
        route.fulfill(status=200, json=body)
    for width in WIDTHS:
        page = on_screen.page_of(b, programs["project"].url, width, HEIGHT[width])
        assert "Trial" not in page.inner_text("#foot")                                   # this copy is none
        page.route("**/api/state", as_trial)
        page.reload()
        page.wait_for_function("() => /Trial 1a2b3c4: not a release/.test(document.querySelector('#foot').innerText)", timeout=60_000)
        assert not page.evaluate(FAULTS, keys()), width
        assert "Not for financing decisions" in page.inner_text("#foot") and page.locator("#foot [data-notice]").is_visible()
        page.context.close()


FOOT = r"""() => { const f = document.querySelector('#foot').getBoundingClientRect(), whole = s => { const e = document.querySelector('#foot ' + s); if (!e) return false; const r = e.getBoundingClientRect(); return r.width > 0 && r.left >= f.left - 0.5 && r.right <= f.right + 0.5 && e.scrollWidth <= e.clientWidth + 1; };
  const bits = [...document.querySelectorAll('#foot .bit')].filter(b => b.checkVisibility()), box = document.querySelector('#foot .bits').getBoundingClientRect(), stop = document.querySelector('#foot .stop'), s = stop && stop.getBoundingClientRect();
  return { notice: whole('.notice-s'), button: whole('[data-notice]'), stop: !!s && s.width > 20 && s.right <= box.right + 0.5, cut: bits.filter(b => b.getBoundingClientRect().right > box.right + 0.5).map(b => b.innerText) }; }"""


@pytest.mark.parametrize("trial", ["", "1a2b3c4"])
def test_the_notice_and_stop_stand_whole_in_the_foot_line_while_something_works(running, trial):
    """A tool with a long name at work, in the program and in a trial of it: at every width the notice, the button beside it and
    "Stop" are there whole, and the working card stands apart from the form under it."""
    b, programs = running
    app = programs["project"]
    job = {"id": 1, "steps": ["tool:cfd_cell_check"], "titles": ["CFD: does the size of the cells matter?"], "stop": "now", "stopping": False, "current": "tool:cfd_cell_check", "done": [], "status": "running",
           "tool": "cfd_cell_check", "log": ["Cells of 200 m, wind from 240 degrees ..."], "seconds": 12.0}

    def at_work(route):
        body = route.fetch().json()
        body["app"]["trial"], body["job"] = trial, job
        route.fulfill(status=200, json=body)
    page = on_screen.page_of(b, app.url)
    page.route("**/api/state", at_work)
    page.route("**/api/job*", lambda r: r.fulfill(status=200, json={**job, "log": []}))
    page.reload()
    page.wait_for_function("() => /Working: CFD/.test(document.querySelector('#foot').innerText)", timeout=60_000)
    on_screen.go(page, "tool:cfd_cell_check")
    page.wait_for_selector(".workcard", timeout=30_000)
    for width in range(800, 1921, 40):
        page.set_viewport_size({"width": width, "height": 800})
        page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
        seen = page.evaluate(FOOT)
        assert seen == {"notice": True, "button": True, "stop": True, "cut": []}, (width, seen)
        gap = page.evaluate("() => { const w = document.querySelector('.workcard').getBoundingClientRect(), f = document.querySelector('.toolform').getBoundingClientRect(); return [f.top - w.bottom, f.width - w.width]; }")
        assert 8 <= gap[0] <= 24 and abs(gap[1]) < 1, (width, gap)
    assert not page.faults
    page.context.close()
