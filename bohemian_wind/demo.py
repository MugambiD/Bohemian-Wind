"""The demo project: an invented site so every step can be tried without any data or internet connection.

Everything in it is made up: the mast records (random numbers shaped like wind, with five faults planted for the
checks to find), the terrain (a ridge drawn from a formula), the long-term reference, the homes and the exclusion
zones. The coordinates are arbitrary. Nothing comes from a real project.
"""
from __future__ import annotations

import json
import math
import tempfile
import zipfile
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from . import terrain
from .project import Project, ProjectError

NAME = "Demo Ridge (invented data)"
LAT, LON, ELEV = -5.0, 35.0, 1640.0
STATION = "DEMO01"
SEED = 20261118
PLANTED = ["Three days with no logger records", "The 58 m vane fixed at one reading for 30 hours",
           "The 40 m cup dead for 20 hours", "One gust record of 1,500 m/s at 80 m",
           "One standard deviation of 61 m/s at 60 m"]


def ground(x, y):
    """Invented terrain, metres above sea level: a north-south ridge through the mast, a lower ridge to the west
    and rolling ground. x east, y north, metres from the mast."""
    crest = 140.0 * np.exp(-(x / 950.0) ** 2) * (0.78 + 0.22 * np.cos(y / 2600.0))
    west = 75.0 * np.exp(-((x + 4300.0) / 1300.0) ** 2) * (0.8 + 0.2 * np.sin(y / 3100.0))
    rolling = 22.0 * np.sin(x / 1700.0 + 0.6) * np.cos(y / 2300.0) + 9.0 * np.sin((x + y) / 900.0)
    return 1500.0 + crest + west + rolling + 0.004 * x


def _ar1(rng, n: int, rho: float) -> np.ndarray:
    e = rng.standard_normal(n) * math.sqrt(1 - rho * rho)
    z = np.empty(n)
    z[0] = rng.standard_normal()
    for i in range(1, n):
        z[i] = rho * z[i - 1] + e[i]
    return z


