"""The uncertainty of the measured wind speed, cup by cup and height by height."""
from __future__ import annotations

from pathlib import Path

from .. import sensor_uncertainty as su
from .. import sensors as sn
from . import Param, Tool, ToolError, common, register
from .sensor_health import invented_mast, open_for

SECTIONS = ("square, sharp members", "triangular, round members", "square, round members")
TITLES = {"calibration": "Calibration", "operation": "Operation in real wind", "mounting": "Mounting", "logger": "Logger", "change": "Change since calibration", "gaps": "Missing records"}


def _example(folder: Path) -> dict:
    data = invented_mast(folder / "invented mast")
    c = folder / "invented certificates.csv"
    c.write_text("sensor,expanded_ms,coverage_k,class_index,type,calibrated_by\nV1,0.10,2,1.5,Invented cup,An invented wind tunnel\n"
                 "V2,0.10,2,1.5,Invented cup,An invented wind tunnel\n", encoding="utf-8")
    return {"data": str(data), "certificates": str(c), "booms": "V1=20, V2=200"}


def run(a: dict, out: Path, log) -> dict:
    from ..energy.budget import DEFAULT_SPEED_UNCERTAINTY, MEASUREMENT  # noqa: PLC0415
    try:
        certs = su.read_certificates(a["certificates"]) if a.get("certificates") else {}
        given = [a.get(k) for k in ("mast_face_m", "boom_length_m", "solidity")]
        if any(v is not None for v in given) and any(v is None for v in given):
            raise ToolError("The mast's grip on the wind needs all three: the width of its face, the distance of the cup from its centre and its solidity.")
        geo = None if given[0] is None else {"face_m": given[0], "boom_m": given[1], "solidity": given[2], "section": a["mast_section"]}
        m = open_for(a, out, log)
        log("Comparing the cups with each other ...")
        b = su.budgets(m, sn.health(m), certs, a["installation"], geo, {"calibration": a["calibration_correlation"]})
    except su.UncertaintyError as e:
        raise ToolError(str(e)) from e
    f2 = lambda v: f"{v:.2f}"      # noqa: E731
    top = b["heights"][0]
    names = [s for s in su.SOURCES]
    row = lambda rows: [f2(next((r["pct"] for r in rows if r["source"] == s), 0.0)) for s in names]      # noqa: E731
    tables = [{"title": "Each height as the mast analysis uses it, % of the mean wind speed, one sigma", "head": ["Height, m", "Cups"] + [TITLES[s] for s in names] + ["Together"],
               "rows": [[f"{h['height_m']:g}", " and ".join(h["cups"])] + row(h["rows"]) + [f2(h["total_pct"])] for h in b["heights"]]},
              {"title": "Each cup alone", "head": ["Cup", "Mean, m/s"] + [TITLES[s] for s in names] + ["Together"],
               "rows": [[c["sensor"], f2(c["mean_ws"])] + row(c["rows"]) + [f2(c["total_pct"])] for c in b["cups"]]},
              {"title": "Where each figure comes from", "head": ["Cup", "Source", "%", "From", ""],
               "rows": [[c["sensor"], TITLES[r["source"]], f2(r["pct"]), r["from"], "generic, provisional" if r["generic"] else ""] for c in b["cups"] for r in c["rows"]]}]
    if any("correlation" in r for h in b["heights"] for r in h["rows"]):
        tables.append({"title": "Two cups at one height: how alike they err", "head": ["Source", "Correlation", "Why"],
                       "rows": [[TITLES[r["source"]], f"{r['correlation']:g}", r["from"]] for h in b["heights"][:1] if "correlation" in h["rows"][0] for r in h["rows"]],
                       "note": "Working values of this program. 1 means a second cup does not help against that error, 0 that it halves its square."})
    common.write_csv(out / "sensor_uncertainty.csv", ["sensor", "height_m", "mean_ms", "source", "standard_uncertainty_pct", "from", "generic"],
                     [[c["sensor"], c["height_m"], round(c["mean_ws"], 4), r["source"], round(r["pct"], 4), r["from"], "yes" if r["generic"] else "no"] for c in b["cups"] for r in c["rows"]])
    n = sum(1 for c in b["cups"] for r in c["rows"] if r["generic"])
    all_ = sum(len(c["rows"]) for c in b["cups"])
    cautions = []
    if n:
        cautions.append(f"{n} of the {all_} figures are generic. They describe instruments and masts in general, not these. Give the certificates and the mast's geometry to replace them.")
    missing = [c["sensor"] for c in b["cups"] if next(r for r in c["rows"] if r["source"] == "calibration")["generic"]]
    if missing:
        cautions.append(f"No calibration certificate was given for {', '.join(missing)}.")
    big = [(c["sensor"], r) for c in b["cups"] for r in c["rows"] if r["source"] == "change" and "not put right" in r["from"]]
    cautions += [f"{s}: {r['from']}. Settle it with the sensor health tool and the exclusions file: a correction removes it from this budget." for s, r in big]
    if b["alone"] and b["shadow_loss_pct"] >= 0.05:
        cautions.append(f"{', '.join(b['alone'])} stand{'s' if len(b['alone']) == 1 else ''} alone at {'its' if len(b['alone']) == 1 else 'their'} height, so nothing stands in when the mast shades "
                        f"{'it' if len(b['alone']) == 1 else 'them'}. The shadow seen at the paired cups would lower such a mean by up to {b['shadow_loss_pct']:.1f} %. That is a bias, not in this budget.")
    std = DEFAULT_SPEED_UNCERTAINTY[MEASUREMENT]
    return {
        "headline": f"The wind speed at {top['height_m']:g} m is known to {top['total_pct']:.1f} % (one sigma), about {2 * top['total_pct']:.1f} % with 95 % confidence.",
        "tiles": [{"k": f"At {top['height_m']:g} m", "v": f"{top['total_pct']:.2f} %", "s": f"one sigma, {'two cups' if len(top['cups']) > 1 else 'one cup'}"},
                  {"k": "Best single cup", "v": f"{min(c['total_pct'] for c in b['cups']):.2f} %", "s": min(b["cups"], key=lambda c: c["total_pct"])["sensor"]},
                  {"k": "Generic figures", "v": f"{n} of {all_}", "s": "stand in for what was not given"},
                  {"k": "In the energy calculation now", "v": f"{std:g} %", "s": "its own default for the measurement"}],
        "tables": tables, "cautions": cautions,
        "notes": ["The step from wind speed to energy is not in this budget: a per cent of wind speed is worth more than a per cent of energy, how much depends on the turbine and the wind. "
                  "The energy calculation does that step. Its measurement line can be set to the figure above by hand; nothing is carried over by itself.",
                  "A record that covers part of a year has a seasonal error as well. That belongs to the long-term correction, and the missing records counted here are only the gaps inside the period.",
                  "What the cups share, and nobody has checked, is not here: a wrong slope typed into the logger, a height that is not the one written."] + m.notes,
        "files": [{"file": "sensor_uncertainty.csv", "what": "Every figure with its source"}], "images": [],
        "data": {"cups": b["cups"], "heights": b["heights"], "correlation": {**su.CORRELATION, "calibration": a["calibration_correlation"]}}, "models_used": ["measurement:cup_budget", "measurement:sensor_health"],
    }


