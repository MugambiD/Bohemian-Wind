"""Instrument checks side by side on measured masts: which faults each one warns of, how soon, and how often it calls
for nothing.

Four arms see the same records over the same time: the rules, the physical check, the learned check, and all of them
together. An alert may use only what was on record at its own time, so the learned relation is fitted again as the
record grows, each time from the past alone. The faults come from a file of labels that a person made without looking
at any arm. The answer is "improved", "no change", "worse" or "not enough evidence", by marks set before the test.

A period without a label is not a healthy one. Alerts there are listed for an engineer to look at.

  python -m bohemian_wind.ai.comparison <prepared masts> --labels labels.csv --out <folder>

labels.csv: mast, sensor, start, end, kind, status, confirmed_by, confirmed_on, source, note. The status is confirmed
(then a name and a date are needed), candidate, uncertain or rejected. Only confirmed events give a verdict.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .. import __version__
from . import diagnostics as dg
from . import masts

SUDDEN = ("dead", "stuck", "frozen", "jump", "wrong scale", "comes and goes", "dragging")
SLOW = ("drift",)
STATUS = ("confirmed", "candidate", "uncertain", "rejected")
ARMS = ("rules", "physical", "learned", "rules and physical", "all together")
TODAY, WITH = "rules and physical", "all together"       # what is there today, and with the learned check added

# The rules and the learned check run as they stand in the program's tool. The physical check runs with two pairs of shear exponents: the
# tool's own, and a wider pair set on the development masts before any held-back mast was opened, by one rule: the widest catch with at
# most half an alert without a label a mast-month. The wider pair is judged, the tool's own is shown beside it. How many events each arm
# would catch by chance stands in the table, because a check that nearly always speaks also "catches" everything.
JUDGED, PROGRAM = "set on development masts", "as in the program"
SHEAR = {JUDGED: (-1.5, 2.5), PROGRAM: dg.SHEAR}

DAY = pd.Timedelta("1D")
STEP = pd.Timedelta("10min")
MONTH_RECORDS = 144 * 365.25 / 12
WARM_UP = pd.Timedelta("28D")          # the same for every arm: the learned relation needs weeks of wind to stand on
REFIT = 7 * 144                        # records between two fits of the learned relation
# The marks. They were set before any held-back mast was opened, and a result never changes them.
MARKS = {"sudden_days": 1.0, "drift_days": 14.0, "before_days": 1.0, "drift_before_days": 14.0, "same_alert_h": 24.0,
         "more_false_a_month": 0.25, "mast_months": 100.0, "events_of_a_kind": 10, "masts_of_a_kind": 5, "events": 30, "masts": 8,
         "more_events": 5}


# ---------- the arms ----------

def learned_from_the_past(df: pd.DataFrame, refit: int = REFIT) -> pd.DataFrame:
    """The learned check as it would have run on the day: the same relation and the same vote as diagnostics.learned, but
    every record is judged by a relation fitted on earlier records only."""
    cols = list(df.columns)
    v = {c: df[c].to_numpy(dtype=float) for c in cols}
    n = len(df)
    out = {c: np.zeros(n, bool) for c in cols}
    for a in range(refit, n, refit):
        b = min(a + refit, n)
        for c in cols:
            votes, pairs = np.zeros(b - a, int), 0
            for o in cols:
                if o == c:
                    continue
                fit = dg._fit(v[o][:a], v[c][:a])
                if fit is None:
                    continue
                slope, icpt, sigma = fit
                x, y = v[o][a:b], v[c][a:b]
                off = np.abs(y - (slope * x + icpt)) > dg.K_SIGMA * sigma
                off &= np.isfinite(x) & np.isfinite(y) & ((x >= dg.MIN_SPEED) | (y >= dg.MIN_SPEED))
                votes += off
                pairs += 1
            if pairs:
                need = max(1, int(np.ceil(pairs / 2.0 + 0.01))) if pairs > 1 else 1
                out[c][a:b] = votes >= need
    return pd.DataFrame({c: dg._runs(out[c], dg.MIN_RUN) for c in cols}, index=df.index)


def flags(df: pd.DataFrame, heights: dict, refit: int = REFIT, setting: str = JUDGED, learned: pd.DataFrame | None = None) -> dict:
    """{arm: boolean frame}. The rules and the physical check look at the last hour only, so they are of the day already."""
    f = {"rules": dg.simple_rules(df), "physical": dg.physical(df, heights, SHEAR[setting]), "learned": learned_from_the_past(df, refit) if learned is None else learned}
    f[TODAY] = f["rules"] | f["physical"]
    f[WITH] = f[TODAY] | f["learned"]
    return f


def raised(flag: np.ndarray) -> list:
    """[(record at which the alert exists, first record, last record)] of each flagged stretch. A run is known once it is
    MIN_RUN records long; a reading that is out of range by itself is known at once."""
    e = np.flatnonzero(np.diff(np.r_[0, np.asarray(flag, bool).astype(np.int8), 0]))
    return [(a + min(dg.MIN_RUN, b - a) - 1, a, b - 1) for a, b in zip(e[::2], e[1::2])]


def alerts(flag: pd.Series) -> list:
    """Alerts of one sensor: stretches less than a day apart are one alert. Each keeps the times at which it was raised."""
    t = flag.index
    out = []
    for r, a, b in raised(flag.to_numpy()):
        if out and t[r] - out[-1]["to"] < pd.Timedelta(hours=MARKS["same_alert_h"]):
            out[-1]["to"] = t[b]
            out[-1]["raised"].append(t[r])
            out[-1]["records"] += b - a + 1
        else:
            out.append({"from": t[a], "to": t[b], "raised": [t[r]], "records": b - a + 1})
    return out


# ---------- the labels ----------

def read_labels(path) -> list:
    out = []
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for i, row in enumerate(csv.DictReader(fh), start=2):
            r = {k: (v or "").strip() for k, v in row.items() if k}
            status, kind = r.get("status", "").lower(), r.get("kind", "").lower()
            if status not in STATUS:
                raise ValueError(f"line {i}: status '{status}' is not one of {', '.join(STATUS)}")
            if status == "confirmed" and not (r.get("confirmed_by") and r.get("confirmed_on")):
                raise ValueError(f"line {i}: a confirmed label needs the name of who confirmed it and the date")
            if status in ("confirmed", "candidate") and kind not in SUDDEN + SLOW:
                raise ValueError(f"line {i}: kind '{kind}' is not one of {', '.join(SUDDEN + SLOW)}")
            a, b = pd.Timestamp(r["start"]), pd.Timestamp(r["end"])
            if not a <= b:
                raise ValueError(f"line {i}: the label ends before it starts")
            out.append({**r, "status": status, "kind": kind, "start": a, "end": b, "line": i})
    return out


def _window(e: dict) -> tuple:
    before = MARKS["drift_before_days"] if e["kind"] in SLOW else MARKS["before_days"]
    return e["start"] - before * DAY, e["end"]


def score(arm_alerts: dict, events: list, unsure: list) -> tuple:
    """One mast and one arm: ({event line: days from the labelled start to the alert, or None}, the alerts with what each
    one is: 'event', 'other sensor of an event', 'unsure period' or 'no label')."""
    hit, said = {e["line"]: None for e in events}, []
    for sensor, al in arm_alerts.items():
        for x in al:
            what = "no label"
            for e in events + unsure:
                a, b = _window(e)
                here = [t for t in x["raised"] if a <= t <= b]
                if not here:
                    continue
                if e in unsure:
                    if e["sensor"] != sensor:
                        continue
                    what = "unsure period" if what == "no label" else what
                elif e["sensor"] == sensor:
                    what = "event"
                    d = (here[0] - e["start"]) / DAY
                    hit[e["line"]] = d if hit[e["line"]] is None else min(d, hit[e["line"]])
                elif what != "event":
                    what = "other sensor of an event"
            said.append({"sensor": sensor, **x, "what": what})
    return hit, said


def chance(arm_alerts: dict, events: list, start, end, draws: int = 200, seed: int = 1) -> float:
    """How many of the events an arm would have caught had they fallen at any other time: the same sensors and lengths, placed at random."""
    rng = np.random.default_rng(seed)
    total = 0.0
    for e in events:
        t = np.sort(np.array([x.value for al in [arm_alerts.get(e["sensor"], [])] for a in al for x in a["raised"]], dtype=np.int64))
        a, b = _window(e)
        room = max((end - start - (b - a)).value, 1)
        at = start.value + (rng.random(draws) * room).astype(np.int64)
        total += float((np.searchsorted(t, at + (b - a).value, side="right") > np.searchsorted(t, at, side="left")).mean()) if len(t) else 0.0
    return total


def one_mast(name: str, df: pd.DataFrame, heights: dict, labels: list, use=("confirmed",), refit: int = REFIT, setting: str = JUDGED, learned: pd.DataFrame | None = None,
             made: dict | None = None) -> dict:
    """Every arm on one mast, over the time that all arms can judge. made: {arm: flags} of other checks, in place of the four arms."""
    start = df.index[0] + WARM_UP
    mine = [e for e in labels if masts._key(e["mast"]) == masts._key(name)]
    for e in mine:
        if e["status"] in ("confirmed", "candidate") and e["sensor"] not in df.columns:
            raise ValueError(f"line {e['line']}: {name} has no sensor {e['sensor']} (it has {', '.join(df.columns)})")
    events = [e for e in mine if e["status"] in use]
    early = [e for e in events if e["start"] < start]
    events = [e for e in events if e["start"] >= start]
    unsure = [e for e in mine if e["status"] == "uncertain" or (e["status"] == "candidate" and "candidate" not in use)] + early
    f = made or flags(df, heights, refit, setting, learned)
    live = df.index >= start
    two = (df.notna().sum(axis=1) >= 2).to_numpy() & live
    res = {"mast": name, "mast_months": float(two.sum() / MONTH_RECORDS), "events": events, "early": early,
           "anemometers": len(df.columns), "missing_share": {c: float(df[c][live].isna().mean()) for c in df.columns}, "arms": {}}
    for arm in f if made else ARMS:
        al = {c: [x for x in alerts(f[arm][c]) if x["to"] >= start] for c in df.columns}
        for c in al:
            for x in al[c]:
                x["raised"] = [t for t in x["raised"] if t >= start]
            al[c] = [x for x in al[c] if x["raised"]]
        hit, said = score(al, events, unsure)
        inside = np.zeros((len(df), len(df.columns)), bool)
        for e in events + unsure:                        # an event explains the whole mast, an unsure period only its own sensor
            a, b = _window(e)
            on = (df.index >= a) & (df.index <= b)
            inside[np.ix_(on, [True] * len(df.columns) if e in events else [c == e["sensor"] for c in df.columns])] = True
        out = f[arm].to_numpy() & ~inside & live[:, None]
        res["arms"][arm] = {"hit": hit, "alerts": said, "hours_outside": float(out.any(axis=1).sum() / 6.0), "by_chance": chance(al, events, start, df.index[-1])}
    return res


# ---------- the comparison ----------

def _in_time(e: dict, d) -> bool:
    return d is not None and d <= (MARKS["drift_days"] if e["kind"] in SLOW else MARKS["sudden_days"])


def summary(results: list) -> dict:
    """Counts of every arm over all masts, and by kind of fault."""
    months = sum(r["mast_months"] for r in results)
    arms = tuple(results[0]["arms"]) if results else ARMS
    out = {"masts": len(results), "mast_months": months, "events": sum(len(r["events"]) for r in results),
           "events_too_early": sum(len(r["early"]) for r in results), "arms": {}, "kinds": {}}
    for arm in arms:
        ev = [(r, e, r["arms"][arm]["hit"][e["line"]]) for r in results for e in r["events"]]
        what = [x["what"] for r in results for x in r["arms"][arm]["alerts"]]
        days = [d for _, _, d in ev if d is not None]
        out["arms"][arm] = {
            "caught": sum(d is not None for _, _, d in ev), "in_time": sum(_in_time(e, d) for _, e, d in ev),
            "median_delay_days": float(np.median(days)) if days else None,
            "alerts": len(what), "no_label": what.count("no label"), "other_sensor": what.count("other sensor of an event"),
            "unsure": what.count("unsure period"), "caught_by_chance": sum(r["arms"][arm]["by_chance"] for r in results),
            "no_label_a_month": what.count("no label") / months if months else None,
            "hours_outside_a_month": sum(r["arms"][arm]["hours_outside"] for r in results) / months if months else None}
        for _, e, d in ev:
            k = out["kinds"].setdefault(e["kind"], {"events": 0, "masts": set(), **{a: 0 for a in arms}})
            k[arm] += int(d is not None)
    for r in results:
        for e in r["events"]:
            out["kinds"][e["kind"]]["events"] += 1
            out["kinds"][e["kind"]]["masts"].add(r["mast"])
    for k in out["kinds"].values():
        k["masts"] = len(k["masts"])
    return out


def verdict(results: list, confirmed: bool, base: str = TODAY, arm: str = WITH) -> dict:
    """The marks, one by one, for an arm against what is there today. Without confirmed labels, or short of the evidence,
    the word is 'not enough evidence' whatever the counts say."""
    s = summary(results)
    pairs = [(e, r["arms"][base]["hit"][e["line"]], r["arms"][arm]["hit"][e["line"]], r["mast"]) for r in results for e in r["events"]]
    gained = [(m, e["line"]) for e, a, b, m in pairs if a is None and b is not None]
    lost = [(m, e["line"]) for e, a, b, m in pairs if a is not None and b is None]
    later = [(m, e["line"]) for e, a, b, m in pairs if e["kind"] in SUDDEN and a is not None and b is not None and b > a + 1e-9]
    late = [(m, e["line"]) for e, a, b, m in pairs if b is not None and not _in_time(e, b)]
    in_time = [x for x in gained if x not in late]
    more = (s["arms"][arm]["no_label_a_month"] or 0.0) - (s["arms"][base]["no_label_a_month"] or 0.0)
    with_events = len({m for _, _, _, m in pairs})
    kinds = {k: v["events"] >= MARKS["events_of_a_kind"] and v["masts"] >= MARKS["masts_of_a_kind"] for k, v in s["kinds"].items()}
    evidence = {"labels confirmed by a person": confirmed, "mast-months": s["mast_months"] >= MARKS["mast_months"],
                "events": s["events"] >= MARKS["events"], "masts with events": with_events >= MARKS["masts"], "a kind of fault with enough events": any(kinds.values())}
    marks = {"none lost": not lost, "no sudden fault later than today": not later, "every event gained was caught in time": len(in_time) == len(gained),
             "false alerts": more <= MARKS["more_false_a_month"] + 1e-9}
    if not all(evidence.values()):
        word = "not enough evidence"
    elif lost or not marks["false alerts"] or later:
        word = "worse"
    elif len(in_time) >= MARKS["more_events"]:
        word = "improved"
    else:
        word = "no change"
    return {"arm": arm, "against": base, "verdict": word, "gained": gained, "lost": lost, "later": later, "caught_too_late": late, "more_alerts_without_label_a_month": more,
            "marks_kept": marks, "evidence": evidence, "kinds_with_enough_events": sorted(k for k, ok in kinds.items() if ok)}


def by_chance(results: list, base: str = TODAY, arm: str = WITH, draws: int = 2000, seed: int = 1) -> dict:
    """The difference between two arms when whole masts are drawn again: the 95 % range of the events gained and of the
    alerts without a label added in a month."""
    rng = np.random.default_rng(seed)
    g = np.array([sum((r["arms"][arm]["hit"][e["line"]] is not None) - (r["arms"][base]["hit"][e["line"]] is not None) for e in r["events"]) for r in results], float)
    n = np.array([sum(x["what"] == "no label" for x in r["arms"][arm]["alerts"]) - sum(x["what"] == "no label" for x in r["arms"][base]["alerts"]) for r in results], float)
    m = np.array([r["mast_months"] for r in results])
    pick = rng.integers(0, len(results), (draws, len(results)))
    return {"events_gained": [float(x) for x in np.percentile(g[pick].sum(axis=1), (2.5, 97.5))],
            "alerts_added_a_month": [float(x) for x in np.percentile(n[pick].sum(axis=1) / np.maximum(m[pick].sum(axis=1), 1e-9), (2.5, 97.5))]}


def run(folder, labels, out, use=("confirmed",), roles=None, open_held_back: bool = False, refit: int = REFIT, log=print) -> dict:
    """Compare on every prepared mast in a folder and write the comparison, event by event and alert by alert."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    lab = read_labels(labels)
    folders = sorted(p.parent for p in Path(folder).glob("*/mast.json"))
    results, manifest, kept, beside = [], [], [], []
    for f in folders:
        try:
            masts.check_open(f.name, roles, open_held_back)
        except masts.HeldBack:
            kept.append(f.name)
            continue
        df, facts = masts.read(f)
        manifest.append({"mast": f.name, "role": masts.role_of(f.name, roles), "from": facts["from"], "to": facts["to"], "records_sha256": facts["records_sha256"],
                         "sources": facts.get("sources", {})})
        seen = learned_from_the_past(df, refit)
        r = one_mast(f.name, df, facts["heights"], lab, use, refit, JUDGED, seen)
        results.append(r)
        beside.append(one_mast(f.name, df, facts["heights"], lab, use, refit, PROGRAM, seen))
        a = r["arms"]
        log(f"{f.name}: {r['mast_months']:.1f} mast-months, {len(r['events'])} events; caught " + ", ".join(f"{k} {sum(v is not None for v in a[k]['hit'].values())}" for k in ARMS))
    if not results:
        raise ValueError("no prepared mast to compare")
    known = {masts._key(r["mast"]) for r in results} | {masts._key(k) for k in kept}
    unknown = sorted({e["mast"] for e in lab if masts._key(e["mast"]) not in known})
    confirmed = tuple(use) == ("confirmed",)
    res = {"version": __version__, "labels": {"file": Path(labels).name, "sha256": masts.sha256(labels), "used": list(use), "of_masts_not_here": unknown},
           "settings": {"marks": MARKS, "warm_up_days": WARM_UP / DAY, "refit_records": refit, "min_run": dg.MIN_RUN, "k_sigma": dg.K_SIGMA, "min_speed": dg.MIN_SPEED, "min_records": dg.MIN_RECORDS, "shear": SHEAR, "judged": JUDGED},
           "manifest": manifest, "held_back_not_opened": kept, "summary": summary(results), "added": verdict(results, confirmed),
           "alone": verdict(results, confirmed, arm="learned"), "by_chance": by_chance(results),
           "as_in_the_program": {"summary": summary(beside), "added": verdict(beside, confirmed)}}
    _write(out, results, res)
    return res


