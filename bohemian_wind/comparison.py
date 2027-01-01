"""One table for every layout of a project: energy, losses, lengths, homes over a limit, the land by its state, capital, cost of energy and return,
with what changed against one of them and why.

The layouts are the kept scenarios and the one in use where it is not kept. Every figure is read from the one record it belongs to: the energy from
the layout's own run, the ground from landstates.py and the costs from economics/record.py on the costs and terms of the project as they stand now.
The changes are taken apart by the parts that make the figure, so that the parts add up to it:

    energy            the megawatts, the wind at the places (or another turbine), the wakes, the other losses
    cost of energy    the yearly cost and the energy

A part is the change of its factor's logarithm times the logarithmic mean of the two totals (Ang, 2004, LMDI): it leaves no rest, and the order of the
parts does not matter.

There is no score and no rank, and no colour says which one is better: what counts is the developer's decision. The one the developer has chosen can be
marked (choose), and the reports then name it as chosen by the developer.

[COMPLIANCE] Screening estimates on the developer's own costs and records. No layout is recommended.
"""
from __future__ import annotations

import math
from datetime import datetime

from . import APP_NOTICE, layouts

IN_USE = "Layout in use"
GROUPS = (("energy", "Energy"), ("lengths", "Roads, cables and line"), ("homes", "Homes"), ("land", "Ground under the turbines"), ("money", "Costs"))


def _parts(a: float, b: float, factors: dict) -> dict:
    """The change from a to b by its factors {name: (then, now)}, whose products give a and b: parts that add up to b - a."""
    mean = a if abs(b - a) < 1e-12 * max(abs(a), abs(b), 1.0) else (b - a) / math.log(b / a)
    return {n: mean * math.log(q1 / q0) if q0 > 0 and q1 > 0 else 0.0 for n, (q0, q1) in factors.items()}


def _of(project, lay: dict, name: str, screening: dict | None, k: dict | None) -> dict:
    """The figures of one layout, by the keys of the rows."""
    from . import landstates  # noqa: PLC0415
    from .economics import record  # noqa: PLC0415
    from .energy import exceedance  # noqa: PLC0415
    from .energy import record as energy_record  # noqa: PLC0415
    e = layouts.energy(k) if k else energy_record.of(lay)
    v = {"turbines": lay["n_placed"], "capacity_mw": lay["capacity_mw"], "gross_gwh": lay["gross_gwh"], "wake_loss_pct": lay["wake_loss_pct"], "other_loss_pct": lay["other_loss_pct"], "p50_gwh": lay["p50_gwh"]}
    if k:
        p90, instead = layouts.p90(project, k)
    else:
        p90, instead = exceedance.kept_layout({"p90_10_year_gwh": (lay.get("uncertainty") or {}).get("p90_10_year"), "exceedance_withheld": (lay.get("uncertainty") or {}).get("withheld"), "positions": lay["positions"]}, lay)
    v["p90_gwh"], says = p90, {}
    if p90 is None:
        says["p90_gwh"] = instead or "not worked out"
    c = record.figure(project, lay if k or name != IN_USE else None, name if k else "") or {}
    if not c.get("km") or "road" not in c["km"]:                  # nobody has given a cost table: the lengths are there all the same
        try:
            q, how, _ = record.quantities(project, lay, own=not k and name == IN_USE)
            on = {"on": f"{c['on']}, on {c['lengths']}"} if c.get("km") else {}
            c = {**c, **on, "lengths": how, "km": {n: float(q[n].value) for n in ("road", "cable", "line") if n in q}}
        except (ValueError, OSError, KeyError):
            pass
    for q, label in (("road", "road_km"), ("cable", "cable_km"), ("line", "line_km")):
        v[label] = (c.get("km") or {}).get(q)
    v.update(capital=c.get("capital"), cost_of_energy=c.get("cost_of_energy"), irr_pct=c.get("irr_pct"))
    if c.get("why"):
        says["cost_of_energy"] = c["why"]
    if screening:
        v.update(noise_homes_over=screening.get("noise_homes_over"), noise_highest_dba=screening.get("noise_highest_dba"), flicker_homes_over=screening.get("flicker_homes_over"))
    else:
        says.update({q: "not screened" for q in ("noise_homes_over", "noise_highest_dba", "flicker_homes_over")})
    ground = landstates.of(project, lay) or {}
    for s in landstates.STATES if ground.get("states") else ():
        v[f"land:{s}"], says[f"land:{s}"] = ground["states"][s]["turbines"], f"{ground['states'][s]['mw']:,.1f} MW"
    return {"values": v, "says": says, "electrical": e["electrical"]["how"], "lengths": c.get("lengths"), "currency": c.get("currency"), "on": c.get("on"), "ground": ground.get("said") or ground.get("why"),
            "noise_limit_dba": (screening or {}).get("noise_limit_dba")}


