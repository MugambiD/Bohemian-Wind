"""Turbines as tools: bring a file in and see it checked, look in the library, set turbines side by side on one wind, carry a
curve to the site's air, work out modes and stops, and set a site beside a design class. The calculations are in
bohemian_wind/turbines; this module only takes the inputs and lays out the answers."""
from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

from .. import checked
from ..climate import span_words
from ..turbines import TurbineError, definition, density, energy, formats, generic, invented, library, operation, series
from ..turbines import suitability as su
from . import Param, Tool, ToolError, common, register, remark

LIBRARY = Param("library", "Library folder", "text", advanced=True, help="Leave empty for the usual one: 'Bohemian Wind projects/Turbine library' in your home folder.")
TURBINE = Param("turbine", "Turbine", "text", required=True, help="A turbine of your library by its name or reference (my-turbine, my-turbine@2), or a public one such as reference:iea-3.4-130. "
                                                                 "The tool 'Turbine library' lists them.")
METHOD = Param("method", "Scaling to the site's air", "choice", default="iec", choices=tuple(density.METHODS), advanced=True,
               words={"iec": "The usual cube root (IEC 61400-12-1)", "refined": "Refined near rated power (Svenningsen 2010)"},
               help="Used where the turbine has no tables on both sides of the site's density.")
PRIVATE = "This result shows figures marked as not to be passed on: keep the run folder to yourself."
COLOURS = ("#0f5c63", "#c2571a", "#5b4b8a", "#3b7d3a", "#8a6d1c", "#7a2f45", "#33658a", "#555555")
f1 = lambda v, d=1: "not given" if v is None else f"{v:,.{d}f}"  # noqa: E731


def _say(fn):
    """A problem of the turbine modules, as the tool's own kind."""
    def inner(a, out, log):
        try:
            return fn(a, out, log)
        except TurbineError as e:
            raise ToolError(str(e)) from e
    return inner


def _figure(draw, path: Path, size=(7.2, 4.2), n=1):
    import matplotlib  # noqa: PLC0415
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # noqa: PLC0415
    fig, ax = plt.subplots(1, n, figsize=size)
    draw(ax)
    for x in np.atleast_1d(ax):
        x.grid(alpha=0.25)
        x.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def _picture(t, path: Path) -> None:
    """Power and thrust of every mode at the density nearest to 1.225."""
    def draw(ax):
        for m, c in zip(t.modes, COLOURS):
            tab = min(m.tables, key=lambda x: abs((x.air_density or 1.225) - 1.225))
            said = m.name + ("" if tab.air_density is None else f", {tab.air_density:g} kg/m³")
            ax[0].plot(tab.ws, tab.power_kw, color=c, label=said)
            if tab.ct is not None:
                ax[1].plot(tab.ws, tab.ct, color=c, label=said)
        ax[0].set_ylabel("power, kW")
        ax[1].set_ylabel("thrust coefficient")
        for x in ax:
            x.set_xlabel("wind speed at the hub, m/s")
        ax[0].legend(frameon=False, fontsize=8)
    _figure(draw, path, (9.6, 3.8), 2)


def _findings(found) -> dict:
    return {"title": "What the checks found", "head": ["Level", "Where", "What"], "rows": [[f.level, f.where, f.text] for f in found] or [["none", "", "Every check passed."]],
            "note": "An error keeps a turbine out of the library. A question is unusual but possible: look at it. A curve that passes is plausible, not verified."}


def _facts(t) -> dict:
    p = t.provenance
    share = "no" if p.may_share is False else "yes" if p.may_share else "nobody has said" + ("; treated as no" if t.private else "")
    return {"title": "The turbine", "head": ["What", "Value"],
            "rows": [["Name", t.name], ["Maker", t.maker or "not given"], ["Rated power", f"{t.rated_kw:,.0f} kW"], ["Rotor diameter", f"{t.rotor_m:g} m"], ["Specific power", f"{t.specific_power:.0f} W/m²"],
                     ["Hub heights", ", ".join(f"{h:g}" for h in t.hub_heights_m) + " m" if t.hub_heights_m else "not given"], ["Design class", t.iec_class or "not given"],
                     ["Operating modes", ", ".join(f"{m.name} ({m.kind})" for m in t.modes)], ["Air densities of the normal mode", ", ".join(f1(d, 3) for d in sorted((x.air_density or 0) or None for x in t.mode().tables)) + " kg/m³"
                                                                                               if all(x.air_density for x in t.mode().tables) else "not given"],
                     ["Cut-in, cut-out, re-cut-in", " / ".join(f1(v) for v in (t.mode().cut_in, t.mode().cut_out, t.mode().recut_in)) + " m/s"],
                     ["Source", p.kind + (f": {p.document}" if p.document else "") + (f", {p.document_date}" if p.document_date else "")], ["May be passed on", share],
                     ["Licence and credit", "; ".join(x for x in (p.licence, p.credit) if x) or "not given"]]}


def _curve_table(t) -> dict:
    m = t.mode()
    tab = min(m.tables, key=lambda x: abs((x.air_density or 1.225) - 1.225))
    cp = definition.cp_of(tab.power_kw, tab.ws, t.area, tab.air_density or 1.225)
    return {"title": f"{m.name}, " + ("air density not given" if tab.air_density is None else f"{tab.air_density:g} kg/m³"), "head": ["Wind speed, m/s", "Power, kW", "Power coefficient", "Thrust coefficient"],
            "rows": [[f"{v:g}", f"{p:,.0f}", f"{c:.3f}", "not given" if tab.ct is None else f"{tab.ct[i]:.3f}"] for i, (v, p, c) in enumerate(zip(tab.ws, tab.power_kw, cp))]}


# ---------- bring a file in ----------

