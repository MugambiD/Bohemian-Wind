"""Sensor health: what a mast's instruments say about each other, and a draft of exclusions for a person to sign."""
from __future__ import annotations

import base64
from pathlib import Path

import numpy as np
import pandas as pd

from .. import exclusions, mastdata
from .. import sensors as sn
from . import Param, Tool, ToolError, common, register


def invented_mast(folder: Path) -> Path:
    """Invented records with four faults of single sensors: both 80 m cups shadowed by the mast, one of them 2.5 % low from
    a day on, a vane turned by 14 degrees and a dead band in the other."""
    from .. import demo  # noqa: PLC0415
    end = pd.Timestamp(2026, 11, 1)
    df = demo.mast_frame(end - pd.DateOffset(months=14), end)
    day = (df.index - df.index[0]).total_seconds().to_numpy() / 86400.0
    wd = (df["D1_78m_Avg"].to_numpy() * 1.6 - 60.0) % 360.0                                  # the demo's wind keeps to the east: spread it
    rng = np.random.default_rng(11)
    for name, centre, depth in (("V1_80m", 200.0, 0.16), ("V2_80m", 20.0, 0.12)):
        d = np.abs(sn.circ_diff(wd, centre))
        shade = 1.0 - depth * np.where(d < 28, 0.5 * (1 + np.cos(np.pi * d / 28)), 0.0)
        for st in ("Avg", "Min", "Max"):
            df[f"{name}_{st}"] = (df[f"{name}_{st}"] * shade).round(3)
    for st in ("Avg", "Min", "Max", "Std"):                                                 # one cup reads low from day 230 on
        df[f"V2_80m_{st}"] = (df[f"V2_80m_{st}"] * np.where(day >= 230, 0.975, 1.0)).round(3)
    band = (wd >= 352) & (wd < 360)
    d1 = np.where(band, np.where(rng.random(len(wd)) < 0.5, 350.5, 0.5), wd)
    df["D1_78m_Avg"] = np.round(d1, 1)
    stuck = (df["D2_58m_Std"] == 0).to_numpy()
    df["D2_58m_Avg"] = np.where(stuck, df["D2_58m_Avg"], np.round((wd + 2.0 + 1.5 * rng.standard_normal(len(wd)) + np.where(day >= 310, 14.0, 0.0)) % 360.0, 1))
    demo.write_toa5(df, folder)
    return folder


def _example(folder: Path) -> dict:
    return {"data": str(invented_mast(folder / "invented mast")), "booms": "V1=20, V2=200"}


def open_for(a: dict, out: Path, log) -> mastdata.Mast:
    """The mast of a tool that asks for logger files, boom directions and exclusions."""
    try:
        return mastdata.open_mast(a["data"], out, log=log, exclusions=a.get("exclusions"), booms=mastdata.parse_booms(a.get("booms")), other_heights=a.get("other_heights") is not False)
    except (mastdata.MastError, ValueError) as e:
        raise ToolError(str(e)) from e


def _save(b64: str, path: Path) -> str:
    path.write_bytes(base64.b64decode(b64))
    return path.name


