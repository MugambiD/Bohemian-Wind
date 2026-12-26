"""Write docs/engineering-register.md: what the program holds, capability by capability, from the program itself.

    python tools/engineering_register.py            writes the page
    python tools/engineering_register.py --check    says whether the page is up to date (used by the tests)

The models, their methods, assumptions, evidence and labels come from the program's catalogue, and the tools from the
toolbox, so the page cannot say anything else than the program does. What is simplified and what is not there is
written by hand below, module by module.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PAGE = ROOT / "docs" / "engineering-register.md"

# which families of models serve which module
FAMILIES = {"prospecting": ("resource",), "campaign": (), "measurement": ("measurement", "longterm", "ai"), "flow": ("flow", "correction"),
            "turbines": ("layout", "wake", "density", "suitability", "preview"), "environment": ("noise", "flicker"), "infrastructure": ("civil",), "grid": ("electrical",),
            "economics": ("economics",)}
# the pages with the method of each tool
PAGES = {"access_roads": "access-roads", "earthworks": "earthworks", "foundations": "foundations", "civil_quantities": "civil-quantities", "collector_network": "collector-network",
         "grid_connection": "grid-connection", "line_rating": "line-rating-and-hybrid", "hybrid_connection": "line-rating-and-hybrid", "cost_table": "cost-table", "cash_flow": "cash-flow",
         "economics_study": "economics-study", "compare_projects": "alternatives", "sensor_health": "sensor-health", "instrument_watch": "instrument-watch", "gap_filling": "gap-filling", "sensor_uncertainty": "sensor-uncertainty", "wind_profiles": "wind-profiles",
         "mast": "exclusions", "loss_budget": "losses", "uncertainty_budget": "uncertainty", "production_tables": "production-tables", "energy_methods": "energy-methods", "repeat_run": "repeat-a-run",
         "noise_bands": "noise-bands", "noise_receptors": "noise-receptors", "flicker_schedule": "flicker-schedule", "visibility": "visibility", "wildlife_stops": "wildlife-stops", "stops_one_clock": "stops-on-one-clock", "restrictions_register": "restrictions-register",
         "turbine_library": "turbines", "turbine_import": "turbines", "turbine_compare": "turbines", "turbine_density": "air-density-power-curve", "turbine_operation": "operating-modes",
         "turbine_suitability": "turbine-suitability", "wake_study": "wake-study", "mast_cross_check": "wind-flow", "land_cover": "wind-flow", "cfd_cell_check": "wind-flow", "cfd_solvers": "wind-flow", "map_confidence": "wind-flow",
         "baseline_assessment": "baseline-assessment", "parcels": "land-parcels", "owner_change": "owner-change", "signed_land": "owner-change", "layout_search": "layout-search", "turbine_count": "layout-search", "turbine_worth": "turbine-worth", "layout_quiet_modes": "layout-search", "mcp_compare": "measure-correlate-predict"}
# hand-written: what is simplified, what is not there
SIMPLE = {
    "prospecting": ["Wind without a mast comes from the Global Wind Atlas: an indication, 13 % too high at one of two masts it was set against."],
    "land": ["A parcel's rights are what your file says. Nothing is looked up in a land registry.",
             "The starting distances of the site baseline are provisional engineering assumptions, not any country's rules."],
    "campaign": ["Candidate positions are compared by the ground they stand for, not by access, permits or a mast's own structure."],
    "measurement": ["Shadow of the mast: the cup out of the wake is used by direction. No speed-up at the side of the mast is corrected.",
                    "Vertical extrapolation: one shear exponent by default. Twelve other ways were tried on 47 public masts, and none was shown to be better.",
                    "LiDAR files are read as wind at heights. No correction for hills is applied."],
    "flow": ["Neutral air everywhere. Night and day, sea breezes and valley winds are not modelled.",
             "A forest is a rough surface, with the height of its trees if you ask for it. The wind inside and just above it is not modelled.",
             "CFD: steady flow, k-epsilon, no stability, no turning with height. Too weak on the top of a measured hill."],
    "turbines": ["The search for a layout rests on the same wind map and wake model as the placement it is set against.", "Generic turbines unless you bring your own curves.", "Wakes are not bent by hills or by the turning of the wind.",
                 "Blockage is shown apart, by two models that nobody agrees on, and is in no energy figure.",
                 "Most losses and uncertainties start as assumptions. The program says which.",
                 "Suitability sets a site beside a design class, item by item. It is no load calculation."],
    "environment": ["The desk baseline knows what OpenStreetMap holds. In rural areas many homes, paths, wells and graves are not on it: \"none mapped\" is never read as none.",
                    "Noise from generic sound power unless you type the maker's.", "Flicker is the worst case unless sunshine shares are given.",
                    "What a home hears or sees has not been set against measurements."],
    "infrastructure": ["Terrain of 30 m cells cannot price earthworks: its height error alone multiplies the volume on gentle ground.",
                       "One soil for the whole site.", "Roads are not set against built ones."],
    "grid": ["The grid behind the connection point is not known to the program.", "A battery follows a simple rule hour by hour, not a market."],
    "economics": ["Your own costs. The program holds no price list.", "Tax and a loan are illustrations you ask for."],
    "reviews": ["A record of what is known. It scores nothing and decides nothing."],
    "reporting": ["Word reports from templates. PDF needs Word or LibreOffice on the computer."],
}
MISSING = {
    "prospecting": ["Mesoscale model runs of its own."],
    "land": ["The distances of any national rule: a screening profile of your own can hold them, each with its clause."],
    "campaign": ["Mast and foundation design."],
    "measurement": ["Raw SymphoniePRO and Symphonie files without the maker's own free reader.", "Correction of LiDAR in complex terrain."],
    "flow": ["Stability, forest canopy and obstacles.", "Coupling to a weather model.", "A held-out test of CFD: between the turbines of two farms seen before it did as well as the linear map, and no better."],
    "turbines": ["Loads, fatigue and site-specific certification.", "Wakes of large farms over tens of kilometres."],
    "environment": ["An environmental impact assessment: the baseline assessment is a screening record.", "Photomontages, radar and telecom studies, bird collision models."],
    "infrastructure": ["Geotechnics, drainage and pavement design.", "Structural design of foundations."],
    "grid": ["Load flow, fault level and stability studies of the grid itself."],
    "economics": ["Finance models for lenders."],
    "reviews": ["Permitting law of any country."],
    "reporting": ["Reports in other languages than English."],
}
HEAD = """# Engineering register