def _columns(project) -> list:
    """[(name, layout in the shape of a result, its screening, the kept record or None)] with the layout in use first where nobody has kept it."""
    out, now = [], layouts.current(project)
    lay = project.result("layout")
    if lay and lay.get("positions") and now is None and project.status("layout") == "done":
        env = project.result("environment") if project.status("environment") == "done" else None
        nz, fl = (env or {}).get("noise") or {}, (env or {}).get("flicker") or {}
        out.append((IN_USE, lay, {"noise_limit_dba": nz.get("limit_dba"), "noise_homes_over": nz.get("over_limit"), "noise_highest_dba": nz.get("highest_dba"), "flicker_homes_over": fl.get("over_limit")} if env else None, None))
    for x in layouts.listing(project):
        k = layouts.kept(project, x["name"])
        out.append((k["name"], layouts.layout_of(project, x["name"]), k.get("screening"), k))
    return out


def _signed(v: float, digits: int = 2) -> str:
    return f"{v:+,.{digits}f}".replace("-", "−")


def _some(items: list, most: int = 5) -> str:
    return ", ".join(items[:most]) + (f" and {len(items) - most} more" if len(items) > most else "")


def _changed(a: dict, b: dict) -> list:
    """What is different between two layouts, in words: turbines moved, taken out and added, another turbine, another basis."""
    pa, pb = ({str(q["id"]): q for q in x["positions"]} for x in (a, b))
    gone, new = [i for i in pa if i not in pb], [i for i in pb if i not in pa]
    moved = [(i, math.hypot(pb[i]["x"] - pa[i]["x"], pb[i]["y"] - pa[i]["y"])) for i in pa if i in pb and pa[i].get("x") is not None and pb[i].get("x") is not None]
    moved = [(i, d) for i, d in moved if d > layouts.MOVED_M]
    out, ta, tb = [], a.get("turbine") or {}, b.get("turbine") or {}
    if ta and tb and (ta.get("name"), ta.get("hub_m"), ta.get("rotor_m"), ta.get("rated_kw")) != (tb.get("name"), tb.get("hub_m"), tb.get("rotor_m"), tb.get("rated_kw")):
        out.append(f"{tb.get('name')}, hub {tb.get('hub_m'):g} m, in place of {ta.get('name')}, hub {ta.get('hub_m'):g} m")
    if moved and len(moved) >= max(6, 0.6 * len(pa)):
        out.append(f"{len(moved)} of {len(pa)} turbines stand elsewhere, {min(d for _, d in moved):,.0f} to {max(d for _, d in moved):,.0f} m away")
    elif moved:
        out.append("moved: " + _some([f"{i} by {d:,.0f} m" for i, d in moved]))
    if gone:
        out.append("without " + _some(gone))
    if new:
        out.append("with " + _some(new) + " added")
    return out or ["the turbines stand in the same places"]


