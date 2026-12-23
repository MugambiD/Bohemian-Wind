"""A bill of quantities: what is built, how much of it, and the user's own rate for each unit.

The program holds no price. A line without a rate is listed with its quantity and is not in the sum, and the sum says so.

[COMPLIANCE] Quantities from a first look at public terrain, times the user's rates. No tender, survey or design stands behind
them, and they must not be used for financing decisions."""
from __future__ import annotations

from dataclasses import dataclass

from . import CivilError


@dataclass
class Line:
    part: str                    # Roads, Crane pads, Foundations, Crossings
    what: str
    unit: str
    quantity: float
    rate_key: str
    rate: float | None = None

    @property
    def amount(self) -> float | None:
        return None if self.rate is None else self.quantity * self.rate


def add_up(lines: list, contingency_pct: float) -> dict:
    """The sum of the lines with a rate, the contingency on it, and the lines left out for want of one."""
    if contingency_pct < 0:
        raise CivilError("The contingency cannot be below zero.")
    if any(x.quantity < 0 or (x.rate is not None and x.rate < 0) for x in lines):
        raise CivilError("A quantity or a rate is below zero.")
    parts: dict = {}
    for x in lines:
        parts[x.part] = parts.get(x.part, 0.0) + (x.amount or 0.0)
    works = sum(parts.values())
    return {"parts": parts, "works": works, "contingency": works * contingency_pct / 100.0, "total": works * (1 + contingency_pct / 100.0),
            "without_rate": [f"{x.part.lower()}: {x.what.lower()}" for x in lines if x.rate is None and x.quantity > 0]}


def quantities(*, roads: dict | None, pads: dict | None, foundations: dict | None, turbines: int, crossings: int, road_m: float, width_m: float, road_stone_m: float,
               pad_m2: float, pad_stone_m: float, spare_m3: float) -> list:
    """The lines of the bill. roads, pads: cut, fill and strip in m3 and area in m2. foundations: concrete_m3, steel_t, pit_m3 and
    backfill_m3 of one. pad_m2: level area of one pad. spare_m3: soil left over in all (below zero: to bring in)."""
    out = []
    if roads:
        out += [Line("Roads", "Formation and drainage", "m", road_m, "rate_road_m"), Line("Roads", "Road stone, placed", "m³", road_m * width_m * road_stone_m, "rate_stone_m3"),
                Line("Roads", "Topsoil stripped and kept", "m³", roads["strip"], "rate_topsoil_m3"), Line("Roads", "Cut", "m³", roads["cut"], "rate_cut_m3"), Line("Roads", "Fill, compacted", "m³", roads["fill"], "rate_fill_m3")]
    if pads:
        out += [Line("Crane pads", "Stone, placed", "m³", turbines * pad_m2 * pad_stone_m, "rate_stone_m3"), Line("Crane pads", "Topsoil stripped and kept", "m³", pads["strip"], "rate_topsoil_m3"),
                Line("Crane pads", "Cut", "m³", pads["cut"], "rate_cut_m3"), Line("Crane pads", "Fill, compacted", "m³", pads["fill"], "rate_fill_m3")]
    if roads or pads:
        out.append(Line("Soil", "Taken away", "m³ in the ground", max(spare_m3, 0.0), "rate_away_m3"))
        out.append(Line("Soil", "Brought in", "m³ in the ground", max(-spare_m3, 0.0), "rate_bring_m3"))
    if foundations:
        out += [Line("Foundations", "Pit", "m³", turbines * foundations["pit_m3"], "rate_cut_m3"), Line("Foundations", "Concrete, placed", "m³", turbines * foundations["concrete_m3"], "rate_concrete_m3"),
                Line("Foundations", "Steel, fixed", "t", turbines * foundations["steel_t"], "rate_steel_t"), Line("Foundations", "Backfill", "m³", turbines * foundations["backfill_m3"], "rate_fill_m3")]
    if crossings:
        out.append(Line("Crossings", "Stream crossing", "each", crossings, "rate_crossing"))
    return [x for x in out if x.quantity > 1e-9 or x.part != "Soil"]
