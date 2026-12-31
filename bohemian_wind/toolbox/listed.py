"""The list of tools as the screens draw it, made when the program is built: tools.json beside this file.

Every tool is a file of its own, and many of them bring in the calculation libraries. Loading them all to draw a menu
took a quarter of a minute on a computer whose virus scanner reads every new file first. What a list and a form show of
a tool does not change while the program runs, so it is written down once and read in a moment. The tool itself is
loaded when it is run. A test holds the list in step with the tools.

    python -m bohemian_wind.toolbox.listed        write the list again after a tool was added or changed

Only the standard library is used here.
"""
from __future__ import annotations

import json
from pathlib import Path

FILE = Path(__file__).with_name("tools.json")

# What a tool needs before it can run, in one line, for the pages that list the tools of a module.
NEEDS = {
    "owner_change": "A project with a layout, and its land parcels",
    "baseline_assessment": "A boundary or a baseline file; open data, turbines and stated distances if you want them",
    "baseline_compare": "Two baselines of one site",
    "parcels": "A file of land parcels",
    "scenarios": "A project with a layout; its land parcels if you have them",
    "signed_land": "A project with a layout, and land parcels with their agreements",
    "screening_profiles": "Nothing: it lists what is there, and keeps your own values",
    "compare_sites": "The boundaries of two sites or more",
    "site_check": "A site boundary",
    "wind_climate": "A place, and Global Wind Atlas files or a table of the wind",
    "instrument_diagnostics": "The mast's time series",
    "mcp_compare": "The mast's time series or a project; reference files if you have them",
    "mast": "Logger files",
    "data_rights": "Nothing to see the register; a data folder or a project to check one",
    "sensor_health": "Logger files",
    "instrument_watch": "Logger files; two cups at one height for the newest checks",
    "gap_filling": "The mast's time series",
    "sensor_uncertainty": "Logger files; calibration certificates if you have them",
    "mast_position": "Turbine positions, and candidate places for the mast",
    "wind_profiles": "Logger files",
    "access_roads": "Turbine positions; existing roads and streams if you have them",
    "turbine_import": "A turbine file",
    "collector_network": "Turbine positions, and the rated power of a turbine",
    "cfd_cell_check": "A project with mast data and terrain",
    "cfd_solvers": "Nothing; the computer is busy for a few minutes",
    "civil_quantities": "Turbine positions; your own rates for the amounts",
    "wake_compare": "A project with a layout",
    "flow_compare": "A project with mast data",
    "map_correction": "A wind map, and a table of masts with their long-term wind",
    "earthworks": "Turbine positions; the roads if they are drawn",
    "model_lineup": "A project with a wind map",
    "energy_methods": "The mast's time series; your own power curve if you have it",
    "foundations": "The turbine's foundation loads, or its size for a rough rule; soil values if you have them",
    "design_chain": "A project with a layout; an entrance and a connection point",
    "turbine_count": "A project with a layout",
    "land_cover": "A project or a place; the land cover is downloaded or your own file",
    "loss_budget": "A project, an hourly output, or an energy figure",
    "noise": "Turbine positions, homes, and the turbine's sound power",
    "noise_bands": "Turbine positions, homes, and the sound power by octave band",
    "noise_receptors": "Turbine positions, homes and limits; neighbouring farms if there are any",
    "turbine_operation": "A turbine, and the mast's time series or a project",
    "production_tables": "A project with a layout, or an hourly output",
    "layout_quiet_modes": "A project with a layout and homes",
    "turbine_density": "A turbine, and a project or a mean wind speed",
    "lengths": "Turbine positions, and where the road and the line begin",
    "layout_search": "A project with a layout; land parcels if you have them",
    "several_masts": "A project with a mast, and a list of the other masts",
    "flicker": "Turbine positions and homes",
    "flicker_schedule": "Turbine positions and homes; neighbouring farms if there are any",
    "turbine_suitability": "A turbine, and the mast's time series or a project",
    "wildlife_stops": "An hourly output, the place, and the rules of an ecologist or an authority",
    "stops_one_clock": "An hourly output, the turbines, and a run of a tool that stops or slows them",
    "restrictions_register": "A project with a restrictions register",
    "mast_cross_check": "A list of two masts or more with their time series",
    "turbine_library": "Nothing: public reference turbines are there, and your own once you bring them in",
    "turbine_compare": "Two turbines or more, and a project or a mean wind speed",
    "uncertainty_budget": "A project with a layout, or a P50 of your own",
    "turbine_worth": "A project with a layout",
    "wake_study": "A project with a layout; neighbouring farms if there are any",
    "visibility": "Turbine positions; viewpoints if you have them",
    "map_confidence": "A project with a wind map; other masts if you have them",
    "compare_projects": "Your cost table, and the alternatives as a file or a project's kept layouts",
    "storage": "An hourly generation, and the battery's power and energy",
    "project_economics": "Your capital cost per MW; a project or an energy figure",
    "cost_table": "Nothing for an empty table; your costs to price a project",
    "decision_record": "A project",
    "generation_vs_demand": "An hourly generation; a demand profile if you have one",
    "line_rating": "An hourly generation, the weather by hour, and the voltage of the line",
    "repeat_run": "The folder of an earlier run",
    "project_report": "A project",
    "grid_connection": "The power of the wind farm; the connections to compare",
    "economics_study": "Your cost table with its lows and highs",
    "hybrid_connection": "Hourly wind and solar generation, and the limit of the connection",
    "cash_flow": "Your cost table; a project or an energy figure",
}

_BLANK = {"default": None, "required": False, "help": "", "choices": [], "words": {}, "unit": "", "low": None, "high": None, "advanced": False, "or_file": False, "of": "", "why": "", "models": []}
_READ = None


def make() -> dict:
    """The list from the tools themselves: every one of them is loaded for it."""
    from .. import jsonout  # noqa: PLC0415
    from .. import mapdata, toolbox  # noqa: PLC0415
    from .. import models  # noqa: PLC0415
    came = {m.key for m in models.added()}                 # a model in a file of its own joins the list where it is read, and never stands in it
    tools = [{**t.describe(), "needs": NEEDS[t.key], "file": t.file, "places": mapdata.holds_places([(p.key, p.kind) for p in t.params])} for t in toolbox.tools()]
    for p in (p for t in tools for p in t["params"] if p["models"]):
        p.update(choices=[c for c in p["choices"] if c not in came], words={k: v for k, v in p["words"].items() if k not in came})
    return json.loads(jsonout.dumps(tools, default=str))


def read() -> list:
    """Every tool with its inputs, as make() gives them, from the file."""
    global _READ  # noqa: PLW0603  (it does not change while the program runs)
    if _READ is None:
        rows = json.loads(FILE.read_text(encoding="utf-8"))
        for t in rows:
            t["params"] = [{**_BLANK, "choices": [], "words": {}, "models": [], **p} for p in t["params"]]
        _READ = rows
    return _READ


def write() -> int:
    """A tool a line, and of an input only what is not the usual, so that a change shows as one line."""
    rows = [{**t, "params": [{k: v for k, v in p.items() if k not in _BLANK or v != _BLANK[k]} for p in t["params"]]} for t in make()]
    FILE.write_text("[\n" + ",\n".join(json.dumps(t, ensure_ascii=False) for t in rows) + "\n]\n", encoding="utf-8", newline="\n")
    return len(rows)


if __name__ == "__main__":
    print(f"{write()} tools written to {FILE}")
