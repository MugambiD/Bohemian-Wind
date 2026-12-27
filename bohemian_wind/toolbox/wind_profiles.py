"""Wind profile and climate of a mast: shear by class, veer, the rotor, turbulence, density and how much of a year it covers."""
from __future__ import annotations

import base64
from pathlib import Path

import numpy as np
import pandas as pd

from .. import mastdata
from .. import profiles as pf
from ..analysis import air_density, height_series, momm, shear
from ..climate import extrapolation_shear
from ..sensors import clock_check
from . import Param, Tool, ToolError, common, register
from .sensor_health import invented_mast

SECTOR_NAMES = ("N", "NNE", "ENE", "E", "ESE", "SSE", "S", "SSW", "WSW", "W", "WNW", "NNW")


def _example(folder: Path) -> dict:
    return {"data": str(invented_mast(folder / "invented mast")), "hub_m": 120.0, "rotor_m": 160.0, "lat": -1.0, "lon": 36.0, "utc_offset_h": 3.0}


def _chart(by_hour, by_sector, by_month, pair) -> str:
    from ..report import PALETTE, _png, plt  # noqa: PLC0415
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 2.9))
    for ax, t, x, title in ((axes[0], by_hour, "Hour of the logger's clock", "By hour"), (axes[1], by_month, "Month", "By calendar month"), (axes[2], by_sector, "Direction, deg", "By direction")):
        if t is None:
            ax.axis("off")
            continue
        at = t.index * 30 if title == "By direction" else t.index
        ax.plot(at, t["alpha"], color=PALETTE[0], marker="o", markersize=4)
        ax.set_xlabel(x)
        ax.set_title(title, loc="left")
        if title == "By direction":
            ax.set_xticks(range(0, 361, 90))
        elif title == "By calendar month":
            ax.set_xticks(range(1, 13))
        else:
            ax.set_xticks(range(0, 25, 6))
    axes[0].set_ylabel(f"Shear exponent, {pair[0]:g} to {pair[1]:g} m")
    lo = min(a.get_ylim()[0] for a, t in zip(axes, (by_hour, by_month, by_sector)) if t is not None)
    hi = max(a.get_ylim()[1] for a, t in zip(axes, (by_hour, by_month, by_sector)) if t is not None)
    for a in axes:
        a.set_ylim(min(lo, 0.0), hi)                               # one scale for the three, from nought: a small swing should look small
    fig.tight_layout()
    return _png(fig)


