"""How well one measured year stands for the months after it, by long-term method and reference, on public masts.

    python tools/public_mast_tests/long_term_methods.py FOLDER --references REFS [--masts development|hold-out|all] [--out OUT.csv]
    python tools/public_mast_tests/long_term_methods.py --summary OUT.csv

FOLDER holds the World Bank's mast files as they come from ENERGYDATA.info, in any sub-folders. REFS is a folder of your own: NASA POWER is
downloaded into it, and REFS/era5/<country>_<mast>.csv is read when it is there (Copernicus' point time series with u100 and v100 for the
mast's position, 2016 to 2019; docs/methods/reference-data.md says how to get one). Without ERA5 files the test runs on MERRA-2 alone.
long_term_methods.csv holds the figures published with the program.

The method, fixed before any prediction was compared with a mast (23 December 2026):
- the first usable month (70 % valid) begins the year that is learned from; every later usable month is predicted from the reference alone;
- both are compared over the calendar months they share, ten at least, every calendar month weighing the same, on the hours that mast
  and both references have;
- beside every method stand no correction and the program's monthly index, with its factor always applied and as shipped (no factor below a monthly
  r squared of 0.80), and what the program's own tool recommends when it sees the first year only;
- ten masts are for development, ten were kept back until the code was frozen.

The first run took one clock for each mast. At the masts of Pakistan the logger clocks change from UTC+5 to UTC in February 2017, which no header says and the thermometers show.
The second run follows that change. The table holds both, in the column "run"; --one-clock repeats the first.

[COMPLIANCE] Developer screening test on public data (World Bank / ESMAP, CC BY 4.0; NASA POWER; ERA5, Copernicus Climate Change Service, CC BY 4.0).
Not an accredited or bankable assessment, and not for financing decisions.
"""
import argparse
import csv
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from bohemian_wind import longterm  # noqa: E402
from bohemian_wind.loggers import esmap  # noqa: E402
from bohemian_wind.longterm import mcp, reference_check as rc, references, testing  # noqa: E402

DEVELOPMENT = ("zambia_chanka", "zambia_choma", "zambia_lusaka", "zambia_mansa", "zambia_mpika", "zambia_mwinilunga", "zambia_petauke", "nepal_khajura", "nepal_pidari",
               "pakistan_bahawalpur")
HOLD_OUT = ("nepal_sitapur", "pakistan_chakri", "pakistan_haripur", "pakistan_peshawar", "pakistan_quaidabad", "pakistan_sadiqabad", "pakistan_sanghar",
            "pakistan_sujawal", "pakistan_tandoghulamali", "pakistan_umerkot")
CIVIL = {"pakistan": 5.0, "nepal": 5.75}                # hours ahead of UTC; Zambia's header sheets name their own
# every mast of the Pakistan campaign whose thermometer shows it went from UTC+5 to UTC between these days of February 2017 (the middle one is their median)
PAKISTAN_CHANGE = tuple(pd.Timestamp(d) for d in ("2017-02-04", "2017-02-08", "2017-02-14"))
FULL = 0.70
FIELDS = ("run", "group", "mast", "test", "method", "reference", "first_month", "learned_months", "predicted_months", "calendar_months", "measured_ms", "predicted_ms", "mean_error_pct",
          "cube_error_pct", "month_rmse_pct", "ks", "emd_ms", "r_hour", "r_day", "r_month", "verdict", "uncertainty_pct", "note")