def mast_frame(start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """Ten-minute records in Campbell column names (V = cup, D = vane, TA, RH, PA), faults included."""
    rng = np.random.default_rng(SEED)
    idx = pd.date_range(start, end, freq="10min", inclusive="left")
    n = len(idx)
    hour = idx.hour.to_numpy() + idx.minute.to_numpy() / 60.0
    doy = idx.dayofyear.to_numpy()
    season = 1.0 + 0.16 * np.cos(2 * np.pi * (doy - 200) / 365.25)
    diurnal = 1.0 + 0.09 * np.cos(2 * np.pi * (hour - 16) / 24.0)
    z = _ar1(rng, n, 0.985)
    p = np.clip(0.5 * (1 + np.vectorize(math.erf)(z / math.sqrt(2))), 1e-6, 1 - 1e-6)
    k = 2.3
    A = 8.55 * season * diurnal
    u80 = A * (-np.log(1 - p)) ** (1 / k)
    regime = _ar1(rng, n, 0.9993)
    wd = 92.0 + 32.0 * np.sin(2 * np.pi * (doy - 60) / 365.25) + 24.0 * _ar1(rng, n, 0.992)
    wd = np.where(regime > 1.45, wd + 165.0, wd) % 360.0
    u80 = np.where(regime > 1.45, u80 * 0.72, u80)                      # the rarer westerlies are weaker
    alpha = 0.15 + 0.06 * np.cos(2 * np.pi * (hour - 3) / 24.0)
    ti = (0.075 + 0.42 / np.maximum(u80, 1.5)) * np.exp(0.15 * rng.standard_normal(n))
    df = pd.DataFrame(index=idx)

    def cup(name: str, h: float, wobble: float):
        u = u80 * (h / 80.0) ** alpha * (1 + wobble * rng.standard_normal(n))
        sd = u * ti * (80.0 / h) ** 0.12
        df[f"{name}_{h:g}m_Avg"] = np.round(u, 3)
        df[f"{name}_{h:g}m_Std"] = np.round(sd, 3)
        df[f"{name}_{h:g}m_Min"] = np.round(np.maximum(u - 2.2 * sd, 0.0), 2)
        df[f"{name}_{h:g}m_Max"] = np.round(u + 2.4 * sd, 2)

    cup("V1", 80, 0.003)
    cup("V2", 80, 0.004)
    cup("V3", 60, 0.006)
    cup("V4", 40, 0.008)
    for name, h, off in (("D1", 78, 0.0), ("D2", 58, 2.0)):
        df[f"{name}_{h}m_Avg"] = np.round((wd + off + 1.5 * rng.standard_normal(n)) % 360.0, 1)
        df[f"{name}_{h}m_Std"] = np.round(np.clip(4.0 + 22.0 / np.maximum(u80, 1.0) + rng.standard_normal(n), 0.5, 60), 1)
    ta = 19.5 + 4.5 * np.cos(2 * np.pi * (hour - 14.5) / 24.0) + 2.2 * np.cos(2 * np.pi * (doy - 20) / 365.25) + 0.8 * _ar1(rng, n, 0.98)
    df["TA_5m_Avg"] = np.round(ta, 2)
    df["RH_5m_Avg"] = np.round(np.clip(62.0 - 2.4 * (ta - 19.5) + 6.0 * _ar1(rng, n, 0.99), 12, 100), 1)
    df["PA_5m_Avg"] = np.round(833.5 + 1.6 * _ar1(rng, n, 0.998) + 0.9 * np.cos(2 * np.pi * (hour - 10) / 12.0), 2)
    df["U_Batt_Avg"] = np.round(13.1 + 0.5 * np.cos(2 * np.pi * (hour - 13) / 24.0), 2)

    # planted faults, placed relative to the start so they exist whatever the dates
    def at(days: float) -> pd.Timestamp:
        return (start + pd.Timedelta(days=days)).floor("10min")
    gap = (df.index >= at(71)) & (df.index < at(74))
    df = df[~gap]
    stuck = (df.index >= at(128)) & (df.index < at(128) + pd.Timedelta(hours=30))
    df.loc[stuck, "D2_58m_Avg"] = 217.4
    df.loc[stuck, "D2_58m_Std"] = 0.0
    dead = (df.index >= at(203)) & (df.index < at(203) + pd.Timedelta(hours=20))
    df.loc[dead, ["V4_40m_Avg", "V4_40m_Min", "V4_40m_Max"]] = 0.3
    df.loc[dead, "V4_40m_Std"] = 0.0
    df.loc[df.index == at(260.5), "V1_80m_Max"] = 1500.0
    df.loc[df.index == at(301.25), "V3_60m_Std"] = 61.0
    return df


def write_toa5(df: pd.DataFrame, folder: Path) -> list:
    """One file a month, in the layout a Campbell logger writes."""
    folder.mkdir(parents=True, exist_ok=True)
    cols = list(df.columns)
    units = []
    for c in cols:
        units.append("m/s" if c.startswith("V") else "Deg" if c.startswith("D") else "degC" if c.startswith("TA")
                     else "%" if c.startswith("RH") else "hPa" if c.startswith("PA") else "V")
    kinds = [c.rsplit("_", 1)[-1] for c in cols]
    head = ('"TOA5","{s}","CR1000X","00000","CR1000X.Std.05.02","CPU:demo_mast.CR1X","00000","DATA_10MIN"\n'
            '"TIMESTAMP","RECORD",{names}\n"TS","RN",{units}\n"","",{kinds}\n').format(
        s=STATION, names=",".join(f'"{c}"' for c in cols), units=",".join(f'"{u}"' for u in units),
        kinds=",".join(f'"{k}"' for k in kinds))
    out, rec = [], 0
    for period, part in df.groupby(df.index.to_period("M")):
        body = part.copy()
        body.insert(0, "RECORD", np.arange(rec, rec + len(body)))
        rec += len(body)
        stamps = part.index.strftime('"%Y-%m-%d %H:%M:%S"')
        rows = body.to_csv(header=False, index=False, lineterminator="\n").splitlines()
        f = folder / f"{STATION}_DATA_10MIN_{period}.dat"
        f.write_text(head + "\n".join(f"{t},{r}" for t, r in zip(stamps, rows)) + "\n", encoding="utf-8")
        out.append(f)
    return out


def reference(df: pd.DataFrame, today: date) -> tuple:
    """Monthly and daily reference in the layout of NASA POWER point files (wind speed at 50 m). Invented: follows
    the mast's months, with the measured period about 3 % windier than the long-term average."""
    rng = np.random.default_rng(SEED + 1)
    mast = df["V1_80m_Avg"].groupby(df.index.to_period("M")).mean()
    cal = mast.groupby(mast.index.month).mean()
    months = pd.period_range("2001-01", f"{today.year - 1}-12", freq="M")
    year_dev = {y: 0.035 * rng.standard_normal() for y in range(2001, today.year + 1)}
    vals = {}
    for p in pd.period_range("2001-01", f"{today.year}-12", freq="M"):
        base = float(cal.get(p.month, mast.mean())) * 0.80 / 1.03
        v = base * (1 + year_dev[p.year]) * (1 + 0.03 * rng.standard_normal())
        if p in mast.index:                       # concurrent months track the mast
            v = float(mast[p]) * 0.80 * (1 + 0.025 * rng.standard_normal())
        vals[p] = v
    monthly = {f"{p.year}{p.month:02d}": round(vals[p], 2) for p in months}
    for y in range(2001, today.year):
        monthly[f"{y}13"] = round(float(np.mean([vals[p] for p in months if p.year == y])), 2)
    daily = {}
    d = date(today.year, 1, 1)
    last = today - timedelta(days=4)
    while d <= last:
        daily[f"{d:%Y%m%d}"] = round(vals[pd.Period(f"{d.year}-{d.month:02d}", "M")] * (1 + 0.22 * rng.standard_normal()), 2)
        d += timedelta(days=1)
    # keep each complete month's mean equal to its monthly value
    s = pd.Series(daily, dtype=float)
    for m, grp in s.groupby(np.array([k[:6] for k in daily])) if daily else ():        # none in the first days of a year: the series comes four days late
        p = pd.Period(f"{m[:4]}-{m[4:]}", "M")
        scale = vals[p] / grp.mean()
        for k in grp.index:
            daily[k] = round(float(s[k] * scale), 2)

    def wrap(values: dict) -> dict:
        return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [LON, LAT, ELEV]},
                "header": {"title": "Invented reference for the Bohemian Wind demo, in the layout of a NASA POWER file"},
                "properties": {"parameter": {"WS50M": values}}}
    return wrap(monthly), wrap(daily)


