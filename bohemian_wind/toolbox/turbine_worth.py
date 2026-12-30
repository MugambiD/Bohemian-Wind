"""What each turbine of the layout brings to the farm, and what it costs, one at a time and by the road that leads to them."""
from __future__ import annotations

import csv
import json
import tempfile
from pathlib import Path

import numpy as np

from ..energy import EnergyError
from ..energy import worth as wo
from . import Param, Tool, ToolError, common, econkit, register
from .design_chain import CABLE_LAYOUT, STAGES
from .review import open_project

GROUP_SHARE, GROUPS_MOST = 1.0 / 3.0, 12          # a road's turbines are taken out together up to a third of the farm
PER_TURBINE, PER_ROAD = ("Crane pads", "Foundations"), ("Roads",)


def _example(folder: Path) -> dict:
    from . import design_chain  # noqa: PLC0415
    from . import run as run_tool  # noqa: PLC0415
    a = design_chain._example(folder)                                                                  # noqa: SLF001
    run_tool("design_chain", a, out=folder / "design", log=lambda m: None)
    return {"project": a["project"], "design": str(folder / "design")}


def _folder(root: Path, key: str) -> Path:
    i = [s[0] for s in STAGES].index(key)
    return root / f"{i + 1} {STAGES[i][1]}"


def _roads(root: Path, ids: dict, xy) -> wo.Roads | None:
    f = _folder(root, "roads") / "roads.geojson"
    if not f.is_file():
        return None
    got = {}
    for q in json.loads(f.read_text(encoding="utf-8"))["features"]:
        p = q["properties"]
        if p.get("part") != "Road" or p.get("to") not in ids:
            continue
        line = np.array([xy(c[1], c[0]) for c in q["geometry"]["coordinates"]], float)
        end = np.array(xy(*ids[p["to"]]), float)
        if np.hypot(*(line[0] - end)) < np.hypot(*(line[-1] - end)):
            line = line[::-1]
        got[p["to"]] = (str(p.get("from") or "").removeprefix("the road to "), line)
    return wo.Roads(got) if got else None


def _cables(root: Path, ids: dict, xy) -> wo.Cables | None:
    from .collector import LAYOUTS  # noqa: PLC0415
    folder = _folder(root, "cables")
    if not (folder / "stretches.csv").is_file():
        return None
    title = dict(LAYOUTS)[CABLE_LAYOUT]
    with open(folder / "stretches.csv", newline="", encoding="utf-8-sig") as fh:
        rows = [r for r in csv.DictReader(fh) if r["layout"] == title]
    s = json.loads((folder / "run.json").read_text(encoding="utf-8"))["result"]["data"]["substation"]
    points = {**{k: xy(*v) for k, v in ids.items()}, "Substation": xy(s["lat"], s["lon"])}
    if not rows or any(r["from"] not in points or r["towards_substation"] not in points for r in rows):
        return None
    return wo.Cables({r["from"]: (r["towards_substation"], float(r["length_m"]) * int(r["cables_side_by_side"])) for r in rows}, points)