def clock(key: str, path, power: pd.DataFrame, first, last, may_change: bool) -> tuple:
    """(hours ahead of UTC, last day before a change, hours after it, first and last day left out round it, how it was found). Where the header names no zone: UTC or
    civil time, whichever makes the mast's thermometer follow the reanalysis temperature inside the day. The wind has no say in it.
    may_change: the clock may have been changed once, on a day the thermometer shows; else one clock is taken for the whole record, as the first run did."""
    info, raw = esmap.read_esmap(path)
    off = (info.get("site") or {}).get("utc_offset_h")
    if off is not None:
        return float(off), None, None, None, "header"
    ta = next(c for c in raw.columns if c.startswith("TA") and c.endswith("_Avg"))
    air, civil = raw[ta].where(raw[ta] > -40), CIVIL[key.split("_")[0]]
    if may_change:
        c = mcp.clock(air, power["t2m_c"], (0.0, civil))
        if c["change"]:
            d = pd.Timestamp(c["change"]["last_day_before"])
            return c["change"]["before_h"], d, c["change"]["after_h"], (d - pd.Timedelta(days=1), d + pd.Timedelta(days=1)), "thermometer"
        if key.startswith("pakistan") and air.dropna().index[-1] < PAKISTAN_CHANGE[0]:
            return civil, PAKISTAN_CHANGE[1], 0.0, (PAKISTAN_CHANGE[0], PAKISTAN_CHANGE[2]), "thermometer until it stops; the change is that of the country's other masts"
        return c["ahead_h"], None, None, None, "thermometer"
    best = {}
    for h in (0.0, civil):
        a = air.copy()
        a.index = a.index - pd.Timedelta(hours=h)
        f = pd.concat([a.resample("h").mean(), power["t2m_c"]], axis=1, join="inner").dropna()
        f = f[(f.index >= first) & (f.index < last)]
        f = f - f.groupby(f.index.normalize()).transform("mean")
        best[h] = mcp.correlation(f.iloc[:, 0], f.iloc[:, 1])
    h = max(best, key=best.get)
    return h, None, None, None, f"thermometer (r inside the day {best[h]:.2f}; {min(best.values()):.2f} for the other clock)"


def usable(ws: pd.Series) -> pd.PeriodIndex:
    return rc.monthly_means(ws, 1.0, FULL).index


def years_apart(t: pd.DatetimeIndex, months: pd.PeriodIndex, back: bool) -> tuple:
    """(hours learned from, hours predicted) as masks: the first twelve calendar months against the later ones, or the last against the earlier."""
    per = t.to_period("M")
    ok = per.isin(months)
    learn = ok & ((per > months[-1] - 12) if back else (per < months[0] + 12))
    return learn, ok & ~learn


def inside_the_year(mast, refs, monthly, months) -> tuple:
    """What the tool says when it sees the learned year only: (its recommendation, each reference's verdict, the uncertainty of any method)."""
    c = mcp.concurrent(mast, refs)
    checks = {n: rc.assess(c, n, None, None) for n in c.names}
    weeks = testing.out_of_time(mast, refs, "weeks")
    seasons = testing.out_of_time(mast, refs, "seasons") if len(set(months.month)) < 12 else None
    out = [n for n, a in checks.items() if a["verdict"] == rc.REJECTED]
    long = mcp.hours_of(refs)                                      # the references' hours at hand, for the spread of what is learned
    rows = {(r["method"], r["reference"]): r for r in weeks["rows"]}
    dist = {}
    if len(refs) == 2:                                            # how far the two references' answers lie apart, method by method
        for m in mcp.METHODS.values():
            if m.several or m.learned or m.key == "none":
                continue
            try:
                a, b = (testing.long_mean(long.t, mcp.fit(m.key, c.only(n)).predict(long.only(n))[0][0]) for n in c.names)
                dist[m.key] = 100.0 * (a / b - 1.0)
            except mcp.Refusal:
                pass

    def doubt(key, later_months: int | None = None) -> dict | None:
        r = rows.get(key)
        if r is None or r["refused"]:
            return None
        names = tuple(r["references"])
        n = len(months)
        slow = mcp.METHODS[key[0]].slow
        spread = None if slow else testing.learning_spread(c.only(*names), key[0], long.only(*names))
        s = next((testing.unexplained(seasons, x) for x in seasons["rows"] if (x["method"], x["reference"]) == key), None) if seasons else None
        apart = dist.get(key[0], dist.get("linear") if len(names) > 1 else None)
        u = testing.uncertainty(key[0], spread, testing.unexplained(weeks, r), monthly, n, set(months.month), apart, s)
        if later_months:                                          # against a second stretch, not against twenty years: its own luck comes on top
            share = 1.0 if key[0] == "none" else testing.unexplained(weeks, r)
            u["total"] = math.sqrt(u["total"] ** 2 + share * rc.window_spread(monthly, later_months) ** 2)
        return u
    first = testing.recommend(seasons or weeks, out)
    budgets = {("none", "none"): doubt(("none", "none")), (first["method"], first["reference"]): doubt((first["method"], first["reference"]))}
    return testing.recommend(seasons or weeks, out, budgets, all_seasons=seasons is None), checks, doubt


