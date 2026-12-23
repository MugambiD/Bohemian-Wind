"""The uncertainty of a layout's energy, component by component, and its exceedance levels for one year, several and the long term.

The method is in energy/uncertainty.py. Over complex terrain and without measurements it gives nothing, in the program's
own words.

[COMPLIANCE] Exceedance levels of a developer's screening estimate: not for financing decisions.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..energy import EnergyError, budget, series
from ..energy import uncertainty as unc
from ..notices import FOOT
from . import Param, Tool, ToolError, common, register

PERIOD_NAMES = {"long_term": "Long-term mean", 1: "One year", 5: "Mean of 5 years", 10: "Mean of 10 years", 20: "Mean of 20 years"}


def _example(folder: Path) -> dict:
    from .losses import invented_year  # noqa: PLC0415
    links = folder / "invented_links.csv"
    g = invented_year(folder)
    links.write_text("a,b,rho\nlong_term,reference,0.4\nvertical,horizontal,0.3\n", encoding="utf-8")
    return {"generation": str(g), "wind_measured": "yes", "complex_terrain": "no", "correlations": str(links)}


def of_project(folder) -> dict:
    """The layout's own P50, sensitivity and terms, as Layout and energy combined them."""
    from ..project import Project, ProjectError  # noqa: PLC0415
    try:
        lay = Project.open(folder).result("layout")
    except ProjectError as e:
        raise ToolError(str(e)) from e
    if not lay:
        raise ToolError("This project has no layout yet: run Layout and energy first, or leave the project out and give the figures.")
    unc.allowed(layout=lay)
    u = lay["uncertainty"]
    s, pos = float(lay["energy_per_speed"]), u.get("by_position") or {}
    exact = {budget.VERTICAL: pos.get("vertical_pct_ws"), budget.HORIZONTAL: pos.get("horizontal_pct_ws"), budget.LONG_TERM: pos.get("long_term_pct_ws"),
             budget.REFERENCE: pos.get("reference_pct_ws"), budget.REFERENCE_TWO: pos.get("reference_pct_ws"), budget.MEASUREMENT: budget.DEFAULT_SPEED_UNCERTAINTY[budget.MEASUREMENT]}
    speed, energy = {}, {}
    for name, v in u["terms_energy_pct"].items():
        if name in exact:
            speed[name] = float(exact[name]) if exact[name] is not None else v / s
        else:
            energy[name] = float(v)
    return {"p50": float(lay["p50_gwh"]), "sensitivity": s, "components": unc.from_budget(speed, energy, float(u["iav_speed_pct"])), "p90_10": u.get("p90_10_year")}


def _with(components: list, group: str, pct, source: str, name: str | None = None) -> list:
    """The components with one kind given by the user in place of the rows of that kind."""
    if pct is None:
        return components
    rows = [c for c in components if c.group == group]
    new = unc.component(group, name or (rows[0].name if rows else None), pct, rows[0].unit if rows else unc.SPEED, rows[0].dist if rows else "normal", "assumed", source)
    at = components.index(rows[0]) if rows else len(components)
    rest = [c for c in components if c not in rows]
    return rest[:at] + [new] + rest[at:]


def _picture(path: Path, mc: dict, an: dict, parts: list, p50: float) -> None:
    import matplotlib  # noqa: PLC0415
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # noqa: PLC0415
    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 4.2), dpi=110, gridspec_kw={"width_ratios": [1, 1.15]})
    lo, hi = np.quantile(mc["sample"][1], [0.001, 0.999]) * p50
    edges = np.linspace(lo, hi, 41)
    for key, colour, name in (("long_term", "#2a6f97", "long-term mean"), (1, "#c26a2d", "one year")):
        h, _ = np.histogram(mc["sample"][key] * p50, edges, density=True)
        a.plot((edges[1:] + edges[:-1]) / 2, h, color=colour, lw=1.8, label=name)
        a.axvline(an["levels"][key][90], color=colour, lw=1, ls="--")
    a.set_xlabel("Energy, GWh a year")
    a.set_yticks([])
    a.set_title("How sure the energy is (dashed: P90)", fontsize=10, loc="left")
    a.set_ylim(0, a.get_ylim()[1] * 1.22)
    a.legend(frameon=False, fontsize=9, ncols=2, loc="upper left")
    rows = parts[::-1]
    b.barh(range(len(rows)), [x["share_pct"] for x in rows], color="#2a6f97", height=0.6)
    b.set_yticks(range(len(rows)), [unc.NAMES[x["group"]] if sum(y["group"] == x["group"] for y in rows) == 1 else x["name"][:44] for x in rows], fontsize=8)
    b.set_xlabel("Share of the variance of one year's energy, %")
    for ax in (a, b):
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    fig.text(0.01, 0.01, FOOT, fontsize=7, color="#666666")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(path)
    plt.close(fig)


