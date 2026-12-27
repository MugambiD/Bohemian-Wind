"""Word report of a site baseline: what is there, what it rules out, what is known and what is not.

It calculates nothing: every figure is the baseline assessment's (environment.baseline_study), for a project or for a run on files
of the user's own. Findings come first, then the land with its map, the tables, what a visit has seen with its photos, and the open
points.

[COMPLIANCE] A screening record prepared by its user. Not an environmental impact assessment, and it says nowhere that a legal
requirement is met. The notice stands on the cover's page and at the end.
"""
from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

from ..environment import baseline as bl
from ..environment import baseline_study as bs
from ..environment import buildings
from ..environment import desk_baseline as dk
from .kit import NOTICE, Report

FLAG = ("A site baseline record is a screening record prepared by its user. It is not an environmental and social impact assessment, and it does not say that a legal requirement is met. "
        "The distances are provisional working values unless a line names the rule or the person they come from: local law, the authorities and the specialists of the site come first.")
MOST = 60


def _day(nm: dict) -> str:
    d = str(nm.get("date") or "")
    try:
        return f"{datetime.strptime(d, '%Y%m%d'):%d %B %Y}".lstrip("0")
    except ValueError:
        return d


def _m(v) -> str:
    return "none" if not v else f"{v:,.0f} m" if v < 10000 else f"{v / 1000:,.1f} km"


def photo(path: Path, most: int = 1100) -> bytes | None:
    """A photo as the record shows it: turned the right way up, made smaller, and without what the camera wrote into the file
    (its position, its time, its owner). None when the file cannot be read here."""
    try:
        from PIL import Image, ImageOps  # noqa: PLC0415
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((most, most))
            clean = Image.new("RGB", im.size)
            clean.paste(im)
            out = io.BytesIO()
            clean.save(out, "JPEG", quality=84)
            return out.getvalue()
    except Exception:  # noqa: BLE001  (a picture that cannot be read is named in the text instead)
        return None


def _what(name: str, label: str) -> str:
    """A feature in a table: its name and what it is. Its ID stands in a column of its own."""
    return f"{name}: {bl.low(label)}" if name else label


def _photo_table(doc, rows: list, folder: Path | None) -> None:
    from docx.shared import Cm, Pt  # noqa: PLC0415
    got, missing = [], []
    for title, status, note, names in rows:
        for name in [n.strip() for n in names.replace(",", ";").split(";") if n.strip()]:
            pic = photo(folder / Path(name).name) if folder is not None and (folder / Path(name).name).is_file() else None
            (got if pic else missing).append((title, status, note, name, pic))
    if got:
        doc.caption("Table", "Photos of the visit")
        t = doc.doc.add_table(rows=0, cols=2)
        t.autofit = False
        for i in range(0, len(got), 2):
            cells = t.add_row().cells
            for c, (title, status, note, name, pic) in zip(cells, got[i:i + 2]):
                c.width = Cm(7.9)
                p = c.paragraphs[0]
                p.add_run().add_picture(io.BytesIO(pic), width=Cm(7.4))
                q = c.add_paragraph()
                q.paragraph_format.space_after = Pt(6)
                r = q.add_run(f"{title}: {status.lower() or 'seen'}." + (f" {note}" if note else ""))
                r.font.size = Pt(8.5)
        doc._borders(t)                                         # noqa: SLF001
        doc.small("The photos are copies: what the camera wrote into the files (place, time, owner) is not carried into this document. Photograph buildings, not people.")
    if missing:
        doc.small("Named in the baseline, and not in the project's photo folder or not readable here: " + "; ".join(f"{m[3]} ({m[0]})" for m in missing[:20]) + ("…" if len(missing) > 20 else "") + ".")


