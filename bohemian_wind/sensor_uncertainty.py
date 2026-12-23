"""How well the wind speed at the mast is known: an uncertainty budget for every cup, and for two cups at one height.

Each cup gets one line a source, as a standard uncertainty (one sigma) in per cent of the mean wind speed:

  calibration   the certificate: its expanded uncertainty divided by its coverage factor. Without one, a generic value.
  operation     how the cup behaves outside the wind tunnel (gusts, slanting flow, friction), from its accuracy class k:
                (0.05 m/s + 0.005 x U) x k / sqrt(3), the form IEC 61400-12-1 uses.
  mounting      the mast, the boom and the clamps bend the flow. In order: your own figure; the geometry of the mast; what
                the ratio of the two cups shows as the wind goes round; a generic value.
  logger        counting, rounding and conversion.
  change        a drift or a step since the calibration: what the comparison of the cups found, or a generic value.
  gaps          the records that are missing: the same gaps laid elsewhere in the record, and how much the mean moves.

They are added as independent errors (the root of the sum of squares; JCGM 100:2008, 5.1.2). For the mean of two cups the
errors both share do not cancel: each source has a correlation between them, stated and open to change (JCGM 100:2008, 5.2.2).

Generic values are the two figures the IEA's Recommended Practice 11 (1999, second print 2003, section 7.3) gives for each
source: a good installation, and one that is not. When nobody knows which it was, this program takes their geometric mean.
That last choice is this program's own and provisional.

What is not in it: the step from wind speed to energy, the long-term correction, the way up to the hub and across the site.
The energy calculation has its own line for each.

[COMPLIANCE] A screening budget prepared by the user, not a calibration certificate, not an accredited or bankable
assessment, and not for financing decisions.
"""
from __future__ import annotations

import csv
from math import sqrt
from pathlib import Path

import numpy as np
import pandas as pd

from . import models as _models

IEA = "IEA Wind Recommended Practice 11 (second print 2003), 7.3"
# source: (standard uncertainty in per cent of speed for a good installation, for a poor one)
IEA_PCT = {"calibration": (1.0, 5.0), "change": (0.2, 3.0), "inclination": (0.2, 1.5), "overspeeding": (0.2, 1.0), "mast": (0.5, 2.0),
           "boom": (0.5, 2.0), "clamps": (0.1, 2.0), "shear": (0.2, 2.0), "logger": (0.2, 1.0)}
MOUNTING = ("mast", "boom", "clamps", "shear")
INSTALLATIONS = ("not known", "good", "poor")
# Accuracy class A of five cups (horizontal wind definition), as published in NRG Systems, #40C Anemometer Uncertainty, Rev 3.0 (2015), Table 1.
CLASS_A = {"NRG #40": 2.4, "RISO P2546": 1.9, "Thies First Class": 1.5, "Vaisala WAA151": 1.7, "Vector L100": 1.8}
CLASS_DEFAULT = max(CLASS_A.values())
SOURCES = ("calibration", "operation", "mounting", "logger", "change", "gaps")
# How alike two cups of one mast err, by source. The working values of this program: provisional, and shown with the result.
CORRELATION = {"calibration": 0.5, "operation": 1.0, "mounting": 0.0, "logger": 1.0, "change": 0.0, "gaps": 1.0}
WHY_CORRELATED = {"calibration": "one wind tunnel's own error is in both certificates, the rest is each cup's",
                  "operation": "two cups of one type overspeed and drag alike (0.5 when the types differ)",
                  "mounting": "booms on opposite sides are disturbed by the mast at different winds",
                  "logger": "one logger counts both", "change": "a knock or a worn bearing is one cup's own", "gaps": "the same hours are missing"}
CERTIFICATE_COLUMNS = ("sensor", "expanded_ms", "expanded_pct", "coverage_k", "class_index", "type", "calibrated_by", "mounting_pct", "logger_pct")


class UncertaintyError(ValueError):
    """The budget cannot be made; the message says why."""


# ---------- single sources ----------

def generic(source: str, installation: str = "not known") -> float:
    good, poor = IEA_PCT[source]
    return {"good": good, "poor": poor, "not known": sqrt(good * poor)}[installation]