class Money:
    """The design's own cost of energy, and the farm's without some of its turbines. Every quantity goes through the tools' own reader."""

    def __init__(self, root: Path, lay: dict):
        from .. import places  # noqa: PLC0415
        rec = places.at_home(json.loads((_folder(root, "cash") / "run.json").read_text(encoding="utf-8")), _folder(root, "cash"))
        self.a, self.lay, self.work = {k: v for k, v in rec["inputs"].items() if v is not None}, lay, tempfile.TemporaryDirectory(prefix="bohemian_")
        self.currency = rec["result"]["data"]["currency"]
        self.lengths = self._read(self.a.get("quantities"))
        self.bill = self._read(self.a.get("civil_bill"))
        self.energy = float(self.a.get("energy_gwh") or lay["p50_gwh"])
        self.whole = self.of(0, 0.0, 0.0, 0.0)

    @staticmethod
    def _read(path) -> list:
        if not path:
            return []
        if not Path(path).is_file():
            raise ToolError(f"The design's file {Path(path).name} is no longer there: run From the layout to its cost in one go again.")
        with open(path, newline="", encoding="utf-8-sig") as fh:
            return list(csv.DictReader(fh))

    def of(self, fewer: int, less_gwh: float, road_m: float, cable_m: float) -> dict:
        """The money of the farm with that many turbines, that energy and those metres less."""
        from ..economics import cashflow as cf  # noqa: PLC0415
        from ..economics import costs  # noqa: PLC0415
        n = len(self.lay["positions"])
        work = Path(self.work.name)
        a = {**self.a, "energy_gwh": self.energy - less_gwh, "turbines": n - fewer, "capacity_mw": self.lay["capacity_mw"] * (n - fewer) / n}
        road = next((float(r["quantity"]) for r in self.lengths if r["item"] == "road"), 0.0)
        if self.lengths:
            less = {"road": road_m / 1000.0, "cable": cable_m / 1000.0}
            a["quantities"] = str(work / common.write_csv(work / "lengths.csv", list(self.lengths[0]), [[max(0.0, float(r["quantity"]) - less.get(r["item"], 0.0)) if k == "quantity" else r[k] for k in r] for r in self.lengths]))
        if self.bill:
            share = {**{p: (n - fewer) / n for p in PER_TURBINE}, **{p: max(0.0, 1.0 - road_m / 1000.0 / road) if road else 1.0 for p in PER_ROAD}}
            a["civil_bill"] = str(work / common.write_csv(work / "bill.csv", list(self.bill[0]), [[float(r["quantity"]) * share.get(r["part"], 1.0) if k == "quantity" else r[k] for k in r] for r in self.bill]))
        r = econkit.inputs(a)
        c = econkit.case(a, r)
        m = cf.measures(cf.flows(costs.price(r.table, r.quantities), c), c)
        coe, pv = float(m["cost_of_energy"]), float(m["pv_cost"])
        return {"coe": coe, "pv_cost": pv, "pv_energy": pv / coe if coe else 0.0, "npv": None if m["npv"] is None else float(m["npv"])}

    def added(self, fewer: int, less_gwh: float, road_m: float, cable_m: float) -> dict:
        """What the turbines left out cost for each MWh they add, the farm's cost of energy without them, and what they add to its value."""
        o, w = self.of(fewer, less_gwh, road_m, cable_m), self.whole
        e = w["pv_energy"] - o["pv_energy"]
        return {"cost_per_mwh": (w["pv_cost"] - o["pv_cost"]) / e if e > 0 else None, "coe_without": o["coe"], "npv": None if w["npv"] is None else w["npv"] - o["npv"]}


def _farm(p, lay: dict, log) -> wo.Farm:
    from .. import climate as _climate  # noqa: PLC0415
    from ..energy.assess import density_factor  # noqa: PLC0415
    from ..energy.turbine import from_dict, generic_model  # noqa: PLC0415
    clim = p.climate()
    turbine = from_dict(lay["turbine"])
    wf = p.wind_field(turbine.hub_m, log)
    _, f, A, k = _climate.at_height(clim, turbine.hub_m, alpha=p.alpha(clim)[0], factor=p.speed_scale(clim)["scale"])
    x, y = np.array([q["x"] for q in lay["positions"]], float), np.array([q["y"] for q in lay["positions"]], float)
    dens = density_factor(wf.grid.elev, float(wf.grid.sample(0.0, 0.0)))
    ratio = np.stack([np.asarray(wf.grid.sample(x, y, wf.ratio[s]), float) for s in range(len(wf.centres))], axis=1) * np.asarray(wf.grid.sample(x, y, dens), float)[:, None]
    return wo.Farm(x, y, ratio, wf.centres, f, A, k, float(lay["ti"]), generic_model(turbine, float(lay.get("rho_hub") or 1.225), float(lay["ti"])), lay["wake_model"])


def _picture(out: Path, rows: list, whole: float, tariff, cur: str) -> None:
    rows = sorted(rows, key=lambda r: -r["cost_per_mwh"])[:40]
    fig, ax = econkit.axes(size=(9, 4.4))
    ax.bar([r["name"] for r in rows], [r["cost_per_mwh"] for r in rows], color=[econkit.ORANGE if r["cost_per_mwh"] > whole else econkit.BLUE for r in rows], width=0.7)
    ax.axhline(whole, color="#333333", lw=1)
    ax.annotate(f"the whole farm: {whole:.1f}", (1.0, whole), xycoords=("axes fraction", "data"), ha="right", va="bottom", fontsize=8)
    if tariff:
        ax.axhline(tariff, color="#333333", lw=1, ls="--")
        ax.annotate(f"your tariff: {tariff:g}", (1.0, tariff), xycoords=("axes fraction", "data"), ha="right", va="bottom", fontsize=8)
    ax.set_ylabel(f"{cur} for each MWh it adds")
    ax.tick_params(axis="x", labelrotation=90 if len(rows) > 15 else 0, labelsize=8)
    econkit.save(fig, out / "turbine_worth.png", [ax])