def run(a: dict, out: Path, log) -> dict:
    try:
        m = mastdata.open_mast(a["data"], out, log=log, exclusions=a.get("exclusions"), other_heights=a.get("other_heights") is not False)
    except mastdata.MastError as e:
        raise ToolError(str(e)) from e
    if (a.get("hub_m") is None) != (a.get("rotor_m") is None):
        raise ToolError("Give both the hub height and the rotor diameter, or neither.")
    if (a.get("lat") is None) != (a.get("lon") is None):
        raise ToolError("Give both the latitude and the longitude, or neither.")
    hub, rotor = a.get("hub_m"), a.get("rotor_m")
    if hub is not None and hub <= rotor / 2:
        raise ToolError(f"A rotor of {rotor:g} m on a hub at {hub:g} m reaches the ground.")
    lat, lon = (a["lat"], a["lon"]) if a.get("lat") is not None else (m.lat, m.lon)
    utc = a["utc_offset_h"] if a.get("utc_offset_h") is not None else m.utc_offset_h
    hs, _ = height_series(m.ds, m.qc, m.sensors)
    hs = {float(h): d for h, d in hs.items() if d["ws"].notna().sum() >= 1000}
    if not hs:
        raise ToolError("No height has a thousand valid records: too few to describe the wind.")
    top = max(hs)
    ws, wd, sd = hs[top]["ws"], hs[top]["wd"], hs[top]["sd"]
    step = float(m.qc["time"].get("interval_s") or 600.0)
    f3 = lambda v, d=3: "" if v is None or not np.isfinite(v) else f"{v:.{d}f}"      # noqa: E731
    z0s = lambda v: "none" if v is None or not np.isfinite(v) else (f"{v:.1e}" if v < 1e-3 else f"{v:.3f}" if v < 10 else "over 10")      # noqa: E731
    tables, notes, cautions, files, images, data = [], [], [], [], [], {}
    temps, baro = sorted((s for s in m.of_kind("temperature") if s.height), key=lambda s: s.height), m.of_kind("pressure")
    clock = clock_check(m.series(temps[0]) if temps else None, lon, utc, m.series(baro[0]) * (10.0 if baro[0].units.lower() == "kpa" else 1.0) if baro else None)
    if clock["steps"] or "does not fit" in clock["verdict"]:
        cautions.append(f"The logger's clock: {clock['verdict']}. Everything here that goes by the hour, or by day and night, mixes different hours of the sun. Correct the clock first.")

    # shear
    sh = shear(hs, wd=wd) if len(hs) > 1 else {}
    alpha, basis = extrapolation_shear(sh) if sh else (None, "one measurement height: no shear measured")
    if alpha is not None:
        frame = pd.DataFrame({h: hs[h]["ws"] for h in sh["heights"]})
        pair = pf.top_pair(sh["heights"])
        line = pf.fit({h: float(sh["means"][h]) for h in sh["heights"]})
        rows = [["All records", f"{sh['n']:,}", f3(alpha), z0s(pf.roughness(sh["means"][pair[0]], sh["means"][pair[1]], *pair))]]
        if len(sh["heights"]) > 2:
            rows.append([f"Fitted to all {len(sh['heights'])} heights", f"{sh['n']:,}", f3(line["alpha"]), ""])
        rec = pf.record_exponents(frame)
        q = rec.quantile([0.1, 0.5, 0.9])
        rows.append(["Single records: 10th, 50th and 90th percentile", f"{int(rec.notna().sum()):,}", " / ".join(f"{q[x]:.2f}" for x in (0.1, 0.5, 0.9)), ""])
        tables.append({"title": f"Shear from {pair[0]:g} to {pair[1]:g} m", "head": ["", "Records", "Exponent", "Roughness length, m"], "rows": rows,
                       "note": f"Records with {pf.MIN_WS:g} m/s or more at every height. A roughness length far from what the ground looks like says that the air is seldom neutral, not that the ground is rough."})
        got = {}
        day = None
        if None not in (lat, lon, utc):
            day = pf.sun_up(frame.index, lat, lon, utc)
            t = pf.by_class(frame, pd.Series(np.where(day, 1.0, 0.0), index=frame.index), pair)
            got["day and night"] = t
            tables.append({"title": "Shear by day and by night", "head": ["", "Records", "Exponent", "Roughness length, m"],
                           "rows": [[n, f"{int(t.loc[k, 'records']):,}", f3(t.loc[k, "alpha"]), z0s(t.loc[k, "z0"])] for k, n in ((1.0, "Sun up"), (0.0, "Sun down")) if k in t.index]})
        else:
            notes.append("Day and night are not told apart: the files do not give the position and the time zone of the clock. Enter them to have it.")
        for kind, title, name in (("sector", "direction", lambda k: f"{SECTOR_NAMES[int(k)]} ({int(k) * 30} deg)"), ("month", "calendar month", pf.month_name), ("hour", "hour", lambda k: f"{int(k):02d}"),
                                  ("speed", "wind speed", lambda k: f"{int(k)} to {int(k) + 1} m/s")):
            k = pf.class_of(kind, frame, wd)
            if k is None:
                continue
            t = got[kind] = pf.by_class(frame, k, pair)
            tables.append({"title": f"Shear by {title}", "head": [title.capitalize(), "Records", "Exponent", "Roughness length, m"],
                           "rows": [[name(i), f"{int(r['records']):,}", f3(r["alpha"]) or "too few records", z0s(r["z0"]) if np.isfinite(r["alpha"]) else ""] for i, r in t.iterrows()]})
        mh = pf.by_class(frame, pf.class_of("month-hour", frame, wd), pair)["alpha"]
        grid = pd.DataFrame({mo: [mh.get(mo * 100 + h, np.nan) for h in range(24)] for mo in range(1, 13)})
        common.write_csv(out / "shear_by_month_and_hour.csv", ["hour"] + [pf.month_name(i) for i in range(1, 13)], [[h] + ["" if not np.isfinite(v) else round(float(v), 4) for v in grid.loc[h]] for h in range(24)])
        files.append({"file": "shear_by_month_and_hour.csv", "what": "The exponent of every hour of every month"})
        pd.DataFrame({"exponent_two_heights": pf.record_exponents(frame[list(pair)]).round(4), "exponent_all_heights": rec.round(4)}).rename_axis("Timestamp").to_csv(
            out / "shear_every_record.csv", lineterminator="\n")
        files.append({"file": "shear_every_record.csv", "what": "The exponent of every record"})
        (out / "shear.png").write_bytes(base64.b64decode(_chart(got.get("hour"), got.get("sector"), got.get("month"), pair)))
        images.append({"file": "shear.png", "alt": "Shear exponent by hour, by calendar month and by direction"})
        data["shear"] = {"alpha": alpha, "basis": basis, "fit": line, "pair": pair, **{k: v.reset_index(names="class").to_dict("records") for k, v in got.items()}}
        if abs(line["alpha"] - alpha) > 0.05 and len(sh["heights"]) > 2:
            cautions.append(f"The exponent of the two highest heights ({alpha:.2f}) and that of all heights ({line['alpha']:.2f}) are apart: one power law does not fit this profile.")
        # carried to the hub
        if hub is not None:
            rows, said = [], {}
            for k, words in pf.METHODS.items():
                try:
                    v = pf.carry(frame, float(hub), k, wd)
                except ValueError:
                    continue
                said[k] = float(v.mean())
                mm, _ = momm(v.dropna(), step)
                rows.append([words[0].upper() + words[1:], f3(said[k], 2), f3(mm, 2) if np.isfinite(mm) else "needs twelve months"])
            tables.append({"title": f"The wind at {hub:g} m, carried from {top:g} m in each of the usual ways", "head": ["Way", "Mean of all records, m/s", "Mean of monthly means, m/s"], "rows": rows,
                           "note": "The first line is what the program uses. How the ways did on public masts, withheld heights and all, is in the validation page on extrapolation."})
            span = [v for k, v in said.items() if k != "fixed"]
            if len(span) > 1 and top < hub:
                cautions.append(f"The ways of carrying the wind from {top:g} to {hub:g} m differ by {100 * (max(span) / min(span) - 1):.1f} % between them. None of them was measured there.")
            data["at_hub"] = said
            one = frame.dropna().index
            rec2 = pf.record_exponents(frame[list(pair)]).reindex(one).fillna(alpha)
            fac = pf.rotor_factor(rec2.to_numpy(), hub, rotor)
            uh = frame[pair[1]].reindex(one).to_numpy() * (hub / pair[1]) ** rec2.to_numpy()
            above = pf.above_share(hub, rotor, top)
            req, rh = float(np.mean(uh * fac)), float(np.mean(uh))
            cube = float(np.mean((uh * fac) ** 3) / np.mean(uh ** 3))
            data["rotor"] = {"hub_m": hub, "rotor_m": rotor, "hub_speed": rh, "equivalent_speed": req, "factor": req / rh, "cube_ratio": cube, "share_above_top": above,
                             "one_exponent_factor": float(pf.rotor_factor(alpha, hub, rotor)[0])}
            tables.append({"title": f"Over a rotor of {rotor:g} m at {hub:g} m", "head": ["What", "Value"],
                           "rows": [["Mean speed at the hub, each record with its own exponent, m/s", f"{rh:.2f}"], ["Rotor-equivalent speed, m/s", f"{req:.2f}"], ["Rotor-equivalent over hub", f"{req / rh:.4f}"],
                                    ["The same with the one exponent of the program", f"{data['rotor']['one_exponent_factor']:.4f}"], ["Energy in the wind over the rotor against the hub speed alone", f"{100 * (cube - 1):+.1f} %"],
                                    [f"Share of the rotor above the top sensor ({top:g} m)", f"{100 * above:.0f} %"]],
                           "note": "Shear only: the turning of the wind over the rotor is left out. It lowers the figure a little."})
            if above > 0:
                cautions.append(f"{100 * above:.0f} % of the rotor turns above {top:g} m, the highest sensor. The wind there is an extrapolation, and low-level jets or a profile that bends would not show.")
    else:
        notes.append(f"No shear: {basis}.")
        if hub is not None:
            cautions.append("Without a measured shear nothing can be said about the hub or the rotor.")

    # veer
    vanes = sorted(m.vanes(), key=lambda s: s.height or 0)
    if len(vanes) >= 2 and (vanes[-1].height or 0) - (vanes[0].height or 0) >= 10:
        lo, hi = vanes[0], vanes[-1]
        d = pf.sun_up(ws.index, lat, lon, utc) if None not in (lat, lon, utc) else np.isin(ws.index.hour, range(8, 17))
        v = pf.veer(m.series(lo), m.series(hi), lo.height, hi.height, ws, d)
        if v:
            data["veer"] = {k: x for k, x in v.items() if k != "by_hour"}
            f1 = lambda x: "not known" if x is None else f"{x:+.1f}"      # noqa: E731
            tables.append({"title": f"Veer from {lo.height:g} to {hi.height:g} m", "head": ["", "deg per 100 m"],
                           "rows": [["As the vanes give it", f1(v["per_100m"])], ["By day", f1(v["day_per_100m"])], ["By night", f1(v["night_per_100m"])], ["Night less day", f1(v["night_less_day_per_100m"])],
                                    ["With the likely mounting offset taken out", f1(v["clean_per_100m"])]],
                           "note": f"Clockwise with height is positive. {'By day and in 8 m/s or more the vanes differ by ' + format(v['mounting_offset_deg'], '+.1f') + ' deg: that much is likely how they were mounted.' if v['mounting_offset_deg'] is not None else 'Too little strong wind by day to tell a mounting offset from veer.'}"
                                   " Night less day does not depend on it."})
            if v["mounting_offset_deg"] is not None and abs(v["mounting_offset_deg"]) > 5:
                cautions.append(f"The two vanes differ by {v['mounting_offset_deg']:+.0f} deg even in well-mixed air: check their north marks before using a direction from this mast.")
    else:
        notes.append("No veer: it needs two vanes 10 m or more apart in height.")

    # turbulence
    if sd is not None and sd.notna().sum() >= 1000:
        t = pf.turbulence(ws, sd, wd)
        tab = t["by_speed"]
        tables.append({"title": f"Turbulence intensity at {top:g} m by wind speed", "head": ["m/s", "Records", "Mean", "Standard deviation", "90th percentile", "Representative"],
                       "rows": [[int(i), f"{int(r['records']):,}"] + [f3(r[k]) if r["records"] >= 20 else "too few" for k in ("mean", "sd", "p90", "representative")] for i, r in tab.iterrows()],
                       "note": "Representative: mean + 1.28 standard deviations. Where it lies far from the 90th percentile the values are not normally spread, and the percentile is the one to look at."})
        if "by_sector" in t:
            tables.append({"title": f"Turbulence intensity at {top:g} m by direction, 4 m/s or more", "head": ["Direction", "Records", "Mean", "90th percentile", "Representative"],
                           "rows": [[f"{SECTOR_NAMES[int(i)]} ({int(i) * 30} deg)", f"{int(r['records']):,}"] + [f3(r[k]) if r["records"] >= pf.MIN_CLASS else "too few" for k in ("mean", "p90", "representative")]
                                    for i, r in t["by_sector"].iterrows()]})
        data["turbulence"] = {k: (v.reset_index(names="class").to_dict("records") if hasattr(v, "reset_index") else v) for k, v in t.items()}
    else:
        notes.append("No turbulence: the records hold no standard deviation at the highest height.")

    # density
    if m.elevation_m is not None:
        m.ds.site.setdefault("Elevation", m.elevation_m)
    d = air_density(m.ds, m.qc, m.sensors)
    if "monthly" in d:
        g = d["rho"].groupby(d["rho"].index.month).mean()
        tables.append({"title": "Air density by calendar month", "head": ["Month", "kg/m3"], "rows": [[pf.month_name(i), f3(v)] for i, v in g.items()], "note": d["note"] + f". At the thermometer's height ({d['sensor_height'] or 0:g} m)."})
        data["density"] = {"mean": d["mean"], "by_month": {int(i): float(v) for i, v in g.items()}}
    else:
        notes.append(d["note"])

    # how much of a year
    c = pf.coverage(ws, wd, step)
    tables.append({"title": f"What the record covers, {top:g} m", "head": ["Month", "Records", "Valid, % of the month", "Share of the record, %", "Mean, m/s"],
                   "rows": [[pf.month_name(i), f"{int(r['records']):,}", "not in the campaign" if not np.isfinite(r["asked"]) else f"{r['valid_pct']:.0f}", f"{r['share_pct']:.1f}", f3(r["mean"], 2)] for i, r in c["months"].iterrows()],
                   "note": "In a whole year each month would hold about 8.3 % of the record."})
    tables.append({"title": "The mean, with every part of the year counted alike", "head": ["", "m/s", "Against all records, %"],
                   "rows": [["All valid records as they are", f3(c["mean"]), ""], ["Each calendar month counts the same", f3(c["momm"]) or "needs twelve months with 70 % valid", "" if c["momm"] is None else f"{c['momm_change_pct']:+.2f}"],
                            ["Each hour of each month counts the same", f3(c["even"]) or f"needs all 288 hours of the year's months; {c['cells']} are there", "" if c["even"] is None else f"{c['even_change_pct']:+.2f}"]]})
    if "sectors" in c:
        tables.append({"title": "Directions seen", "head": ["Direction", "Records", "Share, %", "Mean, m/s"],
                       "rows": [[f"{SECTOR_NAMES[int(i)]} ({int(i) * 30} deg)", f"{int(r['records']):,}", f"{r['share_pct']:.1f}", f3(r["mean"], 2)] for i, r in c["sectors"].iterrows()]})
    seen = int((c["months"]["valid_pct"] >= 70).sum())
    if c["months_70pct"] < 12:
        cautions.append(f"Only {c['months_70pct']} calendar months hold 70 % of their records. The mean is the mean of those months, not of a year.")
    elif abs(c["momm_change_pct"]) >= 1:
        cautions.append(f"Counting each month the same moves the mean by {c['momm_change_pct']:+.1f} %: the record leans towards some seasons.")
    hours = c["hours"]["share_pct"]
    if hours.max() > 1.15 * max(hours.min(), 0.1):
        cautions.append(f"Some hours of the day hold fewer records than others ({hours.min():.1f} to {hours.max():.1f} %, 4.2 % each when even): a sensor or the logger fails at certain hours.")
    data["coverage"] = {k: (v.reset_index(names="class").to_dict("records") if hasattr(v, "reset_index") else v) for k, v in c.items()}
    head = f"{top:g} m: {c['mean']:.2f} m/s over {c['years']:.1f} years, " + (f"shear exponent {alpha:.2f}" if alpha is not None else "no shear measured")
    if "shear" in data and "day and night" in data["shear"]:
        dn = {r["class"]: r["alpha"] for r in data["shear"]["day and night"]}
        if None not in (dn.get(1.0), dn.get(0.0)):
            head += f" ({dn[1.0]:.2f} by day, {dn[0.0]:.2f} by night)"
    return {
        "headline": head + ".",
        "tiles": [{"k": "Shear exponent", "v": f3(alpha, 3) or "none", "s": basis}, {"k": "Turbulence at 15 m/s", "v": _ti15(data), "s": "representative"},
                  {"k": "Months covered", "v": f"{seen} of 12", "s": "with 70 % of their records"},
                  {"k": "Rotor over hub", "v": f"{data['rotor']['factor']:.3f}" if "rotor" in data else "not asked", "s": "rotor-equivalent wind speed" if "rotor" in data else "give a hub and a rotor"}],
        "tables": tables, "cautions": cautions, "notes": notes + ["These are descriptions of what was measured. They change nothing in the mast analysis or in any later calculation."] + m.notes,
        "files": files, "images": images, "data": data, "models_used": ["measurement:profile_descriptors"],
    }