def constraints_files(grid: terrain.Grid) -> dict:
    """Homes, exclusion zones and a boundary as GeoJSON texts. All invented."""
    rng = np.random.default_rng(SEED + 2)

    def ll(x, y):
        lat, lon = grid.to_latlon(np.asarray(x, dtype=float), np.asarray(y, dtype=float))
        return [[round(float(b), 6), round(float(a), 6)] for a, b in zip(np.atleast_1d(lat), np.atleast_1d(lon))]

    homes = []
    spots = [(640, 350), (-590, -650), (820, 1900), (1750, -3900), (1500, -1300), (1350, 900), (1900, 2700),
             (-1500, -2800), (-1400, 300), (-1700, 3400), (2300, -200), (-2200, 1700), (1250, 4300)]
    for x, y in spots:                                    # homesteads on and near the ridge
        homes.append((x + 25 * rng.standard_normal(), y + 25 * rng.standard_normal()))
    for cx, cy, m in ((3600, -1500, 9), (3900, 2600, 7), (-3300, -4200, 6), (-5600, 1500, 5)):   # villages in the valleys
        for _ in range(m):
            homes.append((cx + 420 * rng.standard_normal(), cy + 420 * rng.standard_normal()))
    feats = [{"type": "Feature", "properties": {"name": f"H{i + 1:02d}"},
              "geometry": {"type": "Point", "coordinates": ll(x, y)[0]}} for i, (x, y) in enumerate(homes)]
    receptors = {"type": "FeatureCollection", "name": "Homes (invented)", "features": feats}

    def poly(name, pts):
        ring = ll([p[0] for p in pts], [p[1] for p in pts])
        return {"type": "Feature", "properties": {"name": name}, "geometry": {"type": "Polygon", "coordinates": [ring + ring[:1]]}}

    def line(name, pts):
        return {"type": "Feature", "properties": {"name": name},
                "geometry": {"type": "LineString", "coordinates": ll([p[0] for p in pts], [p[1] for p in pts])}}

    exclusions = {"type": "FeatureCollection", "name": "Exclusion zones (invented)", "features": [
        poly("Forest reserve (invented)", [(-700, 4700), (900, 4500), (1300, 6100), (200, 6900), (-900, 6200)]),
        poly("Wetland (invented)", [(2500, 600), (3300, 300), (3500, 1300), (2700, 1600)]),
        poly("Shrine and burial ground (invented)", [(-250, -3050), (150, -3100), (200, -2750), (-200, -2700)]),
        line("Road (invented)", [(-7800, -1900), (-2500, -2150), (0, -1850), (2600, -2300), (7800, -2000)]),
        line("Power line (invented)", [(-2700, -7800), (-2550, -2000), (-2900, 3000), (-2600, 7800)])]}
    boundary = {"type": "FeatureCollection", "name": "Site boundary (invented)", "features": [
        poly("Land under option (invented)", [(-3400, -6600), (3300, -6800), (3600, 6500), (-3200, 6900)])]}
    return {"receptors.geojson": receptors, "exclusions.geojson": exclusions, "boundary.geojson": boundary}


