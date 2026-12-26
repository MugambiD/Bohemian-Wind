"""Two instruments that should agree: checks that set a cup against its twin at the same height, and a vane against the
other vane, as they would have run on the day.

The rules and the check on the ratio between heights want an hour without a break. Two kinds of fault slip through:
a cup that drops out for ten minutes now and again, and one that reads some per cent low for a day. A twin at the same
height sees the same wind, so it shows both:

- drop: one cup at a quarter or less of its twin, while the twin turns at 3 m/s or more. Known at the record itself;
- level: eight hours of the pair against its usual ratio for that wind direction, off by 6 % and by ten times its usual
  scatter;
- vanes: eight hours of the difference of two vanes against its usual value; and a vane that stands still while the
  other one turns.

What is usual comes from the past alone, looked at again every week. Of a pair the lower cup is named, because dirt, ice
and friction slow a cup; a twin that reads high gives the same picture. A fault that both twins share is not seen, and a
fault that was there from the first day is part of what is usual. Nothing is changed in the data: an alert is a reason to look.

The settings were chosen on public masts whose faults no person has confirmed yet, so they are Experimental.

  python -m bohemian_wind.ai.pair_checks <prepared masts> --labels labels.csv --out <folder>      beside today's checks
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .. import models as _models
from . import diagnostics as dg

SAME_HEIGHT = 1.0                   # m between two cups that count as twins
REFIT = 7 * 144                     # records between two looks at what is usual
WINDOW = 48                         # records: eight hours
HALF = 0.5                          # share of the window that must be there
DROP, DROP_WIND = 0.25, 3.0         # a cup at this share of its twin or less, while the twin reads this much
LEVEL_WIND = 4.0                    # m/s: below it the start and the friction of a cup show, not its level
LEAST_PAST = 1000                   # records of the past before a pair is judged
SECTORS = ((36, 150), (12, 150))    # the usual ratio by 10 degrees where the past holds 150 records, else by 30, else one for all
LEVEL, SCATTER = 0.06, 10.0         # how far off the usual ratio: 6 %, and ten times the usual scatter of eight hours
LEAST_WINDOWS = 300                 # windows of the past from which the usual scatter is taken
TURN, TURN_SCATTER = 20.0, 10.0     # degrees off the usual difference of two vanes, and ten times its usual scatter
STILL, STILL_OTHER = 0.05, 10.0     # degrees: a vane moved less than this for two hours, while the other's readings span more than that
STILL_RUN = 12
VANE_WIND = 3.0

SAYS = {"drop": "read a quarter or less of its twin", "level": "read low against its twin", "vane turned": "differs from the other vane by another angle than before",
        "vane still": "stood still while the other vane turned"}


def twins(heights: dict) -> list:
    """Pairs of cups at one height, the higher pairs first."""
    c = sorted(heights, key=lambda k: (-heights[k], str(k)))
    return [(a, b) for i, a in enumerate(c) for b in c[i + 1:] if abs(heights[a] - heights[b]) <= SAME_HEIGHT]


def one_direction(vanes: pd.DataFrame) -> pd.Series | None:
    """One wind direction for the sectors: the vane with the most records, its gaps filled from the others, turned to fit it."""
    if vanes is None or not len(vanes.columns) or not vanes.notna().any().any():
        return None
    order = sorted(vanes.columns, key=lambda c: -int(vanes[c].notna().sum()))
    out = vanes[order[0]].astype(float).copy()
    for c in order[1:]:
        d = np.radians(out - vanes[c])
        if d.notna().sum() < 100:
            continue
        turn = np.degrees(np.arctan2(np.sin(d).mean(), np.cos(d).mean()))
        out = out.combine_first((vanes[c] + turn) % 360.0)
    return out


def _rolling(x: np.ndarray, n: int = WINDOW) -> np.ndarray:
    c = np.concatenate([[0.0], np.cumsum(x, dtype=float)])
    a = np.maximum(np.arange(1, len(c)) - n, 0)
    return c[1:] - c[a]


def drops(df: pd.DataFrame, heights: dict) -> pd.DataFrame:
    """A cup at a quarter or less of its twin. It looks at one record, so it is of the day already."""
    out = {c: np.zeros(len(df), bool) for c in df.columns}
    for a, b in twins(heights):
        x, y = df[a].to_numpy(float), df[b].to_numpy(float)
        with np.errstate(invalid="ignore"):
            out[a] |= (y >= DROP_WIND) & (x <= DROP * y)
            out[b] |= (x >= DROP_WIND) & (y <= DROP * x)
    return pd.DataFrame(out, index=df.index)


def off_the_usual(x: np.ndarray, y: np.ndarray, wd: np.ndarray | None) -> np.ndarray:
    """The logarithm of x over y less what was usual for that wind direction before the week of the record. Blank in light wind."""
    n = len(x)
    ok = np.isfinite(x) & np.isfinite(y) & (np.fmax(x, y) >= LEVEL_WIND)
    r = np.where(ok, np.log(np.maximum(np.nan_to_num(x), 0.2) / np.maximum(np.nan_to_num(y), 0.2)), np.nan)
    good = ok & (np.fmin(x, y) >= 0.75 * LEVEL_WIND)                       # what is usual is learned from cups that both turn
    keys = []
    for m, least in SECTORS if wd is not None else ():
        k = np.where(np.isfinite(wd), np.round(np.nan_to_num(wd) / (360.0 / m)) % m, m).astype(int)
        keys.append((k, m, least))
    out = np.full(n, np.nan)
    for s in range(REFIT, n, REFIT):
        e, g = min(s + REFIT, n), good[:s]
        if g.sum() < LEAST_PAST:
            continue
        past = r[:s][g]
        usual = np.full(e - s, np.median(past))
        for k, m, least in reversed(keys):                                  # the wide sectors first, the narrow ones over them
            o = np.argsort(k[:s][g], kind="stable")
            ks, rs = k[:s][g][o], past[o]
            edge = np.searchsorted(ks, np.arange(m + 1))
            for j in np.unique(k[s:e]):
                if j < m and edge[j + 1] - edge[j] >= least:
                    usual[k[s:e] == j] = np.median(rs[edge[j]:edge[j + 1]])
        out[s:e] = r[s:e] - usual
    return out


def _beyond(d: np.ndarray, least: float, times: float) -> np.ndarray:
    """The limit for each record of a windowed series: at least so much, and so many times the usual scatter of its own past."""
    lim = np.full(len(d), np.inf)
    for s in range(2 * REFIT, len(d), REFIT):
        p = d[:s]
        p = p[np.isfinite(p)]
        if len(p) > LEAST_WINDOWS:
            lim[s:s + REFIT] = max(times * 1.4826 * float(np.median(np.abs(p - np.median(p)))), least)
    return lim


def level(df: pd.DataFrame, heights: dict, wd: pd.Series | None = None) -> pd.DataFrame:
    """Eight hours in which a cup reads low against its twin, by more than the pair ever wanders."""
    out = {c: np.zeros(len(df), bool) for c in df.columns}
    w = wd.reindex(df.index).to_numpy(float) if wd is not None else None
    for a, b in twins(heights):
        z = off_the_usual(df[a].to_numpy(float), df[b].to_numpy(float), w)
        have = np.isfinite(z)
        n = _rolling(have)
        d = np.where(n >= HALF * WINDOW, _rolling(np.where(have, np.clip(np.nan_to_num(z), -1.0, 1.0), 0.0)) / np.maximum(n, 1), np.nan)
        lim = _beyond(d, LEVEL, SCATTER)
        with np.errstate(invalid="ignore"):
            out[a] |= d < -lim
            out[b] |= d > lim
    return pd.DataFrame(out, index=df.index)


def vanes(dirs: pd.DataFrame, speed: pd.Series) -> dict:
    """{"vane turned": frame, "vane still": frame}. Of two vanes that part, both are named: which one turned cannot be told."""
    turned = {c: np.zeros(len(dirs), bool) for c in dirs.columns}
    still = {c: np.zeros(len(dirs), bool) for c in dirs.columns}
    wind = speed.reindex(dirs.index).to_numpy(float) >= VANE_WIND
    c = list(dirs.columns)
    v = {k: dirs[k].to_numpy(float) for k in c}
    for i, a in enumerate(c):
        for b in c[i + 1:]:
            ok = np.isfinite(v[a]) & np.isfinite(v[b]) & wind
            d = np.radians(np.where(ok, v[a] - v[b], 0.0))
            n = _rolling(ok)
            s8, c8 = _rolling(np.where(ok, np.sin(d), 0.0)), _rolling(np.where(ok, np.cos(d), 0.0))
            mean = np.where(n >= HALF * WINDOW, np.degrees(np.arctan2(s8, c8)), np.nan)
            off = np.full(len(d), np.nan)
            for s in range(REFIT, len(d), REFIT):
                p = ok[:s]
                if p.sum() < LEAST_PAST:
                    continue
                z = np.degrees(d[:s][p])
                mid = np.degrees(np.arctan2(np.sin(d[:s][p]).mean(), np.cos(d[:s][p]).mean()))
                mid += float(np.median((z - mid + 180.0) % 360.0 - 180.0))
                off[s:s + REFIT] = (mean[s:s + REFIT] - mid + 180.0) % 360.0 - 180.0
            with np.errstate(invalid="ignore"):
                far = np.abs(off) > _beyond(off, TURN, TURN_SCATTER)
            turned[a] |= far
            turned[b] |= far
    for a in c:
        x = v[a]
        same = np.r_[False, np.abs((np.diff(x) + 180.0) % 360.0 - 180.0) <= STILL]
        for b in c:
            if b == a:
                continue
            q = pd.Series(np.where(np.isfinite(v[b]), v[b], np.nan))
            step = np.r_[0.0, np.abs((np.diff(q.to_numpy()) + 180.0) % 360.0 - 180.0)]
            moved = _rolling(np.nan_to_num(step), STILL_RUN) >= STILL_OTHER
            run = _rolling(same & wind, STILL_RUN) >= STILL_RUN
            still[a] |= run & moved
    return {"vane turned": pd.DataFrame(turned, index=dirs.index), "vane still": pd.DataFrame(still, index=dirs.index)}


def lost_together(df: pd.DataFrame, least: int = dg.MIN_RUN) -> list:
    """Spells in which two sensors or more are blank at once while the logger still writes others: a cable, a connector or
    a card, rather than the sensors. [{"from", "to", "records", "sensors"}]"""
    blank = df.isna().to_numpy()
    some = (blank.sum(axis=1) >= 2) & (blank.sum(axis=1) < blank.shape[1])
    code = np.where(some, blank @ (1 << np.arange(blank.shape[1], dtype=np.int64)), 0)
    e = np.flatnonzero(np.diff(np.r_[0, code, 0]) != 0)
    out = []
    for a, b in zip(e[:-1], e[1:]):
        if code[a] and b - a >= least:
            out.append({"from": df.index[a], "to": df.index[b - 1], "records": int(b - a), "sensors": [c for i, c in enumerate(df.columns) if blank[a, i]]})
    return out


# ---------- beside today's checks ----------

def flags(df: pd.DataFrame, heights: dict, wd: pd.Series | None = None) -> dict:
    """{arm: boolean frame}: today's two checks, each new check, and today's with the new ones."""
    from . import comparison as cmp  # noqa: PLC0415
    today = dg.simple_rules(df) | dg.physical(df, heights, cmp.SHEAR[cmp.JUDGED])
    d, lv = drops(df, heights), level(df, heights, wd)
    return {TODAY: today, "drop": d, "level": lv, WITH_DROP: today | d, WITH: today | d | lv}


TODAY, WITH_DROP, WITH = "rules and physical", "today's and the drop", "today's and both pair checks"


def run(folder, labels, out, use=("confirmed",), roles=None, open_held_back: bool = False, log=print) -> dict:
    """The new checks beside today's on prepared masts, by the marks of the comparison."""
    from . import comparison as cmp, masts  # noqa: PLC0415
    lab = cmp.read_labels(labels)
    results, kept, single = [], [], []
    for f in sorted(p.parent for p in Path(folder).glob("*/mast.json")):
        try:
            masts.check_open(f.name, roles, open_held_back)
        except masts.HeldBack:
            kept.append(f.name)
            continue
        df, facts = masts.read(f)
        if not twins(facts["heights"]):
            single.append(f.name)
        r = cmp.one_mast(f.name, df, facts["heights"], lab, use, made=flags(df, facts["heights"], one_direction(masts.read_directions(f))))
        results.append(r)
        log(f"{f.name}: {r['mast_months']:.1f} mast-months, {len(r['events'])} events; caught " + ", ".join(f"{k} {sum(v is not None for v in x['hit'].values())}" for k, x in r["arms"].items()))
    if not results:
        raise ValueError("no prepared mast to compare")
    confirmed = tuple(use) == ("confirmed",)
    res = {"labels": {"file": Path(labels).name, "sha256": masts.sha256(labels), "used": list(use)}, "held_back_not_opened": kept, "without_twins": single, "summary": cmp.summary(results),
           "with_the_drop": cmp.verdict(results, confirmed, TODAY, WITH_DROP), "with_both": cmp.verdict(results, confirmed, TODAY, WITH), "by_chance": cmp.by_chance(results, TODAY, WITH),
           "settings": {k: globals()[k] for k in ("SAME_HEIGHT", "REFIT", "WINDOW", "DROP", "DROP_WIND", "LEVEL_WIND", "SECTORS", "LEVEL", "SCATTER", "LEAST_PAST", "LEAST_WINDOWS")}}
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "pair_checks.json").write_text(json.dumps(res, indent=1, default=str, ensure_ascii=False) + "\n", encoding="utf-8")
    s = res["summary"]
    lines = ["# Pair checks beside today's", "", "Screening aid, Experimental. The checks suggest, an engineer decides. Never for financing decisions.", "",
             f"{s['masts']} masts, {s['mast_months']:.0f} mast-months, {s['events']} events ({', '.join(use)} labels). A period without a label is not a healthy one.", "",
             "| Arm | Events caught | By chance | In time | Alerts without a label, a mast-month |", "|---|---|---|---|---|"]
    lines += [f"| {a} | {x['caught']} of {s['events']} | {x['caught_by_chance']:.1f} | {x['in_time']} | {x['no_label_a_month'] or 0:.2f} |" for a, x in s["arms"].items()]
    for title, v in (("With the drop", res["with_the_drop"]), ("With both", res["with_both"])):
        lines += ["", f"## {title}: {v['verdict']}", "", f"Gained {len(v['gained'])} events, lost {len(v['lost'])}, later than today {len(v['later'])}, caught too late {len(v['caught_too_late'])}. "
                  f"{v['more_alerts_without_label_a_month']:+.2f} alerts without a label a mast-month."]
    (out / "pair_checks.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return res


# ---------- planted faults in invented masts ----------

FAULTS = ("comes and goes: ten minutes at zero, now and again for two days", "dragging: 8 % low for three days", "dead for 20 hours", "vane turned by 25 degrees for five days", "vane stands still for a day")


def invented_mast(seed: int, days: int = 120) -> tuple:
    """(speeds, their heights, directions) of an invented mast with twin cups at two heights and two vanes."""
    rng = np.random.default_rng(seed + 500)
    base = dg.invented_mast(seed, days)
    n = len(base)
    df = pd.DataFrame({f"{c[3:]} {side}": np.round(base[c] * f * (1 + rng.normal(0, 0.008, n)), 2) for c in ("ws_100m", "ws_60m") for side, f in (("A", 1.0), ("B", 0.995))}, index=base.index)
    wd = np.empty(n)
    wd[0] = 90.0
    step = rng.normal(0, 4.0, n)
    for i in range(1, n):
        wd[i] = wd[i - 1] + 0.004 * (90.0 - wd[i - 1]) + step[i]
    dirs = pd.DataFrame({"vane high": np.round((wd + rng.normal(0, 1.5, n)) % 360.0, 1), "vane low": np.round((wd + 6.0 + rng.normal(0, 1.5, n)) % 360.0, 1)}, index=base.index)
    return df, {c: float(c.split("m")[0]) for c in df.columns}, dirs


def plant(df: pd.DataFrame, dirs: pd.DataFrame, seed: int) -> tuple:
    """Each kind of fault once. Returns (speeds, directions, events)."""
    rng = np.random.default_rng(seed + 1500)
    df, dirs, events, n = df.copy(), dirs.copy(), [], len(df)
    for k, (kind, length) in enumerate(zip(FAULTS, (288, 432, 120, 720, 144))):
        q = df if k < 3 else dirs
        c = q.columns[int(rng.integers(len(q.columns)))]
        a = int((0.30 + 0.13 * k) * n) + int(rng.integers(0, 144))
        x = q[c].to_numpy().copy()
        if k == 0:
            x[a + np.sort(rng.choice(length, 14, replace=False))] = 0.0
        elif k == 1:
            x[a:a + length] *= 0.92
        elif k == 2:
            x[a:a + length] = 0.0
        elif k == 3:
            x[a:a + length] = (x[a:a + length] + 25.0) % 360.0
        else:
            x[a:a + length] = x[a]
        q[c] = np.round(x, 2)
        events.append({"kind": kind, "sensor": c, "a": a, "b": a + length})
    return df, dirs, events


def experiment(seeds=range(201, 209)) -> dict:
    """Faults found and alerts beside every fault on invented masts, for today's checks, the learned one and the pair checks."""
    from . import comparison as cmp  # noqa: PLC0415
    arms = (TODAY, "learned", "pair checks")
    found, beside, months = {m: dict.fromkeys(FAULTS, 0) for m in arms}, dict.fromkeys(arms, 0), 0.0
    for seed in seeds:
        clean, h, d0 = invented_mast(seed)
        for df, dirs, events in ((*plant(clean, d0, seed),), (clean, d0, [])):
            months += len(df) / cmp.MONTH_RECORDS
            wd = one_direction(dirs)
            v = vanes(dirs, df.iloc[:, 0])
            none = pd.DataFrame(False, index=dirs.index, columns=dirs.columns)
            f = {TODAY: pd.concat([dg.simple_rules(df) | dg.physical(df, h, cmp.SHEAR[cmp.JUDGED]), none], axis=1), "learned": pd.concat([cmp.learned_from_the_past(df), none], axis=1),
                 "pair checks": pd.concat([drops(df, h) | level(df, h, wd), v["vane turned"] | v["vane still"]], axis=1)}
            for m, g in f.items():
                for c in g.columns:
                    for x in cmp.alerts(g[c]):
                        near = [e for e in events if any(df.index[e["a"]] <= t <= df.index[min(e["b"] + WINDOW, len(df) - 1)] for t in x["raised"])]
                        hit = [e for e in near if e["sensor"] == c and any(t <= df.index[e["b"] - 1] for t in x["raised"])]
                        for e in hit:
                            e.setdefault("by", set()).add(m)
                        beside[m] += not near
            for e in events:
                for m in e.get("by", ()):
                    found[m][e["kind"]] += 1
    return {"masts": len(list(seeds)), "faults": list(FAULTS), "found": found, "alerts_beside_a_month": {m: k / months for m, k in beside.items()}}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m bohemian_wind.ai.pair_checks", description="Checks on twin cups beside today's checks, on prepared masts with labels made by a person.")
    p.add_argument("masts", help="folder of prepared masts (python -m bohemian_wind.ai.masts)")
    p.add_argument("--labels", required=True, help="CSV of labelled events")
    p.add_argument("--out", required=True, help="folder for the comparison")
    p.add_argument("--candidates", action="store_true", help="count candidate labels too: exploratory, never a verdict")
    p.add_argument("--roles", help="CSV with the columns mast and role; held-back masts are left closed")
    p.add_argument("--open-held-back", action="store_true", help="for the person who keeps the test, once")
    a = p.parse_args(argv)
    from . import masts  # noqa: PLC0415
    res = run(a.masts, a.labels, a.out, ("confirmed", "candidate") if a.candidates else ("confirmed",), masts.read_roles(a.roles) if a.roles else None, a.open_held_back)
    print(f"With both pair checks: {res['with_both']['verdict']}. Written to {a.out}")
    return 0


_models.register(_models.Model(
    "pair_checks", "ai", "Pair checks: a cup against its twin, a vane against the other",
    "The ratio of two cups at one height and the difference of two vanes, against what was usual for them before that week (medians by wind direction).",
    "Ten-minute records of two cups at one height; wind direction; two vanes for the vane checks.",
    "A fault that both twins share, or that was there from the first day, is not seen. Of a pair the lower cup is named, which need not be the faulty one.",
    "Seconds.", "MIT (part of Bohemian Wind)", "bohemian_wind/ai/pair_checks.py", label="Experimental",
    evidence_ref="docs/methods/instrument-watch.md", evidence="Planted faults on invented masts (tests/test_pair_checks.py). Not yet tested on faults that an engineer confirmed.",
    default=False, bundled=True, version=lambda: "1"))


if __name__ == "__main__":
    sys.exit(main())
