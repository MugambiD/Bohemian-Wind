"""Load flow of a radial network of cables or lines, and its yearly losses.

Every branch is a pi circuit: resistance and reactance in series, half its capacitance at each end. Turbines feed fixed power,
the substation holds the voltage. The currents are added up from the far ends to the substation and the voltages worked out
back again, until nothing moves (backward and forward sweep). With V between phases in kV, Z in ohm and S in MVA of the three
phases, J = conj(S / V) is the current times the square root of three, so dV = Z J and the loss is R |J|^2 in MW.

Every quantity may hold many load levels at once, so a year is a few hundred hours of arithmetic done in one go."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import ElectricalError


@dataclass
class Branches:
    """Branch i joins node i + 1 to parent[i]; node 0 is the substation. r, x in ohm and b in siemens for the whole branch."""
    parent: np.ndarray
    r: np.ndarray
    x: np.ndarray
    b: np.ndarray
    y: np.ndarray | None = None      # siemens to earth at each node, the substation first (the iron of a transformer, a reactor)

    def order(self) -> list:
        """Nodes from the substation outwards."""
        kids: dict = {}
        for i, p in enumerate(self.parent):
            kids.setdefault(int(p), []).append(i + 1)
        out, todo = [], [0]
        while todo:
            n = todo.pop(0)
            out.append(n)
            todo += kids.get(n, [])
        if len(out) != len(self.parent) + 1:
            raise ElectricalError("The network has a loop, or a part that is not joined to the substation.")
        return out


def solve(net: Branches, p_mw, q_mvar, kv: float, tol: float = 1e-10, most: int = 200) -> dict:
    """The flow with p, q fed in at the nodes 1, 2 ... (a row for each node, a column for each load level).
    Returns voltages (kV), currents (A) at both ends of each branch, the loss of each branch (MW) and what reaches the substation."""
    p, q = np.atleast_2d(np.asarray(p_mw, dtype=float).T).T, np.atleast_2d(np.asarray(q_mvar, dtype=float).T).T
    S = p + 1j * q
    n, L = S.shape
    order = net.order()
    z = (np.asarray(net.r) + 1j * np.asarray(net.x))[:, None]
    half = 0.5 * np.asarray(net.b, dtype=float)
    shunt = np.zeros(n + 1)
    np.add.at(shunt, np.arange(1, n + 1), half)
    np.add.at(shunt, np.asarray(net.parent, dtype=int), half)
    Y = 1j * shunt + (0.0 if net.y is None else np.asarray(net.y, dtype=complex))
    V = np.full((n + 1, L), complex(kv))
    J = np.zeros((n, L), complex)
    for it in range(most):
        fed = np.conj(S / V[1:]) - Y[1:, None] * V[1:]
        J = fed.copy()
        for k in reversed(order[1:]):
            up = int(net.parent[k - 1])
            if up:
                J[up - 1] += J[k - 1]
        W = V.copy()
        for k in order[1:]:
            W[k] = W[int(net.parent[k - 1])] + z[k - 1] * J[k - 1]
        move = float(np.abs(W - V).max())
        V = W
        if not np.isfinite(move) or np.abs(V).max() > 3 * kv or np.abs(V).min() < 0.3 * kv:
            break
        if move < tol * kv:
            root = sum((J[k] for k in range(n) if int(net.parent[k]) == 0), np.zeros(L, complex)) - Y[0] * V[0]
            up = np.asarray(net.parent, dtype=int)
            near = J - 1j * half[:, None] * V[up]                    # what reaches the end near the substation
            far = J + 1j * half[:, None] * V[1:]                     # what enters at the far end
            loss = np.asarray(net.r)[:, None] * np.abs(J) ** 2
            return {"v_kv": np.abs(V), "angle_deg": np.degrees(np.angle(V)), "amps": 1000.0 * np.maximum(np.abs(near), np.abs(far)) / np.sqrt(3), "loss_mw": loss,
                    "to_grid": V[0] * np.conj(root), "charging_mvar": float((np.asarray(net.b) * kv * kv).sum()), "rounds": it + 1}
    raise ElectricalError("The load flow found no steady voltage: the power is more than these cables can carry at this voltage.")


# ---------- how often each load comes ----------

@dataclass
class Duration:
    """How a year is spread over the load of the farm, as a share of its rated power."""
    share: np.ndarray            # load levels, 0 to 1
    hours: np.ndarray            # hours a year at each
    source: str
    typed: str = ""              # the wind that somebody typed, or that a form came with: it belongs to no project, and the first line of a result says so
    short: str = ""              # what has to be said where the hours do not give the energy they stand for

    @property
    def capacity_factor(self) -> float:
        return float((self.share * self.hours).sum() / self.hours.sum())

    @property
    def loss_factor(self) -> float:
        """The mean of the square of the load: a loss at full load times this is the mean loss."""
        return float((self.share ** 2 * self.hours).sum() / self.hours.sum())


def from_hours(mw, rated_mw: float, levels: int = 101) -> Duration:
    """From an hourly output: each hour is shared between the two levels beside it, so energy is kept."""
    return from_shares(np.asarray(mw, dtype=float) / rated_mw, np.ones(np.size(mw)), f"hourly output ({np.size(mw):,} hours)", levels)


def from_shares(share, hours, source: str, levels: int = 101, year_h: float = 8760.0) -> Duration:
    """From the output as a share of the installed power, with the hours a year it stands for. The hours are brought to year_h: 8,760 for a
    file of hours, and 8,766, the average year of a P50, for a project's own output."""
    f, w = np.clip(np.asarray(share, dtype=float), 0.0, 1.0), np.asarray(hours, dtype=float)
    x = np.linspace(0, 1, levels)
    pos = f * (levels - 1)
    lo = np.minimum(pos.astype(int), levels - 2)
    h = np.zeros(levels)
    np.add.at(h, lo, w * (1 - (pos - lo)))
    np.add.at(h, lo + 1, w * (pos - lo))
    return Duration(x, h * year_h / w.sum(), source)


def from_weibull(scale: float, shape: float, *, cut_in: float = 3.0, rated: float = 12.0, cut_out: float = 25.0, levels: int = 101) -> Duration:
    """From a wind climate at hub height and a plain power curve that rises with the cube of the wind from cut-in to rated."""
    v = np.arange(0.0, 40.0, 0.02) + 0.01
    pdf = np.exp(-((v - 0.01) / scale) ** shape) - np.exp(-((v + 0.01) / scale) ** shape)
    p = np.where(v < cut_in, 0.0, np.where(v < rated, (v ** 3 - cut_in ** 3) / (rated ** 3 - cut_in ** 3), np.where(v < cut_out, 1.0, 0.0)))
    x = np.linspace(0, 1, levels)
    pos = p * (levels - 1)
    lo = np.minimum(pos.astype(int), levels - 2)
    h = np.zeros(levels)
    np.add.at(h, lo, pdf * (1 - (pos - lo)))
    np.add.at(h, lo + 1, pdf * (pos - lo))
    return Duration(x, h * 8760.0 / h.sum(), f"Weibull wind (A {scale:g} m/s, k {shape:g}) through a plain power curve",
                    f"a wind of A {scale:g} m/s and k {shape:g}")