def run(a: dict, out: Path, log) -> dict:
    from ..project import ProjectError  # noqa: PLC0415
    from ..terrain import metres_per_degree  # noqa: PLC0415
    p = open_project(a["project"])
    lay = p.result("layout")
    if not lay:
        raise ToolError("This project has no layout yet: run Layout and energy first.")
    if p.stale_reason("layout"):
        raise ToolError(f"The layout is out of date ({p.stale_reason('layout')}). Run Layout and energy again first.")
    pos, n = lay["positions"], len(lay["positions"])
    if n < 2:
        raise ToolError("One turbine is the whole farm: there is nothing to set it beside.")
    ids = {q["id"]: (q["lat"], q["lon"]) for q in pos}
    names = list(ids)
    mx, my = metres_per_degree(float(np.mean([q["lat"] for q in pos])))
    la0, lo0 = pos[0]["lat"], pos[0]["lon"]

    def xy(lat, lon) -> tuple:
        return (float(lon) - lo0) * mx, (float(lat) - la0) * my
    roads = cables = money = None
    cautions = []
    if a.get("design"):
        root = Path(a["design"])
        if not (root / "turbines.csv").is_file():
            raise ToolError("That folder is not a run of From the layout to its cost in one go.")
        with open(root / "turbines.csv", newline="", encoding="utf-8-sig") as fh:
            was = {r["name"]: (float(r["latitude"]), float(r["longitude"])) for r in csv.DictReader(fh)}
        if set(was) != set(ids) or any(np.hypot(*np.subtract(xy(*was[k]), xy(*ids[k]))) > 1.0 for k in ids):
            raise ToolError("The design was made for another layout: run From the layout to its cost in one go again.")
        try:
            roads, cables = _roads(root, ids, xy), _cables(root, ids, xy)
        except EnergyError as e:
            raise ToolError(str(e)) from e
        if (_folder(root, "cash") / "run.json").is_file():
            money = Money(root, lay)
        if roads is None:
            cautions.append("The design has no roads, so what each turbine needs of them is not here.")
        elif set(names) - set(roads.roads):
            cautions.append(f"No road reaches {', '.join(sorted(set(names) - set(roads.roads))[:6])}: its cost stands without one.")
        if money is None:
            cautions.append("The design stopped before the cost of energy, so there is no cost here. Give it your cost table and run it again.")
    else:
        cautions.append("No design was given: energy only. Run From the layout to its cost in one go and give its folder for roads, cables and costs.")
    groups = [{k} for k in names]
    if roads:
        most = max(2, int(n * GROUP_SHARE))
        more = []
        for k in roads.roads:
            g = roads.beyond(k)
            if 2 <= len(g) <= most and g not in more:
                more.append(g)
        groups += sorted(more, key=lambda g: (-len(g), sorted(g)))[:GROUPS_MOST]
    log(f"The farm without each of its {n} turbines" + (f", and without {len(groups) - n} groups at the end of a road" if len(groups) > n else "") + " ...")
    try:
        farm = _farm(p, lay, log)
        at, scale = {k: i for i, k in enumerate(names)}, (money.energy if money else float(lay["p50_gwh"])) / farm_total(farm)
        rows = []
        for j, g in enumerate(groups):
            e = farm.without({at[k] for k in g})
            r = {"name": ", ".join(k for k in names if k in g), "turbines": len(g), "own_gwh": e["own"] * scale, "adds_gwh": e["adds"] * scale, "takes_gwh": (e["own"] - e["adds"]) * scale,
                 "road_m": roads.saved(g) if roads else None, "cable_m": cables.saved(g) if cables else None}
            if money:
                r.update(money.added(len(g), r["adds_gwh"], r["road_m"] or 0.0, r["cable_m"] or 0.0))
            rows.append(r)
            if (j + 1) % 10 == 0:
                log(f"  {j + 1} of {len(groups)}")
    except (EnergyError, ProjectError) as e:
        raise ToolError(str(e)) from e
    alone, together = rows[:n], rows[n:]
    order = (lambda r: -r["cost_per_mwh"]) if money and all(r["cost_per_mwh"] is not None for r in rows) else (lambda r: r["adds_gwh"] / r["turbines"])
    alone, together = sorted(alone, key=order), sorted(together, key=order)
    cur = money.currency if money else ""
    head = ["Turbine", "Makes, GWh a year", "Takes from the others", "Adds to the farm", *(["Road only for it, m"] if roads else []), *(["Cable saved, m"] if cables else []),
            *([f"{cur} for each MWh it adds", "Farm's cost of energy without it"] if money else [])]

    def cells(r) -> list:
        return [r["name"], f"{r['own_gwh']:.2f}", f"{r['takes_gwh']:.2f}", f"{r['adds_gwh']:.2f}", *([f"{r['road_m']:,.0f}"] if roads else []), *([f"{r['cable_m']:,.0f}"] if cables else []),
                *(["–" if r["cost_per_mwh"] is None else f"{r['cost_per_mwh']:.1f}", f"{r['coe_without']:.2f}"] if money else [])]
    keys = ["name", "turbines", "own_gwh", "takes_gwh", "adds_gwh", *(["road_m"] if roads else []), *(["cable_m"] if cables else []), *(["cost_per_mwh", "coe_without", *(["npv"] if money.whole["npv"] is not None else [])] if money else [])]
    common.write_csv(out / "turbine_worth.csv", keys, [["" if r[k] is None else round(r[k], 4) if isinstance(r[k], float) else r[k] for k in keys] for r in alone + together])
    least = min(alone, key=lambda r: r["adds_gwh"])
    headline = f"{least['name']} adds the least energy: {least['adds_gwh']:.1f} GWh a year. It makes {least['own_gwh']:.1f} and takes {least['takes_gwh']:.1f} from the others."
    tariff = float(money.a["tariff_per_mwh"]) if money and money.a.get("tariff_per_mwh") else None
    if money:
        dear, whole = alone[0], money.whole["coe"]
        if dear["cost_per_mwh"] is not None:
            above = sum(r["cost_per_mwh"] is not None and r["cost_per_mwh"] > whole for r in alone)
            headline = f"The dearest energy comes from {dear['name']}: {dear['cost_per_mwh']:.1f} {cur} for each MWh it adds. The whole farm stands at {whole:.1f}, " + (f"and {above} of {n} turbines are above it." if above else "and every turbine by itself is below it.")
            losing = [r["name"] for r in alone + together if tariff and r["cost_per_mwh"] is not None and r["cost_per_mwh"] > tariff]
            if losing:
                cautions.append(f"Above your tariff of {tariff:g} {cur} per MWh, so they cost more than they bring: {'; '.join(losing[:6])}.")
            _picture(out, [r for r in alone if r["cost_per_mwh"] is not None], whole, tariff, cur)
    tables = [{"title": "One turbine at a time", "head": head, "rows": [cells(r) for r in alone], "note": "The farm with it less the farm without it. The rows do not add up: with one gone, the next one is worth more."}]
    if together:
        tables.append({"title": "All the turbines at the end of a road", "head": ["Turbines", *head[1:4], *(["Road only for them, m"] if roads else []), *(["Cable saved, m"] if cables else []), *([f"{cur} for each MWh they add", "Farm's cost of energy without them"] if money else [])],
                       "rows": [cells(r) for r in together], "note": "Two turbines at the end of one road each keep it for the other. Only together do they show what it costs."})
    return {"headline": headline,
            "tiles": [{"k": "Least added", "v": f"{least['adds_gwh']:.1f} GWh", "s": least["name"]}, {"k": "Most taken from others", "v": f"{max(r['takes_gwh'] for r in alone):.2f} GWh", "s": max(alone, key=lambda r: r["takes_gwh"])["name"]},
                      *([{"k": "Dearest energy", "v": f"{alone[0]['cost_per_mwh']:.1f} {cur}/MWh", "s": f"{alone[0]['name']}; whole farm {money.whole['coe']:.1f}"}] if money and alone[0]["cost_per_mwh"] is not None else [])],
            "tables": tables, "cautions": cautions,
            "notes": [f"The same wind, wake model ({lay['wake_model']}) and losses as the layout, scaled to its {scale * farm_total(farm):.1f} GWh.", "The other turbines stay where they are. A new search could use the freed place better.",
                      *(["Costs given in all (a substation, the line to the grid) stay as they are, so most turbines come out below the whole farm. Foundations and crane pads are the farm's mean."] if money else [])],
            "images": [{"file": "turbine_worth.png", "alt": "The cost of each MWh that every turbine adds, beside that of the whole farm"}] if (out / "turbine_worth.png").is_file() else [],
            "files": [{"file": "turbine_worth.csv", "what": "Every turbine and group, unrounded"}],
            "data": {"alone": alone, "together": together, "cost_of_energy": money.whole["coe"] if money else None, "currency": cur or None, "energy_gwh": money.energy if money else lay["p50_gwh"]},
            "models_used": [f"wake:{lay['wake_model']}", *(["economics:cash_flow"] if money else [])]}


def farm_total(farm: wo.Farm) -> float:
    return float(farm.net.sum())


register(Tool(
    "turbine_worth", "What each turbine brings", "Design",
    "The farm with and without each of its turbines: the energy it really adds, the road and cable only it needs, and what each MWh of it costs on your own costs.",
    [Param("project", "Project", "folder", required=True, help="A project with an up-to-date layout."),
     Param("design", "A design of this layout", "folder", help="The folder of a run of From the layout to its cost in one go. Without it: energy only.")],
    run, gives="A table of the turbines from the dearest to the cheapest, the same for all turbines at the end of a road, and a picture beside your tariff.", label="Experimental", example=_example))