def one(key: str, path, refs_dir: Path, group: str, may_change: bool = True) -> list:
    from extrapolation import heights  # noqa: PLC0415
    hs, _ = heights(path)
    top = max(hs)
    site = esmap.read_esmap(path)[0]["site"]
    ws, wd = hs[top]["ws"], hs[top].get("wd")
    power = references.fetch_power(site["lat"], site["lon"], ws.index[0].year - (ws.index[0].month == 1), ws.index[-1].year, refs_dir / "power").table
    first = usable(mcp.average(ws)["ws"])[0]
    ahead, day, after, gone, how = clock(key, path, power, first.start_time, (first + 12).start_time, may_change)
    said = f"clock UTC{ahead:+g} h" + (f" until {day:%Y-%m-%d}, UTC{after:+g} h after it" if day is not None else "") + f", {how}"
    at = None if day is None else day + pd.Timedelta(days=1)
    ws, wd = mcp.on_utc(ws, ahead, at, after), mcp.on_utc(wd, ahead, at, after)
    if gone:                                                      # the hours round the change belong to neither clock for certain
        ws = ws[(ws.index < gone[0]) | (ws.index >= gone[1] + pd.Timedelta(days=1))]
    mast = mcp.average(ws, wd)
    refs = {"MERRA-2": power[["ws", "wd"]]}
    era5 = refs_dir / "era5" / f"{key}.csv"
    if era5.is_file():
        refs["ERA5"] = references.read(era5, near=(site["lat"], site["lon"])).table[["ws", "wd"]]
    longterm_files = refs_dir / "monthly" / key
    if not (longterm_files / "power_monthly.json").is_file():
        longterm.fetch_power(site["lat"], site["lon"], longterm_files)
    monthly = longterm.read_power(longterm_files / "power_monthly.json")
    monthly = monthly[monthly.index.year <= 2025]
    c = mcp.concurrent(mast, refs)
    months = usable(pd.Series(c.y, c.t))
    combos = testing.combinations(c.names) + ([("learned", (n,)) for n in c.names] if len(c.names) > 1 else [])
    rows = []
    for back in (False, True):
        learn, later = years_apart(c.t, months, back)
        a, b = c.take(learn), c.take(later)
        both = np.intersect1d(np.unique(a.t.month), np.unique(b.t.month))
        if len(both) < testing.MIN_COMMON_MONTHS:
            print(f"  {key}: {len(both)} calendar months in common, not counted")
            return []
        test = b.take(np.isin(b.t.month, both))
        la, lb = pd.PeriodIndex(sorted(set(a.t.to_period("M")))), pd.PeriodIndex(sorted(set(test.t.to_period("M"))))
        r = {n: _r(a.only(n)) for n in c.names}
        base = {"run": "clock may change" if may_change else "one clock", "group": group, "mast": key, "test": "last year learned" if back else "first year learned", "first_month": str(la[0]), "learned_months": len(la), "predicted_months": len(lb),
                "calendar_months": len(both), "note": said}
        got = {}
        for method, names in combos:
            row = {**base, "method": method, "reference": testing.label(names, method)}
            if len(names) == 1 and method != "none":
                row.update({k: _s(v, 3) for k, v in r[names[0]].items()})
            try:
                p, _ = mcp.fit(method, a.only(*names)).predict(testing.blind(test.only(*names)), testing.DRAWS)
            except mcp.Refusal as e:
                rows.append({**row, "note": f"refused: {e}"})
                continue
            s, q = testing.scores(test.t, test.y, p, by_month=True), testing.shape(test.t, test.y, p, 1.0)
            row.update(measured_ms=_s(s["measured"], 4), predicted_ms=_s(s["predicted"], 4), mean_error_pct=_s(s["mean_pct"], 3), cube_error_pct=_s(s["cube_pct"], 3),
                       month_rmse_pct=_s(q["month_rmse_pct"], 3), ks=_s(q["ks"], 4), emd_ms=_s(q["emd_ms"], 4))
            got[(method, row["reference"])] = row
            rows.append(row)
        none = got[("none", "none")]
        follow = {n: (r[n]["r_month"] or 0.0) if (r[n]["r_month"] or 0.0) > 0 else 0.0 for n in c.names}
        shipped = {n: got[("monthly_index", n)] if follow[n] ** 2 >= longterm.MIN_R2 else none for n in c.names}
        for n in c.names:                                         # today's rule: a loose reference's factor is not applied
            rows.append({**shipped[n], "method": "index as shipped", "reference": n, **{k: _s(v, 3) for k, v in r[n].items()}, "note": "factor applied" if shipped[n] is not none else "factor not applied: r squared below 0.80"})
        if len(c.names) == 2:
            n = c.names[1] if follow[c.names[1]] ** 2 >= follow[c.names[0]] ** 2 + longterm.PICK_MARGIN else c.names[0]
            rows.append({**shipped[n], "method": "index as shipped, closer reference", "reference": n, "note": f"carried: {n}"})
        if not back:
            year = mast[mast.index.isin(a.t)]
            say, checks, doubt = inside_the_year(year, refs, monthly, la)
            k = (say["method"], say["reference"])
            rows.append({**got[k], "method": "what the tool recommends", "reference": k[1], "note": f"{k[0]}" + ("; over years no correction" if say["changed_by_years"] else "")})
            for m in [("none", "none"), k] + [(m, n) for m in ("monthly_index", "variance_ratio", "linear", "matrix") for n in c.names] + [("several", " + ".join(c.names))]:
                u = doubt(m, len(lb)) if m in got else None
                if u:
                    got[m]["uncertainty_pct"] = _s(u["total"], 2)
            rows[-1]["uncertainty_pct"] = got[k].get("uncertainty_pct")
            for row in rows:
                if row["test"] == base["test"] and row["reference"] in checks:
                    row["verdict"] = checks[row["reference"]]["verdict"]
    return rows


