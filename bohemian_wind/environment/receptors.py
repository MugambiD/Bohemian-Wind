"""What every home hears from one wind farm or several, against limits that follow the wind and the time of day, and the
quieter modes that would keep every home within them.

The way from each turbine to each home is worked out once, band by band (noise_bands.py). Then, for each time of day and
each wind speed, the turbines' sound at that speed is put on it and added up over all farms.

A limit is the higher of two figures: a fixed one, and the background noise at that wind speed plus an allowance. Either
can be left out. Both are the user's. The program holds no limit of its own: EXAMPLES prints what some documents say, each
with its name, country and date, so that they can be tried. They are no statement of what applies to a site: check the
current rule.

Quieter modes (plan): for each time of day and wind speed, one mode for each turbine of the user's own farm, or a stop,
such that every home is within its limit at the least loss. The sum of sound energy is a straight sum, so this is an
integer programme with straight constraints, solved to its proven best (HiGHS, through SciPy) unless the time runs out,
which is then said. The loss is output where the modes come with a power at each wind speed; otherwise it is the number
of turbines told, and after that how many decibels they give up. Neighbours are never told anything. A home that the
neighbours alone bring over the limit cannot be helped by the user's own turbines: it is named and left out of the search.

[COMPLIANCE] A screening, downwind of every turbine at once. No accredited noise study, no statement about any rule. The
sound of each mode comes from the turbine's supplier and is entered by the user: none is in the program.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import noise_bands as nb

PERIODS = ("day", "evening", "night")
STOP = "stop"
CUT_OUT = 25.0


class ReceptorError(ValueError):
    """Something in the tables that the user can put right; the message says what."""


@dataclass(frozen=True)
class Limit:
    period: str                          # day, evening, night, or "all"
    fixed: float | None                  # dB(A)
    over_background: float | None = None  # dB above the background noise; the higher of the two figures counts
    ws: float | None = None              # m/s; None: every wind speed
    group: str = ""                      # homes of this class only; empty: every home
    source: str = ""


@dataclass(frozen=True)
class Example:
    key: str
    name: str
    document: str
    country: str
    date: str
    limits: tuple
    hours: str
    says: str = ""

    def words(self) -> str:
        return f"{self.document}, {self.country}, {self.date}. {self.hours} {self.says} An example to try, not a statement of what applies: check the current rule.".replace("  ", " ")


EXAMPLES = {e.key: e for e in (
    Example("kenya_2009", "Kenya 2009, residential, outdoors",
            "Environmental Management and Coordination (Noise and Excessive Vibration Pollution) (Control) Regulations, 2009 (Legal Notice 61), first schedule", "Kenya", "2009",
            (Limit("day", 50.0), Limit("evening", 50.0), Limit("night", 35.0)), "Day 6.01 to 20.00, night 20.01 to 6.00; there is no evening.",
            "Written for mean levels over the whole day and night. A draft to replace the regulations was published in 2023."),
    Example("world_bank_2007", "World Bank Group 2007, residential", "General Environmental, Health and Safety Guidelines, table 1.7.1", "World Bank Group", "30 April 2007",
            (Limit("day", 55.0), Limit("evening", 55.0), Limit("night", 45.0)), "Day 7.00 to 22.00, night 22.00 to 7.00; there is no evening.",
            "Mean levels over one hour; the text also allows a rise of 3 dB over the background."),
    Example("etsu_1996", "United Kingdom, ETSU-R-97", "ETSU-R-97, The Assessment and Rating of Noise from Wind Farms, as the Institute of Acoustics' guide of May 2013 prints it (section 3.2)", "United Kingdom", "1996",
            (Limit("day", 35.0, 5.0), Limit("evening", 35.0, 5.0), Limit("night", 43.0, 5.0)), "Night 23.00 to 7.00; the day limit is set on quiet evenings and weekends.",
            "The fixed part by day lies between 35 and 40: the lower end is used here. In LA90: the guide takes 2 dB off a calculated level first."),
    Example("nz_6808_2010", "New Zealand, NZS 6808:2010", "NZS 6808:2010, Acoustics - Wind farm noise, section 5.2, as public assessments print it", "New Zealand", "2010",
            (Limit("all", 40.0, 5.0),), "The same at every hour.", "In LA90. A stricter evening and night limit can apply where a plan protects quiet."),
    Example("denmark_2011", "Denmark, homes in open country", "Statutory Order on Noise from Wind Turbines, no. 1284, section 4", "Denmark", "15 December 2011",
            (Limit("all", 42.0, ws=6.0), Limit("all", 44.0, ws=8.0)), "The same at every hour.",
            "At 6 and 8 m/s, 10 m above the ground. Stricter figures hold for housing and recreation areas, and low-frequency noise has a limit of its own. Later orders followed (no. 135 of 2019)."),
)}


# ---------- tables ----------

def _rows(path) -> list:
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    first = text.split("\n", 1)[0]
    rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if k is not None}
            for r in csv.DictReader(text.splitlines(), delimiter=";" if first.count(";") > first.count(",") else ",")]
    if not rows:
        raise ReceptorError(f"{p.name} holds no rows.")
    return rows


def _num(v, what, lo=-1e9, hi=1e9):
    if v in (None, ""):
        return None
    try:
        x = float(str(v).replace(",", "."))
    except ValueError:
        raise ReceptorError(f"{what} is not a number ({v!r}).") from None
    if not lo <= x <= hi:
        raise ReceptorError(f"{what} is {x:g}: it must be from {lo:g} to {hi:g}.")
    return x


def read_limits(path) -> list:
    """Limits from a CSV: period (day, evening, night or all), limit_dba, background_plus_db, and if wanted wind_speed,
    class (of home) and source. A source is asked for in every row: a limit nobody can trace is worth nothing."""
    name, out = Path(path).name, []
    for i, r in enumerate(_rows(path), 1):
        period = (r.get("period") or "all").lower()
        if period not in (*PERIODS, "all"):
            raise ReceptorError(f"{name}, row {i}: the period is day, evening, night or all, not {period!r}.")
        lim = Limit(period, _num(r.get("limit_dba"), f"{name}, row {i}: limit_dba", 10, 100), _num(r.get("background_plus_db"), f"{name}, row {i}: background_plus_db", 0, 30),
                    _num(r.get("wind_speed"), f"{name}, row {i}: wind_speed", 0, 40), (r.get("class") or "").lower(), r.get("source") or "")
        if lim.fixed is None and lim.over_background is None:
            raise ReceptorError(f"{name}, row {i}: give limit_dba, background_plus_db, or both.")
        if not lim.source:
            raise ReceptorError(f"{name}, row {i}: say in 'source' where this limit is written (or 'my own figure').")
        out.append(lim)
    return out


def read_background(path) -> dict:
    """Background noise from a CSV: wind_speed, background_dba and, if it differs, period. {period: (speeds, levels)}"""
    name, got = Path(path).name, {}
    for i, r in enumerate(_rows(path), 1):
        period = (r.get("period") or "all").lower()
        if period not in (*PERIODS, "all"):
            raise ReceptorError(f"{name}, row {i}: the period is day, evening, night or all, not {period!r}.")
        ws, lv = _num(r.get("wind_speed"), f"{name}, row {i}: wind_speed", 0, 40), _num(r.get("background_dba"), f"{name}, row {i}: background_dba", 0, 90)
        if ws is None or lv is None:
            raise ReceptorError(f"{name}, row {i}: needs wind_speed and background_dba.")
        got.setdefault(period, []).append((ws, lv))
    return {p: tuple(np.array(v) for v in zip(*sorted(rows))) for p, rows in got.items()}


def background_at(background: dict | None, period: str, ws: float | None) -> float | None:
    """The background noise, on the straight line between two speeds; outside the measured speeds, unknown."""
    t = (background or {}).get(period) or (background or {}).get("all")
    if t is None or ws is None or not t[0][0] <= ws <= t[0][-1]:
        return None
    return float(np.interp(ws, *t))


def limit_for(limits: list, background: dict | None, period: str, ws: float | None, group: str = "") -> tuple:
    """(dB(A), in words) for a time of day, a wind speed and a class of home, or (None, why there is none). Rows for the
    class go before rows for every home, and rows for the wind speed before rows for every speed; between two speeds that
    both have a row, the straight line."""
    rows = [x for x in limits if x.period in (period, "all")]
    rows = [x for x in rows if x.group and x.group == group] or [x for x in rows if not x.group]
    if not rows:
        return None, "no limit was given"
    any_speed = [x for x in rows if x.ws is None]
    by_speed = sorted((x for x in rows if x.ws is not None), key=lambda x: x.ws)

    def value(x):
        bg = background_at(background, period, ws) if x.over_background is not None else None
        parts = [v for v in (x.fixed, None if bg is None else bg + x.over_background) if v is not None]
        return max(parts) if parts else None
    if by_speed and ws is not None and by_speed[0].ws <= ws <= by_speed[-1].ws:
        vals = [(x.ws, value(x)) for x in by_speed]
        if all(v is not None for _, v in vals):
            return float(np.interp(ws, [a for a, _ in vals], [b for _, b in vals])), "by wind speed"
    if any_speed:
        v = value(any_speed[0])
        x = any_speed[0]
        if v is None:
            return None, "the limit follows the background noise, which is not known at this wind speed"
        return v, "background noise plus allowance" if x.fixed is None or v > x.fixed else "fixed figure"
    return None, "no limit was given for this wind speed"


@dataclass
class Modes:
    """The modes of one type of turbine, the full one first: lw[mode, speed, band] in dB(A), kw[mode, speed] or None."""
    names: list
    ws: np.ndarray | None
    lw: np.ndarray
    kw: np.ndarray | None = None

    def at(self, ws: float | None) -> tuple:
        """(lw[mode, band], kw[mode] or None) at a wind speed: the straight line between two speeds of the table, and the
        nearest speed outside it."""
        if self.ws is None or ws is None:
            return self.lw[:, -1], None if self.kw is None else self.kw[:, -1]
        i = int(np.clip(np.searchsorted(self.ws, ws) - 1, 0, max(len(self.ws) - 2, 0)))
        j = min(i + 1, len(self.ws) - 1)
        f = 0.0 if i == j else float(np.clip((ws - self.ws[i]) / (self.ws[j] - self.ws[i]), 0.0, 1.0))
        return (1 - f) * self.lw[:, i] + f * self.lw[:, j], None if self.kw is None else (1 - f) * self.kw[:, i] + f * self.kw[:, j]


def one_mode(spectrum) -> Modes:
    return Modes(["full"], None, np.asarray(spectrum, dtype=float).reshape(1, 1, 8))


def read_modes(path, weighting: str = "A") -> dict:
    """{type: Modes} from a CSV with a row for each mode and wind speed: mode, wind_speed, the level (sound_power_dba, or a
    column for each band), and if wanted type (of turbine, or name of a farm) and power_kw. Without bands the generic
    spectrum is scaled to the level."""
    name, rows = Path(path).name, _rows(path)
    with_bands = sum(nb._band_of(k) in nb.THIRDS for k in rows[0]) >= 3           # noqa: SLF001
    bands = nb.read_spectra(path, weighting) if with_bands else None
    if not with_bands and "sound_power_dba" not in rows[0]:
        raise ReceptorError(f"{name} needs a column sound_power_dba, or a column for each octave band.")
    table: dict = {}
    for i, r in enumerate(rows):
        ws = _num(r.get("wind_speed"), f"{name}, row {i + 1}: wind_speed", 0, 40)
        lv = bands[i]["levels"] if bands else None
        if lv is None:
            total = _num(r.get("sound_power_dba"), f"{name}, row {i + 1}: sound_power_dba", 60, 130)
            if total is None:
                raise ReceptorError(f"{name}, row {i + 1}: sound_power_dba is empty.")
            lv = nb.generic(total)
        key = (r.get("type") or "").lower()
        mode = r.get("mode") or "full"
        cell = table.setdefault(key, {}).setdefault(mode, {})
        if ws in cell:
            raise ReceptorError(f"{name}: the mode {mode!r} has two rows at {'every speed' if ws is None else f'{ws:g} m/s'}.")
        cell[ws] = (lv, _num(r.get("power_kw"), f"{name}, row {i + 1}: power_kw", 0, 40000))
    out = {}
    for key, modes in table.items():
        speeds = [sorted(c, key=lambda v: -1 if v is None else v) for c in modes.values()]
        if any(s != speeds[0] for s in speeds) or (None in speeds[0] and len(speeds[0]) > 1):
            raise ReceptorError(f"{name}: every mode{f' of {key}' if key else ''} needs a row at the same wind speeds.")
        ws = None if speeds[0] == [None] else np.array(speeds[0], dtype=float)
        names = sorted(modes, key=lambda m: -float(np.mean([10.0 ** (nb.add(modes[m][v][0]) / 10.0) for v in speeds[0]])))
        kw = np.array([[modes[m][v][1] if modes[m][v][1] is not None else np.nan for v in speeds[0]] for m in names])
        if np.isnan(kw).any() and np.isfinite(kw).any():
            raise ReceptorError(f"{name}: power_kw is given in some rows and missing in others.")
        out[key] = Modes(names, ws, np.array([[modes[m][v][0] for v in speeds[0]] for m in names]), kw if np.isfinite(kw).all() else None)
    return out


# ---------- levels ----------

def energies(gain: np.ndarray, lw: np.ndarray) -> np.ndarray:
    """Sound energy at the homes: gain[home, turbine, band] = 10^(transfer / 10); lw[turbine, band] -> [home, turbine]."""
    return np.einsum("htb,tb->ht", gain, 10.0 ** (np.asarray(lw, dtype=float) / 10.0))


def db(e):
    return 10.0 * np.log10(np.maximum(e, 1e-12))


def plan(gain: np.ndarray, own: np.ndarray, mode_lw: list, mode_kw: list | None, others: np.ndarray, top: np.ndarray, seconds: float = 20.0) -> dict:
    """The modes for one time of day and one wind speed. gain[home, turbine, band]; own: which turbines are the user's;
    mode_lw: for each own turbine [mode, band], the full mode first and a stop last if it may stop; mode_kw: for each own
    turbine [mode] or None; others: the energy at the homes from every other turbine; top: the highest level allowed at
    each home (nan: no limit). Returns state (mode number of each own turbine), kept (true when every home that can be
    helped is within its limit), beyond_help (homes over by the neighbours alone), and whether it is the proven best."""
    idx = np.flatnonzero(own)
    allowed = 10.0 ** (np.where(np.isfinite(top), top, 200.0) / 10.0)
    beyond = np.isfinite(top) & (others > allowed)
    a = [np.einsum("hb,mb->hm", gain[:, t], 10.0 ** (lw / 10.0)) for t, lw in zip(idx, mode_lw)]              # for each own turbine [home, mode]
    full = others + sum(x[:, 0] for x in a) if a else others
    worst = others + sum(x.max(axis=1) for x in a) if a else others
    need = np.flatnonzero(np.isfinite(top) & ~beyond & (worst > allowed))
    state = np.zeros(len(idx), int)
    done = {"state": state, "beyond_help": beyond, "best": True, "over_before": np.isfinite(top) & (full > allowed)}
    if not (done["over_before"] & ~beyond).any():
        return {**done, "kept": True, "after": full}
    from scipy.optimize import Bounds, LinearConstraint, milp  # noqa: PLC0415
    from scipy.sparse import csr_matrix  # noqa: PLC0415
    n_m = [x.shape[1] for x in a]
    start = np.r_[0, np.cumsum(n_m)]
    cost = np.zeros(start[-1])
    for i, lw in enumerate(mode_lw):
        s = slice(start[i], start[i + 1])
        less = np.minimum(np.maximum(nb.add(lw[0]) - nb.add(lw), 0.0), 40.0)
        if mode_kw is not None and mode_kw[i] is not None:
            cost[s] = np.maximum(mode_kw[i][0] - mode_kw[i], 0.0) + 1e-4 * less + 1e-3 * (np.arange(n_m[i]) > 0)      # output first; a mode that costs nothing is still a change
        else:
            cost[s] = (np.arange(n_m[i]) > 0) + 0.001 * less
    A = np.zeros((len(need), start[-1]))
    for i, x in enumerate(a):
        A[:, start[i]:start[i + 1]] = x[need]
    room = allowed[need] - others[need]
    A /= room[:, None]                                                                                       # each home's room is 1
    one = csr_matrix((np.ones(start[-1]), (np.repeat(np.arange(len(idx)), n_m), np.arange(start[-1]))), shape=(len(idx), start[-1]))
    r = milp(cost, constraints=[LinearConstraint(A, -np.inf, 1.0 - 1e-9), LinearConstraint(one, 1.0, 1.0)], integrality=np.ones(start[-1]), bounds=Bounds(0, 1),
             options={"time_limit": float(seconds), "mip_rel_gap": 1e-6})
    if r.x is None:                                       # not even every stop is enough, or stops are not allowed: the quietest there is
        state = np.array([int(np.argmin(nb.add(lw))) for lw in mode_lw])
    else:
        state = np.array([int(np.argmax(r.x[start[i]:start[i + 1]])) for i in range(len(idx))])
    after = others + sum(x[:, k] for x, k in zip(a, state))
    return {**done, "state": state, "best": bool(r.status == 0) if r.x is not None else False, "kept": bool((after[need] <= allowed[need] * (1 + 1e-7)).all()), "after": after}


def speed_weights(ws: np.ndarray, A: float, k: float, cut_out: float = CUT_OUT) -> np.ndarray:
    """The share of the time near each speed of the table, for a Weibull wind at the height the speeds refer to: half way
    to its neighbours on each side, and for the last one up to cut-out."""
    ws = np.asarray(ws, dtype=float)
    mid = (ws[1:] + ws[:-1]) / 2.0
    lo = np.r_[max(0.0, ws[0] - (mid[0] - ws[0] if len(ws) > 1 else 0.5)), mid]
    hi = np.r_[mid, max(cut_out, ws[-1])]
    below = lambda v: 1.0 - np.exp(-(v / A) ** k)          # noqa: E731
    return below(hi) - below(lo)