register(Tool(
    "sensor_uncertainty", "Uncertainty of the measured wind speed", "Measure",
    "A budget for every cup and every height: calibration, behaviour in real wind, mounting, logger, change since calibration and missing records, each with its source, from your certificates where you give them.",
    [Param("data", "Logger files: a folder, or one file", "folder", required=True, or_file=True, help="One mast per folder: the same files the mast analysis reads."),
     Param("certificates", "Calibration certificates", "file",
           help="A CSV with one cup a line: sensor, expanded_ms (or expanded_pct), coverage_k, class_index, type, calibrated_by, mounting_pct, logger_pct. Only the sensor is needed; fill in what you know."),
     Param("installation", "How well the mast was installed", "choice", default="not known", choices=su.INSTALLATIONS,
           help="Sets the generic figures that stand in for what is not given. 'Good' supposes booms, clamps and cables as the IEA's recommended practice asks."),
     Param("mast_face_m", "Width of the mast's face", "number", unit="m", low=0.05, high=5, advanced=True, help="For a lattice mast, with the next two: how much the mast slows the wind at the cup."),
     Param("boom_length_m", "Distance of the cup from the mast's centre", "number", unit="m", low=0.1, high=20, advanced=True),
     Param("solidity", "Solidity of the mast", "number", low=0.1, high=0.5, advanced=True, help="Area of its members over the area of its outline, seen from one side."),
     Param("mast_section", "Shape of the mast", "choice", default=SECTIONS[1], choices=SECTIONS, advanced=True),
     Param("calibration_correlation", "How alike two certificates err", "number", default=su.CORRELATION["calibration"], low=0, high=1, advanced=True,
           help="0: two unrelated wind tunnels. 1: the same error in both. One tunnel lies between."),
     Param("booms", "Boom directions", "text", advanced=True, help="V1=0, V2=180: where each boom points, degrees from north."),
     Param("other_heights", "Leave out records that do not fit the other heights", "bool", default=True, advanced=True,
           help="Ice or wear can leave a cup turning at a small part of the wind for weeks. Such records are named either way."),
     Param("exclusions", "Exclusions already decided", "file", advanced=True, help="The CSV of the mast analysis. The budget is then made for the records it leaves.")],
    run, gives="The standard uncertainty of the wind speed at each height, every part of it with its source, and which parts are generic.",
    label="Experimental", example=_example))