def pair_chart(p: dict) -> str:
    """One picture a pair: the ratio by direction with each cup's shadow, and the ratio week by week with what changed."""
    from ..report import INK2, MUTED, PALETTE, _png, plt  # noqa: PLC0415
    sh, week, ch = p["shadow"], p["week"], p["change"]
    fig, axes = plt.subplots(1, 2 if sh else 1, figsize=(10 if sh else 7, 3.2), squeeze=False, gridspec_kw={"width_ratios": [1.1, 1] if sh else [1]})
    if sh:
        ax, tab = axes[0][0], sh["table"]
        ok = tab["records"] >= sn.MIN_BIN
        for k, c in (("a", PALETTE[1]), ("b", PALETTE[2])):
            d = sh[k]["shadow"]
            if d:
                lo, hi = d["from_deg"], d["from_deg"] + d["width_deg"]
                for x0, x1 in ((lo, min(hi, 360)), (0, hi - 360)) if hi > 360 else ((lo, hi),):
                    ax.axvspan(x0, x1, color=c, alpha=0.15, linewidth=0)
                ax.annotate(f"{p[k].split(' ')[0]} in shadow", (d["centre_deg"], 1.0), xycoords=("data", "axes fraction"), xytext=(0, -9), textcoords="offset points",
                            fontsize=7.5, color=INK2, ha="center")
        ax.plot(tab.index, tab["smooth_pct"], color=MUTED, linewidth=1)
        ax.plot(tab.index, 100 * (tab["ratio"].where(ok) / sh["level"] - 1), color=PALETTE[0], marker="o", markersize=2.5, linewidth=1.2)
        ax.set_xlim(-3, 360)
        ax.set_xticks(range(0, 361, 45))
        ax.set_xlabel("Wind direction, deg")
        ax.set_ylabel("Ratio off its level, %")
        ax.set_title(f"{p['a']} / {p['b']} by direction", loc="left")
    ax = axes[0][-1]
    if len(week):
        ax.plot(week.index, week["pct"], color=PALETTE[0], marker="o", markersize=2.5, linewidth=0.8)
        lo = week.index[0]
        for i, s in enumerate(ch["steps"]):
            ax.axvline(s["at"], color=PALETTE[7], linewidth=1.2)
            ax.annotate(f"{s['size']:+.1f} %", (s["at"], 1.0), xycoords=("data", "axes fraction"), xytext=(3, -9), textcoords="offset points", fontsize=7.5, color=INK2)
        edges = [lo] + [s["at"] for s in ch["steps"]] + [week.index[-1] + pd.Timedelta(days=7)]
        if ch["kind"] in ("steps", "none"):
            for x0, x1 in zip(edges[:-1], edges[1:]):
                part = week["pct"][(week.index >= x0 - pd.Timedelta(days=3)) & (week.index < x1 - pd.Timedelta(days=3))]
                if len(part):
                    ax.plot([x0, x1], [part.median()] * 2, color=PALETTE[1], linewidth=1.6)
        ax.set_ylabel("Weekly ratio off its middle, %")
        ax.set_title({"none": "No change found", "steps": "Steps found", "gradual": f"A slide of {ch['total'] or 0:+.1f} %", "too short": "Too short to judge"}[ch["kind"]]
                     + f" at {p['height_m']:g} m", loc="left")
        ax.tick_params(axis="x", rotation=30)
    fig.tight_layout()
    return _png(fig)


