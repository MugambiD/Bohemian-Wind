"""Five demonstration projects on real, public wind measurements.

Each demonstration is one public met mast from the World Bank's wind measurement campaigns, published on
ENERGYDATA.info under a project funded by the Energy Sector Management Assistance Program (ESMAP), licensed
CC BY 4.0. The mast's quality-controlled file is cut to its most complete twelve calendar months; its rows are
kept as published, and only the turbulence-intensity columns (a standard deviation divided by a mean) are left out.

Beside the mast file, each demonstration carries what the program needs to run every step without the internet:
- the NASA POWER reference for the site (MERRA-2 wind at 50 m; public domain), for the long-term step;
- the terrain round the site (SRTM, courtesy of the U.S. Geological Survey), as the program's own grid;
- the buildings round the site (OpenStreetMap, ODbL, and Microsoft's Global ML Building Footprints, CDLA Permissive 2.0);
- where it was run, a CFD wind map (OpenFOAM, run as a separate program, quick 200 m cells).

[COMPLIANCE] Developer screening estimates on public data, for learning the program. They are not assessments of
these sites, not accredited or bankable, and not for financing decisions.
"""
from __future__ import annotations

import json
import lzma
import shutil
from pathlib import Path

from .project import Project, ProjectError

YEAR = 2027                                             # the year of the shadow flicker: a project takes the next one, and a demonstration shows the same figures whenever it is opened
DATA = Path(__file__).resolve().parent / "demo_sites"
CREDIT = ("Mast data: World Bank via ENERGYDATA.info, under a project funded by the Energy Sector Management "
          "Assistance Program (ESMAP), CC BY 4.0; cut to twelve months, turbulence-intensity columns left out. "
          "Long-term reference: NASA Langley Research Center POWER Project (MERRA-2). Terrain: SRTM, courtesy of the "
          "U.S. Geological Survey. Buildings: OpenStreetMap contributors, ODbL, and Microsoft Global ML Building "
          "Footprints, CDLA Permissive 2.0.")

# the order is the order on the screen: one site for each kind of ground
SITES = (
    {"key": "pakistan-sujawal", "name": "Sujawal, Pakistan", "country": "Pakistan", "terrain": "Coastal plain", "workflow": "farm",
     "about": "Flat land near the Arabian Sea with a strong, steady monsoon wind.",
     "shows": "Wakes in a strong wind, a long-term reference that follows the mast closely, and homes spread "
              "across open farmland."},
    {"key": "zambia-mpika", "name": "Mpika, Zambia", "country": "Zambia", "terrain": "Plateau", "workflow": "measure",
     "about": "Open woodland on a high plateau, with a mast of the classic layout (two cups at each height).",
     "shows": "Two cups per height compared and the one outside the mast's wake chosen; the seasons of a "
              "trade-wind climate."},
    {"key": "ethiopia-adigala", "name": "Adigala, Ethiopia", "country": "Ethiopia", "terrain": "Dry lowland hills", "workflow": "measure",
     "about": "Dry hills of the Somali region below the Ethiopian escarpment.",
     "shows": "A shorter campaign (eleven full months) and what the checks say about a wind vane whose "
              "directions do not agree with the reanalysis."},
    {"key": "nepal-kagbeni", "name": "Kagbeni, Nepal", "country": "Nepal", "terrain": "Himalayan valley", "workflow": "flow",
     "about": "A mast at about 3,000 m in the Kali Gandaki valley, where a strong valley wind blows each afternoon.",
     "shows": "Steep terrain: the own linear model warns, and the CFD map shows what the mountains do to the wind. "
              "A top cup dead for four months: the 60 m cup, with the whole year, is worked from instead."},
    {"key": "png-launakalana", "name": "Launakalana, Papua New Guinea", "country": "Papua New Guinea",
     "terrain": "Tropical coast", "workflow": "compare",
     "about": "A coastal site in the tropics with a light wind.",
     "shows": "What the program says when the wind is marginal and the long-term reference follows the mast "
              "loosely."},
)
KEYS = tuple(s["key"] for s in SITES)


def _manifest(key: str) -> dict | None:
    f = DATA / key / "demo.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None


def catalogue() -> list:
    """The demonstrations that came with this copy of the program, for the screen: what each is and shows."""
    out = []
    for site in SITES:
        m = _manifest(site["key"])
        if not m:
            continue
        sel = m.get("selection") or {}
        out.append({**site, "window": sel.get("window"), "top_height_m": sel.get("top_height_m"),
                    "records": sel.get("rows"), "valid_top_records": sel.get("valid_top_records"),
                    "cfd": (DATA / site["key"] / "cfd" / "cfd.npz").is_file(), "folder_name": m.get("folder_name") or site["name"]})
    return out


def site(key: str) -> dict:
    for s in SITES:
        if s["key"] == key:
            return s
    raise ProjectError(f"There is no demonstration called '{key}'. Choose one of: {', '.join(KEYS)}.")


def _copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix == ".xz":                               # the mast file travels compressed and is unpacked as published
        with lzma.open(src, "rb") as fi, open(dst.with_suffix(""), "wb") as fo:
            shutil.copyfileobj(fi, fo)
    else:
        shutil.copy2(src, dst)


def create(key: str, folder, log=lambda m: None) -> Project:
    """A demonstration project in folder (which must not hold a project yet), ready to run every step offline."""
    meta = site(key)
    m = _manifest(key)
    if not m:
        raise ProjectError(f"The files of the demonstration '{meta['name']}' are not in this copy of the program.")
    folder = Path(folder)
    project = Project.create(folder, meta["name"])
    src = DATA / key
    log(f"Copying the public records of {meta['name']} ...")
    for f in sorted(src.rglob("*")):
        rel = f.relative_to(src)
        if f.is_file() and rel.parts[0] in ("data", "longterm", "terrain", "constraints", "cfd"):
            _copy(f, folder / rel)
    s = project.s
    for section, values in (m.get("settings") or {}).items():
        if isinstance(values, dict) and isinstance(s.get(section), dict):
            for k, v in values.items():
                if isinstance(v, dict) and isinstance(s[section].get(k), dict):
                    s[section][k].update(v)
                else:
                    s[section][k] = v
    if m.get("buildings"):
        s["results"]["buildings"] = m["buildings"]
    s["environment"]["year"] = YEAR
    s["demo_site"] = key
    s["workflow"] = meta.get("workflow") or "farm"          # it opens on what it was made to show
    (folder / "README.txt").write_text(
        f"Bohemian Wind demonstration: {meta['name']}\n\n{meta['about']}\nWhat it shows: {meta['shows']}\n\n"
        f"The mast records are real and public: one World Bank wind measurement campaign, cut to the twelve calendar "
        f"months {' to '.join(m.get('selection', {}).get('window') or [])}. The figures the program gives are "
        f"screening estimates for learning the program, not an assessment of this site, and not for "
        f"financing decisions.\n\nSources and licences:\n{CREDIT}\n", encoding="utf-8")
    project.save()
    log(f"Demonstration ready: {meta['name']}. Every step runs without the internet.")
    return project


def open_or_create(key: str, folder, log=lambda m: None) -> Project:
    folder = Path(folder)
    try:
        return Project.open(folder)
    except ProjectError:
        return create(key, folder, log=log)