def baseline_example(folder, today: date | None = None, fmt: int = 2) -> Path:
    """An invented site baseline for the demo site, in the Bohemian Wind baseline format: a zip of shapefiles in
    WGS 84 / UTM with the project and study areas and some forty features. Nothing in it is real."""
    from . import gis  # noqa: PLC0415
    from .environment import baseline  # noqa: PLC0415
    today = today or date.today()
    folder = Path(folder)
    m_lat, m_lon = 110574.0, 111320.0 * math.cos(math.radians(LAT))

    def ll(pts):
        return [(round(LAT + y / m_lat, 7), round(LON + x / m_lon, 7)) for x, y in pts]

    def ring(pts):
        r = ll(pts)
        return [r + r[:1]]

    def f(kind, pts, cat, fid, source="Satellite imagery", notes="", **extra):
        coords = ring(pts) if kind == "polygon" else ll(pts)
        props = {"Category": cat, "ID": fid, "Source": source, "Buffer_m": extra.get("buffer"), "NoBuild": extra.get("nobuild", ""),
                 "Receptor": extra.get("receptor", ""), "Status": "", "Photo": "", "Notes": notes}
        return gis.GFeature(kind, coords, props)

    area = [(-3400, -6600), (3300, -6800), (3600, 6500), (-3200, 6900)]
    study = [(-6100, -9300), (6000, -9500), (6300, 9200), (-5900, 9600)]
    points = [f("point", [(0, 0)], "Met mast", "MM01", "Field visit", "the demo mast"),
              f("point", [(900, -500)], "Borehole", "BH01"),
              f("point", [(-1800, 5200)], "Telecom tower", "TT01"),
              f("point", [(2100, 3800)], "Grave", "GR01", "Field visit"),
              f("point", [(-900, -4800)], "Trig point", "TP01", "Public data"),
              f("point", [(1200, -3300)], "Cattle dip", "CD01"),
              f("point", [(-2300, -3600)], "Store", "ST01", notes="a store, not lived in")]
    lines = [f("line", [(-7800, -1900), (-2500, -2150), (0, -1850), (2600, -2300), (7800, -2000)], "Gravel road", "RD01", "Public data"),
             f("line", [(-2700, -7800), (-2550, -2000), (-2900, 3000), (-2600, 7800)], "33 kV line", "PL01", "Satellite imagery"),
             f("line", [(4300, -8800), (3000, -3000), (3300, 0), (2800, 4000), (3100, 8800)], "Seasonal stream", "SS01"),
             f("line", [(-1000, 1500), (-500, 2200), (-200, 3000)], "Gully", "GU01"),
             f("line", [(-2000, -1000), (0, -800), (1500, -600)], "Farm track", "TK01"),
             f("line", [(-3400, -6600), (3300, -6800)], "Fence", "FE01")]
    polys = [f("polygon", [(-700, 4700), (900, 4500), (1300, 6100), (200, 6900), (-900, 6200)], "Forest reserve", "PA01", "Public data"),
             f("polygon", [(2500, 600), (3300, 300), (3500, 1300), (2700, 1600)], "Wetland", "WE01"),
             f("polygon", [(-250, -3050), (150, -3100), (200, -2750), (-200, -2700)], "Shrine", "SH01", "Field visit",
               "agreed with the elders as a sacred site"),
             f("polygon", [(-2350, -650), (-2000, -700), (-1950, -350), (-2300, -300)], "Dam", "DA01"),
             f("polygon", [(1500, 1800), (2300, 1700), (2400, 2600), (1600, 2700)], "Cropland", "CR01")]
    for i, (cx, cy) in enumerate(((3600, -1500), (3900, 2600), (-3300, -4200), (-5600, 1500)), 1):
        polys.append(f("polygon", [(cx - 700, cy - 600), (cx + 700, cy - 650), (cx + 750, cy + 600), (cx - 650, cy + 700)],
                       "Village", f"VI{i:02d}"))
    spots = [(640, 350), (-590, -650), (820, 1900), (1750, -3900), (1500, -1300), (1350, 900), (1900, 2700),
             (-1500, -2800), (-1400, 300), (-1700, 3400), (2300, -200), (-2200, 1700), (1250, 4300)]
    homes = [f("point", [p], "Home", f"H{i:02d}") for i, p in enumerate(spots, 1)]
    crs = gis.crs_for(LAT, LON)
    stem = f"{today:%Y%m%d}_DEMO_Baseline{'1' if fmt == 1 else '1A'}_Rev00"
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{stem}.zip"
    # the shapefiles are written on the computer's own short path for passing files: beside a project kept deep in its
    # folders their long names pass what Windows opens
    with tempfile.TemporaryDirectory(prefix="bw-") as side, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for role, geom, feats, fields in (("ProjectArea", "polygon", [gis.GFeature("polygon", ring(area), {"ID": "PA", "Source": "Other", "Notes": "land under option (invented)"})], baseline.AREA_FIELDS),
                                          ("StudyArea", "polygon", [gis.GFeature("polygon", ring(study), {"ID": "SA", "Source": "Other", "Notes": "about 2.5 km round the project area"})], baseline.AREA_FIELDS),
                                          ("Point", "point", points, baseline.TEMPLATE_FIELDS), ("Line", "line", lines, baseline.TEMPLATE_FIELDS),
                                          ("Polygon", "polygon", polys, baseline.TEMPLATE_FIELDS), ("Receptor", "point", homes, baseline.TEMPLATE_FIELDS)):
            for q in gis.write_shapefile(Path(side) / f"{stem}_{role}", geom, feats, fields, crs):
                z.write(q, q.name)
        z.writestr("README.txt", "An invented site baseline for the Bohemian Wind demo. Nothing in it is real.\n")
    return out


