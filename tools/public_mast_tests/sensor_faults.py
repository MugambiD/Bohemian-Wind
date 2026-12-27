"""Sensor health on public masts: the mast's shadow against the published booms, faults planted in real records, the clock.

    python tools/public_mast_tests/sensor_faults.py FOLDER [--group development|hold-out|all] [--out sensor_faults_out.csv]

FOLDER holds the World Bank's mast files as they come from ENERGYDATA.info (see extrapolation.py). The method and the pass
marks were written down before the module was run on any public mast (23 December 2026):

- Masts are split by the last hexadecimal digit of the file's SHA-256 in extrapolation.csv: 0 to 7 development, 8 to f
  hold-out. Settings may be changed after looking at the first group, never after looking at the second.
- Shadow: every 80 m cup with a published boom and 180 records or more from the side its shadow is expected on. Found, and
  within 20 degrees? Pass: 80 %.
- Step: -2 % planted in one cup of the 80 m pair at 60 % of the common record. Found within 21 days, with a size within
  0.7 % of it? Pass: 80 %; the cup named is the right one in 90 % of the cases in which one is named, and one is named in half.
- Slide: 0 to -3 % planted over the second half. Is a change of -1.5 to -4.5 % reported? Pass: 70 %.
- Vane: the top vane turned by 15 degrees at 60 % of the record. A step within 14 days and 3 degrees? Pass: 80 %; named
  rightly in 90 % of the cases in which one is named.
- Clock: agrees with the zone of the header in 90 % of the masts that give one; refused in 90 % when that zone is put 5 h wrong.

The records themselves may hold real faults: what is scored is the change the planting makes, not what was there before.
[COMPLIANCE] Developer screening test on public data (World Bank / ESMAP, CC BY 4.0). Not an accredited or bankable
assessment, and not for financing decisions.
"""
import argparse
import csv
import pickle
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from bohemian_wind import mastdata, sensors as sn  # noqa: E402
from bohemian_wind.analysis import direction_series  # noqa: E402

TOP = 80.0


def group_of(sha: str) -> str:
    return "development" if int(sha[-1], 16) < 8 else "hold-out"


def planted(m, column: str, values: np.ndarray):
    """The mast with one column of its data replaced (the checks' verdicts are kept: the plantings are too small to change them)."""
    return replace(m, ds=replace(m.ds, data=m.ds.data.assign(**{column: values})))


def pair_of(m):
    cups = sorted((s for s in m.cups() if abs(s.height - TOP) < 1), key=lambda s: -int(m.qc["valid"][s.label].sum()))
    return cups[:2] if len(cups) >= 2 else None


def look(m, a, b):
    """The part of sensors.health() that looks at one pair."""
    xa, xb = m.series(a), m.series(b)
    wd = direction_series(m.ds.data, m.qc["valid"], a.height, m.vanes())
    sh = sn.tower_shadow(xa, xb, wd, m.booms.get(a.label), m.booms.get(b.label)) if wd is not None else None
    ratio = sn.clean_ratio(xa, xb, wd, sh)
    week = sn.weekly_ratio(ratio)
    ch = sn.changes(week["pct"], sn.MIN_STEP_PCT)
    for s in ch["steps"]:
        s["at"] = sn.exact_time(ratio, s["at"])
    thirds = [(c.label, m.series(c)) for c in m.cups() if max(c.height, a.height) / min(c.height, a.height) >= 1.1]
    return {"shadow": sh, "week": week, "change": ch, "thirds": thirds, "xa": xa, "xb": xb, "wd": wd}