def _ti15(data: dict) -> str:
    r = next((x for x in (data.get("turbulence") or {}).get("by_speed", []) if x["class"] == 15 and x["records"] >= 20), None)
    return "not given" if r is None else f"{r['representative']:.3f}"


register(Tool(
    "wind_profiles", "Wind profile and climate of a mast", "Measure",
    "Shear and roughness by direction, month, hour, day and night and wind speed, veer, the wind over your rotor, turbulence, air density, and how much of a year the record covers.",
    [Param("data", "Logger files: a folder, or one file", "folder", required=True, or_file=True, help="One mast per folder: the same files the mast analysis reads."),
     Param("hub_m", "Hub height", "number", unit="m", low=20, high=250, help="With the rotor: the wind at the hub in each of the usual ways, and over the rotor."),
     Param("rotor_m", "Rotor diameter", "number", unit="m", low=10, high=300),
     Param("lat", "Latitude", "number", low=-90, high=90, advanced=True, help="Only if the files do not carry it. For day and night."),
     Param("lon", "Longitude", "number", low=-180, high=180, advanced=True),
     Param("utc_offset_h", "Logger's clock, hours from UTC", "number", low=-12, high=14, advanced=True, help="Only if the files do not say. 3 for East Africa."),
     Param("other_heights", "Leave out records that do not fit the other heights", "bool", default=True, advanced=True,
           help="Ice or wear can leave a cup turning at a small part of the wind for weeks. Such records are named either way."),
     Param("exclusions", "Exclusions already decided", "file", advanced=True, help="The CSV of the mast analysis: the wind is then described with it applied.")],
    run, gives="Tables of shear, veer, turbulence, density and coverage, the exponent of every record in a file, and the rotor-equivalent wind speed.",
    label="Experimental", example=_example))