def rss(values) -> float:
    return float(np.sqrt(np.sum(np.square(np.asarray(list(values), dtype=float)))))


def operation_ms(u: float, class_index: float) -> float:
    """Standard uncertainty, m/s, of a cup of accuracy class k at the speed u."""
    return (0.05 + 0.005 * u) * class_index / sqrt(3.0)


def thrust_coefficient(solidity: float, section: str) -> float:
    """CT of a lattice mast from its solidity (the members' area over the outline's), as the Danish code gives it (quoted in
    IEA Recommended Practice 11, Table 3)."""
    c, hi = {"square, sharp members": (4.4, 0.5), "triangular, round members": (2.1, 0.3), "square, round members": (2.6, 0.3)}[section]
    if not 0.1 <= solidity <= hi:
        raise UncertaintyError(f"The solidity of a {section.split(',')[0]} mast must lie between 0.1 and {hi:g} for this formula, not {solidity:g}.")
    return c * (1.0 - solidity) * solidity


def lattice_deficit_pct(face_m: float, distance_m: float, ct: float) -> float:
    """How much a lattice mast slows the wind in front of it, per cent, at a distance from its centre along the wind
    (IEA Recommended Practice 11, section 5.2: (0.126 CT - 0.006)(L / R - 0.08))."""
    return max(0.0, 100.0 * (0.126 * ct - 0.006) * (face_m / distance_m - 0.08))


def gap_effect_pct(kept: pd.Series, whole: pd.Series, shifts: int = 60) -> float | None:
    """What a record's gaps do to its mean, per cent, one sigma. kept: True where the cup has a valid record; whole: the best
    record there is of the same wind. The pattern of gaps is laid over `whole` at other times, day by day round the record,
    and the scatter of the means is the answer. It keeps the length of the gaps, which a simple count of records does not."""
    w = whole.to_numpy(dtype=float)
    k = kept.reindex(whole.index).fillna(False).to_numpy(dtype=bool)
    if k.all() or not k.any():
        return 0.0 if k.all() else None
    n, day = len(w), max(1, int(round(pd.Timedelta(days=1) / (whole.index[1] - whole.index[0]))))
    full = np.nanmean(w)
    steps = np.unique(np.linspace(day, n - day, shifts).astype(int) // day * day)
    err = [100.0 * (np.nanmean(w[np.roll(k, s)]) / full - 1.0) for s in steps if s > 0 and np.isfinite(w[np.roll(k, s)]).any()]
    return float(np.sqrt(np.mean(np.square(err)))) if err else None


# ---------- the certificates ----------

def read_certificates(path) -> dict:
    """{sensor name: {...}} from a CSV with the columns CERTIFICATE_COLUMNS (sensor needed, the rest as known)."""
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise UncertaintyError(f"{p.name} could not be read: {e}") from e
    rows = [r for r in text.splitlines() if r.strip(" ,;") and not r.startswith("#")]
    if not rows:
        raise UncertaintyError(f"{p.name} is empty. Its columns are: {', '.join(CERTIFICATE_COLUMNS)}.")
    sep = max(",;\t", key=rows[0].count)
    out, bad = {}, []
    for i, r in enumerate(csv.DictReader(rows, delimiter=sep), 2):
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if k is not None}
        wrong = sorted(set(r) - set(CERTIFICATE_COLUMNS) - {""})
        if "sensor" not in r or wrong:
            raise UncertaintyError(f"{p.name}: " + (f"the column {wrong[0]!r} is not known. " if wrong else "a column 'sensor' is needed. ") + f"The columns are: {', '.join(CERTIFICATE_COLUMNS)}.")
        c = {"type": r.get("type", ""), "calibrated_by": r.get("calibrated_by", "")}
        for k, hi in (("expanded_ms", 5.0), ("expanded_pct", 50.0), ("coverage_k", 4.0), ("class_index", 30.0), ("mounting_pct", 30.0), ("logger_pct", 30.0)):
            t = r.get(k, "")
            if t:
                try:
                    v = float(t.replace(",", ".") if sep != "," else t)
                except ValueError:
                    v = np.nan
                if not 0 < v <= hi:
                    bad.append(f"line {i}: {k} must be a number above 0 and up to {hi:g}, not {t!r}")
                c[k] = v
        if c.get("expanded_ms") and c.get("expanded_pct"):
            bad.append(f"line {i}: give the expanded uncertainty in m/s or in per cent, not both")
        if (c.get("expanded_ms") or c.get("expanded_pct")) and not c.get("coverage_k"):
            bad.append(f"line {i}: the certificate's coverage factor k is needed beside its expanded uncertainty (it is usually 2)")
        if not r["sensor"]:
            bad.append(f"line {i}: no sensor is named")
        out[r["sensor"]] = c
    if bad:
        raise UncertaintyError(f"{p.name}: " + "; ".join(bad[:10]) + ".")
    return out