def one(m, odd: bool) -> dict:
    out = {}
    temps, baro = sorted((s for s in m.of_kind("temperature") if s.height), key=lambda s: s.height), m.of_kind("pressure")
    t, p = m.series(temps[0]) if temps else None, m.series(baro[0]) if baro else None
    c = sn.clock_check(t, m.lon, m.utc_offset_h, p)
    out.update(clock_by=c["by"], zone_in_header="" if m.utc_offset_h is None else f"UTC{m.utc_offset_h:+g}",
               zone_found="; ".join(f"UTC{x['utc_offset_h']:+.1f} from {x['from']:%Y-%m-%d}" for x in c["parts"]))
    if m.utc_offset_h is not None:
        out["clock_difference_h"] = None if c["difference_h"] is None else round(c["difference_h"], 2)
        out["clock_agrees"] = "no" if c["steps"] else "" if c["difference_h"] is None else "yes" if "agrees" in c["verdict"] else "no"
        wrong = sn.clock_check(t, m.lon, m.utc_offset_h + 5, p)
        out["clock_wrong_by_5h_refused"] = "" if wrong["difference_h"] is None else "yes" if "does not fit" in wrong["verdict"] else "no"
    p = pair_of(m)
    if p is None:
        return {**out, "pair": ""}
    a, b = p
    r = look(m, a, b)
    out.update(pair=f"{a.label} / {b.label}", weeks=len(r["week"]))
    if r["shadow"]:
        for k in "ab":
            v = r["shadow"][k]
            out[f"boom_{k}"], out[f"expected_{k}"], out[f"records_{k}"] = v["boom_deg"], v["expected_deg"], v["records_expected"]
            if v["shadow"]:
                out[f"found_{k}"], out[f"depth_{k}_pct"], out[f"width_{k}_deg"] = round(v["shadow"]["centre_deg"], 1), round(v["shadow"]["depth_pct"], 1), v["shadow"]["width_deg"]
                out[f"off_{k}_deg"] = None if v["difference_deg"] is None else round(v["difference_deg"], 1)
    if r["shadow"]:                                                # is the shadow a property of the mast? then both halves of the record show it in the same place
        i = r["xa"].index
        both = i[(r["xa"].notna() & r["xb"].notna()).to_numpy()]
        halves = [sn.tower_shadow(r["xa"][s], r["xb"][s], r["wd"][s], None, None) for s in (i < both[len(both) // 2], i >= both[len(both) // 2])]
        for k in "ab":
            v = r["shadow"][k]["shadow"]
            seen = [0 if h is None or v is None else int(h["table"]["records"][np.abs(sn.circ_diff(h["table"].index.to_numpy(), v["centre_deg"])) <= 20].sum()) for h in halves]
            if min(seen) >= 180:
                z = [min(h[k]["dips"], key=lambda d: abs(sn.circ_diff(d["centre_deg"], v["centre_deg"])), default=None) for h in halves]
                out[f"halves_{k}_deg"] = "not in both" if None in z else round(abs(float(sn.circ_diff(z[0]["centre_deg"], z[1]["centre_deg"]))), 1)
        z = [r["shadow"][k]["shadow"] for k in "ab"]
        if None not in z:
            out["shadows_apart_deg"] = round(abs(float(sn.circ_diff(z[0]["centre_deg"], z[1]["centre_deg"]))), 1)
    out["changed_per_header"] = "; ".join(m.swaps) if getattr(m, "swaps", None) else ""
    c = r["change"]
    out["own_changes"] = "; ".join(f"{s['at']:%Y-%m-%d} {s['size']:+.1f} %" for s in c["steps"]) or (f"slide {c['total']:+.1f} %" if c["kind"] == "gradual" else c["kind"])
    if len(r["week"]) >= 40 and r["thirds"]:
        both = (r["xa"].notna() & r["xb"].notna()).to_numpy()
        when = m.ds.data.index[np.flatnonzero(both)]
        cut, half = when[int(0.6 * len(when))], when[int(0.5 * len(when))]
        s, sign = (a, 1) if odd else (b, -1)                       # planted in the first cup of the pair, or in the second
        x = m.ds.data[s.avg_col].to_numpy(dtype=float)
        idx = m.ds.data.index
        out.update(planted_in=s.label, planted_at=f"{cut:%Y-%m-%d}")
        q = look(planted(m, s.avg_col, np.where(idx >= cut, 0.98 * x, x)), a, b)
        near = [z for z in q["change"]["steps"] if abs(z["at"] - cut) <= pd.Timedelta(days=21)]
        if near:
            z = min(near, key=lambda z: abs(z["size"] * sign + 2.0))
            out["step_days_off"], out["step_size_pct"] = abs((z["at"] - cut).days), round(z["size"] * sign, 2)
            w = sn.who_changed(q["xa"], q["xb"], q["thirds"], {"kind": "step", "at": z["at"]}, q["wd"], q["shadow"])
            out["step_named"] = "" if w["who"] is None else "right" if (w["who"] == "a") == (s is a) else "wrong"
            out["step_odds"] = None if w["odds"] is None else round(min(w["odds"], 1e6), 1)
        out["step_found"] = "yes" if near and abs(out["step_size_pct"] + 2.0) <= 0.7 else "no"
        t = np.clip((idx - half) / (when[-1] - half), 0, None).to_numpy(dtype=float)
        q = look(planted(m, s.avg_col, x * (1 - 0.03 * t)), a, b)
        k = q["change"]
        total = (k["total"] or 0.0) * sign if k["kind"] in ("gradual", "steps") else 0.0
        out["slide_kind"], out["slide_total_pct"] = k["kind"], round(total, 2)
        out["slide_seen"] = "yes" if -4.5 <= total <= -1.5 else "no"
    vanes = sorted(m.vanes(), key=lambda v: -(v.height or 0))
    if len(vanes) >= 2:
        va, vb = vanes[:2]
        d = m.series(va)
        when = d.index[(d.notna() & m.series(vb).notna()).to_numpy()]
        if len(when) > 40 * 1008:
            cut = when[int(0.6 * len(when))]
            m2 = planted(m, va.avg_col, np.where(d.index >= cut, (m.ds.data[va.avg_col].to_numpy(dtype=float) + 15.0) % 360.0, m.ds.data[va.avg_col].to_numpy(dtype=float)))
            said = []
            r2 = look(m2, a, b)
            rec = {"a": a.label, "b": b.label, "shadow": r2["shadow"]}
            rows = sn._vanes(m2, m2.cups(), [va, vb], [rec], lambda *x: said.append(x), [], d.index[-1])       # noqa: SLF001
            near = [z for q in rows if "change" in q for z in q["change"]["steps"] if abs(z["at"] - cut) <= pd.Timedelta(days=14)]
            out["vane_step_deg"] = round(min(near, key=lambda z: abs(z["size"] - 15))["size"], 1) if near else None
            out["vane_found"] = "yes" if near and abs(out["vane_step_deg"] - 15) <= 3 else "no"
            named = [w[1] for w in said if "It is " in w[2] and any(f"{z['at']:%d %b %Y}" in w[2] for z in near)]
            out["vane_named"] = "" if not named else "right" if named[0] == va.label else "wrong"
    return out


def swaps(header) -> list:
    """The days on which the header says an 80 m cup was replaced inside the record: a sensor listed again with a later start."""
    from bohemian_wind.loggers.esmap import _read_header_text  # noqa: PLC0415
    if header is None or Path(header).suffix.lower() != ".csv":
        return []
    first: dict = {}
    out = []
    for x in _read_header_text(header).get("sensors", []):
        if x["kind"].lower() == "anemometer" and abs(x["height_m"] - TOP) < 1 and x["from"]:
            if x["boom"] in first and x["from"] != first[x["boom"]]:
                out.append(f"{x['from'][:4]}-{x['from'][4:6]}-{x['from'][6:8]} (boom {x['boom']})")
            first.setdefault(x["boom"], x["from"])
    return sorted(set(out))


def share(rows, key, good="yes", among=None):
    have = [r for r in rows if r.get(key) not in (None, "")] if among is None else among
    n = sum(1 for r in have if r.get(key) == good)
    return f"{n} of {len(have)}" + (f" ({100 * n / len(have):.0f} %)" if have else "")


def main(argv=None) -> int:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("folder", type=Path)
    a.add_argument("--group", choices=("development", "hold-out", "all"), default="all")
    a.add_argument("--out", type=Path, default=Path("sensor_faults_out.csv"))
    a.add_argument("--cache", type=Path, help="a folder of masts already read (pickles, named as the files): saves the reading")
    a = a.parse_args(argv)
    known = list(csv.DictReader(open(HERE / "extrapolation.csv", encoding="utf-8")))
    found = {p.name: p for p in sorted(a.folder.rglob("*_qc.csv"))} if not a.cache else {}
    rows = []
    for i, r in enumerate(known):
        g = group_of(r["sha256"])
        if a.group not in ("all", g):
            continue
        kept = a.cache / (r["file"].split("_wb-esmap")[0].replace("wind-measurements_", "") + ".pkl") if a.cache else None
        if kept is not None and kept.is_file():
            m = pickle.load(open(kept, "rb"))                      # noqa: S301 (the user's own files)
        elif r["file"] in found:
            m = mastdata.open_mast(found[r["file"]], a.out.parent, log=lambda s: None, other_heights=False)
        else:
            print(f"{r['file']}: not in the folder, skipped")
            continue
        if r["file"] in found or a.folder.is_dir():
            from bohemian_wind.loggers.esmap import header_sheet  # noqa: PLC0415
            at = found.get(r["file"]) or next(iter(a.folder.rglob(r["file"])), None)
            m.swaps = swaps(header_sheet(at)) if at else []
        rows.append({"country": r["country"], "mast": r["mast"], "group": g, **one(m, odd=i % 2 == 0)})
        print(rows[-1], flush=True)
    if not rows:
        print("Nothing was run.")
        return 1
    names = list(dict.fromkeys(k for r in rows for k in r))
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, names, restval="")
        w.writeheader()
        w.writerows(rows)
    for g in ("development", "hold-out"):
        q = [r for r in rows if r["group"] == g]
        if not q:
            continue
        cups = [(r["mast"], k, r.get(f"off_{k}_deg")) for r in q for k in "ab" if r.get(f"records_{k}") is not None and r[f"records_{k}"] >= 180]
        fit = [c for c in cups if c[2] is not None and abs(c[2]) <= 20]
        named = [r for r in q if r.get("step_named")]
        halves = [r[f"halves_{k}_deg"] for r in q for k in "ab" if r.get(f"halves_{k}_deg") not in (None, "")]
        apart = [r["shadows_apart_deg"] for r in q if r.get("shadows_apart_deg") not in (None, "")]
        print(f"\n{g}: {len(q)} masts")
        print(f"  shadow agrees with the boom: {len(fit)} of {len(cups)} cups ({100 * len(fit) / max(len(cups), 1):.0f} %); not: " + ", ".join(f"{m} {k} ({o})" for m, k, o in cups if (m, k, o) not in fit))
        print(f"  the same shadow in both halves of the record, within 10 deg: {sum(1 for h in halves if h != 'not in both' and h <= 10)} of {len(halves)}; "
              f"two shadows 140 deg or more apart: {sum(1 for x in apart if x >= 140)} of {len(apart)}")
        print(f"  step found: {share(q, 'step_found')}; median days off {np.median([r['step_days_off'] for r in q if r.get('step_found') == 'yes'] or [np.nan]):.0f}; "
              f"named in {len(named)} of {sum(1 for r in q if r.get('step_found'))}, rightly {share(q, 'step_named', 'right', named)}")
        print(f"  slide seen: {share(q, 'slide_seen')}")
        print(f"  vane found: {share(q, 'vane_found')}; named rightly {share(q, 'vane_named', 'right')}")
        print(f"  clock agrees: {share(q, 'clock_agrees')}; five hours wrong is refused: {share(q, 'clock_wrong_by_5h_refused')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
