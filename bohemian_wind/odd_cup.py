"""Which cup of a mast is the wrong one: two heights that disagree, and a third that tells which of them it is.

A ratio between two heights that no wind profile gives says that one of the two cups is wrong, and not which. Where the mast has
a third cup that turns at the same time, that one agrees with the healthy cup and not with the other. So the wrong one can be
named, and the healthy one left alone.

Two things rest on it. *Instrument watch* names one cup in place of two. *Gaps in the record* leaves out of its learning the
records in which a cup reads a small part of its neighbours: a cup that is iced up or worn still gives numbers, and a relation
learned from them is a relation to a fault.

And the check of the mast data (flag) leaves the same records out of the statistics, under a mark of its own that can be switched off.

Nothing is changed in the data. A cup that is named is a cup to look at.

[COMPLIANCE] A screening aid, Experimental. Not a calibration, and not for financing decisions.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

BEYOND = (-1.5, 2.5)                # shear exponents that no wind profile gives: the limits of Instrument watch
AGREE = (-0.6, 1.2)                 # and those between which two heights are taken to agree
TWIN_BEYOND, TWIN_AGREE = 4.0, 1.25  # at the same height: so many times apart, or nearer than this
SAME_HEIGHT = 1.0                   # m between two cups that count as one height
WIND = 3.0                          # m/s that one of the two reads at least
STORM = 6.0                         # m/s that one cup reads while the others say that there is little wind
NEAR = 0.5                          # m/s between twins that say the same in light wind
STRONG = 4.0                        # m/s for a whole spell: on calm nights two heights go their own ways
DAY = 144                           # records looked back on first: a cup that agreed with nobody all day is the likelier one now
RUN = 6                             # windy records in a row, an hour, before a spell is a spell
PART = 0.5                          # over a spell, a cup in doubt reads less than this share of its neighbours, or more than its inverse


def pair(x: np.ndarray, y: np.ndarray, hx: float, hy: float, wind: float = WIND) -> tuple:
    """(the records in which two cups cannot both be right, those in which they agree). Neither in light wind, or where one is blank."""
    ok = np.isfinite(x) & np.isfinite(y) & (np.fmax(np.nan_to_num(x), np.nan_to_num(y)) >= wind)
    lo, hi = (x, y) if hx <= hy else (y, x)
    r = np.where(ok, np.log(np.maximum(np.nan_to_num(hi), 0.1) / np.maximum(np.nan_to_num(lo), 0.1)), 0.0)
    if abs(hx - hy) <= SAME_HEIGHT:
        return ok & (np.abs(r) >= np.log(TWIN_BEYOND)), ok & (np.abs(r) <= np.log(TWIN_AGREE))
    k = np.log(max(hx, hy) / min(hx, hy))
    return ok & ((r < BEYOND[0] * k) | (r > BEYOND[1] * k)), ok & (r >= AGREE[0] * k) & (r <= AGREE[1] * k)


def support(v: dict, pairs: dict, wind: float = WIND) -> tuple:
    """(the others that read wind as each cup does, those that say as it does that there is little), record by record."""
    windy, calm = ({c: np.zeros(len(x)) for c, x in v.items()} for _ in range(2))
    for (a, b), (_, good) in pairs.items():
        x, y = np.nan_to_num(v[a]), np.nan_to_num(v[b])
        both, still = good & (np.minimum(x, y) >= WIND), np.isfinite(v[a]) & np.isfinite(v[b]) & (np.maximum(x, y) < wind)
        for c in (a, b):
            windy[c] += both
            calm[c] += still
    return windy, calm


def between(a: str, b: str, v: dict, windy: dict, calm: dict) -> tuple:
    """(a is the wrong one, b is, nothing tells), where the two cannot both be right. The cups that read wind decide first. Where they do
    not, those that say there is little can speak against the higher reading, a storm in a calm, and never against the lower one:
    two dead cups agree with each other too."""
    x, y = np.nan_to_num(v[a]), np.nan_to_num(v[b])
    even = windy[a] == windy[b]
    first = (windy[a] < windy[b]) | (even & (x > np.maximum(y, STORM)) & (calm[a] < calm[b]))
    second = (windy[b] < windy[a]) | (even & (y > np.maximum(x, STORM)) & (calm[b] < calm[a]))
    return first, second, ~first & ~second


def judge(df: pd.DataFrame, heights: dict, wind: float = WIND) -> tuple:
    """(named, either, well): boolean frames like df. named: the cup that the others speak against. either: both cups of a pair that
    disagrees while no other cup tells which is wrong. well: the cup agrees with another one and nothing speaks against it."""
    cols, n = list(df.columns), len(df)
    v = {c: df[c].to_numpy(float) for c in cols}
    pairs = {(a, b): pair(v[a], v[b], heights[a], heights[b], wind) for i, a in enumerate(cols) for b in cols[i + 1:]}
    (windy, calm), seen = support(v, pairs, wind), {c: np.zeros(n, bool) for c in cols}
    for (a, b), (_, good) in pairs.items():
        seen[a] |= good
        seen[b] |= good
    named, either = ({c: np.zeros(n, bool) for c in cols} for _ in range(2))
    for (a, b), (bad, _) in pairs.items():
        first, second, open_ = between(a, b, v, windy, calm)
        named[a] |= bad & first
        named[b] |= bad & second
        either[a] |= bad & open_
        either[b] |= bad & open_
    either = {c: either[c] & ~named[c] for c in cols}
    well = {c: seen[c] & ~named[c] & ~either[c] for c in cols}
    return tuple(pd.DataFrame(x, index=df.index, columns=cols) for x in (named, either, well))


def doubtful(df: pd.DataFrame, heights: dict, run: int = RUN) -> pd.DataFrame:
    """The spells in which a cup is not to be believed beside its neighbours: named by a third cup, or the lower one where only two turn, in
    every windy record for an hour of them or more, and in all of them together less than half of what the others read, or more than double.
    The light winds between belong to the spell. A single record is let pass: a gust front may reach one height before the other. So is a
    night on which the wind at 40 m is stronger than at 80: such nights are weather, and both cups at 80 m then say the same."""
    named, either, well = judge(df, heights, STRONG)
    out, two = {}, df.notna().sum(axis=1).to_numpy() == 2
    for c in df.columns:
        x = df[c].to_numpy(float)
        rest = df.drop(columns=c)
        bad = named[c].to_numpy() | (either[c].to_numpy() & two & (np.nan_to_num(x) < np.nan_to_num(rest.max(axis=1).to_numpy(float))))
        beside = rest.where(well.drop(columns=c)).median(axis=1).fillna(rest.median(axis=1)).to_numpy(float)
        twins = [rest[o].to_numpy(float) for o in rest if abs(heights[c] - heights[o]) <= SAME_HEIGHT]
        same = [np.abs(np.nan_to_num(x - y, nan=np.inf)) <= np.maximum((TWIN_AGREE - 1) * np.nan_to_num(np.fmax(x, y)), NEAR) for y in twins]
        out[c] = _spells(bad, well[c].to_numpy(), x, beside, np.any(same, axis=0) if same else np.zeros(len(x), bool), run) & np.isfinite(x)
    return pd.DataFrame(out, index=df.index)


def _spells(bad: np.ndarray, well: np.ndarray, x: np.ndarray, beside: np.ndarray, twin: np.ndarray, run: int = RUN) -> np.ndarray:
    """From the last record in which the cup was well to the next one, where so many (run) bad records or more lie between with none that was well,
    the cup read far from its neighbours in them (PART), and no twin at its own height read the same."""
    out = np.zeros(len(bad), bool)
    told = np.flatnonzero(bad | well)
    if not len(told):
        return out
    b = bad[told]
    e = np.flatnonzero(np.diff(np.r_[0, b.astype(np.int8), 0]))
    for i, j in zip(e[::2], e[1::2]):
        k = told[i:j]
        if j - i >= run and twin[k].mean() < 0.5 and not PART * beside[k].sum() <= x[k].sum() <= beside[k].sum() / PART:
            out[(told[i - 1] + 1 if i else 0):(told[j] if j < len(told) else len(bad))] = True
    return out


def spells(flag: pd.Series, apart: int = 144) -> list:
    """[(from, to, records)] of the flagged records, those less than a day apart taken together."""
    k = np.flatnonzero(flag.to_numpy())
    if not len(k):
        return []
    cut = np.flatnonzero(np.diff(k) > apart)
    return [(flag.index[a[0]], flag.index[a[-1]], len(a)) for a in np.split(k, cut + 1)]


# ---------- in the check of the mast data ----------

FLAG = "other_heights"
COLUMNS = ("sensor", "from", "to", "records", "reading_ms", "others_ms", "mean_without_ms", "mean_with_ms", "left_out")


def flag(data: pd.DataFrame, sensors: list, qcr: dict, on: bool = True) -> pd.DataFrame:
    """Leave out the spells in which a cup does not fit the other heights: flag FLAG of qc.run_qc's result, after every other check, on the records
    those let through. Returns one row a cup. on=False: the rows are the same, and the records stay in use. A LiDAR is left alone: one
    instrument reads all its heights, and has no cup that freezes."""
    cups = [s for s in sensors if s.kind == "wind_speed" and s.height and s.avg_col in data and s.label in qcr["valid"]]
    if len({s.height for s in cups}) < 2 or any(s.cols.get("Avail") for s in cups):
        return pd.DataFrame(columns=COLUMNS)
    df = pd.DataFrame({s.label: pd.to_numeric(data[s.avg_col], errors="coerce").where(qcr["valid"][s.label]) for s in cups})
    doubt = doubtful(df, {s.label: float(s.height) for s in cups}, max(RUN, int(np.ceil(3600.0 / float(qcr["time"].get("interval_s") or 600.0)))))
    good, rows = df.mask(doubt), []
    for c in df.columns:
        d = doubt[c]
        if not d.any():
            continue
        k = np.flatnonzero(d.to_numpy())
        rows.append({"sensor": c, "from": d.index[k[0]], "to": d.index[k[-1]], "records": len(k), "reading_ms": float(df[c][d].median()),
                     "others_ms": float(good.drop(columns=c)[d].median(axis=1).median()), "mean_without_ms": float(good[c].mean()), "mean_with_ms": float(df[c].mean()), "left_out": bool(on)})
        if on:
            qcr["flags"][c][FLAG] = d.copy()
            qcr["valid"][c] = qcr["valid"][c] & ~d
    return pd.DataFrame(rows, columns=COLUMNS)


def told(rows: pd.DataFrame) -> list:
    """One sentence a cup, for the findings of a run."""
    out = []
    for r in rows.to_dict("records"):
        n, one = r["records"], r["records"] == 1
        out.append(f"{r['sensor']}: {n:,} record{'' if one else 's'} between {r['from']:%d %b %Y} and {r['to']:%d %b %Y} do{'es' if one else ''} not fit the other heights: {r['reading_ms']:.1f} m/s where they read "
                   f"{r['others_ms']:.1f}. " + (f"Left out. The mean of this cup is {r['mean_without_ms']:.2f} m/s without them and {r['mean_with_ms']:.2f} with them. To use them, switch off the check against the other heights."
                                                 if r["left_out"] else f"They are used, because the check against the other heights is switched off. The mean of this cup is {r['mean_with_ms']:.2f} m/s with them and {r['mean_without_ms']:.2f} without them."))
    return out


# ---------- as a daily check would have seen it ----------

def on_the_day(df: pd.DataFrame, heights: dict, runs) -> tuple:
    """(named, either): runs is a function of a boolean array that keeps what holds for long enough. Of two heights that no wind profile lets
    stand together, the one that found less than half as much agreement as the other over the day up to that record. Where the day does not
    tell, as at the start of a fault, the one that the others spoke against in the last hour. Both, where neither tells. Nothing later than a record is used for it. Cups at one height are not compared here: they have checks of their own."""
    cols, n = list(df.columns), len(df)
    v = {c: df[c].to_numpy(float) for c in cols}
    pairs = {(a, b): pair(v[a], v[b], heights[a], heights[b]) for i, a in enumerate(cols) for b in cols[i + 1:]}
    votes, calm = support(v, pairs)
    windy, calm, day = {c: _last(x, RUN) for c, x in votes.items()}, {c: _last(x, RUN) for c, x in calm.items()}, {c: _last(x, DAY) for c, x in votes.items()}
    named, either = ({c: np.zeros(n, bool) for c in cols} for _ in range(2))
    for a, b in pairs:
        if abs(heights[a] - heights[b]) <= SAME_HEIGHT:
            continue
        bad = runs(a, b)
        first, second, open_ = between(a, b, v, windy, calm)
        lone, other = 2 * day[a] < day[b], 2 * day[b] < day[a]
        first, second = lone | (first & ~other), other | (second & ~lone)
        open_ = ~first & ~second
        named[a] |= bad & first
        named[b] |= bad & second
        either[a] |= bad & open_
        either[b] |= bad & open_
    return tuple(pd.DataFrame(x, index=df.index, columns=cols) for x in (named, {c: either[c] & ~named[c] for c in cols}))


def _last(x: np.ndarray, records: int) -> np.ndarray:
    c = np.concatenate([[0.0], np.cumsum(x, dtype=float)])
    return c[1:] - c[np.maximum(np.arange(1, len(c)) - records, 0)]


def silences(df: pd.DataFrame, least: int = 144) -> list:
    """The sensors that gave no record for a day or longer while another one of the mast did: [{"sensor", "raised", "from", "to", "records"}].
    A day is counted in records that others wrote, so a mast that is silent as a whole raises nothing."""
    there, out = df.notna(), []
    for c in df.columns:
        k = np.flatnonzero(there.drop(columns=c).any(axis=1).to_numpy())
        if not len(k):
            continue
        e = np.flatnonzero(np.diff(np.r_[0, (~there[c].to_numpy()[k]).astype(np.int8), 0]))
        out += [{"sensor": c, "raised": df.index[k[a + least - 1]], "from": df.index[k[a]], "to": df.index[k[b - 1]], "records": int(b - a)} for a, b in zip(e[::2], e[1::2]) if b - a >= least]
    return out