def run(a: dict, out: Path, log) -> dict:
    m = open_for(a, out, log)
    log("Comparing the sensors with each other ...")
    h = sn.health(m)
    F = h["findings"]
    look, advice = [f for f in F if f["level"] == "look"], [f for f in F if f["level"] == "advice"]
    tables = [{"title": "What to look at", "head": ["Sensor", "What was found", "What to do"], "rows": [[f["what"], f["text"], f["do"]] for f in look + advice],
               "note": "Nothing was changed. Each line is a reason to look at the site log, the certificates and the photographs."}] if look or advice else []
    n1 = lambda v, d=1: "" if v is None or not np.isfinite(v) else f"{v:.{d}f}"      # noqa: E731
    shade_rows, change_rows, use_rows, light_rows, csv_rows, images = [], [], [], [], [], []
    for p in h["pairs"]:
        sh = p["shadow"]
        name = f"{p['a']} / {p['b']}"
        if sh:
            for k in "ab":
                v, d = sh[k], sh[k]["shadow"]
                shade_rows.append([p[k], "none found" if d is None else sn.span_text(d["from_deg"], d["to_deg"]), "" if d is None else n1(d["centre_deg"], 0),
                                   "" if d is None else n1(d["depth_pct"]), "" if d is None else f"{d['records']:,}", "" if v["boom_deg"] is None else f"{v['boom_deg']:.0f}",
                                   "" if v["expected_deg"] is None else f"{v['expected_deg']:.0f}", v["verdict"]])
            use = sh["table"]["use"]
            for lab, words in (("a", p["a"]), ("b", p["b"])):
                runs = _sectors(use == lab)
                if runs:
                    use_rows.append([f"{p['height_m']:g}", ", ".join(runs), words, "the other cup stands behind the mast"])
            free = _sectors(use == "either")
            if free:
                use_rows.append([f"{p['height_m']:g}", ", ".join(free), "either", "both clear of the mast"])
            for d, r in sh["table"].iterrows():
                csv_rows.append([name, d, r["records"], r["ratio"], r["smooth_pct"], r["off_smooth_pct"], r["use"]])
        c = p["change"]
        what = {"none": "none", "too short": "too few weeks", "gradual": "slide", "steps": f"{len(c['steps'])} step{'s' if len(c['steps']) != 1 else ''}"}[c["kind"]]
        named = [p[w["who"]] if w["who"] else "cannot be told" for w in p["who"]]
        change_rows.append([name, c["weeks"], what, "; ".join(f"{s['at']:%d %b %Y}: {s['size']:+.1f} %" for s in c["steps"]) or (f"{c['total']:+.1f} % from {c['from']:%b %Y}" if c["kind"] == "gradual" else ""),
                            "" if c["per_year"] is None or c["kind"] == "steps" else f"{c['per_year']:+.2f} ({c['low']:+.2f} to {c['high']:+.2f})", "; ".join(named)])
        lw = p["light"]
        if lw:
            light_rows.append([name, n1(lw["slope"], 4), n1(lw["offset_ms"], 3), n1(lw["low_wind_difference_ms"], 3), n1(lw["stands_still_a_pct"]), n1(lw["stands_still_b_pct"])])
        images.append({"file": _save(pair_chart(p), out / f"pair_{len(images) + 1}.png"), "alt": f"{name}: the ratio by direction and week by week"})
    if shade_rows:
        tables.append({"title": "The mast's shadow", "head": ["Cup", "Reads low with wind from", "Middle, deg", "Deepest, %", "Records in it", "Boom, deg", "Shadow expected, deg", "Set against the boom"],
                       "rows": shade_rows})
        tables.append({"title": "Which cup to use, by wind direction", "head": ["Height, m", "Wind from", "Use", "Why"], "rows": use_rows,
                       "note": "The mast analysis already takes, in each sector, the cup of a pair that reads higher. This table is for a check, and for masts whose second cup has gone."})
    if change_rows:
        tables.append({"title": "Cups at one height against each other, over time", "head": ["Pair", "Weeks", "Change", "When and how much", "Slope, % a year (95 %)", "Which one"], "rows": change_rows})
    if light_rows:
        tables.append({"title": "Light wind", "head": ["Pair (first / second)", "Slope", "Offset, m/s", "First less second at 1 to 3 m/s, m/s", "First stands still, %", "Second stands still, %"], "rows": light_rows,
                       "note": "Stands still: at its lowest reading while the other cup turns at 1.5 to 3 m/s."})
    vp = [r for r in h["vanes"] if "change" in r]
    if h["vanes"]:
        tables.append({"title": "Vanes", "head": ["Vane", "Difference, deg", "Middle half of it, deg", "Steps", "Gaps and piles"],
                       "rows": [[r["vane"], f"{r['offset_deg']:+.1f}", f"{r['spread_deg']:.1f}", "; ".join(f"{s['at']:%d %b %Y}: {s['size']:+.0f}" for s in r["change"]["steps"]) or "none", ""] for r in vp]
                       + [[r["vane"], "", "", "", "; ".join(f"{g['kind']} at {sn.span_text(g['from_deg'], g['to_deg'])}" for g in r["gaps"]) or "none"] for r in h["vanes"] if "gaps" in r]})
    rec = h["records"]
    tables.append({"title": "Records each sensor lost by itself", "head": ["Sensor", "Records", "Spells", "Longest, records", "In spells of an hour or less"],
                   "rows": [[r["sensor"], f"{r['records']:,}", f"{r['spells']:,}", f"{r['longest']:,}", f"{r['in_short_spells']:,}"] for r in rec["sensors"]],
                   "note": f"{rec['missing']:,} of {rec['expected']:,} time stamps are missing for the whole mast, in {len(rec['gaps']):,} gaps. {rec['duplicates']:,} repeated records were merged on reading."})
    files = []
    if csv_rows:
        files.append({"file": common.write_csv(out / "ratio_by_direction.csv", ["pair", "direction_deg", "records", "ratio", "smooth_part_pct", "off_the_smooth_part_pct", "use"], csv_rows), "what": "Every pair, every 5 degrees"})
    weeks = [[f"{p['a']} / {p['b']}", f"{t:%Y-%m-%d}", round(float(r["pct"]), 4), int(r["records"]), "%"] for p in h["pairs"] for t, r in p["week"].iterrows()] \
        + [[r["vane"], f"{t:%Y-%m-%d}", round(float(x["deg"]), 3), int(x["records"]), "deg"] for r in vp for t, x in r["week"].iterrows()]
    if weeks:
        files.append({"file": common.write_csv(out / "week_by_week.csv", ["pair", "week_from", "off_its_middle", "records", "unit"], weeks), "what": "Every pair of cups and vanes, week by week"})
    if h["draft"]:
        (out / "exclusions_draft.csv").write_text(exclusions.draft(h["draft"]), encoding="utf-8")
        files.append({"file": "exclusions_draft.csv", "what": "A draft of exclusions. It is refused until you put your name to each line you agree with"})
    n = len(look)
    clock = h["clock"]
    head = (f"{n} thing{'s' if n != 1 else ''} to look at among {len(m.cups())} cups and {len(m.vanes())} vane{'s' if len(m.vanes()) != 1 else ''}. Nothing was changed." if n else
            f"Nothing out of place was found among {len(m.cups())} cups and {len(m.vanes())} vane{'s' if len(m.vanes()) != 1 else ''}. That is not proof that nothing is.")
    named = sum(1 for p in h["pairs"] for w in p["who"])
    return {
        "headline": head,
        "tiles": [{"k": "To look at", "v": str(n), "s": "findings"}, {"k": "Changes in cup pairs", "v": str(named), "s": f"in {len(h['pairs'])} pair{'s' if len(h['pairs']) != 1 else ''}"},
                  {"k": "Warmest hour", "v": "not known" if clock["warmest_logger_hour"] is None else f"{clock['warmest_logger_hour']:.1f} h", "s": "by the logger's clock"},
                  {"k": "Drafted lines", "v": str(sum(1 for d in h["draft"] if not d.get("instead"))), "s": "for you to sign or delete"}],
        "tables": tables, "findings": [f["text"] for f in F if f["level"] == "info"], "cautions": [f"{f['what']}: {f['text']}" for f in look],
        "notes": ["Nothing here is applied. A change is made only by a line you sign, in the mast analysis.",
                  f"The clock against the sun: {clock['verdict']}.",
                  "A fault that both cups share, such as a wrong certificate or two bearings that wear alike, shows in no comparison between them.",
                  "Experimental. How it did on public masts with planted faults is in the method page."] + m.notes,
        "files": files, "images": images[:8],
        "data": {"findings": F, "draft": h["draft"], "clock": {k: v for k, v in clock.items() if k != "steps"},
                 "pairs": [{"a": p["a"], "b": p["b"], "height_m": p["height_m"], "kind": p["change"]["kind"], "steps": [{**s, "at": str(s["at"]), "after": str(s["after"])} for s in p["change"]["steps"]],
                            "total": p["change"]["total"], "per_year": p["change"]["per_year"], "per_year_low": p["change"]["low"], "per_year_high": p["change"]["high"], "who": p["who"],
                            "shadow": None if not p["shadow"] else {k: {x: p["shadow"][k][x] for x in ("shadow", "expected_deg", "difference_deg", "verdict")} for k in "ab"},
                            "light_wind": {k: v for k, v in (p["light"] or {}).items() if k not in ("monthly", "change")}} for p in h["pairs"]]},
        "models_used": ["measurement:sensor_health"],
    }