def _f(v, d=1) -> str:
    return "–" if v is None else f"{v:.{d}f}"


def _write(out: Path, results: list, res: dict) -> None:
    ev, al = [], []
    for r in results:
        for e in r["events"]:
            ev.append([r["mast"], e["sensor"], e["kind"], e["start"], e["end"], e["status"], *(_f(r["arms"][a]["hit"][e["line"]], 2) for a in ARMS)])
        for a in ARMS:
            al += [[r["mast"], a, x["sensor"], x["raised"][0], x["from"], x["to"], x["records"], x["what"]] for x in r["arms"][a]["alerts"]]
    for name, head, rows in (("events.csv", ["mast", "sensor", "kind", "start", "end", "status", *(f"{a}: days to the alert" for a in ARMS)], ev),
                             ("alerts.csv", ["mast", "arm", "sensor", "raised", "from", "to", "records", "what"], al)):
        with open(out / name, "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(head)
            w.writerows(rows)
    (out / "comparison.json").write_text(json.dumps(res, indent=1, default=str, ensure_ascii=False) + "\n", encoding="utf-8")
    s, v = res["summary"], res["added"]
    lines = ["# Instrument checks side by side", "", "Screening aid, Experimental. The checks suggest, an engineer decides. Never for financing decisions.", "",
             f"{s['masts']} masts, {s['mast_months']:.0f} mast-months, {s['events']} events ({', '.join(res['labels']['used'])} labels). A period without a label is not a healthy one.", "",
             "| Arm | Events caught | Would be caught by chance | In time | Median days to the alert | Alerts without a label, a mast-month | Hours under such alerts, a mast-month | Alerts on another sensor of an event |", "|---|---|---|---|---|---|---|---|"]
    old = res["as_in_the_program"]["summary"]
    for a, x in [(a, s["arms"][a]) for a in ARMS] + [(f"{a}, with the shear limits of the program's tool", old["arms"][a]) for a in ("physical", TODAY)]:
        lines.append(f"| {a} | {x['caught']} of {s['events']} | {_f(x['caught_by_chance'])} | {x['in_time']} | {_f(x['median_delay_days'], 2)} | {_f(x['no_label_a_month'], 2)} | {_f(x['hours_outside_a_month'], 1)} | {x['other_sensor']} |")
    lines += ["", "| Kind of fault | Events | Masts | " + " | ".join(ARMS) + " |", "|---|---|---|" + "---|" * len(ARMS)]
    lines += [f"| {k} | {x['events']} | {x['masts']} | " + " | ".join(str(x[a]) for a in ARMS) + " |" for k, x in sorted(s["kinds"].items())]
    for title, v in (("The learned check added to today's checks", res["added"]), ("The learned check alone against today's checks", res["alone"])):
        lines += ["", f"## {title}: {v['verdict']}", "", f"Gained {len(v['gained'])} events, lost {len(v['lost'])}, later than today {len(v['later'])}, caught too late {len(v['caught_too_late'])}. "
                  f"{v['more_alerts_without_label_a_month']:+.2f} alerts without a label a mast-month.", "",
                  *(f"- {'kept' if ok else 'missed'}: {k}" for k, ok in v["marks_kept"].items()), *(f"- {'enough' if ok else 'not enough'}: {k}" for k, ok in v["evidence"].items())]
    c = res["by_chance"]
    lines += ["", f"Drawing the masts again (95 of 100 draws): events gained {c['events_gained'][0]:.0f} to {c['events_gained'][1]:.0f}, alerts added {c['alerts_added_a_month'][0]:.2f} to {c['alerts_added_a_month'][1]:.2f} a mast-month.", ""]
    (out / "comparison.md").write_text("\n".join(lines), encoding="utf-8")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m bohemian_wind.ai.comparison", description="Instrument checks side by side on measured masts, against labels made by a person.")
    p.add_argument("masts", help="folder of prepared masts (python -m bohemian_wind.ai.masts)")
    p.add_argument("--labels", required=True, help="CSV of labelled events")
    p.add_argument("--out", required=True, help="folder for the comparison")
    p.add_argument("--candidates", action="store_true", help="count candidate labels too: exploratory, never a verdict")
    p.add_argument("--roles", help="CSV with the columns mast and role; held-back masts are left closed")
    p.add_argument("--open-held-back", action="store_true", help="for the person who keeps the test, once")
    a = p.parse_args(argv)
    res = run(a.masts, a.labels, a.out, ("confirmed", "candidate") if a.candidates else ("confirmed",),
              masts.read_roles(a.roles) if a.roles else None, a.open_held_back)
    print(f"With the learned check added: {res['added']['verdict']}. Written to {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
