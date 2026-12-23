"""Shadow flicker from several farms at once, at windows that face one way, and a calendar of stops that keeps every home
within the limits the user sets.

Which minutes count is worked out as in flicker.py (the sun as a point, at least 3 degrees up, within a distance of the
turbine, the rotor square to the sun), with three additions:
  farms     every turbine has its own hub height and rotor. Only the user's own turbines can be stopped; the minutes of a
            neighbour count at the home all the same;
  windows   a home may say which way its window faces: the sun counts only from in front of the glass. A home that says
            nothing is taken as a glass house, open to every side;
  distance  ten rotor diameters, or, when the mean width of the blade is given, as far as the blade still covers a fifth of
            the sun's disc. A strip that covers a fifth of a disc is 0.158 of it wide, and the sun is 0.533 degrees across:
            that is 682 blade widths. The fifth comes from the German LAI guidance on the shadows of wind turbines.

Expected hours (optional) set the worst case against the share of daylight with sun, the wind rose and the share of time
running, as flicker.py does.

The calendar (stops): a home is over when its worst case passes the hours a year or the minutes on a day. A minute is taken
away by stopping every own turbine that throws a shadow on the home in that minute. First the days with too many minutes are
cut, then the year: longest shadows first, so that the stops are few and long. A stop made for one home counts for every
other, and stops that turn out not to be needed are put back. It is a good calendar, not a proven smallest one. Minutes that
a neighbour's turbine causes too cannot be taken away. Where a neighbour alone brings a home over a limit, the user's own
turbines are stopped so that they add nothing there, and the home is named.

Left out: trees, buildings, curtains and clouds in the worst case, and the time a rotor needs to come to rest unless a
guard time is given. The calendar is for one year; the sun is back at the same place within a day in any other.

[COMPLIANCE] A screening. It does not say what an authority asks for, and a turbine's own shadow module, with a light
sensor, does this in service.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import flicker, solar

SUN_DISC_DEG = 0.533
STRIP_FOR_A_FIFTH = 0.1577                       # width of a strip through the middle of a disc that covers a fifth of it, in diameters


def blade_reach_m(width_m: float) -> float:
    """How far from the turbine a blade of this mean width still covers a fifth of the sun."""
    return float(width_m) / (STRIP_FOR_A_FIFTH * np.radians(SUN_DISC_DEG))


@dataclass
class Shadows:
    """The steps of a year with the sun up, and for each home the steps in which each turbine shades it."""
    t: np.ndarray                                # UTC
    step_min: int
    day: np.ndarray                              # which day (on the local clock) a step belongs to: an index into days
    days: np.ndarray                             # datetime64[D] on the local clock
    local: np.ndarray                            # the step on the local clock
    hits: list = field(default_factory=list)     # [home] {turbine: steps}
    expected: list | None = None                 # [home] expected hours a year
    ignored: list = field(default_factory=list)

    def minutes(self, home: int, stopped: np.ndarray | None = None, only=None) -> np.ndarray:
        """The steps in which a home is in flicker, as true and false, with the stops taken away."""
        on = np.zeros(len(self.t), bool)
        for j, idx in self.hits[home].items():
            if only is None or only[j]:
                on[idx] |= True if stopped is None else ~stopped[j, idx]
        return on

    def per_day(self, on: np.ndarray) -> np.ndarray:
        return np.bincount(self.day, weights=on, minlength=len(self.days)) * self.step_min


def local_clock(t: np.ndarray, offset_h: float | None, zone: str | None) -> np.ndarray:
    """UTC times on the clock of the site: a fixed number of hours from UTC, or a named zone with its summer time."""
    if not zone:
        return t + np.timedelta64(int(round(float(offset_h) * 60)), "m")
    from zoneinfo import ZoneInfo  # noqa: PLC0415
    import pandas as pd  # noqa: PLC0415
    try:
        z = ZoneInfo(zone)
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"The time zone {zone!r} is not known on this computer. Write it like Africa/Nairobi, or give the hours from UTC instead.") from e
    return pd.DatetimeIndex(t).tz_localize("UTC").tz_convert(z).tz_localize(None).to_numpy().astype("datetime64[s]")


def shadows(grid, turbines: list, homes: list, year: int, *, step_min: int = 1, offset_h: float | None = None, zone: str | None = None, min_sun: float = flicker.MIN_SUN_ELEVATION,
            reach_rotors: float = flicker.MAX_DISTANCE_ROTORS, blade_width_m: float | None = None, hills: bool = False, expected: dict | None = None, days=None) -> Shadows:
    """turbines: x, y, hub_m, rotor_m. homes: x, y, and if wanted facing (degrees from north the window looks to) and
    eye_m (height of the window). expected: as flicker.at_receptors, with "run" per sector."""
    offset_h = round(grid.lon0 / 15.0) if offset_h is None else float(offset_h)
    t = flicker.year_times(year, step_min, days)
    elev, az = solar.position(t, grid.lat0, grid.lon0)
    up = elev >= min_sun
    t, sun = t[up], solar.unit_vector(elev[up], az[up])
    local = local_clock(t, offset_h, zone)
    day_ids, day = np.unique(local.astype("datetime64[D]"), return_inverse=True)
    s = Shadows(t, step_min, day, day_ids, local, expected=[] if expected else None)
    tx, ty = (np.array([q[k] for q in turbines], dtype=float) for k in ("x", "y"))
    hub, R = np.array([q["hub_m"] for q in turbines], dtype=float), np.array([q["rotor_m"] for q in turbines], dtype=float) / 2.0
    tz = grid.sample(tx, ty) + hub
    reach = np.full(len(tx), blade_reach_m(blade_width_m)) if blade_width_m else reach_rotors * 2.0 * R
    ex = flicker._expected_inputs(expected, len(turbines)) if expected else None                   # noqa: SLF001
    share = ex["sunshine"][t.astype("datetime64[M]").astype("int64") % 12] if ex else None
    for h in homes:
        eye = float(grid.sample(h["x"], h["y"])) + float(h.get("eye_m") or flicker.EYE_HEIGHT)
        v = np.column_stack([tx - h["x"], ty - h["y"], tz - eye])
        d = np.linalg.norm(v, axis=1)
        got = {}
        for j in np.flatnonzero((d <= reach) & (d > R)):
            idx = np.flatnonzero(sun @ (v[j] / d[j]) >= np.sqrt(1.0 - (R[j] / d[j]) ** 2))
            if h.get("facing") is not None and len(idx):
                f = np.radians(float(h["facing"]))
                idx = idx[sun[idx, 0] * np.sin(f) + sun[idx, 1] * np.cos(f) > 0]
            if len(idx):
                got[int(j)] = idx
        if hills and got:
            every = np.unique(np.concatenate(list(got.values())))
            clear = every[~flicker.sun_hidden(grid, h["x"], h["y"], eye, sun[every])]
            got = {j: k for j, idx in got.items() if len(k := np.intersect1d(idx, clear, assume_unique=True))}
        s.hits.append(got)
        if ex:
            steps = np.unique(np.concatenate(list(got.values()))) if got else np.zeros(0, int)
            chance = np.zeros((len(steps), ex["n"]))
            for j, idx in got.items():
                k = np.searchsorted(steps, idx)
                chance[k] = np.maximum(chance[k], flicker._through_disc(sun[idx], v[j], ex["normals"], R[j]) * ex["run"][j][None, :])      # noqa: SLF001
            s.expected.append(float((share[steps] * (chance @ ex["freq"])).sum() * step_min / 60.0))
    return s


def _blocks(steps: np.ndarray, day: np.ndarray, t: np.ndarray, step_min: int) -> list:
    """Runs of steps that follow one another on the same day."""
    if not len(steps):
        return []
    gap = (np.diff(t[steps]).astype("timedelta64[m]").astype(int) > step_min) | (np.diff(day[steps]) != 0)
    return np.split(steps, np.flatnonzero(gap) + 1)


def stops(s: Shadows, own: np.ndarray, hours_year: float, minutes_day: float) -> dict:
    """stopped[turbine, step]: when each own turbine must stand, and per home whether that was enough."""
    n_t = len(own)
    stopped = np.zeros((n_t, len(s.t)), bool)
    most_year = int(np.floor(hours_year * 60.0 / s.step_min + 1e-9))
    most_day = int(np.floor(minutes_day / s.step_min + 1e-9))
    H = len(s.hits)

    def left(h):
        return s.minutes(h, stopped)

    def fixed(h):
        """Steps a neighbour causes: no stop of the user's own turbines takes them away."""
        on = np.zeros(len(s.t), bool)
        for j, idx in s.hits[h].items():
            if not own[j]:
                on[idx] = True
        return on

    def stop(h, steps):
        mark = np.zeros(len(s.t), bool)
        mark[steps] = True
        for j, idx in s.hits[h].items():
            if own[j]:
                stopped[j, idx[mark[idx]]] = True

    def count(on):
        return np.bincount(s.day, weights=on, minlength=len(s.days)).astype(int)
    first = {h: left(h) for h in range(H)}
    over = [h for h in range(H) if first[h].sum() > most_year or count(first[h]).max(initial=0) > most_day]
    for h in sorted(over, key=lambda h: -int(first[h].sum())):
        cannot = fixed(h)
        on = left(h)
        for d in np.flatnonzero(count(on) > most_day):                                       # the days first: cut from the start of the day's shadow
            k = np.flatnonzero(on & (s.day == d))
            free = k[~cannot[k]]
            stop(h, free[:len(k) - most_day])
        on = left(h)
        excess = int(on.sum()) - most_year
        if excess > 0:                                                                       # then the year: the longest shadows first
            for b in sorted(_blocks(np.flatnonzero(on & ~cannot), s.day, s.t, s.step_min), key=lambda b: -len(b)):
                stop(h, b[:excess])
                excess -= len(b)
                if excess <= 0:
                    break
    # put back what is not needed after all, the longest stops first
    if over:
        now = {h: left(h) for h in range(H) if s.hits[h]}
        year = {h: int(v.sum()) for h, v in now.items()}
        by_day = {h: count(v) for h, v in now.items()}
        hit_by = {j: [h for h in now if j in s.hits[h]] for j in range(n_t)}
        todo = [(j, b) for j in np.flatnonzero(stopped.any(axis=1)) for b in _blocks(np.flatnonzero(stopped[j]), s.day, s.t, s.step_min)]
        for j, b in sorted(todo, key=lambda q: -len(q[1])):
            back = {}
            for h in hit_by[int(j)]:
                again = np.intersect1d(b, s.hits[h][int(j)], assume_unique=True)
                again = again[~now[h][again]]
                if len(again):
                    d = s.day[b[0]]
                    if year[h] + len(again) > most_year or by_day[h][d] + len(again) > most_day:
                        break
                    back[h] = again
            else:
                stopped[j, b] = False
                for h, again in back.items():
                    now[h][again] = True
                    year[h] += len(again)
                    by_day[h][s.day[b[0]]] += len(again)
    kept = []
    for h in range(H):
        on = left(h)
        kept.append(bool(on.sum() <= most_year and count(on).max(initial=0) <= most_day))
    return {"stopped": stopped, "over_before": [h in set(over) for h in range(H)], "kept": kept}