def _sectors(mask) -> list:
    """The runs of a direction table as text: "150 to 215 deg"."""
    v, n, w = np.asarray(mask, dtype=bool), len(mask), 360.0 / len(mask)
    if v.all():
        return ["every direction"]
    if not v.any():
        return []
    start = int(np.flatnonzero(~v)[0])
    r = np.roll(v, -start)
    e = np.flatnonzero(np.diff(np.r_[0, r.astype(np.int8), 0]))
    return [sn.span_text((a + start - 0.5) * w, (b + start - 0.5) * w) for a, b in zip(e[::2], e[1::2])]


register(Tool(
    "sensor_health", "Sensor health", "Measure",
    "Sets each cup and vane against its companions: where the mast shades a cup, when one stepped or wore, a vane that slipped, dropouts, copied records and the logger's clock. It recommends and drafts; it changes nothing.",
    [Param("data", "Logger files: a folder, or one file", "folder", required=True, or_file=True, help="One mast per folder: the same files the mast analysis reads."),
     Param("booms", "Boom directions", "text", help="Where each boom points from the mast, in degrees from north: V1=0, V2=180. Leave empty if the files carry them or you do not know them."),
     Param("other_heights", "Leave out records that do not fit the other heights", "bool", default=True, advanced=True,
           help="Ice or wear can leave a cup turning at a small part of the wind for weeks. Such records are named either way."),
     Param("exclusions", "Exclusions already decided", "file", advanced=True, help="The CSV of the mast analysis: the sensors are then compared with it applied.")],
    run, gives="What to look at and what to do about it, which cup to use by wind direction, and a draft of exclusions that does nothing until you sign it.",
    label="Experimental", example=_example))
