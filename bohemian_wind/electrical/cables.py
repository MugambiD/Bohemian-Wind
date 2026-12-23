"""Cable data: a table of the user's own, or an example worked out from the size of the conductor.

A cable maker's data sheet is the right source. For a first look the program works out a plain single-core cable with an
aluminium conductor, XLPE insulation and a light copper screen, three of them laid touching in a triangle, in the ground:

  resistance   30.5 / area at 20 C (ohm mm2/km, stranded aluminium), warmed to 90 C, with skin effect
  reactance    2 pi f x 2e-7 x (ln(2 s / d) + 1/4), s the spacing (the cable's own diameter), d the conductor's
  capacitance  2 pi e0 er / ln(D / dc) of the insulation, er 2.4 (cross-linked polyethylene)
  current      the one that warms the conductor to 90 C through insulation, sheath and soil (the thermal ladder of IEC 60287):
               I^2 R (T1 + (1 + screen loss) (T3 + T4)) = 90 - soil temperature,
               T4 = 1.5 / pi x soil resistivity x (ln(4 depth / De) - 0.63) for three touching cables

[COMPLIANCE] An invented cable for comparing layouts. It is no product: ask the maker for the data of the cable chosen."""
from __future__ import annotations

import csv
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from . import ElectricalError

SIZES = (95, 150, 240, 400, 630)
INSULATION_MM = ((11.0, 3.4), (22.0, 5.5), (36.0, 8.0))        # rated voltage up to, kV: nominal thickness, mm (IEC 60502-2)
COLUMNS = ("name", "r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km", "ampacity_a")


@dataclass(frozen=True)
class Cable:
    name: str
    r: float                     # ohm/km at working temperature
    x: float                     # ohm/km
    c: float                     # nF/km, each phase to earth
    amps: float                  # A it may carry all the time, as laid
    price: float | None = None   # for each metre, typed by the user
    size_mm2: float | None = None


def insulation_mm(kv: float) -> float:
    for top, t in INSULATION_MM:
        if kv <= top:
            return t
    raise ElectricalError(f"The example cables go up to 36 kV; give your own table for {kv:g} kV.")


def example(mm2: float, kv: float, *, hz: float = 50.0, soil_c: float = 25.0, soil_km_w: float = 1.2, depth_m: float = 0.8, screen_mm2: float = 25.0) -> Cable:
    """A single-core aluminium cable of this size for this voltage (between phases), three touching in the ground."""
    w = 2 * np.pi * hz
    d = 1.18 * np.sqrt(mm2)                                          # compacted conductor, mm
    dc, t = d + 1.2, insulation_mm(kv)                                # over the conductor screen
    di = dc + 2 * t
    ds, de = di + 3.0, di + 8.5                                       # copper screen; over the sheath
    r20 = 30.5 / mm2
    r = r20 * (1 + 0.00403 * 70.0)
    xs = 8 * np.pi * hz / (r / 1000.0) * 1e-7
    r *= 1 + xs ** 2 / (192 + 0.8 * xs ** 2)                          # skin effect
    x = w * 2e-4 * (np.log(2 * de / d) + 0.25)
    c = 2 * np.pi * 8.854e-12 * 2.4 / np.log(di / dc) * 1e12          # F/m -> nF/km
    rs = 17.24 / screen_mm2 * (1 + 0.00393 * 60.0)
    xm = w * 2e-4 * np.log(2 * de / ds)
    screen = rs / r / (1 + (rs / xm) ** 2)
    ohm = 1e-3 * r
    t1, t3 = 3.5 / (2 * np.pi) * np.log(di / d), 5.0 / (2 * np.pi) * np.log(de / (de - 5.0))
    t4 = 1.5 / np.pi * soil_km_w * (np.log(4000.0 * depth_m / de) - 0.63)
    amps = np.sqrt((90.0 - soil_c) / (ohm * (t1 + (1 + screen) * (t3 + t4))))
    return Cable(f"{mm2:g} mm² Al (example)", float(r), float(x), float(c), float(amps), None, float(mm2))


def examples(kv: float, sizes=SIZES, **kw) -> list:
    return [example(m, kv, **kw) for m in sizes]


def read(path) -> list:
    """The user's cables from a CSV with the columns COLUMNS (and price_per_m, optional), smallest rating first."""
    p = Path(path)
    with p.open(newline="", encoding="utf-8-sig") as f:
        rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]
    if not rows:
        raise ElectricalError(f"{p.name} holds no cable.")
    missing = [c for c in COLUMNS if c not in rows[0]]
    if missing:
        raise ElectricalError(f"{p.name} needs the columns {', '.join(COLUMNS)} (and price_per_m if you like); missing: {', '.join(missing)}.")
    out = []
    for i, r in enumerate(rows, 1):
        try:
            v = [float(r[c].replace(",", ".")) for c in COLUMNS[1:]]
            price = float(r["price_per_m"].replace(",", ".")) if r.get("price_per_m") else None
        except ValueError:
            raise ElectricalError(f"{p.name}, cable {i}: a value is not a number.") from None
        if v[0] <= 0 or v[1] < 0 or v[2] < 0 or v[3] <= 0:
            raise ElectricalError(f"{p.name}, cable {i}: resistance and ampacity must be above zero, reactance and capacitance not below.")
        out.append(Cable(r["name"] or f"Cable {i}", *v, price))
    return sorted(out, key=lambda c: c.amps)


def derated(cables: list, factor: float) -> list:
    return [replace(c, amps=c.amps * factor) for c in cables]
