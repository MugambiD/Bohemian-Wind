"""What a turbine is, in one file with its units, and the checks every turbine passes before it is used.

A turbine has a rating, a rotor, hub heights, a design class and one or more operating modes. Each mode holds its power
and thrust by wind speed for one or several air densities, and may hold its sound. The provenance says where the figures
come from, who entered them and whether they may be passed on.

The checks (check) sort what they find into three levels:
  error      the figures cannot be right, or something is missing that no later calculation can do without
  question   the figures are unusual: right for some turbines, a slip for most; to be looked at
  note       worth knowing
Physical limits used: no rotor in open flow takes more than 16/27 (0.593) of the wind's power (Betz 1920); the power
taken cannot be more than the thrust times the wind speed (Cp not above Ct); for a given thrust, simple momentum theory
gives at most Cp = Ct (1 + sqrt(1 - Ct)) / 2. Measured electrical power coefficients above about 0.52 are not known from
turbines on the market, so a higher one is asked about.

[COMPLIANCE] A curve that passes these checks is plausible, not verified: only the maker's signed document is evidence of
what a turbine does.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from . import TurbineError

FORMAT, FORMAT_VERSION = "bohemian-wind-turbine", 1
SCHEMA_FILE = Path(__file__).with_name("schema.json")
BETZ = 16.0 / 27.0
CP_QUESTION = 0.52            # an electrical power coefficient above this is asked about
CT_MAX = 1.5                  # above this no unyawed rotor works: the column holds something else
RHO0 = 1.225                  # kg/m3, the standard density curves are stated for
KINDS = ("generic", "public", "manufacturer-supplied", "user-defined")
MODE_KINDS = ("normal", "noise-reduced", "high-wind", "other")
OCTAVES = (31.5, 63.0, 125.0, 250.0, 500.0, 1000.0, 2000.0, 4000.0, 8000.0)
WIND_CLASSES, TURBULENCE_CLASSES = ("I", "II", "III", "S"), ("A+", "A", "B", "C", "S")


@dataclass
class Table:
    """Power and thrust of one mode at one air density."""
    air_density: float | None                    # kg/m3; None: the file does not say
    ws: list                                     # m/s at hub height, 10-minute means
    power_kw: list
    ct: list | None = None                       # thrust coefficient; None: not given

    def arrays(self) -> tuple:
        return (np.asarray(self.ws, float), np.asarray(self.power_kw, float), None if self.ct is None else np.asarray(self.ct, float))


@dataclass
class Sound:
    """Sound power level by wind speed: the total in dB(A), and by octave band (A-weighted) when it is known."""
    ws: list
    lwa: list                                    # dB(A)
    ws_height: str = "hub height"                # where those wind speeds are meant: "hub height" or "10 m"
    octaves: dict = field(default_factory=dict)  # {"63": [dB(A) at each wind speed], ...}
    uncertainty_db: float | None = None


@dataclass
class Mode:
    name: str = "Normal"
    kind: str = "normal"
    tables: list = field(default_factory=list)
    cut_in: float | None = None                  # m/s
    rated_ws: float | None = None
    cut_out: float | None = None                 # 10-minute mean at which it stops
    recut_in: float | None = None                # the lower speed at which it starts again after a storm stop
    sound: Sound | None = None
    restrictions: str = ""


@dataclass
class Temperature:
    """Air temperature limits at hub height, and the power allowed at each temperature."""
    min_c: float | None = None                   # stops below
    max_c: float | None = None                   # stops above
    derating: list = field(default_factory=list)  # [[temperature C, highest power in % of rated], ...], rising temperature


@dataclass
class Provenance:
    kind: str = "user-defined"
    document: str = ""
    document_date: str = ""
    entered_by: str = ""
    entered_on: str = ""
    may_share: bool | None = None                # None: nobody has said, which counts as no for a manufacturer's figures
    licence: str = ""
    credit: str = ""
    file_name: str = ""                          # the file it was read from, and its mark
    file_sha256: str = ""
    notes: list = field(default_factory=list)    # what the reading of the file assumed


@dataclass
class Turbine:
    name: str
    rated_kw: float
    rotor_m: float
    hub_heights_m: list = field(default_factory=list)
    maker: str = ""
    regulation: str = "pitch"                    # "pitch" or "stall": decides how the curve follows the air density
    wind_class: str = ""                         # I, II, III or S
    turbulence_class: str = ""                   # A+, A, B, C or S
    class_limits: dict = field(default_factory=dict)   # class S: {"vref_ms", "vave_ms", "iref", ...}, from the maker's document
    modes: list = field(default_factory=list)
    temperature: Temperature = field(default_factory=Temperature)
    restrictions: str = ""
    provenance: Provenance = field(default_factory=Provenance)

    @property
    def area(self) -> float:
        return math.pi * self.rotor_m ** 2 / 4.0

    @property
    def specific_power(self) -> float:
        """W per m2 of rotor."""
        return self.rated_kw * 1000.0 / self.area

    @property
    def iec_class(self) -> str:
        return f"{self.wind_class}{self.turbulence_class}"

    @property
    def private(self) -> bool:
        """May not be passed on: said so, or a manufacturer's figures about which nobody has said."""
        p = self.provenance
        return p.may_share is False or (p.kind == "manufacturer-supplied" and p.may_share is not True)

    def mode(self, name: str = "") -> Mode:
        """The mode of that name; with no name, the normal one."""
        if not self.modes:
            raise TurbineError(f"{self.name} has no power curve.")
        if not name:
            return next((m for m in self.modes if m.kind == "normal"), self.modes[0])
        for m in self.modes:
            if m.name.lower() == str(name).strip().lower():
                return m
        raise TurbineError(f"{self.name} has no mode called {name!r}. Its modes are: {', '.join(m.name for m in self.modes)}.")

    # ---------- the file ----------

    def to_dict(self) -> dict:
        def table(t: Table) -> dict:
            d = {"air_density_kg_m3": t.air_density, "wind_speed_ms": list(t.ws), "power_kw": list(t.power_kw)}
            return d if t.ct is None else {**d, "thrust_coefficient": list(t.ct)}

        def mode(m: Mode) -> dict:
            d = {"name": m.name, "kind": m.kind, "cut_in_ms": m.cut_in, "rated_ms": m.rated_ws, "cut_out_ms": m.cut_out,
                 "re_cut_in_ms": m.recut_in, "restrictions": m.restrictions, "tables": [table(t) for t in m.tables]}
            if m.sound:
                d["sound"] = {"wind_speed_ms": list(m.sound.ws), "wind_speed_at": m.sound.ws_height, "sound_power_dba": list(m.sound.lwa),
                              "octave_bands_dba": {k: list(v) for k, v in m.sound.octaves.items()}, "uncertainty_db": m.sound.uncertainty_db}
            return d
        return {"format": FORMAT, "format_version": FORMAT_VERSION, "name": self.name, "maker": self.maker, "rated_power_kw": self.rated_kw,
                "rotor_diameter_m": self.rotor_m, "hub_heights_m": list(self.hub_heights_m), "power_regulation": self.regulation,
                "design_class": {"wind": self.wind_class, "turbulence": self.turbulence_class, "limits": dict(self.class_limits)},
                "modes": [mode(m) for m in self.modes],
                "temperature": {"stops_below_c": self.temperature.min_c, "stops_above_c": self.temperature.max_c,
                                "derating_c_pct": [list(r) for r in self.temperature.derating]},
                "restrictions": self.restrictions, "provenance": asdict(self.provenance)}

    def fingerprint(self) -> str:
        """SHA-256 of everything the turbine is (its provenance included), whatever the order of the keys."""
        return hashlib.sha256(json.dumps(self.to_dict(), sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def _num(v, what: str, need: bool = False):
    if v is None or v == "":
        if need:
            raise TurbineError(f"{what} is missing.")
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise TurbineError(f"{what} must be a number, not {v!r}.") from None
    if not math.isfinite(f):
        raise TurbineError(f"{what} must be a number, not {v!r}.")
    return f


def _nums(v, what: str) -> list:
    if not isinstance(v, (list, tuple)):
        raise TurbineError(f"{what} must be a list of numbers.")
    return [_num(x, f"{what}, value {i}", True) for i, x in enumerate(v, 1)]


def split_class(text) -> tuple:
    """("II", "B") from texts such as "IIB", "IEC IIIa", "2A+", "S" and "1B"."""
    s = re.sub(r"(?i)\b(iec|class|wind|turbine)\b|[\s_\-/,.]", "", str(text or "")).upper()
    if not s:
        return "", ""
    m = re.fullmatch(r"(III|II|I|S|[123])(A\+|A|B|C|S)?", s)
    if not m:
        raise TurbineError(f"The design class {text!r} is not understood: write I, II, III or S, then A+, A, B or C, for example IIB.")
    return {"1": "I", "2": "II", "3": "III"}.get(m.group(1), m.group(1)), m.group(2) or ""


def from_dict(d: dict) -> Turbine:
    """A turbine from its file, with every key named when it is wrong."""
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        raise TurbineError(f"This is not a turbine file of the program: it should say \"format\": \"{FORMAT}\".")
    if int(d.get("format_version") or 0) > FORMAT_VERSION:
        raise TurbineError("This turbine file was written by a later version of the program: update it, then open the file again.")
    known = {"format", "format_version", "name", "maker", "rated_power_kw", "rotor_diameter_m", "hub_heights_m", "power_regulation", "design_class",
             "modes", "temperature", "restrictions", "provenance"}
    extra = sorted(set(d) - known)
    if extra:
        raise TurbineError(f"The turbine file holds a key that is not known: {extra[0]!r}. The keys are: {', '.join(sorted(known))}.")
    modes = []
    for i, m in enumerate(d.get("modes") or [], 1):
        what = f"Mode {i} ({m.get('name') or 'no name'})"
        tabs = []
        for t in m.get("tables") or []:
            rho = _num(t.get("air_density_kg_m3"), f"{what}: air density")
            w = f"{what}, {'density not given' if rho is None else f'{rho:g} kg/m3'}"
            tabs.append(Table(rho, _nums(t.get("wind_speed_ms"), f"{w}: wind speeds"), _nums(t.get("power_kw"), f"{w}: power"),
                              None if t.get("thrust_coefficient") is None else _nums(t["thrust_coefficient"], f"{w}: thrust coefficients")))
        s = m.get("sound")
        sound = None if not s else Sound(_nums(s.get("wind_speed_ms"), f"{what}: wind speeds of the sound"), _nums(s.get("sound_power_dba"), f"{what}: sound power"),
                                         str(s.get("wind_speed_at") or "hub height"),
                                         {str(k): _nums(v, f"{what}: sound in the {k} Hz band") for k, v in (s.get("octave_bands_dba") or {}).items()},
                                         _num(s.get("uncertainty_db"), f"{what}: sound uncertainty"))
        modes.append(Mode(str(m.get("name") or f"Mode {i}"), str(m.get("kind") or "normal"), tabs, _num(m.get("cut_in_ms"), f"{what}: cut-in"),
                          _num(m.get("rated_ms"), f"{what}: rated wind speed"), _num(m.get("cut_out_ms"), f"{what}: cut-out"),
                          _num(m.get("re_cut_in_ms"), f"{what}: re-cut-in"), sound, str(m.get("restrictions") or "")))
    c, tc, pv = d.get("design_class") or {}, d.get("temperature") or {}, dict(d.get("provenance") or {})
    unknown = sorted(set(pv) - set(Provenance.__dataclass_fields__))
    if unknown:
        raise TurbineError(f"The provenance holds a key that is not known: {unknown[0]!r}.")
    return Turbine(str(d.get("name") or "").strip(), _num(d.get("rated_power_kw"), "Rated power (rated_power_kw)", True),
                   _num(d.get("rotor_diameter_m"), "Rotor diameter (rotor_diameter_m)", True), _nums(d.get("hub_heights_m") or [], "Hub heights"),
                   str(d.get("maker") or ""), str(d.get("power_regulation") or "pitch"), str(c.get("wind") or ""), str(c.get("turbulence") or ""),
                   {k: _num(v, f"Class limit {k}") for k, v in (c.get("limits") or {}).items() if v not in (None, "")}, modes,
                   Temperature(_num(tc.get("stops_below_c"), "Lowest temperature"), _num(tc.get("stops_above_c"), "Highest temperature"),
                               [_nums(r, "Derating row") for r in tc.get("derating_c_pct") or []]),
                   str(d.get("restrictions") or ""), Provenance(**pv))


# ---------- the checks ----------

@dataclass(frozen=True)
class Finding:
    level: str                                   # error, question or note
    where: str
    text: str


def errors(findings: list) -> list:
    return [f for f in findings if f.level == "error"]


def cp_of(power_kw, ws, area_m2: float, rho: float):
    """Electrical power coefficient."""
    ws = np.asarray(ws, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(ws > 0, np.asarray(power_kw, float) * 1000.0 / (0.5 * rho * area_m2 * ws ** 3), 0.0)


def cp_limit(ct):
    """The most power coefficient simple momentum theory allows for a thrust coefficient (up to Ct = 1)."""
    ct = np.clip(np.asarray(ct, float), 0.0, 1.0)
    return ct * (1.0 + np.sqrt(1.0 - ct)) / 2.0


def _at(ws, mask, n: int = 4) -> str:
    v = np.asarray(ws, float)[np.asarray(mask, bool)]
    return ", ".join(f"{x:g}" for x in v[:n]) + (f" and {len(v) - n} more" if len(v) > n else "") + " m/s"


def _check_table(out: list, t: Turbine, m: Mode, tab: Table) -> None:
    where = f"{m.name}, " + ("air density not given" if tab.air_density is None else f"{tab.air_density:g} kg/m³")
    add = lambda level, text: out.append(Finding(level, where, text))  # noqa: E731
    n = len(tab.ws)
    if n != len(tab.power_kw) or (tab.ct is not None and len(tab.ct) != n):
        add("error", f"The columns are not the same length: {n} wind speeds, {len(tab.power_kw)} powers"
                     + (f", {len(tab.ct)} thrust coefficients." if tab.ct is not None else "."))
        return
    if n < 5:
        add("error", f"Only {n} wind speeds: a power curve needs at least five.")
        return
    ws, p, ct = tab.arrays()
    if (ws < 0).any():
        add("error", "A wind speed is negative.")
        return
    back = np.flatnonzero(np.diff(ws) <= 0)
    if len(back):
        add("error", f"The wind speeds do not rise from row to row: row {back[0] + 2} has {ws[back[0] + 1]:g} m/s after {ws[back[0]]:g} m/s.")
        return
    if ws[-1] > 60:
        add("error", f"The wind speeds go up to {ws[-1]:g}: that looks like km/h or knots. Give them in m/s.")
        return
    gap = float(np.diff(ws).max())
    if gap > 2.5:
        add("question", f"Two wind speeds in the table are {gap:g} m/s apart: the curve between them is a straight line, which is coarse.")
    if tab.air_density is None:
        add("error", f"The air density the curve is stated for is missing. Most curves are for {RHO0:g} kg/m³: check the document and enter it.")
    elif not 0.7 <= tab.air_density <= 1.4:
        add("error", f"An air density of {tab.air_density:g} kg/m³ is outside 0.7 to 1.4: check the figure and its unit.")
        return
    rho = tab.air_density or RHO0
    top = float(p.max())
    if top <= 0:
        add("error", "The power is never above zero.")
        return
    r = top / t.rated_kw
    if r < 0.02:
        add("error", f"The highest power is {top:g} and the rated power {t.rated_kw:,.0f} kW: the power column looks like MW. Give its unit (power_unit).")
        return
    if r > 50:
        add("error", f"The highest power is {top:,.0f} and the rated power {t.rated_kw:,.0f} kW: the power column looks like W. Give its unit (power_unit).")
        return
    if r > 1.10:
        add("error", f"The power goes up to {top:,.0f} kW, {100 * (r - 1):.0f} % above the rated {t.rated_kw:,.0f} kW: check the rating, or whether the column is "
                     "the rotor's mechanical power.")
    elif r > 1.01:
        add("question", f"The power goes up to {top:,.0f} kW, {100 * (r - 1):.1f} % above the rated {t.rated_kw:,.0f} kW: a boosted rating, or power before the "
                        "generator's losses?")
    elif r < 0.97 and m.kind == "normal":
        add("question", f"The power never reaches the rated {t.rated_kw:,.0f} kW: its highest value is {top:,.0f} kW.")
    if float(p.min()) < -0.02 * t.rated_kw:
        add("error", f"The power falls to {p.min():,.0f} kW: more than a turbine draws for itself.")
    elif float(p.min()) < 0:
        add("note", f"The power is slightly negative at {_at(ws, p < 0)}: the turbine's own consumption.")
    reach = int(np.argmax(p >= 0.98 * top))
    dips = np.flatnonzero(np.diff(p[:reach + 1]) < -0.01 * t.rated_kw)
    if len(dips):
        add("question", f"The power falls between {ws[dips[0]]:g} and {ws[dips[0] + 1]:g} m/s, below its highest value: check those rows.")
    cp = cp_of(p, ws, t.area, rho)
    said = "" if tab.air_density else f" (worked out for {RHO0:g} kg/m³)"
    if (cp > BETZ + 1e-9).any():
        add("error", f"The power is more than the wind can give at {_at(ws, cp > BETZ + 1e-9)}: a power coefficient of {cp.max():.2f}{said}, above the limit of "
                     f"{BETZ:.3f} (Betz). Check the rotor diameter, the air density and the power's unit.")
    elif (cp > CP_QUESTION).any():
        add("question", f"The power coefficient reaches {cp.max():.3f}{said} at {_at(ws, cp > CP_QUESTION)}: higher than turbines on the market are known to reach "
                        f"(about {CP_QUESTION:g}).")
    elif cp.max() < 0.30:
        add("question", f"The power coefficient never passes {cp.max():.2f}{said}: low for a modern turbine. Check the rotor diameter.")
    if ct is None:
        add("question", "No thrust coefficients: the energy of a turbine standing alone can be worked out, but not wakes or added turbulence.")
        return
    if float(ct.max()) > CT_MAX:
        hint = "thrust in kN" if ct.max() > 100 else "a percentage or another quantity"
        add("error", f"The thrust coefficient goes up to {ct.max():g}: no rotor facing the wind has more than about {CT_MAX:g}. The column looks like {hint}.")
        return
    if float(ct.min()) < 0:
        add("error", f"The thrust coefficient is negative at {_at(ws, ct < 0)}.")
    if (ct > 1).any():
        add("question", f"The thrust coefficient is above 1 at {_at(ws, ct > 1)}, where simple momentum theory no longer holds: wake models take it as just below 1.")
    run = (p > 0) & (ws > 0)
    if (run & (cp > ct + 0.005)).any():
        add("error", f"At {_at(ws, run & (cp > ct + 0.005))} the power is more than the thrust times the wind speed, which cannot be: the thrust and the power belong to "
                     "different curves, or a column is shifted.")
    else:
        odd = run & (ct <= 1) & (cp > 1.05 * cp_limit(ct) + 0.005)
        if odd.any():
            add("question", f"At {_at(ws, odd)} the thrust is lower than momentum theory needs for that power: check that thrust and power are the same mode and density.")


def _check_mode(out: list, t: Turbine, m: Mode) -> None:
    add = lambda level, text: out.append(Finding(level, m.name, text))  # noqa: E731
    if m.kind not in MODE_KINDS:
        add("error", f"The kind of mode {m.kind!r} is not known: {', '.join(MODE_KINDS)}.")
    if not m.tables:
        add("error", "The mode has no power table.")
        return
    before = len(errors(out))
    for tab in m.tables:
        _check_table(out, t, m, tab)
    rhos = [x.air_density for x in m.tables]
    if len(m.tables) > 1:
        if None in rhos:
            add("error", "The mode has several tables and one of them does not say its air density.")
        dup = sorted({r for r in rhos if r is not None and rhos.count(r) > 1})
        if dup:
            add("error", f"Two tables are for the same air density, {dup[0]:g} kg/m³: they are different modes, or one is a copy.")
    if len(errors(out)) == before and len(m.tables) > 1:                    # denser air gives more power below rated
        tabs = sorted(m.tables, key=lambda x: x.air_density)
        for a, b in zip(tabs, tabs[1:]):
            v = np.asarray(a.ws, float)
            pa, pb = np.asarray(a.power_kw, float), np.interp(v, b.ws, b.power_kw)
            wrong = (pb < pa - 0.01 * t.rated_kw) & (pa < 0.95 * max(a.power_kw)) & (pa > 0)
            if wrong.any():
                add("question", f"At {_at(v, wrong)} the table for {b.air_density:g} kg/m³ gives less power than the one for {a.air_density:g}: denser air should give more.")
    ci, ra, co, rc = m.cut_in, m.rated_ws, m.cut_out, m.recut_in
    if ci is not None and co is not None and ci >= co:
        add("error", f"The cut-in ({ci:g} m/s) is not below the cut-out ({co:g} m/s).")
    if ra is not None and ((ci is not None and ra <= ci) or (co is not None and ra >= co)):
        add("error", f"The rated wind speed ({ra:g} m/s) is not between cut-in and cut-out.")
    if rc is not None and co is not None and rc > co:
        add("error", f"The re-cut-in ({rc:g} m/s) is above the cut-out ({co:g} m/s): after a storm stop a turbine starts again at a lower wind speed.")
    if co is None:
        add("question", "The cut-out wind speed is not given: the last wind speed of the table is taken.")
    else:
        for tab in m.tables:
            ws, p = np.asarray(tab.ws, float), np.asarray(tab.power_kw, float)
            if len(ws) == len(p) and len(ws):
                if ws[-1] < co - 0.51:
                    add("question", f"The table ends at {ws[-1]:g} m/s, before the cut-out at {co:g} m/s: the last power is kept up to it.")
                    break
                if (p[ws > co + 1e-9] > 0).any():
                    add("question", f"The table still gives power above the cut-out at {co:g} m/s: nothing is counted there.")
                    break
    if m.sound:
        s = m.sound
        if len(s.ws) != len(s.lwa) or not s.ws:
            add("error", f"The sound has {len(s.ws)} wind speeds and {len(s.lwa)} levels.")
            return
        if (np.diff(np.asarray(s.ws, float)) <= 0).any():
            add("error", "The wind speeds of the sound do not rise from row to row.")
        lwa = np.asarray(s.lwa, float)
        if lwa.min() < 60 or lwa.max() > 130:
            add("error", f"Sound power levels from {lwa.min():g} to {lwa.max():g} dB(A) are outside 60 to 130: is the column a sound pressure level, or another unit?")
        elif lwa.max() > 112:
            add("question", f"A sound power level of {lwa.max():g} dB(A) is high for a turbine: check it.")
        if s.ws_height not in ("hub height", "10 m"):
            add("error", f"The wind speeds of the sound are at {s.ws_height!r}: say 'hub height' or '10 m'.")
        bad = [k for k, v in s.octaves.items() if len(v) != len(s.ws)]
        unknown = [k for k in s.octaves if float(k) not in OCTAVES]
        if bad or unknown:
            add("error", f"The octave band {(bad + unknown)[0]} Hz " + ("does not have one level for each wind speed." if bad else "is not one of the octave bands."))
        elif len(s.octaves) >= 7:
            total = 10.0 * np.log10(np.sum(10.0 ** (np.asarray(list(s.octaves.values()), float) / 10.0), axis=0))
            off = float(np.abs(total - lwa).max())
            if off > 1.0:
                add("question", f"The octave bands add up to a level {off:.1f} dB from the stated total: are they A-weighted?")


def check(t: Turbine) -> list:
    """Everything the checks find, errors first."""
    out: list = []
    add = lambda level, where, text: out.append(Finding(level, where, text))  # noqa: E731
    if not t.name.strip():
        add("error", "Name", "The turbine has no name.")
    if not 1.0 <= t.rotor_m <= 400.0:
        add("error", "Rotor", f"A rotor diameter of {t.rotor_m:g} m is outside 1 to 400 m: check the figure (diameter, not radius, in metres).")
    if t.rated_kw <= 0:
        add("error", "Rating", "The rated power must be above zero.")
    elif 1.0 <= t.rotor_m <= 400.0:
        s = t.specific_power
        if s < 40:
            add("error", "Rating", f"{t.rated_kw:g} kW on a {t.rotor_m:g} m rotor is {s:.2g} W/m²: the rating looks like MW. Give it in kW.")
        elif s > 2000:
            add("error", "Rating", f"{t.rated_kw:,.0f} kW on a {t.rotor_m:g} m rotor is {s:,.0f} W/m²: the rating looks like W, or the rotor figure is a radius.")
        elif not 140 <= s <= 750:
            add("question", "Rating", f"{s:.0f} W per m² of rotor is outside the usual 140 to 750: check the rating and the rotor diameter.")
    if len({m.name.lower() for m in t.modes}) != len(t.modes):
        add("error", "Modes", "Two modes have the same name.")
    if not t.modes:
        add("error", "Modes", "There is no power curve.")
    elif sum(m.kind == "normal" for m in t.modes) != 1:
        add("error" if not any(m.kind == "normal" for m in t.modes) else "question", "Modes", "One mode, and only one, should be the normal one.")
    if not errors(out):
        for m in t.modes:
            _check_mode(out, t, m)
    if not t.hub_heights_m:
        add("question", "Hub height", "No hub height is given: it has to be typed wherever the turbine is used.")
    for h in t.hub_heights_m:
        if not 10 <= h <= 300 or h <= t.rotor_m / 2 + 5:
            add("error", "Hub height", f"A hub height of {h:g} m does not fit a {t.rotor_m:g} m rotor: check both.")
    if t.regulation not in ("pitch", "stall"):
        add("error", "Regulation", "The power regulation is 'pitch' or 'stall'.")
    if t.wind_class and t.wind_class not in WIND_CLASSES or t.turbulence_class and t.turbulence_class not in TURBULENCE_CLASSES:
        add("error", "Design class", f"The design class {t.iec_class!r} is not known: I, II, III or S with A+, A, B or C.")
    elif not t.wind_class:
        add("question", "Design class", "No design class is given: the site cannot be set beside the class limits.")
    elif "S" in (t.wind_class, t.turbulence_class) and not t.class_limits:
        add("question", "Design class", "Class S has limits of its own, and none are entered: take them from the maker's document.")
    der = t.temperature.derating
    if der:
        temps, pct = [r[0] for r in der], [r[1] for r in der]
        if any(len(r) != 2 for r in der) or any(b <= a for a, b in zip(temps, temps[1:])) or any(b > a for a, b in zip(pct, pct[1:])) or min(pct) < 0 or max(pct) > 100:
            add("error", "Temperature", "The derating table needs rising temperatures, each with a highest power from 100 % down to 0 % of rated.")
    if t.temperature.min_c is not None and t.temperature.max_c is not None and t.temperature.min_c >= t.temperature.max_c:
        add("error", "Temperature", "The lowest temperature is not below the highest.")
    p = t.provenance
    if p.kind not in KINDS:
        add("error", "Provenance", f"The source {p.kind!r} is not known: {', '.join(KINDS)}.")
    if p.kind in ("public", "manufacturer-supplied") and not p.document.strip():
        add("question", "Provenance", "The document the figures come from is not named.")
    if p.kind == "manufacturer-supplied" and p.may_share is None:
        add("note", "Provenance", "Nobody has said whether these figures may be passed on: they are treated as private.")
    normal = next((m for m in t.modes if m.kind == "normal" and m.tables), None)
    if normal and not errors(out):
        base = min(normal.tables, key=lambda x: abs((x.air_density or RHO0) - RHO0))
        for m in t.modes:
            if m.kind != "noise-reduced":
                continue
            same = min(m.tables, key=lambda x: abs((x.air_density or RHO0) - (base.air_density or RHO0)))
            if (np.asarray(same.power_kw) > np.interp(same.ws, base.ws, base.power_kw) + 0.01 * t.rated_kw).any():
                add("question", m.name, "This noise-reduced mode gives more power than the normal one at some wind speeds: check which table is which.")
            if m.sound and normal.sound and max(m.sound.lwa) > max(normal.sound.lwa):
                add("question", m.name, "This noise-reduced mode is louder than the normal one: check which table is which.")
    order = {"error": 0, "question": 1, "note": 2}
    return sorted(out, key=lambda f: order[f.level])