def _why(a: dict, b: dict, A: dict, B: dict) -> list:
    """Why the figures differ, in sentences whose parts add up. a, b: layouts; A, B: what _of says of them."""
    out, va, vb = [], A["values"], B["values"]
    same = (a.get("turbine") or {}).get("name") == (b.get("turbine") or {}).get("name") and (a.get("turbine") or {}).get("hub_m") == (b.get("turbine") or {}).get("hub_m")
    d = vb["p50_gwh"] - va["p50_gwh"]
    if abs(d) >= 0.005 and va["p50_gwh"] > 0 and vb["p50_gwh"] > 0:
        per = [v["gross_gwh"] / v["capacity_mw"] for v in (va, vb)]
        wake = [1.0 - v["wake_loss_pct"] / 100.0 for v in (va, vb)]
        rest = [v["p50_gwh"] / (v["gross_gwh"] * w) for v, w in zip((va, vb), wake)]
        p = _parts(va["p50_gwh"], vb["p50_gwh"], {"mw": (va["capacity_mw"], vb["capacity_mw"]), "wind": tuple(per), "wake": tuple(wake), "rest": tuple(rest)})
        n = vb["turbines"] - va["turbines"]
        words = {"mw": (f"{abs(n)} turbine{'s' if abs(n) != 1 else ''} {'more' if n > 0 else 'fewer'}" if n else "another rated power"),
                 "wind": ("windier places" if p["wind"] > 0 else "less windy places") if same else "another turbine and its places", "wake": "less wake loss" if p["wake"] > 0 else "more wake loss", "rest": "other losses"}
        told = [f"{_signed(v)} {words[k]}" for k, v in p.items() if abs(v) >= max(0.005, 0.02 * abs(d))]
        out.append(f"Energy {_signed(d)} GWh a year ({_signed(100 * d / va['p50_gwh'])} %): {', '.join(told)}.")
    ca, cb = va.get("cost_of_energy"), vb.get("cost_of_energy")
    if ca and cb and A["currency"] == B["currency"] and abs(cb - ca) >= 0.005:
        p = _parts(ca, cb, {"cost": (ca * va["p50_gwh"], cb * vb["p50_gwh"]), "energy": (1.0 / va["p50_gwh"], 1.0 / vb["p50_gwh"])})
        told = [f"{_signed(v)} {w}" for v, w in ((p["cost"], "higher costs" if p["cost"] > 0 else "lower costs"), (p["energy"], "less energy" if p["energy"] > 0 else "more energy")) if abs(v) >= 0.005]
        out.append(f"Cost of energy {_signed(cb - ca)} {B['currency']} per MWh: {', '.join(told)}.")
    for key, one, many in (("noise_homes_over", "home", "homes"), ("flicker_homes_over", "home", "homes")):
        x, y = va.get(key), vb.get(key)
        if x is not None and y is not None and x != y:
            out.append(f"{abs(y - x):,.0f} {'more' if y > x else 'fewer'} {one if abs(y - x) == 1 else many} over {'the noise level' if key[0] == 'n' else 'a flicker limit'}.")
    states = [k for k in vb if k.startswith("land:") and va.get(k) is not None and vb[k] != va[k]]
    if states:
        out.append("Ground: " + ", ".join(f"{_signed(vb[k] - va[k], 0)} {k[5:]}" for k in states) + ".")
    return out


def _mind(a: dict, b: dict, A: dict, B: dict, name_a: str) -> list:
    """What makes two layouts hard to compare: another wind, other losses, rough lengths, another noise level."""
    out = []
    ka, kb = a.get("rests") or {}, b.get("rests") or {}
    for what, key in (("wind", "wind"), ("wake model", "wake_model"), ("losses", "losses")):
        if key in ka and key in kb and ka[key] != kb[key] and not (key == "losses" and A["electrical"] != B["electrical"]):
            out.append(f"It does not rest on the same {what} as {name_a}: part of the difference comes from that.")
    if A["electrical"] != B["electrical"]:
        out.append(f"One of the two holds the electrical loss of its own cables and line, the other the one that the table assumes. That is part of the difference to {name_a}.")
    if A["lengths"] and B["lengths"] and A["lengths"] != B["lengths"]:
        out.append(f"Its roads and cables are {B['lengths']}, those of {name_a} are {A['lengths']}.")
    if A["noise_limit_dba"] and B["noise_limit_dba"] and A["noise_limit_dba"] != B["noise_limit_dba"]:
        out.append(f"Its homes were screened at {B['noise_limit_dba']:g} dB(A), those of {name_a} at {A['noise_limit_dba']:g}.")
    return out