def _r(c) -> dict:
    f = pd.DataFrame({"y": c.y, "x": c.X[:, 0]}, index=c.t)
    d, m = f.resample("D").mean().dropna(), pd.concat([rc.monthly_means(f[k], 1.0) for k in "yx"], axis=1).dropna()
    return {"r_hour": mcp.correlation(f["y"], f["x"]), "r_day": mcp.correlation(d["y"], d["x"]), "r_month": mcp.correlation(m["y"], m["x"])}


def _s(v, n):
    return "" if v is None else round(float(v), n)


# ---------- summary ----------

def difference(a: np.ndarray, b: np.ndarray, seed: int = 0) -> tuple:
    """Mean of |a| - |b| over the masts, with the 90 % range of 10,000 draws of the masts."""
    d = np.abs(a) - np.abs(b)
    m = d[np.random.default_rng(seed).integers(0, len(d), (10000, len(d)))].mean(axis=1)
    return float(d.mean()), float(np.quantile(m, 0.05)), float(np.quantile(m, 0.95))


def word(d: tuple) -> str:
    return "better" if d[2] < 0 and d[0] <= -0.5 else "worse" if d[1] > 0 and d[0] >= 0.5 else "not told apart"


def summary(rows: pd.DataFrame, what: str = "mean_error_pct") -> pd.DataFrame:
    f = rows[pd.to_numeric(rows[what], errors="coerce").notna()].copy()
    f[what] = f[what].astype(float)
    wide = f.pivot_table(index="mast", columns=["method", "reference"], values=what)
    strategies = ("what the tool recommends", "index as shipped, closer reference")
    one_of = {s: f[f["method"] == s].set_index("mast")[what] for s in strategies if (f["method"] == s).any()}
    shipped = wide[("index as shipped", "MERRA-2")]
    out = []
    for key in [k for k in wide.columns if k[0] not in strategies] + list(one_of):
        e = one_of[key] if isinstance(key, str) else wide[key].dropna()
        none, now = wide[("none", "none")][e.index], shipped[e.index]
        a, b = difference(e.to_numpy(), none.to_numpy()), difference(e.to_numpy(), now.to_numpy())
        out.append({"method": key if isinstance(key, str) else key[0], "reference": "its own choice" if isinstance(key, str) else key[1], "masts": len(e), "mae": e.abs().mean(), "bias": e.mean(),
                    "rmse": math.sqrt((e ** 2).mean()), "worst": e.abs().max(), "better_than_none": int((e.abs() < none.abs()).sum()), "to_none": a[0], "none_low": a[1], "none_high": a[2],
                    "to_none_word": word(a) if key != ("none", "none") else "", "to_shipped": b[0], "shipped_low": b[1], "shipped_high": b[2], "to_shipped_word": word(b)})
    return pd.DataFrame(out)