# ---------- the budget ----------

def cup_budget(u: float, certificate: dict | None = None, installation: str = "not known", mounting: tuple | None = None, change: tuple | None = None,
               gaps_pct: float | None = 0.0) -> list:
    """One row a source: {"source", "pct", "from", "generic"}. u: the mean wind speed. mounting, change: (per cent, where it is
    from) when something better than the generic value is known."""
    c = certificate or {}
    words = {"good": "a good installation", "poor": "a poor installation", "not known": "between a good and a poor installation"}[installation]
    rows = []

    def add(source, pct, said, is_generic=False):
        rows.append({"source": source, "pct": float(pct), "from": said, "generic": is_generic})
    if c.get("expanded_ms") or c.get("expanded_pct"):
        ms = c.get("expanded_ms")
        pct = 100.0 * ms / u if ms else c["expanded_pct"]
        add("calibration", pct / c["coverage_k"], f"certificate: {f'{ms:g} m/s' if ms else f'{pct:g} %'} with k = {c['coverage_k']:g}" + (f", {c['calibrated_by']}" if c.get("calibrated_by") else ""))
    else:
        add("calibration", generic("calibration", installation), f"no certificate given: {IEA}, {words}", True)
    k = c.get("class_index")
    add("operation", 100.0 * operation_ms(u, k or CLASS_DEFAULT) / u,
        f"accuracy class {k:g}, as given" if k else f"class not given: {CLASS_DEFAULT:g}, the highest class A of five cups (NRG Systems 2015, Table 1)", not k)
    if c.get("mounting_pct"):
        add("mounting", c["mounting_pct"], "as given")
    elif mounting:
        add("mounting", *mounting)
    else:
        add("mounting", rss(generic(s, installation) for s in MOUNTING), f"mast, boom, clamps and shear: {IEA}, {words}", True)
    if c.get("logger_pct"):
        add("logger", c["logger_pct"], "as given")
    else:
        add("logger", generic("logger", installation), f"{IEA}, {words}", True)
    if change:
        add("change", *change)
    else:
        add("change", generic("change", installation), f"no companion to watch it: {IEA}, {words}", True)
    if gaps_pct is not None:
        add("gaps", gaps_pct, "the same gaps laid elsewhere in the record")
    return rows


def total(rows: list) -> float:
    return rss(r["pct"] for r in rows)


def pair_budget(a: list, b: list, weight_a: float, correlation: dict | None = None) -> list:
    """The budget of a series that is cup A in a share weight_a of its records and cup B in the rest, or their weighted mean.
    Per source: u^2 = (wa ua)^2 + (wb ub)^2 + 2 r wa ua wb ub."""
    rho = {**CORRELATION, **(correlation or {})}
    wb = 1.0 - weight_a
    out = []
    for ra in a:
        rb = next((r for r in b if r["source"] == ra["source"]), None)
        if rb is None:
            continue
        r = rho[ra["source"]]
        if not -1 <= r <= 1:
            raise UncertaintyError(f"A correlation lies between -1 and 1; {ra['source']} was given {r:g}.")
        ua, ub = weight_a * ra["pct"], wb * rb["pct"]
        out.append({"source": ra["source"], "pct": float(np.sqrt(max(0.0, ua * ua + ub * ub + 2 * r * ua * ub))), "correlation": r, "from": WHY_CORRELATED[ra["source"]],
                    "generic": ra["generic"] or rb["generic"]})
    return out