ROWS = (("energy", "turbines", "Turbines", "", 0), ("energy", "capacity_mw", "Capacity", "MW", 1), ("energy", "gross_gwh", "Gross energy", "GWh a year", 1), ("energy", "wake_loss_pct", "Wake loss", "%", 2),
        ("energy", "other_loss_pct", "Other losses", "%", 2), ("energy", "p50_gwh", "Net energy, P50", "GWh a year", 1), ("energy", "p90_gwh", "P90 over ten years", "GWh a year", 1),
        ("lengths", "road_km", "Roads", "km", 1), ("lengths", "cable_km", "Cables", "km", 1), ("lengths", "line_km", "Line to the grid", "km", 1),
        ("homes", "noise_homes_over", "Homes over the noise level", "", 0), ("homes", "noise_highest_dba", "Highest noise level", "dB(A)", 1), ("homes", "flicker_homes_over", "Homes over a flicker limit", "", 0),
        ("money", "capital", "Capital", "", 0), ("money", "cost_of_energy", "Cost of energy", "per MWh", 2), ("money", "irr_pct", "Return at the tariff of the project", "%", 1))


def table(project, base: str = "") -> dict:
    """{"base", "layouts": [{"name", "in_use", "chosen", "kept", "values", "says", "changed", "why", "mind"}], "rows": [{"group", "key", "label", "unit",
    "digits"}]}. A row that no layout has a figure for is left out."""
    from . import landstates  # noqa: PLC0415
    cols, now, reg = _columns(project), layouts.current(project), layouts._registry(project)      # noqa: SLF001
    out = []
    for name, lay, screening, k in cols:
        basis = (k or {}).get("basis") or {}
        lay = {**lay, "rests": {"wind": basis.get("wind"), "wake_model": basis.get("wake_model"), "losses": [r for r in basis.get("losses") or [] if r.get("group") != "Electrical"] if isinstance(basis.get("losses"), list) else None} if k
               else {"wind": lay.get("based_on"), "wake_model": lay.get("wake_model"), "losses": [r for r in lay.get("losses") or [] if r.get("group") != "Electrical"]}}
        q = reg.get(layouts._key(project, name)) or {} if k else {}                                # noqa: SLF001
        out.append({"name": name, "kept": bool(k), "in_use": name == now or not k, "chosen": bool(q.get("chosen")), "chosen_at": q.get("chosen"), "parent": (k or {}).get("parent"), "saved": (k or {}).get("saved"),
                    **_of(project, lay, name, screening, k), "_lay": lay})
    if not out:
        return {"base": None, "layouts": [], "rows": [], "groups": [], "notice": APP_NOTICE}
    ref = next((x for x in out if x["name"] == base), None) or next((x for x in out if x["kept"]), out[0])
    for x in out:
        if x is ref:
            x.update(changed=[], why=[], mind=[])
        else:
            x.update(changed=_changed(ref["_lay"], x["_lay"]), why=_why(ref["_lay"], x["_lay"], ref, x), mind=_mind(ref["_lay"], x["_lay"], ref, x, ref["name"]))
    for x in out:
        del x["_lay"]
    cur = next((x["currency"] for x in out if x["currency"]), "")
    rows = [{"group": g, "key": k, "label": n, "unit": f"{cur}{' ' + u if u else ''}".strip() if g == "money" and k != "irr_pct" else u, "digits": d} for g, k, n, u, d in ROWS]
    at = next(i for i, r in enumerate(rows) if r["group"] == "money")
    rows[at:at] = [{"group": "land", "key": f"land:{s}", "label": landstates.ON[s][:1].upper() + landstates.ON[s][1:] if s in landstates.ON else s, "unit": "turbines", "digits": 0} for s in landstates.STATES]
    rows = [r for r in rows if any(x["values"].get(r["key"]) not in (None, 0) or (x["values"].get(r["key"]) == 0 and not r["key"].startswith("land:")) for x in out)]
    return {"base": ref["name"], "layouts": out, "rows": rows, "groups": [[k, n] for k, n in GROUPS if any(r["group"] == k for r in rows)], "currency": cur, "notice": APP_NOTICE}