def _import_example(folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / "invented turbine.csv"
    formats.write(invented.turbine(), f)
    return {"file": str(f), "library": str(folder / "library"), "note": "The invented example"}


@_say
def run_import(a: dict, out: Path, log) -> dict:
    said = {k: a.get(k) for k in formats.GIVEN if k in a}
    said["may_share"] = {"yes": True, "no": False}.get(a["may_share"])
    if a["regulation"] == "as in the file":
        said.pop("regulation")
    if a["kind"] == "as in the file":
        said.pop("kind")
    t = formats.read(a["file"], **said)
    found = definition.check(t)
    bad = definition.errors(found)
    ask = [f for f in found if f.level == "question"]
    formats.to_json(t, out / "turbine.json")
    images = []
    if not bad:
        _picture(t, out / "curves.png")
        images = [{"file": "curves.png", "alt": "Power and thrust of every operating mode by wind speed"}]
    entry, new = None, False
    if a["store"] and not bad:
        entry, new = library.add(t, a.get("library"), a.get("note") or "")
    n = lambda k, one: f"{k} {one}{'' if k == 1 else 's'}"  # noqa: E731
    where = ("Not stored: correct the errors and import it again." if bad else "Not stored, as asked." if entry is None else
             f"Stored as {entry.ref}." if new else f"The same turbine is in the library already, as {entry.ref}.")
    return {"headline": f"{t.name}: {n(len(bad), 'error')} and {n(len(ask), 'question')}. {where}",
            "tiles": [{"k": "Rated power", "v": f"{t.rated_kw:,.0f} kW", "s": f"{t.rotor_m:g} m rotor, {t.specific_power:.0f} W/m²"},
                      {"k": "Modes", "v": str(len(t.modes)), "s": ", ".join(m.name for m in t.modes)},
                      {"k": "Errors", "v": str(len(bad)), "s": "keep it out of the library"}, {"k": "Questions", "v": str(len(ask)), "s": "to be looked at"},
                      {"k": "In the library", "v": entry.ref if entry else "no", "s": f"version {entry.version}" if entry else ""}],
            "tables": [_findings(found), _facts(t)] + ([] if bad else [_curve_table(t)]), "cautions": [PRIVATE] if t.private else [],
            "notes": t.provenance.notes + ["The library is a folder on this computer. Nothing is sent anywhere, and an earlier version is never written over."],
            "images": images, "files": [{"file": "turbine.json", "what": "The turbine as the program read it"}] + ([{"file": "curves.png", "what": "Its curves"}] if images else []),
            "data": {"stored": entry.ref if entry else None, "new": new, "version": entry.version if entry else None, "sha256": t.fingerprint(), "private": t.private,
                     "findings": [f.__dict__ for f in found], "file_sha256": t.provenance.file_sha256}, "models_used": []}


register(Tool(
    "turbine_import", "Bring in a turbine file", "Design",
    "Read a turbine from CSV, Excel, WAsP .wtg, JSON or YAML, see its curves checked against physics, and keep it in the library on this computer.",
    [Param("file", "Turbine file", "file", required=True, help="CSV or Excel with wind speed (m/s), power and thrust coefficient; a WAsP .wtg; windIO, FLORIS or turbine-models YAML; or the program's own JSON."),
     Param("name", "Name", "text", help="Only what the file does not say, or gets wrong, needs filling in below."), Param("maker", "Maker", "text"),
     Param("rated_kw", "Rated power", "number", unit="kW", low=0.1, high=50000), Param("rotor_m", "Rotor diameter", "number", unit="m", low=1, high=400),
     Param("hub_heights_m", "Hub heights", "text", help="In metres, for example 110; 130."),
     Param("air_density", "Air density of the curve", "number", unit="kg/m³", low=0.7, high=1.4, help="Only when the file does not state it: see the maker's document."),
     Param("power_unit", "Unit of the power", "choice", choices=("kW", "MW", "W"), help="Only when the heading does not name it."),
     Param("design_class", "Design class", "text", help="For example IIB, IIIA or S."),
     Param("cut_in", "Cut-in wind speed", "number", unit="m/s", low=0, high=10, advanced=True), Param("cut_out", "Cut-out wind speed", "number", unit="m/s", low=10, high=50, advanced=True),
     Param("recut_in", "Re-cut-in wind speed after a storm", "number", unit="m/s", low=8, high=50, advanced=True),
     Param("regulation", "Power regulation", "choice", default="as in the file", choices=("as in the file", "pitch", "stall"), advanced=True),
     Param("kind", "Where the figures come from", "choice", default="as in the file", choices=("as in the file",) + definition.KINDS),
     Param("document", "Source document", "text", help="Its name and number."), Param("document_date", "Date of the document", "text", help="YYYY-MM-DD"),
     Param("entered_by", "Entered by", "text"), Param("may_share", "May these figures be passed on?", "choice", default="not said", choices=("not said", "yes", "no"),
                                                      help="A manufacturer's figures count as private until you say yes."),
     Param("licence", "Licence of a public source", "text", advanced=True), Param("credit", "Credit it asks for", "text", advanced=True),
     Param("note", "Note for the library", "text"), Param("store", "Keep it in the library", "bool", default=True), LIBRARY],
    run_import, gives="The errors and questions the checks found, the curves, and the turbine's place in the library.", label="Experimental", example=_import_example))


# ---------- the library ----------

def _library_example(folder: Path) -> dict:
    lib = folder / "library"
    t = invented.turbine()
    library.add(t, lib, "The invented example")
    t.mode().tables[2].power_kw[10] += 40.0
    library.add(t, lib, "A second version, 40 kW more at 8 m/s")
    return {"library": str(lib), "turbine": "example-4.0-mw-150-m-invented@1", "other": "example-4.0-mw-150-m-invented@2"}


@_say
def run_library(a: dict, out: Path, log) -> dict:
    folder = a.get("library") or None
    kept, chosen = None, library.get(a["turbine"], folder) if a.get("turbine") else None
    if chosen is not None and a["keep"] and chosen.shipped:                # copied first, so that the list and its count hold it
        kept, _ = library.add(chosen.turbine, folder, f"Copied from {chosen.ref}")
    rows = library.entries(a.get("search") or "", folder, bool(a["every_version"]), bool(a["reference"]))
    data = [e.row() for e in rows]
    tables = [{"title": "Turbines", "head": ["Reference", "Name", "Rated, kW", "Rotor, m", "W/m²", "Hub heights, m", "Class", "Modes", "Thrust", "Source", "Pass on?", "Version"],
               "rows": [[d["ref"], d["name"], f"{d['rated_kw']:,.0f}", f"{d['rotor_m']:g}", f"{d['specific_power_w_m2']:.0f}", ", ".join(f"{h:g}" for h in d["hub_heights_m"]) or "not given",
                         d["design_class"] or "not given", len(d["modes"]), "yes" if d["thrust"] else "no", "reference" if d["shipped"] else d["source"], "no" if d["private"] else "yes" if not d["shipped"] else "yes, with credit",
                         d["version"]] for d in data], "note": "In the order of their names, your own first. Nothing is ranked."}]
    own = sum(not d["shipped"] for d in data)
    head = f"{own} turbine{'' if own == 1 else 's'} of your own and {len(data) - own} public reference turbines" + (f" hold {a['search']!r}" if a.get("search") else "") + "."
    files, images, cautions, notes = [], [], [], [f"The library is the folder {library.home(folder)}. It works without a connection."]
    extra = {}
    if chosen is not None:
        e = chosen
        t = e.turbine
        if kept is not None:
            notes.append(f"{e.ref} was copied into your library as {kept.ref}: it can now be chosen in a project's Layout and energy.")
            extra["kept"] = kept.ref
        _picture(t, out / "curves.png")
        images.append({"file": "curves.png", "alt": f"Power and thrust of {t.name}"})
        files.append({"file": "curves.png", "what": f"The curves of {t.name}"})
        tables = [_facts(t), _curve_table(t), _findings(definition.check(t))] + tables
        head = f"{t.name}, {e.ref}" + ("" if e.shipped else f", version {e.version} of {len(library.versions(e.id, folder))}") + "."
        notes += t.provenance.notes
        cautions += [PRIVATE] if t.private else []
        if a.get("other"):
            o = library.get(a["other"], folder)
            d = library.differences(t, o.turbine)
            tables.insert(0, {"title": f"{e.ref} and {o.ref}", "head": ["What", e.ref, o.ref], "rows": [list(x) for x in d] or [["Every figure", "the same", "the same"]]})
            head = f"{e.ref} and {o.ref} differ in {len(d)} place{'' if len(d) == 1 else 's'}."
            extra["differences"] = d
        if a.get("export"):
            name = f"{e.id}{'' if e.shipped else f'-v{e.version}'}.{a['export']}"
            lost = library.export(e, out / name, a["purpose"] == "to share")
            files.append({"file": name, "what": f"{t.name}, exported {a['purpose']}"})
            if lost:
                notes.append(f"A .{a['export']} file cannot hold: {'; '.join(lost)}.")
    elif a.get("export") or a.get("other") or a["keep"]:
        raise ToolError("Name the turbine first (turbine).")
    return {"headline": head, "tiles": [{"k": "Your own", "v": str(own), "s": "turbines"}, {"k": "Reference", "v": str(len(data) - own), "s": "public, nobody's product"},
                                        {"k": "Private", "v": str(sum(d["private"] for d in data)), "s": "not to be passed on"}],
            "tables": tables, "cautions": cautions, "notes": notes, "images": images, "files": files, "data": {"turbines": data, **extra}, "models_used": []}


register(Tool(
    "turbine_library", "Turbine library", "Design",
    "The turbines kept on this computer and the public reference turbines: search them, open one, set two versions side by side, export one.",
    [Param("search", "Search", "text", help="Words from the name, maker, class, document or note, such as 150m or IIB."),
     Param("turbine", "Open a turbine", "text", help="Its reference, for example my-turbine@2 or reference:iea-3.4-130."),
     Param("other", "Set another beside it", "text", help="What changed between two versions or two turbines."),
     Param("export", "Export as", "choice", choices=("json", "csv", "wtg")),
     Param("purpose", "The export is", "choice", default="to share", choices=("to share", "for my own use"), help="A turbine marked as not to be passed on is refused for sharing."),
     Param("keep", "Copy the reference turbine into my library", "bool", default=False, help="Then it can be chosen in a project's Layout and energy."),
     Param("every_version", "List every version", "bool", default=False, advanced=True), Param("reference", "List the public reference turbines", "bool", default=True, advanced=True), LIBRARY],
    run_library, gives="A list with each turbine's size, class, source and version; the curves and checks of one; what changed between two.", label="Experimental", example=_library_example))


# ---------- the wind a tool works on ----------

WIND = [Param("project", "Project folder", "folder", help="A project whose mast data has been checked: its sectors, shear and long-term scale are used."),
        Param("mean_ws", "Or a mean wind speed", "number", unit="m/s", low=2, high=15), Param("weibull_k", "Weibull shape", "number", default=2.0, low=1.0, high=4.0, advanced=True),
        Param("at_height_m", "Height of that mean wind", "number", unit="m", low=10, high=300, help="Default: the hub height."),
        Param("shear", "Shear exponent", "number", low=-0.1, high=0.6, advanced=True, help="To carry a typed mean wind to the hub. Default 0.14, or the project's own."),
        Param("air_density_site", "Air density at the hub", "number", unit="kg/m³", low=0.6, high=1.4, help="Default: the project's, else from the elevation."),
        Param("elevation_m", "Ground elevation", "number", unit="m", low=-430, high=5500, advanced=True)]


class Wind:
    """The wind climate a turbine tool works on: a project's, or a mean and a shape."""

    def __init__(self, a: dict):
        from ..energy.turbine import air_density  # noqa: PLC0415
        self.a, self.clim, self.project, self.notes = a, None, None, []
        if a.get("project"):
            from ..project import Project, ProjectError  # noqa: PLC0415
            try:
                p = self.project = Project.open(a["project"])
                self.clim = p.climate()
                self.scale = p.speed_scale(self.clim)["scale"]
                self.alpha = float(a["shear"]) if a.get("shear") is not None else p.alpha(self.clim)[0]
                site = p.site(need_position=False)
            except ProjectError as e:
                raise ToolError(str(e)) from e
            elev, d, ref = site.get("elevation_m"), self.clim.get("density") or {}, (p.result("longterm") or {}).get("reference_air")
            self.source = f"{p.name if hasattr(p, 'name') else p.s['name']}: {self.clim['mean_ws']:.2f} m/s at {self.clim['height_m']:g} m, scaled by {self.scale:.3f}, shear exponent {self.alpha:.3f}"
        elif a.get("mean_ws"):
            self.alpha = 0.14 if a.get("shear") is None else float(a["shear"])
            elev, d, ref = a.get("elevation_m"), {}, None
            self.source = f"typed: {float(a['mean_ws']):.2f} m/s, Weibull shape {float(a['weibull_k']):.2f}, the same from every direction"
        else:
            raise ToolError("Give a project, or a mean wind speed.")
        if a.get("elevation_m") is not None:
            elev = float(a["elevation_m"])
        self.ti = float(((self.clim or {}).get("ti") or {}).get("mean_above_3") or 0.12)       # as the layout takes it (energy.assess)

        def rho(hub):
            if a.get("air_density_site"):
                return float(a["air_density_site"]), "typed"
            if elev is None and d.get("mean") is None:
                return 1.225, "sea level assumed: no elevation and no measured density were given"
            return air_density(elev, hub, d.get("mean"), d.get("sensor_height_m"), reference=ref)
        self.rho = rho

    def at(self, hub: float) -> tuple:
        """(sector centres, frequencies, Weibull A, k) at the hub."""
        if self.clim is not None:
            from .. import climate as _climate  # noqa: PLC0415
            centres, f, A, k = _climate.at_height(self.clim, hub, alpha=self.alpha, factor=self.scale)
            return (np.asarray(centres, float) + self.project.vane_offset()[0]) % 360.0, f, A, k        # turned as the layout turns it
        k = float(self.a["weibull_k"])
        mean = float(self.a["mean_ws"]) * (hub / float(self.a.get("at_height_m") or hub)) ** self.alpha
        return np.arange(0.0, 360.0, 30.0), np.full(12, 1 / 12), np.full(12, mean / math.gamma(1 + 1 / k)), np.full(12, k)

    def mean(self, hub: float) -> float:
        _, f, A, k = self.at(hub)
        return float(sum(fi * ai * math.gamma(1 + 1 / ki) for fi, ai, ki in zip(f, A, k)))


def _hub(t, given, project=None, entry=None) -> float:
    """The hub height asked for; else the project's, when its layout uses this very turbine; else the turbine's first."""
    if given not in (None, ""):
        h = float(given)
    elif project is not None and entry is not None and (m := library.IN_PROJECT.search(str(project.s["layout"].get("turbine")))) and m.group(1) == entry.id:
        h = float(project.s["layout"]["hub_m"])
    elif t.hub_heights_m:
        h = t.hub_heights_m[0]
    else:
        raise ToolError(f"{t.name} has no hub height in its definition: give one.")
    if h <= t.rotor_m / 2 + 5:
        raise ToolError(f"A hub height of {h:g} m does not fit the {t.rotor_m:g} m rotor of {t.name}.")
    return h


# ---------- turbines side by side ----------

def _compare_example(folder: Path) -> dict:
    lib = folder / "library"
    library.add(invented.turbine(), lib)
    return {"turbines": "reference:iea-3.4-130; reference:nrel-6-170; example-4.0-mw-150-m-invented", "mean_ws": 7.5, "at_height_m": 100.0, "elevation_m": 1200.0, "library": str(lib)}


@_say
def run_compare(a: dict, out: Path, log) -> dict:
    refs = [r.strip() for r in re.split(r"[;\n]+", a["turbines"]) if r.strip()]
    if len(refs) < 1 or len(refs) > 12:
        raise ToolError("Name one to twelve turbines, with ; between them.")
    heights = [h for h in re.split(r"[;\s]+", str(a.get("hub_m") or "")) if h]
    if len(heights) not in (0, 1, len(refs)):
        raise ToolError(f"Give one hub height for all, or one for each of the {len(refs)} turbines.")
    w = Wind(a)
    rows, data, curves, cautions, notes = [], [], [], [], []
    for i, r in enumerate(refs):
        size = generic.named(r)                              # one of the sizes that Layout and energy offers
        try:
            e = None if size else library.get(r, a.get("library") or None)
        except TurbineError as x:
            raise ToolError(f"{x} The sizes that Layout and energy offers can be named too: {'; '.join(generic.names())}.") from None
        t = size or e.turbine
        try:
            hub = _hub(t, (heights[0 if len(heights) == 1 else i] if heights else size.hub_m if size else None))
        except ValueError:
            raise ToolError("Hub heights are numbers in metres.") from None
        rho, rho_src = w.rho(hub)
        if size:
            t = generic.turbine(size, hub, rho, w.ti)
            notes.append(f"{t.name}: {generic.NOTE}.")
        c = density.at_density(t, rho, "", a["method"])
        _, f, A, k = w.at(hub)
        g = energy.at_site(t, c, f, A, k)
        data.append({"ref": e.ref if e else t.name, "name": t.name, "rated_kw": t.rated_kw, "rotor_m": t.rotor_m, "hub_m": hub, "mean_ws": w.mean(hub), "rho": rho, "design_class": t.iec_class, "private": t.private, **g})
        curves.append((t.name, c))
        notes += [f"{t.name}: {n}" for n in g["notes"]]
        if t.private and PRIVATE not in cautions:
            cautions.append(PRIVATE)
        rows.append([t.name, f"{t.rated_kw:,.0f}", f"{t.rotor_m:g}", f"{hub:g}", f"{t.specific_power:.0f}", t.iec_class or "not given", f"{data[-1]['mean_ws']:.2f}", f"{rho:.3f}", f"{g['gross_mwh']:,.0f}",
                     f"{100 * g['capacity_factor']:.1f}", f"{g['full_load_hours']:,.0f}", f"{g['mwh_per_m2']:.3f}", f"generic, worked out for {rho:.3f} kg/m³" if size else c.how])
    head = ["Turbine", "Rated, kW", "Rotor, m", "Hub, m", "W/m²", "Class", "Mean wind at the hub, m/s", "Air, kg/m³", "Gross energy, MWh a year", "Gross capacity factor, %", "Full-load hours", "MWh per m² of rotor", "Curve"]
    common.write_csv(out / "turbines.csv", head, rows)

    def draw(ax):
        v = np.arange(0.0, 27.0, 0.1)
        for (n, c), col in zip(curves, COLOURS * 2):
            ax.plot(v, c.power(v), color=col, label=n)
        ax.set_xlabel("wind speed at the hub, m/s")
        ax.set_ylabel("power in the site's air, kW")
        ax.legend(frameon=False, fontsize=8)
    _figure(draw, out / "curves.png")
    lo, hi = min(d["gross_mwh"] for d in data), max(d["gross_mwh"] for d in data)
    return {"headline": f"{len(rows)} turbine{'s' if len(rows) != 1 else ''} on one wind climate: gross energy from {lo:,.0f} to {hi:,.0f} MWh a year for one machine. They stand in the order given; nothing is ranked.",
            "tiles": [{"k": d["name"], "v": f"{d['gross_mwh']:,.0f} MWh", "s": f"gross; {100 * d['capacity_factor']:.1f} % of rated, hub {d['hub_m']:g} m"} for d in data[:8]],
            "tables": [{"title": "Side by side", "head": head, "rows": rows,
                        "note": "Gross: one turbine standing alone, before wakes, losses and uncertainty. A larger rotor for the same rating gives a higher capacity factor and says nothing about cost, loads, noise or roads."}],
            "cautions": cautions + ["Energy alone does not choose a turbine: suitability for the site's wind, noise at homes, transport, service and price are not in this table."],
            "notes": [f"Wind: {w.source}.", f"Air density: {rho_src}."] + list(dict.fromkeys(notes)), "images": [{"file": "curves.png", "alt": "The power curves in the site's air"}],
            "files": [{"file": "turbines.csv", "what": "The table"}, {"file": "curves.png", "what": "The curves"}], "data": {"turbines": data, "ranked": False}, "models_used": [f"density:{a['method']}"]}


register(Tool(
    "turbine_compare", "Turbines side by side at a site", "Design",
    "Several turbines on one wind climate and in the site's air: gross energy, capacity factor, specific power. In the order you give, never ranked.",
    [Param("turbines", "Turbines", "text", required=True, help="References with ; between them, for example reference:iea-3.4-130; my-turbine@2. A size of Layout and energy can stand among them: 4.5 MW, 163 m rotor."),
     Param("hub_m", "Hub heights", "text", help="One for all or one for each, with ; between them. Default: each turbine's first.")] + WIND + [METHOD, LIBRARY],
    run_compare, gives="A table and the curves in the site's air.", label="Experimental", example=_compare_example))


# ---------- the curve in the site's air ----------

def _density_example(folder: Path) -> dict:
    lib = folder / "library"
    library.add(invented.turbine(), lib)
    return {"turbine": "example-4.0-mw-150-m-invented", "library": str(lib), "mean_ws": 7.5, "elevation_m": 1700.0}


@_say
def run_density(a: dict, out: Path, log) -> dict:
    e = library.get(a["turbine"], a.get("library") or None)
    t = e.turbine
    hub = _hub(t, a.get("hub_m"))
    w = Wind(a)
    rho, src = w.rho(hub)
    _, f, A, k = w.at(hub)
    r = density.compare(t, rho, f, A, k, a.get("mode") or "")
    c = density.at_density(t, rho, a.get("mode") or "", a["method"])
    v = np.unique(np.r_[np.arange(math.ceil(c.cut_in * 2) / 2, c.cut_out, 0.5), c.cut_out])
    cp = definition.cp_of(c.power(v), v, t.area, rho)
    common.write_csv(out / "site_curve.csv", ["wind_speed_ms", "power_kw", "thrust_coefficient"], [[f"{x:g}", f"{p:.2f}", "" if c.ct is None else f"{q:.4f}"] for x, p, q in
                                                                                                         zip(v, c.power(v), c.thrust(v) if c.ct is not None else v)])
    names = {"tables": "between the maker's tables", "iec": "wind speed scaling, 1/3", "refined": "larger exponent near rated", "none": "no correction"}

    def draw(ax):
        for (key, q), col in zip(r["curves"].items(), COLOURS):
            ax[0].plot(q.ws, q.power_kw, color=col, label=names[key])
        base = density.at_density(t, r["base"], a.get("mode") or "", only=r["base"])
        ax[0].plot(base.ws, base.power_kw, color="#999999", ls="--", label=f"as stated for {r['base']:g} kg/m³")
        u = np.arange(3.0, 20.0, 0.1)
        ref = next(iter(r["curves"].values())).power(u)
        for (key, q), col in list(zip(r["curves"].items(), COLOURS))[1:]:
            ax[1].plot(u, q.power(u) - ref, color=col, label=names[key])
        ax[1].axhline(0, color="#555555", lw=0.8)
        ax[0].set_ylabel("power, kW")
        ax[1].set_ylabel(f"kW against '{names[next(iter(r['curves']))]}'")
        for x in ax:
            x.set_xlabel("wind speed at the hub, m/s")
            x.legend(frameon=False, fontsize=8)
    _figure(draw, out / "density.png", (9.6, 3.9), 2)
    first = r["ways"][0]
    none = next(x for x in r["ways"] if x["way"] == "none")
    tables = [{"title": "A year's gross energy by each way", "head": ["Way", "How", "MWh a year", "Against the first, %"],
               "rows": [[names[x["way"]], x["how"], f"{x['mwh']:,.0f}", f"{x['against_first_pct']:+.2f}"] for x in r["ways"]]}]
    if r["against_tables"]:
        tables.append({"title": f"How well a scaling finds the maker's own tables, from the one for {r['base']:g} kg/m³", "head": ["Table, kg/m³", "Scaling", "Energy, % off", "Largest difference, kW", "at, m/s"],
                       "rows": [[f"{x['density']:g}", names[x["method"]], f"{x['energy_error_pct']:+.2f}", f"{x['largest_kw']:+,.0f}", f"{x['at_ms']:.1f}"] for x in r["against_tables"]],
                       "note": "On this wind climate. It shows which scaling fits this turbine where no table reaches."})
    tables.append({"title": f"The curve at {rho:.3f} kg/m³ ({c.how})", "head": ["Wind speed, m/s", "Power, kW", "Power coefficient", "Thrust coefficient"],
                   "rows": [[f"{x:g}", f"{p:,.0f}", f"{q:.3f}", "not given" if c.ct is None else f"{float(c.thrust(x)):.3f}"] for x, p, q in zip(v, c.power(v), cp)]})
    return {"headline": f"{t.name} in air of {rho:.3f} kg/m³: {first['mwh']:,.0f} MWh a year, gross. The curve for {r['base']:g} kg/m³ used uncorrected would say {none['against_first_pct']:+.1f} %.",
            "tiles": [{"k": names[x["way"]].capitalize(), "v": f"{x['mwh']:,.0f} MWh", "s": f"{x['against_first_pct']:+.2f} %"} for x in r["ways"]],
            "tables": tables, "cautions": ([PRIVATE] if t.private else []) + c.notes, "notes": [f"Wind: {w.source}.", f"Air density: {src}.",
                                                                                                    "A calculated curve is not a warranted one: ask the maker for the curve at the site's air density."],
            "images": [{"file": "density.png", "alt": "The curves by each way, and what parts them"}], "files": [{"file": "site_curve.csv", "what": "The curve in the site's air"}, {"file": "density.png", "what": "The picture"}],
            "data": {"rho": rho, "base": r["base"], "ways": r["ways"], "against_tables": r["against_tables"], "checks": r["checks"]}, "models_used": ["density:iec", "density:refined"]}


register(Tool(
    "turbine_density", "Power curve in the site's air", "Design",
    "Carry a turbine's curve to the air density of the site, by the maker's tables or by scaling, and see what each way makes of a year's energy.",
    [TURBINE, Param("mode", "Operating mode", "text", help="Default: the normal one."), Param("hub_m", "Hub height", "number", unit="m", low=10, high=300, help="Default: the turbine's first.")] + WIND + [METHOD, LIBRARY],
    run_density, gives="The curve at the site's density, a year's energy by each way, and how well a scaling finds the maker's own tables.", label="Experimental", example=_density_example))


# ---------- modes, storms, hot air ----------

TIMES = Param("timeseries", "Time series of the mast", "file", help="timeseries_by_height.csv from a mast data run folder, or a CSV with ws_80m, sd_80m, wd_78m, temp_5m. Not needed with a project.")


def _run_series(p) -> Path | None:
    d = p.result("data") or {}
    if not d.get("run_dir"):
        return None
    return checked.find(p.path(d["run_dir"]))


def _record(a: dict, project) -> series.Record:
    f = a.get("timeseries") or (_run_series(project) if project else None)
    if not f:
        raise ToolError("Give the mast's time series, or a project whose mast data has been checked from logger files.")
    r = series.read(f)
    known = float(r.ws[r.top].notna().mean())
    if known < 0.9:
        remark(f"{100 * (1 - known):.0f} % of the records of {r.file} hold no wind speed at {r.top:g} m. They were left out, not filled.")
    return r


def invented_mast(days: int = 400, seed: int = 4) -> pd.DataFrame:
    """Invented 10-minute records: a daily and a yearly swing, spells of weather, turbulence, gusts and warm afternoons."""
    rng = np.random.default_rng(seed)
    n = days * 144
    t = pd.date_range("2025-01-01", periods=n, freq="10min")
    h, d = t.hour.to_numpy() + t.minute.to_numpy() / 60.0, t.dayofyear.to_numpy()
    e = rng.normal(size=n)
    z = np.zeros(n)
    for i in range(1, n):                                    # spells of weather that last about a day
        z[i] = 0.993 * z[i - 1] + 0.118 * e[i]
    from scipy.stats import norm  # noqa: PLC0415
    top = 8.6 * (-np.log(1 - np.clip(norm.cdf(z), 1e-9, 1 - 1e-9))) ** (1 / 1.9) * (1 + 0.10 * np.cos((h - 2) / 24 * 2 * np.pi) + 0.08 * np.cos((d - 200) / 365 * 2 * np.pi))
    alpha = 0.16 + 0.08 * np.cos((h - 2) / 24 * 2 * np.pi)
    sd = np.maximum(0.05, 0.095 * top + 0.35 + rng.normal(0, 0.18, n))
    wd = (100 + 45 * np.sin(d / 365 * 2 * np.pi) + 25 * rng.normal(size=n)) % 360
    temp = 24 + 7 * np.sin((h - 9) / 24 * 2 * np.pi) + 4 * np.cos((d - 40) / 365 * 2 * np.pi) + rng.normal(0, 1, n)
    out = pd.DataFrame({"ws_80m": top, "ws_60m": top * (60 / 80) ** alpha, "ws_40m": top * (40 / 80) ** alpha, "sd_80m": sd, "gust_80m": top + sd * (2.6 + 0.4 * rng.random(n)),
                        "wd_78m": wd, "temp_5m": temp}, index=t).round(3)
    out.index.name = "Timestamp"
    return out


def _operation_example(folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    library.add(invented.turbine(), folder / "library")
    invented_mast().to_csv(folder / "invented mast.csv")
    (folder / "schedule.csv").write_text("name,mode,from_hour,to_hour,months,from_deg,to_deg,ws_min,ws_max,temp_min,temp_max,reason\n"
                                         "nights,Quiet 101,22,6,,,,,,,,homes near the site\nbats,stop,18,6,3-5,,,,6,15,,invented rule\n", encoding="utf-8")
    return {"turbine": "example-4.0-mw-150-m-invented", "library": str(folder / "library"), "timeseries": str(folder / "invented mast.csv"), "schedule": str(folder / "schedule.csv"), "air_density_site": 1.05}


@_say
def run_operation(a: dict, out: Path, log) -> dict:
    e = library.get(a["turbine"], a.get("library") or None)
    t, w = e.turbine, Wind(a) if a.get("project") else None
    hub = _hub(t, a.get("hub_m"), w.project if w else None, e)
    r = _record(a, w.project if w else None)
    h = r.nearest(w.clim["height_m"] if w else a.get("mast_height_m"))
    alpha = float(a["shear"]) if a.get("shear") is not None else w.alpha if w else series.exponent(r)
    said = "typed" if a.get("shear") is not None else "the project's" if w else "from the record's own heights"
    if alpha is None:
        alpha, said = 0.14, "an assumption: the record has one height"
    scale = w.scale if w else 1.0
    if a.get("air_density_site") or w:
        rho, rho_src = w.rho(hub) if w else (float(a["air_density_site"]), "typed")
    else:
        from ..energy.turbine import air_density  # noqa: PLC0415
        rho, rho_src = air_density(a.get("elevation_m"), hub) if a.get("elevation_m") is not None else (1.225, "sea level assumed: no elevation and no density were given")
    s = pd.DataFrame({"ws": r.ws[h] * (hub / h) ** alpha * scale})
    if r.wd is not None:
        s["wd"] = (r.wd + (w.project.vane_offset()[0] if w else 0.0)) % 360.0
    if r.temp is not None:
        s["temp"] = r.temp
    rules = operation.read_schedule(a["schedule"]) if a.get("schedule") else []
    log(f"{t.name}: {int(s['ws'].notna().sum()):,} records at {h:g} m, carried to {hub:g} m ...")
    o = operation.simulate(t, s, rho, rules, a["method"], float(a["clock_offset_h"]), max(0.0, hub - (r.temp_m or hub)))
    p = o.pop("power_kw")
    months = p.groupby(p.index.month).mean()
    common.write_csv(out / "losses.csv", ["item", "pct", "mwh_a_year", "hours_a_year", "basis", "takes_the_place_of"],
                     [[x["item"], f"{x['pct']:.3f}", f"{x['mwh']:.1f}", f"{x['hours']:.0f}", x["basis"], x["replaces"]] for x in o["losses"]])
    pd.DataFrame({"wind_speed_hub_ms": s["ws"].round(3), "power_kw": p.round(1)}).rename_axis("time").to_csv(out / "power_by_record.csv", lineterminator="\n")
    return {"headline": f"{t.name}: {o['normal_mwh']:,.0f} MWh a year in its normal mode, {o['final_mwh']:,.0f} with the schedule, storm stops and hot air: {o['total_loss_pct']:.1f} % less.",
            "tiles": [{"k": x["item"], "v": f"{x['pct']:.2f} %", "s": f"{x['mwh']:,.0f} MWh, {x['hours']:,.0f} hours a year"} for x in o["losses"]] + [
                {"k": "Gross capacity factor", "v": f"{100 * o['capacity_factor']:.1f} %", "s": "after these, before wakes and other losses"}],
            "tables": [{"title": "Calculated losses, one after the other", "head": ["Loss", "%", "MWh a year", "Hours a year", "Basis", "Takes the place of"],
                        "rows": [[x["item"], f"{x['pct']:.2f}", f"{x['mwh']:,.0f}", f"{x['hours']:,.0f}", x["basis"], x["replaces"] or "nothing in the table of losses"] for x in o["losses"]],
                        "note": "Each is worked out on what the one before it left. In a table of losses a calculated loss takes the place of the assumed one, never on top of it."},
                       {"title": "Always in one mode", "head": ["Mode", "Kind", "MWh a year", "Against normal, %", "Highest power, kW", "Curve"],
                        "rows": [[m["mode"], m["kind"], f"{m['mwh']:,.0f}", f"{m['against_normal_pct']:+.2f}", f"{m['highest_kw']:,.0f}", m["how"]] for m in o["by_mode"]]},
                       {"title": "Mean power by calendar month", "head": ["Month", "kW"], "rows": [[pd.Timestamp(2025, int(m), 1).strftime("%B"), f"{v:,.0f}"] for m, v in months.items()]}],
            "cautions": [PRIVATE] if t.private else [], "notes": [f"Wind: {r.file}, {h:g} m carried to {hub:g} m with a shear exponent of {alpha:.3f} ({said})" + (f", scaled by {scale:.3f}" if scale != 1 else "") +
                                                                   f"; mean {o['mean_ws']:.2f} m/s, {o['valid_pct']:.0f} % of the records valid.", f"Air density {rho:.3f} kg/m³: {rho_src}."] + o["notes"],
            "files": [{"file": "losses.csv", "what": "The losses, for a table of losses"}, {"file": "power_by_record.csv", "what": "Wind and power, record by record"}],
            "data": {**o, "rho": rho, "hub_m": hub, "shear": alpha, "rules": [{"name": x.name, "mode": x.mode, "when": x.words()} for x in rules]}, "models_used": [f"density:{a['method']}"]}


register(Tool(
    "turbine_operation", "Operating modes, storm stops and hot air", "Design",
    "What a turbine loses to quiet modes, stops for wildlife, waiting after a storm and hot air, record by record from the mast's own time series.",
    [TURBINE, TIMES, Param("project", "Or a project folder", "folder", help="Its checked records, shear, long-term scale and air density are used."),
     Param("schedule", "Schedule of modes", "file", help="CSV: name, mode, from_hour, to_hour, months, from_deg, to_deg, ws_min, ws_max, temp_min, temp_max, reason. The mode is one of the turbine's, or stop. "
                                                         "The first rule that fits decides."),
     Param("clock_offset_h", "Hours to add to the record's clock for local time", "number", default=0.0, low=-14, high=14, help="Loggers often run on UTC."),
     Param("hub_m", "Hub height", "number", unit="m", low=10, high=300, help="Default: the project's when its layout uses this turbine, else the turbine's first."), Param("mast_height_m", "Measurement height to use", "number", unit="m", low=5, high=300, advanced=True),
     Param("shear", "Shear exponent", "number", low=-0.1, high=0.6, advanced=True, help="Default: the project's, or the record's own."),
     Param("air_density_site", "Air density at the hub", "number", unit="kg/m³", low=0.6, high=1.4), Param("elevation_m", "Ground elevation", "number", unit="m", low=-430, high=5500, advanced=True), METHOD, LIBRARY],
    run_operation, gives="Each loss with its hours and basis, the energy of each mode, and the power record by record.", label="Experimental", example=_operation_example))


# ---------- a site beside a design class ----------

def _suitability_example(folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    library.add(invented.turbine(), folder / "library")
    invented_mast().to_csv(folder / "invented mast.csv")
    return {"turbine": "example-4.0-mw-150-m-invented", "library": str(folder / "library"), "timeseries": str(folder / "invented mast.csv"), "air_density_site": 1.05}


# what a limit of a design class can be at all: it stops a slip of the pen (16 for 0.16), and judges nothing
_SPAN = {"vref_ms": (10, 100), "vave_ms": (2, 20), "iref": (0.03, 0.5), "ve50_ms": (15, 140), "shear_max": (0, 1), "shear_min": (-0.5, 0.5), "inflow_max_deg": (0, 45),
         "density_max_kg_m3": (0.5, 1.6), "temp_min_c": (-60, 20), "temp_max_c": (-20, 70)}
LIMITS = [Param(k, v[0].upper() + v[1:], "number", advanced=True, low=_SPAN[k][0], high=_SPAN[k][1], help="Goes before the class. For class S, from the maker's document.") for k, v in su.LIMIT_KEYS.items()]


@_say
def run_suitability(a: dict, out: Path, log) -> dict:
    e = library.get(a["turbine"], a.get("library") or None)
    t = e.turbine
    lim = su.limits(t, a.get("wind_class") or "", a.get("turbulence_class") or "", {k: a.get(k) for k in su.LIMIT_KEYS})
    w = Wind(a) if a.get("project") else None
    p = w.project if w else None
    hub = _hub(t, a.get("hub_m"), p, e)
    r = _record(a, p)
    h = r.nearest(w.clim["height_m"] if w else a.get("mast_height_m"))
    ws = r.ws[h]
    sh = su.shear_range(r.ws, r.wd)
    alpha = float(a["shear"]) if a.get("shear") is not None else w.alpha if w else series.exponent(r)
    notes, cautions = [], []
    if alpha is None:
        alpha = 0.14
        notes.append("The record has one height: the mean wind was carried to the hub with an assumed exponent of 0.14.")
    carry, carry_x = (hub / h) ** alpha, (hub / h) ** float(a["extreme_shear"])
    from ..analysis import weibull_fit  # noqa: PLC0415
    v = ws.dropna()
    _, k = weibull_fit(v[v > 0])
    mean_mast = float(v.mean())
    monthly = v.groupby(v.index.month).mean()
    whole = len(monthly) == 12
    mean_hub = w.mean(hub) if w else float((monthly * operation.DAYS).sum() / operation.DAYS.sum()) * carry if whole else None
    if not whole:
        from ..energy.hourly import MONTHS  # noqa: PLC0415
        gone = [n for i, n in enumerate(MONTHS, 1) if i not in monthly.index]
        notes.append(f"The record holds nothing from {', '.join(gone[:-1]) + ' and ' + gone[-1] if len(gone) > 1 else gone[0]}: no yearly mean wind is given from it.")
    ex = su.extreme(ws, float(monthly.mean()) if whole else mean_mast, float(k), r.gust.get(h))
    cautions += ex["cautions"] + ([ex["refused"]] if ex["refused"] else [])
    if w:
        rho, rho_src = w.rho(hub)
    elif a.get("air_density_site"):
        rho, rho_src = float(a["air_density_site"]), "typed"
    elif a.get("elevation_m") is not None:
        from ..energy.turbine import air_density  # noqa: PLC0415
        rho, rho_src = air_density(float(a["elevation_m"]), hub)
    else:
        rho, rho_src = None, "no density and no elevation were given"
    curve = density.at_density(t, rho or 1.225, "", "iec")
    band = su.judged_bins(lim["vref_ms"], curve.rated_ws, curve.cut_out)
    grid, lay = None, None
    if p is not None:
        from ..energy import budget  # noqa: PLC0415
        try:
            grid = p.grid()
        except Exception as e:  # noqa: BLE001  (no terrain on this computer and no connection: said, not hidden)
            notes.append(f"The terrain is not at hand ({e}): the inflow angle is not known.")
        lay = p.result("layout") if p.status("layout") == "done" else None
        if p.result("layout") and lay is None:
            notes.append("The layout is out of date, so its turbines were left out: run Layout and energy again.")
    steep = float(grid.steep_share_round(0.0, 0.0, budget.STEEP_RADIUS_M, budget.STEEP_LIMIT_PCT)[0]) if grid is not None else 0.0
    typed_factor = a.get("structure_factor")
    factor = float(typed_factor) if typed_factor else su.COMPLEX_FACTOR if grid is not None and budget.is_complex(steep) else 1.0
    bins = su.turbulence_bins(ws, r.sd[h], carry, factor) if h in r.sd and r.sd[h].notna().any() else None
    temp = None if r.temp is None else r.temp - operation.LAPSE * max(0.0, hub - r.temp_m)
    ground = su.inflow(grid, 0.0, 0.0, hub) if grid is not None else None
    ambient, ti_rows = su.turbulence_item("Turbulence without wakes", bins, None if bins is None else bins["sigma_rep"], lim, band,
                                          "representative (90 %) value" + (f", times {factor:g} for the turbulence components" if factor != 1 else ""))
    items = su.extreme_items(lim, ex, carry_x, rho) + su.wind_items(lim, mean_hub, float(k)) + [ambient, su.shear_item(lim, sh), su.inflow_item(lim, ground)] + su.air_items(lim, rho, temp, t, rho_src)
    head = ["Item", "Site", f"Limit, class {lim['class']}", "Beside the limit", "Basis"]
    table = lambda title, its, note="": {"title": title, "head": head, "rows": [[i["item"], i["site"], i["limit"], i["state"], i["basis"]] for i in its], "note": note}  # noqa: E731
    tables = [table(f"At the mast, {hub:g} m above ground", items, "Within, outside or not known, one item at a time. The items are not added up to a verdict.")]
    turbines = []
    if lay and lay.get("positions"):
        pos = lay["positions"]
        if abs(float(lay["turbine"]["hub_m"]) - hub) > 0.5 or abs(float(lay["turbine"]["rotor_m"]) - t.rotor_m) > 0.5:
            notes.append(f"The layout was made with {lay['turbine']['name']} at {lay['turbine']['hub_m']:g} m. Its positions are screened here with {t.name} at {hub:g} m.")
        x, y = [q["x"] for q in pos], [q["y"] for q in pos]
        centres, f, A, kk = w.at(hub)
        vb = None if bins is None else bins.index.to_numpy(float)
        rose = None if vb is None else su.rose_by_speed(vb, centres, f, A, kk)
        for i, q in enumerate(pos):
            ratio = float(q["ratio_to_mast"])
            near = su.neighbours_of(i, x, y, t.rotor_m)
            its = su.extreme_items(lim, ex, carry_x, rho, ratio)[:1] + su.wind_items(lim, None if mean_hub is None else mean_hub * ratio, float(k))[:1]
            if bins is None or curve.ct is None:
                its.append(su.item("Turbulence with wakes", "not known", "class curve", "not known", "no standard deviations in the record" if bins is None else "the turbine has no thrust curve"))
            else:
                eff = su.effective_sigma(vb, bins["sigma_rep"], np.maximum(curve.thrust(vb), 1e-4), near, float(a["wohler_m"]), rose)
                its.append(su.turbulence_item("Turbulence with wakes", bins, eff, lim, band, f"{len(near)} turbine{'' if len(near) == 1 else 's'} within {su.WAKE_REACH_D:g} rotor diameters"
                                              + (f", the nearest at {near[0][0]:.1f}" if near else ""))[0])
            its.append(su.inflow_item(lim, su.inflow(grid, x[i], y[i], hub) if grid is not None else None))
            turbines.append({"id": q["id"], "ratio_to_mast": ratio, "nearest_d": near[0][0] if near else None, "items": its})
        names = [i["item"] for i in turbines[0]["items"]]
        tables.append({"title": "Turbine by turbine", "head": ["Turbine", "Nearest neighbour, rotor diameters"] + [x for n in names for x in (n, "beside the limit")],
                       "rows": [[q["id"], "none within 10" if q["nearest_d"] is None else f"{q['nearest_d']:.1f}"] + [x for i in q["items"] for x in (i["site"], i["state"])] for q in turbines],
                       "note": "The 50-year wind and the mean wind are the mast's times the wind map's ratio for the position; storms may speed up over ground differently from the mean wind."})
        if len(pos) > 25:
            cautions.append("Deep inside a large wind farm the whole farm raises the turbulence. That is left out here.")
    if ex["ways"]:
        lh = lambda x: f"{x:.1f}"  # noqa: E731
        tables.append({"title": f"The 50-year 10-minute wind, by every way ({h:g} m, and carried to {hub:g} m)", "head": ["Way", f"At {h:g} m, m/s", "90 % range of the fit, m/s", f"At {hub:g} m, m/s", "Maxima used"],
                       "rows": [[x["method"], lh(x["v50"]), "none given" if x["se"] is None else f"{lh(x['v50'] - 1.645 * x['se'])} to {lh(x['v50'] + 1.645 * x['se'])}", lh(x["v50"] * carry_x), x["n"] or ""] for x in ex["ways"]],
                       "note": f"The highest of those that rest on maxima is set beside the class, with the whole range of them. The last two are rules for comparison, not measurements of storms. The highest 10-minute mean of the record is {ex['highest_measured']:.1f} m/s ({ex['highest_at']})."})
    if ti_rows:
        common.write_csv(out / "turbulence_by_wind_speed.csv", ["wind_speed_hub_ms", "records", "representative_ti", "class_ti", "judged"], [[f"{q['ws']:g}", q["records"], "" if q["ti"] is None else f"{q['ti']:.4f}",
                                                                                                                        f"{q['class_ti']:.4f}", "yes" if q["judged"] else "no"] for q in ti_rows])
        tables.append({"title": "Turbulence by wind speed at the hub", "head": ["m/s", "Records", "Site, representative, %", "Class, %", "Judged"],
                       "rows": [[f"{q['ws']:g}", q["records"], "" if q["ti"] is None else f"{100 * q['ti']:.1f}", f"{100 * q['class_ti']:.1f}", "yes" if q["judged"] else "no"] for q in ti_rows]})

    def draw(ax):
        if ti_rows:
            good = [q for q in ti_rows if q["ti"] is not None and q["records"] >= su.BIN_RECORDS]
            ax[0].plot([q["ws"] for q in good], [100 * q["ti"] for q in good], "o-", color=COLOURS[0], ms=3.5, label="site, 90 % value")
            ax[0].plot([q["ws"] for q in ti_rows], [100 * q["class_ti"] for q in ti_rows], color=COLOURS[1], label=f"class {lim['class']}")
            ax[0].axvspan(band[0], band[1], color="#0f5c63", alpha=0.06)
            ax[0].set_ylim(0, max([100 * q["class_ti"] for q in ti_rows if q["ws"] >= 4] + [100 * q["ti"] for q in good if q["ws"] >= 4] + [10]) * 1.15)
            ax[0].legend(frameon=False, fontsize=8)
        ax[0].set_xlabel("wind speed at the hub, m/s")
        ax[0].set_ylabel("turbulence intensity, %")
        if ex.get("peaks") is not None:
            pk = ex["peaks"].to_numpy()[:-1]
            from scipy.special import digamma  # noqa: PLC0415
            yr = 1.0 / np.exp(digamma(np.arange(1, len(pk) + 1)) - math.log(ex["coverage"]["valid_years"]))
            ax[1].semilogx(yr, pk, "o", color=COLOURS[0], ms=4, label="strongest storms")
            m, u = len(pk), ex["storms"]["threshold"]
            s = float((pk ** 2 - u ** 2).mean())
            T = np.geomspace(yr.min(), 50, 60)
            ax[1].semilogx(T, np.sqrt(u ** 2 + s * (digamma(m + 1) - math.log(ex["coverage"]["valid_years"]) + np.log(T))), color=COLOURS[1], label="fit to the storms")
            for j, q in enumerate([x for x in ex["ways"] if x["se"] is not None]):
                ax[1].errorbar([50 * 1.12 ** j], [q["v50"]], yerr=[1.645 * q["se"]], fmt="s", ms=5, color=COLOURS[1 + j], capsize=4, label=q["method"] + ", 90 % range")
            ax[1].legend(frameon=False, fontsize=8)
        else:
            ax[1].text(0.5, 0.5, "no 50-year wind: less than a year of records", ha="center", va="center", transform=ax[1].transAxes, fontsize=8)
        ax[1].set_xlabel("mean years between storms as strong")
        ax[1].set_ylabel(f"10-minute wind at {h:g} m, m/s")
    _figure(draw, out / "screening.png", (9.6, 3.9), 2)
    images = [{"file": "screening.png", "alt": "Turbulence by wind speed beside the class, and the strongest storms with the fitted line to 50 years"}]
    out_names = [i["item"] for i in items if i["state"] == "outside"]
    ex.pop("peaks", None)
    unknown = [i["item"] for i in items if i["state"] == "not known"]
    low = lambda names: ", ".join(n[0].lower() + n[1:] for n in names) or "nothing"  # noqa: E731
    return {"headline": f"{t.name} beside class {lim['class']}, item by item at the mast. Outside: {low(out_names)}. Not known: {low(unknown)}. {su.SETTLES}",
            "tiles": [{"k": i["item"], "v": i["site"], "s": f"{i['state']}; limit {i['limit']}"} for i in items],
            "tables": tables, "cautions": [su.SETTLES + " This screening works out no loads."] + ([f"Outside the class at the mast: {', '.join(out_names)}. Ask the maker about these first."] if out_names else []) + cautions
            + ([PRIVATE] if t.private else []),
            "notes": [f"Wind: {r.file}, {h:g} m, {ex['coverage']['first']} to {ex['coverage']['last']}, {span_words(365.25 * ex['coverage']['valid_years'])} of valid records. Mean wind carried to the hub with an exponent of {alpha:.3f}, "
                      f"the 50-year wind with {float(a['extreme_shear']):g}.", "The standard deviation of the wind is taken to stay the same from the measurement height to the hub.",
                      f"Turbulence with wakes uses a Wöhler exponent of {float(a['wohler_m']):g}: about 4 for welded steel, 10 or more for blades. Ask the maker which to use.",
                      "The 50-year wind is that of the measured period: no long-term scale is laid on it."] + notes,
            "images": images, "files": [{"file": "screening.png", "what": "The picture"}] + ([{"file": "turbulence_by_wind_speed.csv", "what": "Turbulence by wind speed"}] if ti_rows else []),
            "data": {"class": lim, "items": items, "turbines": turbines, "extreme": ex, "turbulence": ti_rows, "shear": sh, "verdict": None}, "models_used": ["suitability:class_screening", "density:iec"]}


register(Tool(
    "turbine_suitability", "Site beside the turbine's design class", "Design",
    "Set a site beside the limits of a turbine's design class, item by item: 50-year wind, gust, turbulence with and without wakes, shear, inflow angle, air. Never an overall verdict.",
    [TURBINE, TIMES, Param("project", "Or a project folder", "folder", help="Its checked records, wind map, layout and terrain are used, and every turbine of the layout is screened."),
     Param("wind_class", "Wind class", "choice", choices=("I", "II", "III", "S"), help="Default: the turbine's own. For S, type the limits below."), Param("turbulence_class", "Turbulence class", "choice", choices=("A+", "A", "B", "C", "S")),
     Param("hub_m", "Hub height", "number", unit="m", low=10, high=300, help="Default: the project's when its layout uses this turbine, else the turbine's first."), Param("mast_height_m", "Measurement height to use", "number", unit="m", low=5, high=300, advanced=True),
     Param("air_density_site", "Air density at the hub", "number", unit="kg/m³", low=0.6, high=1.4), Param("elevation_m", "Ground elevation", "number", unit="m", low=-430, high=5500, advanced=True),
     Param("shear", "Shear exponent of the mean wind", "number", low=-0.1, high=0.6, advanced=True), Param("extreme_shear", "Shear exponent of the 50-year wind", "number", default=su.EXTREME_SHEAR, low=0, high=0.3, advanced=True),
     Param("wohler_m", "Wöhler exponent for turbulence with wakes", "number", default=10.0, low=3, high=15, advanced=True),
     Param("structure_factor", "Factor for the turbulence components", "number", low=1.0, high=1.3, advanced=True, help="Default 1; 1.15 where the ground round the mast is complex.")] + LIMITS + [LIBRARY],
    run_suitability, gives="A table of items, each within, outside or not known; the 50-year wind by every way with its range; turbulence by wind speed; every turbine of the layout.", label="Experimental",
    example=_suitability_example))