def _mounting_from_pair(shadow: dict) -> tuple | None:
    """What the ratio of two cups shows of the mast's grip on them: its swing round the compass, outside the shadow. The mast
    disturbs both, at opposite winds, so each is given the scatter of the ratio over the square root of two."""
    tab, ok = shadow["table"], shadow["undisturbed"]
    n = tab["records"].to_numpy(dtype=float)[ok]
    if len(n) < 24 or n.sum() < 2000:                              # a third of the compass at least
        return None
    y = 100.0 * np.log(tab["ratio"].to_numpy(dtype=float)[ok])
    m = float(np.average(y, weights=n))
    s = float(np.sqrt(np.average((y - m) ** 2, weights=n)))
    return s / sqrt(2.0), f"the ratio of the two cups swings by {s:.1f} % (one sigma) with the direction, clear of the mast's shadow"


def _change_from(pairs: list, label: str) -> tuple | None:
    """What the comparison with its companion says of a cup's constancy: (per cent, words)."""
    best = None
    for p in pairs:
        if label not in (p["a"], p["b"]):
            continue
        c = p["change"]
        if c["kind"] == "too short":
            continue
        if c["kind"] == "none":
            got = (max(generic("change", "good"), 0.5 / sqrt(3.0)), f"watched against {p['b'] if label == p['a'] else p['a']} for {c['weeks']} weeks: no change of 0.5 % or more")
        else:
            level = p["week"]["pct"]
            effect = abs(float(level.mean() - level.iloc[:max(4, len(level) // 10)].median()))      # what the change does to the mean, against how the pair began
            named = [p[w["who"]] for w in p["who"] if w["who"]]
            if p["who"] and len(named) == len(p["who"]) and label not in named:
                got = (generic("change", "good"), f"{named[0]} is the one that changed, by the cups at other heights")
            else:
                got = (max(0.5, effect) / sqrt(3.0), f"a change of {abs(c['total'] or 0):.1f} % against its companion, not put right: it moves the mean by up to {effect:.1f} %")
        best = got if best is None or got[0] < best[0] else best
    return best


def _weights(m, a, b) -> float:
    """The share of the records at one height that the mast analysis takes from cup A."""
    from .analysis import combine_pair, direction_series, pair_analysis  # noqa: PLC0415
    valid = m.qc["valid"]
    if int(valid[b.label].sum()) > int(valid[a.label].sum()):
        a, b, turned = b, a, True
    else:
        turned = False
    wd = direction_series(m.ds.data, valid, a.height, m.vanes())
    ws, _ = combine_pair(m.ds.data, valid, a, b, wd, pair_analysis(m.ds.data, valid, a, b, wd))
    got = ws.notna()
    share = float((ws[got] == m.ds.data[a.avg_col][got]).mean()) if got.any() else 0.5
    return 1.0 - share if turned else share


def budgets(m, health: dict, certificates: dict | None = None, installation: str = "not known", geometry: dict | None = None, correlation: dict | None = None) -> dict:
    """The budgets of a mast (mastdata.Mast) after sensors.health(): {"cups": [...], "heights": [...], "notes": [...]}.
    geometry: {"face_m", "boom_m", "solidity", "section"} of a lattice mast."""
    certificates = certificates or {}
    cups = m.cups()
    find = lambda s: next((c for k, c in certificates.items() if k.casefold() in (s.label.casefold(), s.label.split(" ")[0].casefold(), f"ch{s.channel}")), None)      # noqa: E731
    known = {k.casefold() for s in cups for k in (s.label, s.label.split(" ")[0], f"ch{s.channel}")}
    lost = [k for k in certificates if k.casefold() not in known]
    if lost:
        raise UncertaintyError(f"The certificates name {lost[0]!r}, which is no cup of this mast. The cups are: {', '.join(s.label for s in cups)}.")
    geo = None
    if geometry:
        ct = thrust_coefficient(geometry["solidity"], geometry["section"])
        d = lattice_deficit_pct(geometry["face_m"], geometry["boom_m"], ct)
        geo = (d / sqrt(3.0), f"mast face {geometry['face_m']:g} m, cup {geometry['boom_m']:g} m from its centre, CT {ct:.2f}: up to {d:.1f} % slowed (IEA Recommended Practice 11, 5.2), anywhere between nought and that")
        rest = rss(generic(s, installation) for s in ("boom", "clamps", "shear"))
        geo = (rss((geo[0], rest)), geo[1] + f"; boom, clamps and shear {rest:.2f} % ({IEA})")
    best = max(cups, key=lambda s: int(m.qc["valid"][s.label].sum()))
    whole = m.series(best)
    grid = m.qc["time"]["grid"]
    whole = whole.reindex(grid)
    out, by_h = [], {}
    for s in cups:
        x = m.series(s)
        u = float(x.mean())
        if not np.isfinite(u) or u <= 0:
            continue
        mine = [p for p in health["pairs"] if s.label in (p["a"], p["b"])]
        seen = next((g for g in (_mounting_from_pair(p["shadow"]) for p in mine if p["shadow"]) if g), None)
        kept = pd.Series(m.qc["valid"][s.label].to_numpy(dtype=bool), index=x.index).reindex(grid).fillna(False)
        gaps = gap_effect_pct(kept, whole) if whole.notna().sum() > 1000 else None
        if seen:                                                   # a boom or a clamp that slows the wind alike from every side shows in no ratio
            rest = rss(generic(x, installation) for x in ("boom", "clamps"))
            seen = (rss((seen[0], rest)), seen[1] + f"; boom and clamps, which that does not show, {rest:.2f} % ({IEA})")
        rows = cup_budget(u, find(s), installation, geo or seen, _change_from(health["pairs"], s.label), gaps)
        out.append({"sensor": s.label, "height_m": s.height, "mean_ws": u, "rows": rows, "total_pct": total(rows), "type": (find(s) or {}).get("type", "")})
        by_h.setdefault(round(s.height, 1), []).append((s, out[-1]))
    heights = []
    for h in sorted(by_h, reverse=True):
        g = sorted(by_h[h], key=lambda x: -int(m.qc["valid"][x[0].label].sum()))
        if len(g) < 2:
            heights.append({"height_m": h, "cups": [g[0][1]["sensor"]], "total_pct": g[0][1]["total_pct"], "rows": g[0][1]["rows"], "weight_first": 1.0})
            continue
        (a, ba), (b, bb) = g[0], g[1]
        rho = dict(correlation or {})
        if ba["type"] and bb["type"] and ba["type"].casefold() != bb["type"].casefold():
            rho.setdefault("operation", 0.5)
        w = _weights(m, a, b)
        rows = pair_budget(ba["rows"], bb["rows"], w, rho)
        heights.append({"height_m": h, "cups": [a.label, b.label], "weight_first": w, "rows": rows, "total_pct": total(rows)})
    shaded = max((p["shadow"][k]["mean_loss_pct"] for p in health["pairs"] if p["shadow"] for k in "ab"), default=0.0)
    alone = [h["cups"][0] for h in heights if len(h["cups"]) == 1]
    return {"cups": out, "heights": heights, "best": best.label, "alone": alone, "shadow_loss_pct": shaded}


_models.register(_models.Model(
    "cup_budget", "measurement", "Uncertainty budget of the cups",
    "Calibration, accuracy class, mounting, logger, change since calibration and gaps, added as independent errors; for two cups with a stated correlation for each source.",
    "The mast's records; certificates, accuracy class and mast geometry when known.",
    "Generic values stand in for what is not given and are marked. The correlations between two cups are this program's working values. The step to energy is not in it.",
    "Seconds.", "MIT (part of Bohemian Wind)", "bohemian_wind/sensor_uncertainty.py", label="Calculation-verified",
    evidence="The accuracy-class term against NRG Systems' published 0.168 m/s for class 2.4 at 4 m/s, the mast's grip against the distances the IEA's Recommended Practice 11 gives for 1 % and 0.5 %, "
             "the sum against its total for a poor installation, two cups against the square root of two of the Wind Resource Assessment Handbook, and the gap test against a direct simulation.",
    evidence_ref="tests/test_sensor_uncertainty.py", default=False, bundled=True, version=lambda: "1"))
