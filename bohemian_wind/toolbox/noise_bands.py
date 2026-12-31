"""Noise at homes in octave bands, by a named method, with the other named methods beside it."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .. import models
from ..definitions import ASKED, setting
from . import Param, Tool, ToolError, common, register
from .screening import HOMES, TERRAIN, TURBINES, _HUB, _MAP, _ROTOR, _maps, _place
from .screening import _example as _homes_example

DEFAULT_LW = 105.0
COMPARE_HOMES = 200                       # the other methods are worked out for so many homes, the loudest first
AS_METHOD = "as the method says"


def _example(folder: Path) -> dict:
    a = _homes_example(folder)
    f = folder / "spectrum.csv"
    f.write_text("band_hz,level_db\n" + "".join(f"{b},{v}\n" for b, v in ((63, 85.0), (125, 93.5), (250, 97.5), (500, 99.5), (1000, 99.0), (2000, 96.0), (4000, 90.0), (8000, 78.0))),
                 encoding="utf-8")
    return {**a, "spectrum": str(f)}


def hard_cells(grid, path):
    """The cells of the grid inside the areas of a file, as hard ground; None without a file."""
    if not path:
        return None
    from ..environment import constraints  # noqa: PLC0415
    areas = [f for f in common.features(path) if f.kind == "polygon"]
    if not areas:
        raise ToolError(f"{Path(path).name} holds no area: hard ground (water, rock, tarmac) is given as closed outlines.")
    out = np.zeros(grid.shape, bool)
    for f in areas:
        out |= constraints.polygon_mask(grid, f)
    return out


def spectrum_of(a: dict) -> tuple:
    """(A-weighted bands, in words where they come from) from the inputs of the tool."""
    from ..environment import noise_bands as nb  # noqa: PLC0415
    if a.get("spectrum"):
        try:
            rows = nb.read_spectra(a["spectrum"], "none" if a["weighting"] == "not weighted" else "A")
        except ValueError as e:
            raise ToolError(str(e)) from e
        loud = max(rows, key=lambda r: r["total"])
        lv, name = loud["levels"], Path(a["spectrum"]).name
        more = f", the loudest of its {len(rows)} spectra" if len(rows) > 1 else ""
        if a.get("sound_power_dba") is None:
            return lv, f"your file {name}{more}: {loud['total']:.1f} dB(A)"
        lw = float(a["sound_power_dba"])
        return np.where(lv > nb.NONE, lv + lw - loud["total"], nb.NONE), f"your file {name}{more}, moved from {loud['total']:.1f} to {lw:g} dB(A)"
    lw = float(a["sound_power_dba"] if a.get("sound_power_dba") is not None else DEFAULT_LW)
    return nb.generic(lw), f"the generic spectrum (mean of 56 turbines up to 2 MW, German LAI guidance 2016), scaled to {lw:g} dB(A). It is no turbine's own"


def hills_words(p: dict, m, own: dict, lw, total) -> str:
    """A caution when thin edges take more off than the documents written for turbines let hills take, or nothing."""
    from ..environment import noise_bands as nb  # noqa: PLC0415
    if (own.get("screening") or m.screening) != "iso" or (m.screening_max if own.get("screening_max") is None else own["screening_max"]) is not None:
        return ""
    off = nb.levels(nb.transfer(p, m, **{**own, "screening": "none"}), lw)["total"] - total
    if off.max(initial=0) <= 3.0:
        return ""
    n = int((off > 3.0).sum())
    return (f"Hills take up to {off.max():.0f} dB off by this method, and more than 3 dB at {n} home{'' if n == 1 else 's'}. For turbines the UK guide allows 2 dB and ISO 9613-2:2024 is reported to advise 3: "
            "such a home may be a good deal louder than shown. A limit can be set under 'Most that hills may take off'.")


def run(a: dict, out: Path, log) -> dict:
    from ..environment import noise, noise_bands as nb  # noqa: PLC0415
    m = nb.METHODS[a["method"]]
    grid, turbines, homes = _place(a, log)
    flat = a["terrain"] == "flat"
    lw, words = spectrum_of(a)
    hard = hard_cells(grid, a.get("hard_ground"))
    rcv = m.receiver_m if a["receiver_m"] is None else float(a["receiver_m"])
    kpa = nb.pressure_kpa(a["altitude_m"] or 0.0)
    own = {"g": a["ground_factor"], "temp_c": a["temperature_c"], "humidity": a["humidity_pct"], "kpa": kpa, "c0": float(a["c0"] or 0.0),
           "screening": None if a["hills"] == AS_METHOD else {"thin edges": "iso", "2 dB when the tips are hidden": "tip", "left out": "none"}[a["hills"]],
           "screening_max": a["hills_max_db"], "valley": None if a["valley"] == AS_METHOD else a["valley"] == "yes",
           "favourable": a["favourable_pct"] / 100.0}
    if m.ground == "cnossos" and own["screening"] not in (None, "none"):
        raise ToolError("CNOSSOS-EU works hills out in its own way: leave 'Hills in the way' as the method says.")
    if m.carry and (own["screening"] is not None or own["valley"] is not None or own["screening_max"] is not None or own["c0"]):
        raise ToolError(f"{m.name} works hills, valleys and the correction C0 out in its own way: leave them as the method says.")
    log(f"Working out {len(homes):,} homes against {len(turbines)} turbines in eight bands ...")
    seen = {}

    def way(method, receiver, rows, key, g=None):
        g = nb.own_ground(method, g)
        p = seen.get((receiver, key, g))
        if p is None:
            p = seen[(receiver, key, g)] = nb.paths(grid, turbines, rows, a["hub_m"], a["rotor_m"], receiver, hills=not flat, hard=hard, cnossos_g=g)
        return p
    p = way(m, rcv, homes, "all", a["ground_factor"])
    tr = nb.transfer(p, m, **own)
    got = nb.levels(tr, lw)
    limit, unc = float(a["limit_dba"]), float(a["uncertainty_db"])
    order = np.argsort(-got["total"], kind="stable")
    near = p["dp"].argmin(axis=1)
    rows = [{"name": homes[i]["name"], "lat": homes[i]["lat"], "lon": homes[i]["lon"], "x": homes[i]["x"], "y": homes[i]["y"], "level_dba": float(got["total"][i]),
             "bands": got["by_band"][i], "over_limit": bool(got["total"][i] > limit), "over_with_uncertainty": bool(got["total"][i] + unc > limit),
             "nearest_turbine": turbines[near[i]]["id"], "distance_m": float(p["dp"][i, near[i]]), "loudest_turbine": turbines[int(got["by_turbine"][i].argmax())]["id"],
             "paths_hidden": int((p["edges"][i] > 0).sum()), "tips_hidden": int(p["tip_hidden"][i].sum())} for i in order]
    # the other named methods at the loudest homes, each with its own ground, air, receiver height and hills
    top = [homes[i] for i in order[:COMPARE_HOMES]]
    others, silent = {}, []
    for k, q in nb.METHODS.items():
        try:
            others[k] = nb.levels(nb.transfer(way(q, q.receiver_m, top, "top"), q), lw)["total"]
        except models.ModelError as e:                 # a method that was added and fails here takes nothing from the others
            silent.append(f"{e} It is left out of the comparison.")
    named = {k: q for k, q in nb.METHODS.items() if k in others}
    single = noise.at_receptors(grid, turbines, top, a["hub_m"], float(nb.add(lw)))["receptors"]
    others["single"] = np.array([{r["name"]: r["level_dba_precise"] for r in single}[h["name"]] for h in top])
    common.write_csv(out / "noise_bands_at_homes.csv",
                     ["home", "latitude", "longitude", "level_dba", "level_plus_uncertainty_dba", "limit_dba", "margin_db", "over_limit"] + [f"{b}_hz_dba" for b in nb.BANDS]
                     + ["nearest_turbine", "distance_m", "loudest_turbine", "hubs_behind_a_hill", "tips_behind_a_hill"],
                     [[r["name"], r["lat"], r["lon"], round(r["level_dba"], 2), round(r["level_dba"] + unc, 2), limit, round(limit - r["level_dba"], 2), "yes" if r["over_limit"] else "no"]
                      + [round(float(v), 2) if v > -20 else "" for v in r["bands"]] + [r["nearest_turbine"], round(r["distance_m"]), r["loudest_turbine"], r["paths_hidden"], r["tips_hidden"]] for r in rows])
    common.write_csv(out / "noise_by_method.csv", ["home"] + [q.key for q in named.values()] + ["single_band_500_hz"],
                     [[h["name"]] + [round(float(others[k][i]), 2) for k in [*named, "single"]] for i, h in enumerate(top)])
    files = [{"file": "noise_bands_at_homes.csv", "what": "Every home with its level, by band"}, {"file": "noise_by_method.csv", "what": "The loudest homes by every named method"}]
    images = []
    if a["map"]:
        from .. import gridfile, jsonout  # noqa: PLC0415
        from ..environment import contours  # noqa: PLC0415
        field = nb.on_grid(grid, turbines, lw, a["hub_m"], a["rotor_m"], m, receiver_m=rcv, hard=hard, **own)
        images = _maps("noise", out, grid, turbines, rows, levels=field, limit=limit, subtitle=f"{len(turbines)} turbines; {m.name}; " + ("flat ground assumed" if flat else grid.source or "terrain"))
        (out / "noise_lines.geojson").write_text(jsonout.dumps(contours.isolines(grid, field, sorted({35.0, 40.0, 45.0, 50.0, 55.0, limit}), "level_dba", "{:g} dB(A)")), encoding="utf-8")
        r = gridfile.write_geo(out / "noise_level", gridfile.geometry(grid), field, quantity="A-weighted sound pressure level", units="dB(A)")
        files += [{"file": i["file"], "what": "The map"} for i in images] + [{"file": "noise_lines.geojson", "what": "Lines of equal level, for a GIS program"}, {"file": r.name, "what": "The level in every cell, for a GIS program"}]
    over, more = sum(r["over_limit"] for r in rows), sum(r["over_with_uncertainty"] for r in rows)
    first = [float(others[k][0]) for k, q in named.items() if not q.carry]
    one = lambda v: f"{v:.1f}"      # noqa: E731
    changed = [w for w, v in (("ground factor", a["ground_factor"]), ("receiver height", a["receiver_m"]), ("temperature", a["temperature_c"]), ("humidity", a["humidity_pct"]),
                              ("height above the sea", a["altitude_m"]), ("limit on hills", a["hills_max_db"]), ("C0", a["c0"])) if v is not None]
    changed += [w for w, v in (("hills", a["hills"]), ("valleys", a["valley"])) if v != AS_METHOD]
    cautions = [c for c in (
        models.untested(models.get("noise", m.key)) if m.carry else "", *silent,
        "Flat ground was assumed: a valley between a turbine and a home raises the level, a hill between them lowers it." if flat else "",
        "No spectrum was given. Large turbines often have more low sound than the generic spectrum, and low sound travels further: ask the supplier for the octave bands." if not a.get("spectrum") else "",
        hills_words(p, m, own, lw, got["total"]),
        f"Not as the document says, by your own choice: {', '.join(changed)}." if changed else "",
        f"{sum(r['distance_m'] < 300 for r in rows)} homes stand within 300 m of a turbine: a rotor that near is not a point." if any(r["distance_m"] < 300 for r in rows) else "",
        "Some homes are more than 5 km from every turbine: none of the methods was tested that far." if any(r["distance_m"] > 5000 for r in rows) else "") if c]
    return {
        "headline": f"{over} of {len(rows)} homes over {limit:g} dB(A) by the {m.name}; the highest level is {one(rows[0]['level_dba'])} dB(A). At that home the named methods run from {one(min(first))} to {one(max(first))} dB(A).",
        "tiles": [{"k": "Homes over the limit", "v": str(over), "s": f"of {len(rows)}; limit {limit:g} dB(A)"}, {"k": "Highest level", "v": f"{one(rows[0]['level_dba'])} dB(A)", "s": rows[0]["name"]},
                  {"k": "Over with the uncertainty added", "v": str(more), "s": f"+{unc:g} dB"}, {"k": "Spread of the methods", "v": f"{max(first) - min(first):.1f} dB", "s": "at the loudest home"}],
        "tables": [{"title": "Homes, loudest first", "head": ["Home", "Level, dB(A)", "With uncertainty", "Margin, dB", "Nearest turbine", "Distance, m", "Over the limit"],
                    "rows": [[r["name"], one(r["level_dba"]), one(r["level_dba"] + unc), f"{limit - r['level_dba']:+.1f}", r["nearest_turbine"], f"{r['distance_m']:.0f}", "yes" if r["over_limit"] else "no"] for r in rows[:200]],
                    "note": f"{m.name}. {m.source}. {m.where}."},
                   {"title": "The named methods at the loudest homes, dB(A)", "head": ["Method", "Where and when"] + [h["name"] for h in top[:5]],
                    "rows": [[q.name, q.where] + [one(others[k][i]) for i in range(min(5, len(top)))] for k, q in named.items()]
                    + [["This program's single band at 500 Hz", "noise.py"] + [one(others["single"][i]) for i in range(min(5, len(top)))]],
                    "note": "Each with its own ground, air, receiver height and treatment of hills. A name says how a document calculates, not what an authority asks for today: check the current rule."},
                   {"title": "The loudest home, band by band", "head": ["Band, Hz"] + [str(b) for b in nb.BANDS],
                    "rows": [["Sound power, dB(A)"] + [one(v) if v > nb.NONE else "–" for v in lw], [f"At {rows[0]['name']}, dB(A)"] + [one(v) if v > -20 else "–" for v in rows[0]["bands"]]]}],
        "cautions": cautions,
        "notes": [f"The spectrum: {words}.", m.says, f"Receiver {rcv:g} m above the ground. Trees, buildings, reflections, tones and low-frequency noise indoors are left out.",
                  "A noise study for a permit follows the country's own rules; this is a screening."],
        "files": files, "images": images, "models_used": [f"noise:{m.key}" if m.carry else "noise:octave_bands", "noise:iso9613"],
        "data": {"method": m.key, "over_limit": over, "over_limit_with_uncertainty": more, "highest_dba": rows[0]["level_dba"], "n_receptors": len(rows), "limit_dba": limit, "spectrum_dba": [None if v <= nb.NONE else float(v) for v in lw],
                 "by_method_at_the_loudest": {k: float(v[0]) for k, v in others.items()},
                 "homes": [{**{k: r[k] for k in ("name", "level_dba", "over_limit", "distance_m", "nearest_turbine", "paths_hidden", "tips_hidden")}, "bands_dba": [round(float(v), 2) for v in r["bands"]]} for r in rows[:500]]}}


def _params():
    from ..environment.noise_bands import METHODS  # noqa: PLC0415
    return [TURBINES, HOMES, _HUB, _ROTOR,
            Param("spectrum", "Sound power by octave band", "file", help="CSV: two columns, band_hz and level_db; or a column for each band, 63 to 8000. Empty: a generic spectrum, scaled to the level below."),
            setting("sound_power_dba", default=ASKED, help=f"Empty: the total of the file, or {DEFAULT_LW:g} for the generic spectrum."),
            Param("weighting", "The levels in the file are", "choice", default="A-weighted", choices=("A-weighted", "not weighted")),
            setting("method", of="sound_method", choices=tuple(METHODS), words={k: m.name for k, m in METHODS.items()}, models=("noise",)),
            setting("limit_dba"), TERRAIN,
            setting("uncertainty_db", advanced=True),
            setting("ground_factor", advanced=True, help="0 hard (water, rock, tarmac), 1 soft (farmland, grass). Empty: as the method says."),
            Param("hard_ground", "Areas of hard ground", "file", advanced=True, help="Outlines of water, rock or tarmac (KML, GeoJSON, shapefile): the ground factor is 0 inside."),
            setting("receiver_m", advanced=True, help="Empty: as the method says (4 or 1.5 m)."),
            Param("temperature_c", "Air temperature", "number", unit="°C", low=-30, high=50, advanced=True, help="Empty: as the method says (10 °C). Warm, dry air takes more of the high notes."),
            Param("humidity_pct", "Relative humidity", "number", unit="%", low=5, high=100, advanced=True, help="Empty: as the method says."),
            setting("altitude_m", label="Height above the sea, for the air pressure", advanced=True, help="Empty: sea level, as the methods do."),
            Param("hills", "Hills in the way", "choice", default=AS_METHOD, choices=(AS_METHOD, "thin edges", "2 dB when the tips are hidden", "left out"), advanced=True),
            Param("hills_max_db", "Most that hills may take off", "number", unit="dB", low=0, high=25, advanced=True),
            Param("valley", "Add for a valley", "choice", default=AS_METHOD, choices=(AS_METHOD, "yes", "no"), advanced=True),
            Param("c0", "Long-term weather correction C0", "number", unit="dB", low=0, high=5, advanced=True, help="From local wind statistics or the authority. Empty: none, the downwind level."),
            setting("favourable_pct", advanced=True, help="The share of the time with wind towards the home or a clear, still night. Used by cnossos_2015 only."), _MAP]


register(Tool(
    "noise_bands", "Noise at homes in octave bands", "Design",
    "The noise level at every home, band by band from 63 Hz to 8 kHz, by a named method (UK, Germany, Denmark, New Zealand, ISO 1996 and 2024, CNOSSOS-EU), with the others beside it.",
    _params(), run, gives="Each home's level and margin, its bands, what the other methods give, a map, lines of equal level and a raster.", label="Experimental", example=_example))