What Bohemian Wind holds today, module by module: how it is done, what it rests on, what it leaves out, and how far it has been tested. The tables come from the program itself (`python tools/engineering_register.py`), and a test fails when this page falls behind.

> **[COMPLIANCE]** Developer screening tools. No result is an accredited or bankable assessment, and none is for financing decisions.

**Labels.** *Experimental*: works, with limited testing. *Calculation-verified*: checked against known answers, which proves the calculation and not that it fits a site. *Measurement-validated* and *Recommended*: held by nothing yet. A new model or tool enters as Experimental whatever its tests show, and a higher label is given, not claimed.

**Where to see tests against measurements:** [flow models](validation/flow-models.md), [wake models on operating farms](validation/wakes-operating-farms.md), [the whole chain on operating farms](validation/farm-energy.md), [public masts](validation/public-masts.md), [ways of carrying wind upwards](validation/extrapolation-methods.md), [ways of working out energy](validation/energy-methods.md), [long-term methods](validation/long-term-methods.md), [Zambia](validation/zambia-esmap.md), [all validation](validation.md).
"""


# hand-written: what the program asks of others, and on what terms
SERVICES = """## The map, and what the program asks of others

One map stands on every page that has a place on it: the same layers, the same legend, the same choice. It works with no connection, from what the project holds. How it is drawn and what it leaves out: [the map](methods/maps.md).