def write(path, a: dict, b: bl.Baseline, picture, *, name: str, doc_id: str, date: datetime | None = None, by: dict | None = None, photos: Path | None = None, visit: dict | None = None,
          views: list | None = None, layout: str = "", history: list | None = None) -> Path:
    """The record as a Word file. a: baseline_study.assess()'s figures; picture: the file of the map."""
    date = date or datetime.now()
    nm = a.get("name") or {}
    stage = "Field baseline" if a["stage"] == "field" else "Desk baseline"
    doc = Report("Site Baseline Record", name, doc_id, [f"{stage}, revision {nm.get('rev', '?')}" + (f", {_day(nm)}" if nm else "")], date, by=by)
    about = a.get("about") or {}
    given = sorted({i.given or i.source for i in b.items if i.given or i.source})
    doc.control(basis=[("Baseline", f"{a['file']}: {len(b.items):,} features in {len(a['categories'])} categories"),
                       ("Format", "2: nature, heritage, aviation, defence and mining have no starting distance, the distance is asked" if a["format"] == 2 else "1, the earlier one: it brings a starting distance for each of nine categories whose distance the program now asks; each is a working value"),
                       ("Checked on the ground", "Nobody has checked it on the ground." if a["stage"] == "desk" else
                        (f"{visit['confirmed'] + visit['changed'] + visit['new']} features seen, {visit['not_visited']} not visited, {visit['gone']} gone" if visit else "Partly: see the chapter on the visit.")),
                       ("Known from", "; ".join(given[:6]) or "not said"),
                       ("Turbine", f"{a['tip_m']:g} m to the blade tip, rotor {a['rotor_m']:g} m: some distances follow from these"),
                       *([("Layout", layout)] if layout else [])])
    doc.flag(FLAG)
    n = len(a["open"])
    doc.cover_note(f"{n} point{'' if n == 1 else 's'} open, listed before the contents." if n else "No open points recorded.")
    doc.title("Open points")
    if n:
        doc.bullets([o["text"] for o in a["open"]])
    else:
        doc.small("None recorded.")
    doc.contents()

    doc.h1("What to look at first")
    if a["stage"] == "desk":
        doc.p("This is a desk baseline: nobody has checked it on the ground. It shows what maps, pictures and records hold, and that is not the same as what is there.")
    if a["findings"]:
        doc.bullets([f["text"] for f in a["findings"]])
    else:
        doc.p("Nothing that has to come before the tables below.")
    if a["turbines_stand"]:
        doc.table(["Turbine", "Where it stands", "IDs"], [[str(r["turbine"]), r["text"], ", ".join(r["features"])] for r in a["turbines_stand"][:MOST]], widths=[1.8, 11.3, 2.8],
                  caption="Turbines of the present layout that stand where the baseline does not want them", numeric_from=None)
        if len(a["turbines_stand"]) > MOST:
            doc.small(f"{len(a['turbines_stand']) - MOST} more in the program.")

    doc.h1("The land")
    doc.p(f"Of {bl.km2_text(a['area_km2'])} km² of project area, {a['left_km2']:.1f} km² ({a['left_pct']:.0f} %) is left for turbines after the baseline. Slope, wind speed and the search radius round the mast are not in this figure."
          + (f" {a['not_known']['text'][0].upper()}{a['not_known']['text'][1:]}." if a["not_known"]["n"] else ""))
    doc.kv([("Project area", f"{bl.km2_text(a['area_km2'])} km²"), ("No-build area", f"{a['no_build_km2']:.2f} km²: nothing may be built here, not even a road"),
            ("No-turbine area", f"{a['no_turbine_km2']:.2f} km²: the features, and the distance kept round each"),
            ("Edge of the project area", f"{a['edge_alone_km2']:.2f} km² more: the rotor stays {a['rotor_m'] / 2:g} m inside"), ("Land left, all together", f"{a['left_km2']:.2f} km²" + (f"; {bl.unknown_text(a['not_known']['n'])}" if a["not_known"]["n"] else "")),
            *([("Land left without the disputed", f"{a['left_without_disputed_km2']:.2f} km²")] if a.get("left_without_disputed_km2") is not None else [])], caption="The land, by what may stand on it")
    if a.get("withheld"):
        doc.p(a["withheld"]["text"])
        if a["withheld"]["areas"]:
            doc.table(["Area", "km²"], [[q["name"], f"{q['km2']:.2f}"] for q in a["withheld"]["areas"][:MOST]], widths=[12.0, 3.9], caption="Restricted areas shown without their reason", numeric_from=1)
    doc.figure(picture, "The project area with the no-build area, the no-turbine area and the land left", 15.0)
    c = a.get("costs_most")
    if c:
        doc.p(f"The constraint that costs the most is {bl.low(c['label'])}: {c['alone_km2']:.2f} km² that nothing else rules out.")

    doc.h1("What is there, and what it takes")
    doc.table(["What", "Count", "Known", "Distance kept", f"{bs.BY}, km²", f"{bs.ONLY}, km²", "Asked"],
              [[r["label"], f"{r['n']:,}", r["state"], bs.distance_text(r), f"{r['takes_km2']:.2f}", f"{r['alone_km2']:.2f}", r["asked"]] for r in a["categories"]],
              widths=[4.3, 1.3, 2.7, 2.2, 1.6, 1.8, 2.0], caption="Every category in the baseline")
    doc.small(bs.WHY_THREE + " “Confirmed present” means that a source shows it or a person has confirmed it. "
              f"Counted on cells of {a['cell_m']:g} m that add up to the project area, with every distance measured from the feature itself. Where something is, is told from the middle of the project area.")
    if a["features_alone"]:
        doc.table(["Feature", "Where", "Distance kept", f"{bs.ONLY}, km²", "ID"], [[_what(r["name"], r["label"]), r["where"], _m(r["distance_m"]), f"{r['alone_km2']:.2f}", r["id"]] for r in a["features_alone"][:8]],
                  widths=[4.7, 4.9, 2.0, 2.0, 2.3], caption="The single features that cost the most")

    doc.h1("The distances, and where they come from")
    doc.p("A distance is one of four things: a working value of the program (an engineering assumption, provisional), a value the user has set, a rule that applies to the site with where it is written, or a value derived from measurements.")
    doc.table(["What", "Distance kept", "Kind", "From"], [[r["label"], bs.distance_text(r), (r["distance_kind"] or "none yet") + (", provisional" if r["distance_provisional"] else ""), r["distance_source"]] for r in a["categories"]
                                                            if r["not_known"] or (r["distances_m"] and max(r["distances_m"]) > 0)], widths=[4.1, 2.0, 4.9, 4.9], caption="Distances kept", numeric_from=None)

    doc.h1("Distances somebody has stated")
    if a["stated"]:
        doc.p("A distance that an authority, an expert or a neighbour has stated for one place, or that the developer has promised in public, always holds. Each layout is checked against all of them, from the tower to the nearest point of the place.")
        doc.table(["Place", "Distance", "Stated by", "When and where", "Nearest turbine", "Kept"],
                  [[s["place"], _m(s["distance_m"]), (s["who"] or s["role_text"]) + (f" ({s['species']})" if s.get("species") else ""), ", ".join(x for x in (s["date"], s["document"]) if x) or "not given",
                    (f"{x['nearest']} at {_m(x['nearest_m'])}" if x and x["nearest"] is not None else "no layout"), ("yes" if x["kept"] else "NO") if x and x["kept"] is not None else ""]
                   for s in a["stated"] for x in ([q for q in s["layouts"] if q["now"]] or [None])], widths=[3.6, 1.9, 3.3, 3.2, 2.6, 1.3], caption="Stated distances and the present layout", numeric_from=None)
        other = [[s["place"], x["layout"], f"{x['nearest']} at {_m(x['nearest_m'])}", "yes" if x["kept"] else "NO"] for s in a["stated"] for x in s["layouts"] if not x["now"]]
        if other:
            doc.table(["Place", "Scenario", "Nearest turbine", "Kept"], other[:MOST], widths=[5.0, 5.0, 4.2, 1.7], caption="The same for every scenario kept in the project", numeric_from=None)
    else:
        doc.p("None is recorded.")

    r = a["receptors"]
    doc.h1("Homes and other places where people are")
    doc.p(f"{r['n']:,} receptor{'s' if r['n'] != 1 else ''} are handed to the noise and shadow flicker screening, one for each home or place: {r['homes']:,} said to be homes, {r['possible_homes']:,} building{'s' if r['possible_homes'] != 1 else ''} or settlement{'s' if r['possible_homes'] != 1 else ''} "
          f"known only from a map, and {r['others']:,} other place{'s' if r['others'] != 1 else ''} such as schools and clinics. A building on a map is not a home until somebody has looked.")
    d = a["dates"]
    if d["dated"]:
        doc.p(f"The sources are of {d['oldest'][:10]} to {d['newest'][:10]}." + (f" {d['old']:,} features come from a source more than {d['years']} years old and have not been seen on the ground since." if d["old"] else ""))

    doc.h1("What a visit has seen")
    if visit:
        doc.p(f"Between the desk baseline ({visit['desk']}) and this field baseline, the land left went from {visit['left_desk_km2']:.2f} to {visit['left_field_km2']:.2f} km² ({visit['change_km2']:+.2f} km²), and the homes from "
              f"{visit['receptors_desk']['homes']:,} to {visit['receptors_field']['homes']:,}.")
        doc.kv([("Confirmed", str(visit["confirmed"])), ("Changed", str(visit["changed"])), ("New", str(visit["new"])), ("Gone", str(visit["gone"])), ("Not visited", str(visit["not_visited"]))], caption="What was found")
        if visit["rows"]:
            doc.table(["Feature", "Where", "Change", "Effect on the land, km²", "ID"], [[_what(x["name"], x["label"]), x["where"], x["change"], f"{x['land_effect_km2']:+.3f}", x["id"]] for x in visit["rows"][:MOST]],
                      widths=[3.6, 3.6, 4.3, 2.2, 2.2], caption="What the visit changed, and what each change gives or takes of the land on its own")
            if visit["rows_all"] > MOST:
                doc.small(f"{visit['rows_all'] - MOST} more in the program.")
    elif a["stage"] == "field":
        doc.p("The baseline carries the statuses of a field check. The desk baseline it began from is not in this project, so the two are not compared.")
    else:
        doc.p("Nobody has been to the site for this baseline yet.")
    label = {k: c.label for k, c in bl.BY_KEY.items()}
    found = {"Verified": "seen", "Changed": "changed", "New": "new"}
    centre = bl.middle(b)
    # what is gone is told by the place it was at
    gone = [(g.get("name") or "", label.get(g.get("category"), "") or "Feature", bl.whereabouts(b, bl.Item("point", "", "point", [tuple(g["at"])], g.get("category"), ""), centre) if g.get("at") else "", g) for g in a.get("gone") or []]
    seen = [(_what(i.name, label[i.category]), bl.whereabouts(b, i, centre), found[i.status], i.date, i.notes, i.id) for i in b.items if i.status in found]
    seen += [(_what(nm_, what), where, "gone", g.get("date") or "", g.get("note") or "", str(g.get("id") or "")) for nm_, what, where, g in gone]
    if seen:
        doc.table(["Feature", "Where", "Found", "When", "Note", "ID"], [list(x) for x in seen[:MOST]], widths=[3.4, 3.4, 1.6, 1.9, 3.7, 1.9], caption="Every feature somebody has seen, and those that are gone", numeric_from=None)
        if len(seen) > MOST:
            doc.small(f"{len(seen) - MOST:,} more in the program.")
    title = lambda nm_, what, where, fid: f"{_what(nm_, what)}{', ' + where if where else ''} ({fid})"      # noqa: E731
    pics = [(title(i.name, label[i.category], bl.whereabouts(b, i, centre), i.id), i.status, i.notes, i.photo) for i in b.items if i.photo]
    pics += [(title(nm_, what, where, g.get("id")), "Gone", g.get("note") or "", g["photo"]) for nm_, what, where, g in gone if g.get("photo")]
    if pics:
        _photo_table(doc, pics, photos)

    doc.h1("Whose land it is, and who must agree")
    doc.table(["Outline", "km²", "Land", "Who must agree", "Asked"], [[x["called"], bl.km2_text(x["km2"]), x["tenure_text"], x["agree"] or "not known", x["asked"]] for x in a["areas"][:MOST]], widths=[4.0, 1.9, 3.0, 4.6, 2.4],
              caption="The project area, outline by outline")
    doc.small("As recorded by the user. Not a title search, and no statement about who holds a right.")

    if views:
        doc.h1("Places that look at the site")
        doc.table(["Place", "Where", "Turbines in view", "Nearest turbine, km"], [[_what(v["name"], v["label"]), v["where"], v["why"] if v["seen"] is None else f"{v['seen']} of {v['of']}", "" if v["nearest_km"] is None else f"{v['nearest_km']:.1f}"] for v in views[:MOST]],
                  widths=[5.2, 5.0, 3.1, 2.6], caption="How many turbines each place sees")
        doc.small("Blade tips in view over the bare ground, from 2 m above it. Trees and buildings may hide some.")

    doc.h1("What is not known")
    none = [x["label"] for x in a["empty"] if x["state"] == "none mapped"]
    unk = [x["label"] for x in a["empty"] if x["state"] == "unknown"]
    absent = [x["label"] for x in a["empty"] if x["state"] == "confirmed absent"]
    odd = [x["label"] for x in [*a["empty"], *a["categories"]] if x["state"] == "conflicting"]
    doc.kv([("Confirmed absent", "; ".join(absent) or "nothing"), *([("None shown here", "; ".join(x["label"] for x in a["empty"] if x["state"] == "none shown here") or "nothing")] if a.get("withheld") else []), ("None mapped", "; ".join(none) or "nothing"), ("Conflicting", "; ".join(odd) or "nothing"), ("Unknown", "; ".join(unk) or "nothing")], caption="The categories that are not in the baseline")
    doc.small("None mapped: the source was asked and holds none. That is not the same as none being there. Unknown: nobody has looked. Confirmed absent: a person looked and found none.")

    doc.h1("Sources and licences")
    if dk.from_osm(b):
        doc.p(f"{dk.OSM_NAME}" + (f", asked on {about['asked_at']}" if about.get("asked_at") else "") + (f"; the server's data as of {about['data_as_of'][:10]}" if about.get("data_as_of") else "") + ". "
              + dk.CREDIT + ". The files made from it are under the same licence when they are passed on.")
    if any(i.given == dk.MS_NAME for i in b.items):
        doc.p(buildings.ATTRIBUTION["microsoft"] + " Found by a machine in pictures from above: some may not be buildings, and the date of a picture is not given.")
    if given:
        doc.p("As the baseline names them: " + "; ".join(given[:20]) + ".")
    if history:
        doc.table(["File", "Baseline", "Revision", ""], [[h["name"], "Field" if h["n"] == 2 else "Desk", str(h["rev"]), "in use" if h.get("now") else ""] for h in history[-20:]], widths=[8.6, 2.6, 2.3, 2.4], caption="Revisions in the project", numeric_from=None)
    doc.flag(FLAG)
    doc.small(NOTICE)
    return doc.save(path)