def map_answer() -> dict:
    """An invented answer of OpenStreetMap for the demo site, in the form its servers give (Overpass JSON): homes, villages, a school with
    its building, roads, lines, water, a protected place, an airstrip beyond the study area whose distance still reaches in, and one that
    does not. Nothing in it is real, and nobody was asked."""
    m_lat, m_lon = 110574.0, 111320.0 * math.cos(math.radians(LAT))
    out: list = []

    def at(x, y):
        return {"lat": round(LAT + y / m_lat, 7), "lon": round(LON + x / m_lon, 7)}

    def meta(typ, num, tags, day):
        return {"type": typ, "id": num, "timestamp": f"{day}T08:00:00Z", "version": 1, "tags": tags}

    def node(num, x, y, tags, day="2025-06-10"):
        out.append({**meta("node", num, tags, day), **at(x, y)})

    def way(num, pts, tags, day="2025-06-10", closed=False, middle=False):
        pts = [*pts, pts[0]] if closed else pts
        geo = [at(*q) for q in pts]
        body = {"center": at(sum(q[0] for q in pts[:-1]) / (len(pts) - 1), sum(q[1] for q in pts[:-1]) / (len(pts) - 1))} if middle else {"geometry": geo}
        out.append({**meta("way", num, tags, day), **body})

    def relation(num, outer, inner, tags, day="2025-06-10"):
        mem = [{"type": "way", "ref": 9000 + num + k, "role": r, "geometry": [at(*q) for q in pts]} for k, (r, pts) in enumerate([("outer", w) for w in outer] + [("inner", w) for w in inner])]
        out.append({**meta("relation", num, {"type": "multipolygon", **tags}, day), "members": mem})
    rng = np.random.default_rng(7)
    spots = [(640, 350), (-590, -650), (820, 1900), (1750, -3900), (1500, -1300), (1350, 900), (1900, 2700), (-1500, -2800), (-1400, 300), (-1700, 3400), (2300, -200), (-2200, 1700), (1250, 4300)]
    for i, (x, y) in enumerate(spots):                                # single buildings on the ridge: half of them drawn years ago
        way(101 + i, [(x, y), (x + 9, y), (x + 9, y + 7), (x, y + 7)], {"building": "yes" if i % 3 else "house"}, "2014-03-02" if i % 2 else "2025-08-19", closed=True, middle=True)
    n = 200
    for k, (cx, cy) in enumerate(((3600, -1500), (3900, 2600), (-3300, -4200))):        # three villages, and a fourth of which only the name is mapped
        node(51 + k, cx, cy, {"place": "village", "name": f"Village {'ABC'[k]} (invented)"})
        for _ in range(9):
            dx, dy = (float(v) for v in 330 * rng.standard_normal(2))
            n += 1
            node(n, round(cx + dx, 1), round(cy + dy, 1), {"building": "yes"}, "2025-02-11")
    node(54, -4600, 1500, {"place": "hamlet", "name": "Hamlet D (invented)"}, "2012-01-20")
    way(301, [(-2300, -3600), (-2280, -3600), (-2280, -3585), (-2300, -3585)], {"building": "warehouse"}, closed=True, middle=True)
    way(302, [(2150, 700), (2162, 700), (2162, 712), (2150, 712)], {"building": "ruins"}, closed=True, middle=True)
    school = [(3950, -900), (4080, -900), (4080, -780), (3950, -780)]
    way(311, school, {"amenity": "school", "name": "Hillside School (invented)"}, closed=True)
    way(312, [(3990, -860), (4020, -860), (4020, -845), (3990, -845)], {"building": "yes"}, closed=True, middle=True)      # inside the school's grounds
    way(313, [(3300, -2450), (3330, -2450), (3330, -2430), (3300, -2430)], {"building": "church", "amenity": "place_of_worship", "religion": "christian", "name": "Chapel (invented)"}, closed=True, middle=True)
    way(313, [(3300, -2450), (3330, -2450), (3330, -2430), (3300, -2430)], {"building": "church", "amenity": "place_of_worship", "religion": "christian", "name": "Chapel (invented)"}, closed=True)
    node(314, 4150, 2450, {"amenity": "clinic", "name": "Clinic (invented)"})
    node(315, -4300, 4300, {"tourism": "camp_site", "name": "Ridge View Camp (invented)"})
    way(401, [(-7800, -1900), (-2500, -2150), (0, -1850), (2600, -2300), (7800, -2000)], {"highway": "secondary", "surface": "gravel", "ref": "R1"})
    way(402, [(-2000, -1000), (0, -800), (1500, -600)], {"highway": "track"})
    way(403, [(5400, -9400), (5300, 0), (5500, 9400)], {"highway": "trunk", "surface": "asphalt", "name": "Valley highway (invented)"})
    way(411, [(5700, -9400), (5650, 9400)], {"railway": "rail"})
    way(421, [(-2700, -7800), (-2550, -2000), (-2900, 3000), (-2600, 7800)], {"power": "line", "voltage": "132000;33000"})
    way(422, [(3600, -1500), (2400, -1200), (1500, -1300)], {"power": "minor_line"})
    way(431, [(-2760, 2950), (-2700, 2950), (-2700, 3010), (-2760, 3010)], {"power": "substation", "voltage": "132000", "name": "Ridge substation (invented)"}, closed=True)
    node(441, -1800, 5200, {"man_made": "mast", "tower:type": "communication"})
    way(451, [(-3400, 1000), (-1000, 1200)], {"man_made": "pipeline", "substance": "water"})
    way(501, [(4300, -8800), (3000, -3000), (3300, 0), (2800, 4000), (3100, 8800)], {"waterway": "stream", "intermittent": "yes"})
    way(502, [(-1000, 1500), (-500, 2200), (-200, 3000)], {"waterway": "drain"})
    way(503, [(-2350, -320), (-1950, -350)], {"waterway": "dam", "name": "Dam wall (invented)"})
    relation(511, [[(-2350, -650), (-2000, -700)], [(-2350, -650), (-2300, -300), (-1950, -350)], [(-1950, -350), (-2000, -700)]],
             [[(-2200, -520), (-2120, -520), (-2120, -450), (-2200, -450), (-2200, -520)]], {"natural": "water", "water": "reservoir", "name": "Dam (invented)"})
    way(521, [(2500, 600), (3500, 1300), (3300, 300), (2700, 1600)], {"natural": "wetland", "wetland": "marsh"}, closed=True)       # its outline crosses itself
    relation(601, [[(900, 4500), (1300, 6100)], [(-700, 4700), (900, 4500)], [(1300, 6100), (200, 6900), (-900, 6200), (-700, 4700)]], [],
             {"boundary": "protected_area", "protect_class": "4", "protection_title": "Forest reserve", "name": "Forest reserve (invented)"})
    relation(602, [[(9000, 3000), (12000, 3000), (12000, 8000), (9000, 8000), (9000, 3000)]], [], {"boundary": "protected_area", "name": "Far reserve (invented)"})
    way(611, [(-250, -3050), (150, -3100), (200, -2750), (-200, -2700)], {"landuse": "cemetery"}, closed=True)
    node(621, 2050, 4900, {"historic": "archaeological_site", "name": "Old terraces (invented)"})
    way(701, [(6050, -4800), (6100, -3900)], {"aeroway": "runway", "name": "Airstrip (invented)", "surface": "grass"})      # some 2.6 km from the project area
    way(702, [(-12500, 0), (-12500, 1200)], {"aeroway": "aerodrome", "name": "Far airstrip (invented)"})
    way(801, [(-900, -5900), (-600, -5900), (-600, -5600), (-900, -5600)], {"landuse": "quarry", "resource": "gravel"}, closed=True)
    return {"version": 0.6, "generator": "invented for the demonstration", "osm3s": {"timestamp_osm_base": "2025-09-01T00:00:00Z"}, "elements": out, "_server": "", "_asked_at": "2025-09-01 09:00", "_round": True, "_invented": True}