| What | From | Terms, as read | What the program does |
|---|---|---|---|
| Street pictures behind the map, off until you switch them on | the tile server of the OpenStreetMap Foundation (tile.openstreetmap.org) | Data: Open Database Licence. Server: its tile usage policy (operations.osmfoundation.org/policies/tiles), read on 24 December 2026: use the given address and keep it changeable; name the program and a contact in the User-Agent, never pose as a browser or another program; send no Referer from a program that is not a web page; keep pictures as the headers say, seven days at least where they cannot be read; ask again with the marks the server gave; never fetch in bulk or ahead of need; show the credit; the service may be refused without notice | Asks for the pictures on the screen and no others, four side by side at most, as `Bohemian-Wind/<version> (+repository)`. Keeps them on disk for as long as the headers say and seven days at least, then asks only whether they changed. Shows "© OpenStreetMap contributors" on the map and on every picture made from it. Says a refusal in words, shows the terrain, and leaves the server alone for an hour |
| A map source of your own | the address you type | Yours to keep: the program does not know them | Asks for the pictures on the screen, keeps them only as that server's headers allow, and shows the credit line you typed. The address stays in the settings of the computer |
| Buildings and site features, for "Get buildings" and the site check | OpenStreetMap, through public Overpass servers | Open Database Licence; the servers ask for light use | Asks once for an area at your request and keeps the answer in the project |
| The features of a desk baseline: twenty-one kinds, named in its [method page](methods/baseline-assessment.md) | OpenStreetMap, through the same servers | The same | Asks twice, at your request: for the kinds in a box round the project area, and for the protected and military areas that hold its middle. Keeps the answer in the project, gives every feature its source and date, and puts the credit on the map, the record and the files |
| Building outlines | Microsoft Global ML Building Footprints | Community Data License Agreement, Permissive 2.0 | The same |
| Heights of the ground | SRTM 1 arc-second, as Terrain Tiles on Amazon S3 | Public domain (U.S. Geological Survey, NASA) | Fetches the 1° tiles of the site once and keeps them |
| Long-term wind | NASA POWER | Free to use, with credit | Fetches the years asked for and keeps them in the project |

No satellite picture is built in.

Databases of protected areas (WDPA), of key biodiversity areas (WDKBA) and the World Heritage lists are not asked for and not carried: the terms of the first two, read on 24 December 2026, allow neither use by or for a company nor passing them on without a licence, and the World Heritage Centre asks for written permission. Outlines you hold a right to can be brought in the site baseline.
"""


NO_RESULT = {"cfd_solvers": "measures this computer's speed: no engineering result"}     # tools that carry no model at all

def cell(text) -> str:
    return " ".join(str(text or "").split()).replace("|", "/")


def link(ref: str) -> str:
    if not ref:
        return "the program's tests"
    if ref.startswith("docs/"):
        return f"[page]({ref[5:]})"
    return f"`{ref}`"


def page() -> str:
    from bohemian_wind import models, modules, toolbox  # noqa: PLC0415
    tools = {t.key: t for t in toolbox.tools()}
    every, out = models.catalogue(), [HEAD]
    out.append(f"**In all:** {len(tools)} tools and {len(every)} models in {len(modules.MODULES)} modules.\n")
    shown = set()
    for m in modules.MODULES:
        out.append(f"## {m['title']}\n\n{m['question']}\n")
        keys = [i[5:] for i in m["items"] if i.startswith("tool:")]
        rows = [tools[k] for k in keys if k not in shown]
        shown.update(keys)
        if rows:
            out.append("| Tool | What it does | Label |\n|---|---|---|")
            for t in rows:
                name = f"[{t.title}](methods/{PAGES[t.key]}.md)" if t.key in PAGES else t.title
                out.append(f"| {name} | {cell(t.summary)} | {t.label or NO_RESULT.get(t.key) or 'shows labels of the models it compares'} |")
            out.append("")
        mods = [r for r in every if r["family"] in FAMILIES.get(m["key"], ())]
        if mods:
            out.append("| Model | Method and basis | Assumes or leaves out | Computing | Evidence | Label |\n|---|---|---|---|---|---|")
            for r in mods:
                out.append(f"| {cell(r['name'])}{' **(default)**' if r['default'] else ''} | {cell(r['method'])} | {cell(r['assumptions'])} | {cell(r['computing'])} | "
                           f"{cell(r['evidence']) or 'None on record.'} ({link(r['evidence_ref'])}) | {r['label']} |")
            out.append("")
        out.append("**Simplified:** " + " ".join(SIMPLE[m["key"]]) + "\n")
        out.append("**Not there:** " + " ".join(MISSING[m["key"]] + ([m["outside"]] if m.get("outside") else [])) + "\n")
    left = [r for r in every if not any(r["family"] in f for f in FAMILIES.values())]
    if left:
        raise SystemExit("These families of models belong to no module in this script: " + ", ".join(sorted({r["family"] for r in left})))
    missing = sorted(set(tools) - shown)
    if missing:
        raise SystemExit("These tools stand in no module: " + ", ".join(missing))
    out.append(SERVICES)
    return "\n".join(out).rstrip() + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    text = page()
    if a.check:
        same = PAGE.is_file() and PAGE.read_text(encoding="utf-8") == text
        print("Up to date." if same else "docs/engineering-register.md is behind the program: run python tools/engineering_register.py")
        return 0 if same else 1
    PAGE.write_text(text, encoding="utf-8")
    print(f"{PAGE}: {len(text.splitlines())} lines")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