def site_baseline(project, path, date: datetime | None = None) -> Path:
    """The record of the open project's baseline."""
    import tempfile  # noqa: PLC0415

    from .. import baselines, confidential, issuer  # noqa: PLC0415
    from ..environment import restrictions as restr  # noqa: PLC0415
    from ..environment import baseline_picture  # noqa: PLC0415
    from .build import _slug  # noqa: PLC0415
    o = confidential.outward(project)
    a, land, b = o.a, o.land, o.b
    date, name = date or datetime.now(), project.s["name"] or "Project"
    lay = project.result("layout") or {}
    turbines = [{"id": q["id"], "lat": q["lat"], "lon": q["lon"]} for q in lay.get("positions") or []]
    nm = a.get("name") or {}
    with tempfile.TemporaryDirectory(prefix="bw_record_") as tmp:
        pic = Path(tmp) / "baseline.png"
        baseline_picture.draw(pic, b, land, a, f"Baseline assessment: {name}", f"{'Field' if a['stage'] == 'field' else 'Desk'} baseline, revision {nm.get('rev', '?')}, {_day(nm)}", turbines, [restr.to_stated(r) for r in o.rows if restr.is_plain(r)],
                              dk.credit_line(b), entries_=baselines.register_shapes(project, a, land, o.rows), withheld=confidential.drawn(o))
        return write(path, a, b, pic, name=name, doc_id=f"BAS-{_slug(name)}-{date:%Y%m%d}", date=date, by=issuer.details(project), photos=project.folder / "constraints" / "photos",
                     visit=a.get("visit"), views=a.get("views"), history=a.get("history"),
                     layout=(f"{lay['n_placed']} turbines, {lay['capacity_mw']:.1f} MW, of {lay.get('at', '')}" + (", out of date" if project.stale_reason("layout") else "")) if turbines else "")