def calendar(s: Shadows, stopped: np.ndarray, guard_min: int = 0) -> list:
    """The stops as rows: turbine (number), day, and start and end in UTC and on the local clock. The end is the first
    minute the turbine may run again. guard_min: so many minutes earlier and later; stops that then touch become one."""
    rows, step, g = [], np.timedelta64(s.step_min, "m"), np.timedelta64(int(guard_min), "m")
    for j in np.flatnonzero(stopped.any(axis=1)):
        last = None
        for b in _blocks(np.flatnonzero(stopped[j]), s.day, s.t, s.step_min):
            a, e = s.t[b[0]] - g, s.t[b[-1]] + step + g
            shift = s.local[b[0]] - s.t[b[0]]
            if last is not None and a <= last["end_utc"]:
                last["end_utc"], last["end"] = e, e + shift
            else:
                last = {"turbine": int(j), "day": s.days[s.day[b[0]]], "start_utc": a, "end_utc": e, "start": a + shift, "end": e + shift}
                rows.append(last)
    for r in rows:
        r["minutes"] = int((r["end_utc"] - r["start_utc"]) / np.timedelta64(1, "m"))
    return rows


def ics(rows: list, names: list, title: str = "Shadow flicker") -> str:
    """The stops as a calendar file (iCalendar, RFC 5545), in UTC, which any calendar shows on its own clock."""
    f = lambda v: str(v.astype("datetime64[s]")).replace("-", "").replace(":", "") + "Z"       # noqa: E731
    esc = lambda x: str(x).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", " ")      # noqa: E731
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Bohemian Wind//Turbine stops//EN", "CALSCALE:GREGORIAN"]
    for r in rows:
        out += ["BEGIN:VEVENT", f"UID:{f(r['start_utc'])}-{r['turbine']}@bohemian-wind", f"DTSTAMP:{f(rows[0]['start_utc'])}", f"DTSTART:{f(r['start_utc'])}", f"DTEND:{f(r['end_utc'])}",
                f"SUMMARY:{esc(names[r['turbine']])}: stop", f"DESCRIPTION:{esc(title)}. Screening calendar\\, not a control setting.", "END:VEVENT"]
    lines = []
    for x in [*out, "END:VCALENDAR"]:                       # no line longer than 75 bytes
        raw = x.encode("utf-8")
        while len(raw) > 74:
            cut = 74
            while raw[cut] & 0xC0 == 0x80:
                cut -= 1
            lines.append(raw[:cut].decode("utf-8"))
            raw = b" " + raw[cut:]
        lines.append(raw.decode("utf-8"))
    return "\r\n".join(lines) + "\r\n"