def create(folder, today: date | None = None, months: int = 14, log=lambda m: None) -> Project:
    """Build the demo project in folder (which must not hold a project yet). Works offline."""
    folder = Path(folder)
    today = today or date.today()
    end = pd.Timestamp(today.year, today.month, 1)
    start = end - pd.DateOffset(months=months)
    project = Project.create(folder, NAME, LAT, LON, ELEV)
    log("Writing invented mast records ...")
    df = mast_frame(start, end)
    files = write_toa5(df, folder / "data")
    log(f"  {len(df):,} ten-minute records in {len(files)} monthly files, {start:%b %Y} to {(end - pd.Timedelta(days=1)):%b %Y}.")
    grid = terrain.from_function(ground, LAT, LON, half_km=10.0, res=100.0,
                                 source="invented terrain for the demo (a formula, not a survey)")
    grid.save(project.path("terrain", "grid.npz"))
    monthly, daily = reference(df, today)
    project.path("longterm", "demo_reference_monthly.json").write_text(json.dumps(monthly), encoding="utf-8")
    project.path("longterm", "demo_reference_daily.json").write_text(json.dumps(daily), encoding="utf-8")
    for name, obj in constraints_files(grid).items():
        project.path("constraints", name).write_text(json.dumps(obj, indent=1), encoding="utf-8")
    baseline_example(project.path("constraints"), today)
    project.path("README.txt").write_text(
        "Bohemian Wind demo project\n\nEverything here is invented so the software can be tried without data or internet:\n"
        "the mast records, the terrain, the long-term reference, the homes and the exclusion zones. The coordinates are\n"
        "arbitrary. Nothing comes from a real project, and no result means anything about a real site.\n\n"
        "constraints\\ holds the same site as a site baseline in one file (YYYYMMDD_DEMO_Baseline1A_Rev00.zip): choose it\n"
        "under 'Site baseline' in Layout and energy to try the baseline rules.\n\n"
        "Faults planted in the mast records for the checks to find:\n" + "".join(f"  - {p}\n" for p in PLANTED), encoding="utf-8")
    s = project.s
    s["demo"] = True
    # one thing a person "checked", so the demo shows a confirmed absence beside what is merely not mapped
    s["evidence"] = {"aviation": {"state": "absent", "by": "Demo user", "date": f"{today:%Y-%m-%d}",
                                  "note": "invented for the demo: no airfield within 30 km"}}
    s["data"]["folder"] = "data"
    s["longterm"].update(source="file", monthly_file="longterm/demo_reference_monthly.json",
                         daily_file="longterm/demo_reference_daily.json")
    s["map"].update(engine="linear", height_m=120.0, half_km=8.0, res_m=100.0)
    s["layout"].update(n_turbines=10, exclusions_file="constraints/exclusions.geojson",
                       receptors_file="constraints/receptors.geojson", boundary_file="constraints/boundary.geojson")
    s["layout"]["rules"].update(radius_km=7.0)
    s["environment"]["year"] = today.year + 1
    project.save()
    return project


def open_or_create(folder, log=lambda m: None) -> Project:
    folder = Path(folder)
    try:
        return Project.open(folder)
    except ProjectError:
        return create(folder, log=log)