def run(a: dict, out: Path, log) -> dict:
    try:
        return _run(a, out, log)
    except EnergyError as e:
        raise ToolError(str(e)) from e


def _run(a: dict, out: Path, log) -> dict:
    if a.get("project"):
        p = of_project(a["project"])
        measured_by = "the project's own layout"
    else:
        yes = {"yes": True, "no": False, None: None}
        unc.allowed(yes[a.get("complex_terrain")], yes[a.get("wind_measured")])
        p, measured_by = {"components": unc.from_budget()}, "your answers"
    s = series.read(a["generation"]) if a.get("generation") else None
    power, slope = None, None
    if s is not None:
        if s.ws is None:
            raise ToolError(f"{s.name} has no wind speed column: the farm's energy at other wind speeds cannot be read from it.")
        power = (unc.FACTORS, series.energy_against_speed(s.ws, s.mw, unc.FACTORS))
        slope = float((np.interp(1.01, *power) - np.interp(0.99, *power)) / 0.02)
    p50 = a.get("p50_gwh") or p.get("p50")
    if p50 is None and s is not None and s.is_year and "net_mw" in s.outputs:
        p50 = s.mwh(s.outputs["net_mw"]) / 1000.0
    sens = a.get("energy_per_speed") or p.get("sensitivity") or slope
    if p50 is None or sens is None:
        raise ToolError("Give the P50, and how much the energy changes for one per cent of wind speed (or the layout's hourly output, or a project, that hold both).")
    comps = unc.read_components(a["components"]) if a.get("components") else p["components"]
    comps = _with(comps, "measurement", a.get("measurement_pct"), "the figure you gave")
    comps = _with(comps, unc.YEARLY, a.get("iav_pct"), "the figure you gave", "Year-to-year variability of the wind")
    if a.get("losses_pct") is not None:
        comps = [c for c in comps if c.group != "losses"] + [unc.component("losses", "Losses", a["losses_pct"], unc.ENERGY, source="the figure you gave")]
    last = unc.lasting(comps)
    if not last:
        raise ToolError("No component with a figure: there is no uncertainty to combine.")
    doubts = unc.twice(comps)
    r, mended = None, ""
    if a.get("correlations"):
        r, mended = unc.checked(unc.read_correlation(a["correlations"], last), len(last), repair=a["repair"])
    link = float(a["yearly_link"])
    an = unc.analytical(comps, p50, sens, r, link)
    log(f"Monte Carlo, {int(a['draws']):,} draws ...")
    mc = unc.monte_carlo(comps, p50, sens, r, link, n=int(a["draws"]), seed=int(a["seed"]), power=power)
    parts = unc.shares(comps, sens, r, years=1, autocorrelation=link)
    long_parts = {x["name"]: x["share_pct"] for x in unc.shares(comps, sens, r)}
    keys = ["long_term", *unc.PERIODS]
    absolute = {k: an["sigma_pct"][k] / 100.0 * p50 for k in keys}
    say = lambda v, k: unc.honest(v, absolute[k])  # noqa: E731
    d50 = say(p50, 1)
    levels = [[f"P{q}"] + [say(an["levels"][k][q], k) for k in keys] for q in unc.LEVELS] + [["1 sigma, %"] + [f"{an['sigma_pct'][k]:.1f}" for k in keys]]
    counted = [[f"P{q}"] + [f"{say(mc['levels'][k][q], k)} ± {1.96 * mc['sampling_error'][k][q]:.1g}" for k in keys] for q in unc.LEVELS]

    def p90(matrix):
        x = unc.analytical(comps, p50, sens, matrix, link)
        return [say(x["levels"][k][90], k) for k in (1, 10, "long_term")] + [f"{x['sigma_pct']['long_term']:.1f}"]
    n, rho = len(last), float(a["link_shown"])
    every = lambda v: np.where(np.eye(n) > 0, 1.0, v)  # noqa: E731
    means = [["Every error independent (the program's rule)"] + p90(None)] + ([["The links you gave"] + p90(r)] if r is not None else []) \
        + [[f"Every pair of errors linked by {rho:g} (to show what independence does, not a finding)"] + p90(every(rho)), ["Every error in step with every other (the upper limit)"] + p90(every(1.0))]
    shaped = sorted({c.dist for c in comps if c.sigma_pct is not None})
    straight = [["Normal errors, straight lines (analytical)"] + [say(an["levels"][k][q], k) for q in (90, 95, 99) for k in (1,)],
                [("The farm's own energy at every wind speed" if power else "Straight lines") + ", " + "/".join(shaped) + " errors (Monte Carlo)"] + [say(mc["levels"][1][q], 1) for q in (90, 95, 99)]]
    unc.write_components(comps, out / "components.csv")
    unc.write_correlation(np.eye(n) if r is None else r, last, out / "correlation.csv")
    common.write_csv(out / "levels.csv", ["level", "period", "analytical_gwh", "monte_carlo_gwh", "monte_carlo_sampling_error_gwh"],
                     [[f"P{q}", PERIOD_NAMES[k], f"{an['levels'][k][q]:.3f}", f"{mc['levels'][k][q]:.3f}", f"{mc['sampling_error'][k][q]:.3f}"] for k in keys for q in unc.LEVELS])
    common.write_csv(out / "one_year_distribution.csv", ["chance_of_less_pct", "energy_gwh"], [[q, f"{v:.3f}"] for q, v in mc["one_year"].items()])
    _picture(out / "uncertainty.png", mc, an, parts, p50)
    cautions = list(doubts) + ([mended] if mended else [])
    gap = {k: abs(mc["levels"][k][90] - an["levels"][k][90]) for k in keys}
    if gap[1] > max(3 * mc["sampling_error"][1][90], 0.02 * absolute[1]):
        cautions.append(f"The two ways part on the one-year P90 ({say(an['levels'][1][90], 1)} against {say(mc['levels'][1][90], 1)} GWh): the energy does not follow the wind on a straight line, "
                        "or an error is not normal. The counted figure holds that; the analytical one does not.")
    if mc["outside_share"] > 0.001:
        cautions.append(f"{100 * mc['outside_share']:.1f} % of the draws fell outside the wind speeds the farm's energy was read at ({unc.FACTORS[0]:g} to {unc.FACTORS[-1]:g} times): the ends of the distribution are cut.")
    if p.get("sensitivity") and slope and not a.get("energy_per_speed") and abs(slope / p["sensitivity"] - 1) > 0.15:
        cautions.append(f"The hourly output gives {slope:.2f} % of energy for one per cent of wind speed, the layout {p['sensitivity']:.2f} %: the hourly file may belong to another run.")
    none = [unc.NAMES[g] for g, _ in unc.GROUPS if not any(c.group == g and c.sigma_pct is not None for c in comps)]
    climate = next((c for c in comps if c.group == "climate" and c.sigma_pct is not None), None)
    assumed = sum(1 for c in comps if c.basis == "assumed" and c.sigma_pct)
    notes = ["The long-term mean and one year are two questions. The errors in the long-term mean are the same every year and do not shrink over a project's life; the weather of single years averages out.",
             "Taking the errors as independent makes the total smaller than it is when they go together: two errors that both rest on one reanalysis, or on one shear exponent, do. The table 'What independence does' shows by how much.",
             (f"Future climate: {climate.sigma_pct:g} % ({climate.source or 'no source given'})." if climate else
              "Future climate: not considered. The years to come are taken to be like the years behind the long-term correction."),
             f"Not considered: {', '.join(n_.lower() for n_ in none)}." if none else "Every kind of uncertainty in the list has a figure.",
             f"Allowed by {measured_by}: the wind was measured and the terrain is not flagged as complex. Figures are rounded to what their uncertainty bears; the files hold them unrounded.",
             f"Monte Carlo: {mc['draws']:,} draws, seed {mc['seed']}. The same inputs give the same figures."]
    if p.get("p90_10") is not None:
        notes.append(f"The layout's own P90 over 10 years, as Layout and energy gives it: {say(p['p90_10'], 10)} GWh a year.")
    return {
        "headline": f"P50 {d50} GWh a year. P90: {say(an['levels'][1][90], 1)} for one year, {say(an['levels'][10][90], 10)} for the mean of 10 years, {say(an['levels']['long_term'][90], 'long_term')} for the long-term mean.",
        "tiles": [{"k": "P50", "v": f"{d50} GWh", "s": "a year"}, {"k": "Long-term mean, 1 sigma", "v": f"{an['sigma_pct']['long_term']:.0f} %", "s": "of the energy; the same every year"},
                  {"k": "One year to the next, 1 sigma", "v": f"{an['yearly_pct']:.0f} %", "s": "of the energy; averages out"},
                  {"k": "P90, one year", "v": f"{say(an['levels'][1][90], 1)} GWh", "s": f"{100 * an['levels'][1][90] / p50:.0f} % of the P50"},
                  {"k": "P90, 10 years", "v": f"{say(an['levels'][10][90], 10)} GWh", "s": f"{100 * an['levels'][10][90] / p50:.0f} % of the P50"},
                  {"k": "On assumptions", "v": f"{assumed} of {sum(1 for c in comps if c.sigma_pct)}", "s": "components with a figure somebody chose"}],
        "tables": [{"title": "Exceedance levels, GWh a year (analytical)", "head": ["Level"] + [PERIOD_NAMES[k] for k in keys], "rows": levels,
                    "note": "P90: the energy that is passed with a chance of 90 %."},
                   {"title": "The components, largest first", "head": ["Component", "Kind", "1 sigma, % of energy", "Share of one year's variance, %", "Share for the long-term mean, %", "1 sigma of one year without it, %"],
                    "rows": [[x["name"], unc.NAMES[x["group"]], f"{x['sigma_energy_pct']:.1f}", f"{x['share_pct']:.0f}", f"{long_parts[x['name']]:.0f}" if x["name"] in long_parts else "none",
                              f"{x['sigma_without_pct']:.1f}"] for x in parts],
                    "note": f"One per cent of wind speed is {sens:.2f} % of energy here."},
                   {"title": "What independence does: the P90", "head": ["Errors", "One year, GWh", "10 years, GWh", "Long-term mean, GWh", "1 sigma of the long-term mean, %"], "rows": means},
                   {"title": "What the shape does: one year", "head": ["Way", "P90, GWh", "P95, GWh", "P99, GWh"], "rows": straight,
                    "note": "The far levels lean most on the shape of the distribution, which nobody has measured."},
                   {"title": "The same levels, counted (Monte Carlo)", "head": ["Level"] + [PERIOD_NAMES[k] for k in keys], "rows": counted, "note": "± is the 95 % sampling error of the draw, not an uncertainty of the site."},
                   {"title": "Does the draw settle?", "head": ["Draws", "P50 of one year, GWh", "P90 of one year, GWh", "Sampling error (1 sigma), GWh"],
                    "rows": [[f"{x['draws']:,}", f"{x['p50']:.2f}", f"{x['p90']:.2f}", f"{x['p90_error']:.2f}"] for x in mc["convergence"]]}],
        "cautions": cautions, "notes": notes, "images": [{"file": "uncertainty.png", "alt": "Distribution of the long-term mean and of one year, and the share of each component in the variance"}],
        "files": [{"file": "components.csv", "what": "The components, to change and give again"}, {"file": "correlation.csv", "what": "The links between them, to change and give again"},
                  {"file": "levels.csv", "what": "Every level, both ways, unrounded"}, {"file": "one_year_distribution.csv", "what": "The energy of one year, per cent by per cent"},
                  {"file": "uncertainty.png", "what": "The picture"}],
        "data": {"p50_gwh": p50, "energy_per_speed": sens, "slope_of_the_hours": slope, "analytical": {"sigma_pct": an["sigma_pct"], "yearly_pct": an["yearly_pct"], "levels": an["levels"]},
                 "monte_carlo": {k: mc[k] for k in ("levels", "sampling_error", "sigma_pct", "mean", "convergence", "draws", "seed", "outside_share")}, "shares": parts,
                 "components": [c.__dict__ for c in comps], "correlation": (np.eye(n) if r is None else r).tolist(), "correlation_mended": mended, "yearly_link": link,
                 "p90_every_pair_linked": {"rho": rho, **{str(k): v for k, v in zip((1, 10, "long_term"), [unc.analytical(comps, p50, sens, every(rho), link)["levels"][k][90] for k in (1, 10, "long_term")])}}},
        "models_used": [],
    }