def words(t: dict) -> list:
    """The table as lines for a terminal: a row for each figure, a column for each layout, then what changed and why."""
    if not t["layouts"]:
        return ["The project has no layout yet: run Layout and energy, or keep a scenario."]
    L = t["layouts"]
    heads = [x["name"] + (" (chosen)" if x["chosen"] else " (in use)" if x["in_use"] else "") for x in L]
    left = max([len(f"{r['label']}, {r['unit']}" if r["unit"] else r["label"]) for r in t["rows"]] + [10])
    wide = [max(len(h), 12) for h in heads]
    out = [" " * left + "  " + "  ".join(h.rjust(w) for h, w in zip(heads, wide))]
    for g, title in t["groups"]:
        out.append(title)
        for r in (r for r in t["rows"] if r["group"] == g):
            cells = ["–" if x["values"].get(r["key"]) is None else f"{x['values'][r['key']]:,.{r['digits']}f}" for x in L]
            out.append((f"{r['label']}, {r['unit']}" if r["unit"] else r["label"]).ljust(left) + "  " + "  ".join(c.rjust(w) for c, w in zip(cells, wide)))
    for x in L:
        if x["name"] != t["base"]:
            out += ["", f"{x['name']} against {t['base']}: {'; '.join(x['changed'])}."] + ["  " + w for w in x["why"]] + ["  Mind: " + w for w in x["mind"]]
    return out + ["", t["notice"]]


def choose(project, name: str, on: bool = True) -> dict:
    """Marks the scenario that the developer has chosen, or takes the mark off. One at most carries it; no figure changes."""
    key = layouts._key(project, name)                              # noqa: SLF001
    layouts.kept(project, name)                                    # one that is not kept is said in words
    reg = layouts._registry(project)                               # noqa: SLF001
    for k, r in reg.items():
        r.pop("chosen", None)
        if on and k == key:
            r["chosen"] = f"{datetime.now():%Y-%m-%d %H:%M}"
    layouts._write_registry(project, reg)                          # noqa: SLF001
    return table(project)


def chosen(project) -> tuple:
    """(the scenario that the developer has marked as chosen, when), or (None, None)."""
    r = next((r for r in layouts._registry(project).values() if r.get("chosen")), None)      # noqa: SLF001
    return (r["name"], r["chosen"]) if r else (None, None)


def which(project) -> dict | None:
    """What a report on the layout says of the developer's choice: None where nothing is marked, else {"name", "day", "in_use", "here", "said"}. A report
    describes the layout in use, so it says when that is not the chosen one."""
    name, at = chosen(project)
    if not name:
        return None
    now, day = layouts.current(project), f"{datetime.strptime(at, '%Y-%m-%d %H:%M'):%d %B %Y}".lstrip("0")
    said = f"“{name}”, chosen by the developer on {day}"
    return {"name": name, "day": day, "in_use": now, "here": now == name,
            "said": said + ("" if now == name else f". The figures here are those of the layout in use, {f'“{now}”' if now else 'which is not kept as a scenario'}")}


def open_point(project) -> list:
    """The open point of a project whose layout in use is not the one its developer has chosen."""
    w = which(project)
    if not w or w["here"]:
        return []
    used = f"“{w['in_use']}”" if w["in_use"] else "another, not kept as a scenario"
    return [f"The developer has chosen the layout “{w['name']}” ({w['day']}), and the one in use is {used}. "
            "The reports describe the one in use: restore the chosen one under Scenarios, or choose the one in use."]