def report(path) -> None:
    every = pd.read_csv(path, keep_default_na=False)
    for run in every["run"].unique():
        print(f"\n========== run: {run} ==========")
        _report(every[every["run"] == run])


def _report(rows: pd.DataFrame) -> None:
    pd.set_option("display.width", 220, "display.max_columns", 30, "display.max_rows", 200, "display.float_format", "{:.2f}".format)
    for test in ("first year learned", "last year learned"):
        for group in ("development", "hold-out", "all"):
            f = rows[(rows["test"] == test) & ((rows["group"] == group) | (group == "all"))]
            if not len(f):
                continue
            for what in ("mean_error_pct", "cube_error_pct"):
                print(f"\n{test}, {group}, {what} ({f['mast'].nunique()} masts)")
                print(summary(f, what).sort_values("mae").to_string(index=False))
    u = rows[(rows["uncertainty_pct"] != "") & (rows["test"] == "first year learned")].copy()
    if len(u):
        u["z"] = u["mean_error_pct"].astype(float) / u["uncertainty_pct"].astype(float)
        print("\nHow honest the uncertainty is: errors over the standard deviation given")
        print(u.groupby(["group", "method"])["z"].agg(masts="count", within_one=lambda z: (z.abs() <= 1).mean(), within_two=lambda z: (z.abs() <= 2).mean(), size=lambda z: math.sqrt((z ** 2).mean())).to_string())


def main(argv=None) -> int:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("folder", type=Path, nargs="?")
    a.add_argument("--references", type=Path, default=Path("references"))
    a.add_argument("--masts", choices=("development", "hold-out", "all"), default="all")
    a.add_argument("--out", type=Path, default=Path("long_term_methods_out.csv"))
    a.add_argument("--one-clock", action="store_true", help="take one clock for each mast's whole record, as the first run did")
    a.add_argument("--summary", type=Path)
    a = a.parse_args(argv)
    if a.summary:
        report(a.summary)
        return 0
    if not a.folder:
        print("Give the folder with the mast files, or --summary with a table.")
        return 1
    found = {p.name: p for p in sorted(a.folder.rglob("*_qc.csv"))}
    rows = []
    for group, keys in (("development", DEVELOPMENT), ("hold-out", HOLD_OUT)):
        if a.masts not in (group, "all"):
            continue
        for key in keys:
            name = f"wind-measurements_{key}_wb-esmap_qc.csv"
            if name not in found:
                print(f"{key}: not in the folder, skipped")
                continue
            got = one(key, found[name], a.references, group, not a.one_clock)
            rows += got
            line = {(r["method"], r["reference"]): r.get("mean_error_pct") for r in got if r["test"] == "first year learned"}
            print(f"{group}, {key}: no correction {line.get(('none', 'none'))} %, monthly index {line.get(('monthly_index', 'MERRA-2'))} %", flush=True)
            with open(a.out, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, FIELDS, lineterminator="\n", restval="")
                w.writeheader()
                w.writerows(rows)
    if rows:
        report(a.out)
    return 0 if rows else 1


if __name__ == "__main__":
    sys.exit(main())