register(Tool(
    "uncertainty_budget", "Uncertainty and exceedance levels", "Design",
    "The P50, P75, P90, P95 and P99 of one year, of several and of the long-term mean, from a table of uncertainties you can change and link, worked out in two ways.",
    [Param("project", "Project folder", "folder", help="Takes the layout's P50 and its own terms. Without a project, answer the next two."),
     Param("wind_measured", "Was the wind measured at the site?", "choice", choices=("yes", "no"), help="Without measurements no exceedance level is given."),
     Param("complex_terrain", "Is the terrain complex (steep)?", "choice", choices=("no", "yes"), help="Over complex terrain no exceedance level is given: it needs an independent flow study."),
     Param("p50_gwh", "P50", "number", unit="GWh a year", low=0.001, high=1000000),
     Param("energy_per_speed", "Energy for one per cent of wind speed", "number", unit="%", low=0.05, high=4),
     Param("generation", "Hourly output", "file", help="A layout's hourly_output_typical_year.csv: the farm's own energy at every wind speed is read from it."),
     Param("components", "Table of uncertainties", "file", help="A components.csv this tool wrote, changed by you. Empty: the layout's terms, or the program's starting values."),
     Param("correlations", "Links between them", "file", help="A CSV with a, b, rho (names or kinds, such as vertical, horizontal, 0.3), or a correlation.csv this tool wrote. Empty: independent."),
     Param("repair", "Mend links that cannot all be true", "bool", default=False, advanced=True, help="Moves them to the nearest set that can be, and says how far."),
     Param("measurement_pct", "Measurement uncertainty", "number", unit="% of wind speed, 1 sigma", low=0, high=30, help="From a sensor budget, in place of the program's assumption."),
     Param("losses_pct", "Uncertainty of the losses", "number", unit="% of energy, 1 sigma", low=0, high=30, advanced=True),
     Param("iav_pct", "Year-to-year variability", "number", unit="% of wind speed, 1 sigma", low=0, high=30),
     Param("yearly_link", "Link from one year to the next", "number", default=0.0, low=-0.9, high=0.95, advanced=True, help="0: independent years. Above 0: windy years follow windy years, and averaging helps less."),
     Param("link_shown", "Show also every pair linked by", "number", default=0.3, low=0, high=1, advanced=True),
     Param("draws", "Monte Carlo draws", "integer", default=unc.MONTE_CARLO_N, low=1000, high=1000000, advanced=True),
     Param("seed", "Seed of the draw", "integer", default=unc.SEED, low=0, high=2147483647, advanced=True)],
    run, gives="Levels for five periods worked out in two ways, the share of each component, what independence and the shape of the distribution do, and tables to change and give again.",
    label="Experimental", example=_example))
