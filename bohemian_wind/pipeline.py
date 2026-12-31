"""One run: convert RLD (if needed), read exports, check, analyse, write outputs."""
from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import APP_NAME, __version__
from . import convert as conversions
from . import heights as _heights
from . import odd_cup, paths
from . import settings as site_settings
from . import unopened as _unopened
from .analysis import analyse
from .points import VISIT_PAD
from .convert import convert_tree, find_rld_folders, find_sympro, is_sympro_running, pending_rld
from .qc import build_sensors, flag_periods, flag_summary, recovery_by_month, run_qc
from .report import write_excel, write_html, write_meta, write_timeseries
from .sympro import channel_changes, find_exports, read_dataset


class PipelineError(Exception):
    """A problem the user can fix; the message says how."""


def safe_name(s: str) -> str:
    s = re.sub(r"[^\w\-. ]+", "_", str(s)).strip().strip(".")
    return re.sub(r"\s+", "_", s)[:60] or "site"


BELOW_A_RUN = 40            # characters that the longest file name below the folder of a run takes, "figures" and its slashes with it


def run_folder_name(runs, name: str) -> str:
    """<name>_<date-time> for a run in the folder `runs`. Where that lies so deep that Windows would not open the figures of the
    run, the name is cut: it only helps to find the run, and the run itself holds the full one."""
    stamp = f"_{datetime.now():%Y%m%d-%H%M%S}"
    room = paths.WINDOWS_PATH_LIMIT - len(os.path.abspath(runs)) - 1 - len(stamp) - BELOW_A_RUN
    return safe_name(name)[:max(4, room)].rstrip("_. ") + stamp


def new_run_folder(output_root, name: str) -> Path:
    """runs/<name>_<date-time>, made here. Two runs started within the same second get folders of their own."""
    from .folders import fresh_folder  # noqa: PLC0415
    runs = Path(output_root) / "runs"
    return fresh_folder(runs, run_folder_name(runs, name), sep="-")


def default_output(input_dir) -> Path:
    return Path(input_dir).parent / "Bohemian Wind QC outputs"


def default_settings(input_dir, output_root=None) -> Path:
    """Where a run looks for the site settings file of this data folder."""
    root = Path(output_root) if output_root else default_output(input_dir)
    return root / site_settings.FOLDER / f"{safe_name(Path(input_dir).name)}.json"


_sha256 = conversions.content


def extra_rows(extras) -> list:
    """[((role, name, bytes, sha256), path)] of the other files a result depends on, each file once."""
    out, seen = [], set()
    for role, p in extras:
        p = Path(p)
        if p.is_file() and p.resolve() not in seen:
            seen.add(p.resolve())
            out.append(((role, p.name, p.stat().st_size, _sha256(p)), p))
    return sorted(out, key=lambda x: x[0][:2])


def write_inventory(path: Path, input_dir: Path, converted_dir: Path, txt_files, output_root: Path, extras=()) -> dict:
    """SHA-256 of every file in the data folder, of every converted export read and of every other file the result
    depends on (extras: [(role, path)], such as a header sheet or a settings file kept elsewhere), so a result can be
    traced to its exact inputs. The inventory's own hash fingerprints the whole set."""
    rows, skip = [], Path(output_root).resolve()
    # outputs kept inside the data folder are not inputs; a data folder kept inside a project folder is all input
    data_inside_outputs = Path(input_dir).resolve().is_relative_to(skip)
    top = Path(paths.shown(input_dir))
    if top.is_file():
        top = top.parent
    for p in sorted(paths.files(input_dir)) if input_dir.is_dir() else [input_dir]:
        try:
            if not data_inside_outputs and Path(paths.shown(p.resolve())).is_relative_to(skip):
                continue
        except OSError:
            continue
        try:
            mark = _sha256(p)
        except OSError:                        # named in the findings; the list of inputs says that it was not read
            mark = "not opened"
        rows.append(("data folder", Path(paths.shown(p)).relative_to(top).as_posix(), p.stat().st_size, mark))
    conv = converted_dir.resolve() if converted_dir.exists() else None
    for p in txt_files:
        if conv is not None and p.resolve().is_relative_to(conv):
            rows.append(("converted export", p.resolve().relative_to(conv).as_posix(), p.stat().st_size, _sha256(p)))
    seen = Path(input_dir).resolve()
    rows += [r for r, p in extra_rows(extras) if data_inside_outputs or not p.resolve().is_relative_to(seen)]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["role", "file", "bytes", "sha256"])
    w.writerows(rows)
    text = buf.getvalue()
    # bytes, not text mode: Windows would turn \n into \r\n and the file would no longer match its fingerprint
    path.write_bytes(text.encode("utf-8"))
    return {"file": path.name, "files": len(rows), "bytes": sum(r[2] for r in rows),
            "data_folder_files": sum(r[0] == "data folder" for r in rows),
            "converted_exports": sum(r[0] == "converted export" for r in rows),
            "inventory_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}


def run(input_dir, output_root=None, sympro_path=None, password: str = "", convert: bool = True,
        export_timeseries: bool = True, site_name: str | None = None, settings_path=None,
        log=print, progress=None, work_height=None, unopened=(), exclusions=None, other_heights: bool = True) -> dict:
    t0 = time.time()
    input_dir = Path(input_dir)
    single = input_dir if input_dir.is_file() else None               # one export given by itself
    if single is not None and single.suffix.lower() == ".rld":
        raise PipelineError("Choose the folder that holds the .rld files, not one of them: NRG's own program converts them a folder at a time.")
    if single is None and not input_dir.is_dir():
        raise PipelineError(f"Folder not found: {input_dir}")
    output_root = Path(output_root) if output_root else default_output(input_dir)
    run_dir = new_run_folder(output_root, input_dir.name)
    log_path = run_dir / "run.log"

    def say(msg: str):
        # written line by line, so a run that fails still leaves its log
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now():%H:%M:%S}  {msg}\n")
        log(msg)

    say(f"{APP_NAME} v{__version__}")
    say(f"Input:  {input_dir}")
    say(f"Output: {run_dir}")
    rld_groups = {} if single else find_rld_folders(input_dir)
    raw = [f for group in rld_groups.values() for f in group]
    n_rld, name = len(raw), safe_name(input_dir.name)
    converted_dir = conversions.home(output_root, input_dir, name, make=bool(raw)) or output_root / "converted" / name          # what was made of this very folder
    shut = list(unopened)                      # files that could not be opened, each with the reason (unopened.py)
    txt_in = [single] if single else find_exports(input_dir, blocked=shut)
    say(f"Found {n_rld} RLD file{'' if n_rld == 1 else 's'} in {len(rld_groups)} folder{'' if len(rld_groups) == 1 else 's'} and {len(txt_in)} TXT file{'' if len(txt_in) == 1 else 's'}.")
    conversion = None
    if n_rld and convert and not pending_rld(input_dir, converted_dir):
        say(f"All {n_rld} RLD files were converted in an earlier run; SymPRO Desktop is not needed this time.")
        conversion = convert_tree(input_dir, converted_dir, sympro_exe="", log=lambda m: None)
        say(f"  {conversion['txt_files']} TXT files available; {len(conversion['failure_logs'])} conversion failure logs.")
    elif n_rld and convert:
        exe = find_sympro(sympro_path)
        already = conversions.texts(converted_dir, input_dir, raw)
        if not exe:
            if not txt_in and not already:
                raise PipelineError(
                    "RLD files need NRG SymphoniePRO Desktop to convert them, and it was not found. "
                    "Install it (free from NRG Systems) or set its path, then run again. "
                    "Alternatively export the RLD files to TXT in SymPRO Desktop and select that folder.")
            say("SymPRO Desktop not found: using TXT files already available.")
        else:
            if is_sympro_running():
                raise PipelineError("SymPRO Desktop is open. Close it, then run again (its converter cannot run alongside the window).")
            say(f"Converting with {exe}")
            say(f"Converted TXT files go to {converted_dir}")
            conversion = convert_tree(input_dir, converted_dir, exe, password=password, log=say)
            for e in conversion["errors"]:
                say(f"  WARNING {e}")
            say(f"  {conversion['txt_files']} TXT files available; {len(conversion['failure_logs'])} conversion failure logs.")
    # every export in the input folder, plus what was made of its raw files and archives and is not exported there already
    seen = {p.name.lower() for p in txt_in}
    txt_files = list(txt_in) + [p for p in conversions.texts(converted_dir, input_dir, raw) if p.name.lower() not in seen]
    failed = []
    if raw:                                    # a raw file without a text is told with its real reason, never as a gap
        failed = conversion["not_converted"] if conversion else conversions.not_converted(converted_dir, raw, "NRG's SymPRO Desktop, which converts it, was not found on this computer" if convert else "the conversion was switched off")
        failed = [(f, f"NRG's converter does not take a path of {len(paths.shown(f))} characters" if convert and paths.too_long(f) else why) for f, why in failed if f"{f.stem.lower()}_meas.txt" not in seen]
        if failed:
            say(f"  {len(failed):,} of {n_rld:,} RLD files have no text: " + "; ".join(f"{n:,}: {why}" for why, n in Counter(w for _, w in failed).most_common(3)) + ".")
    if not txt_files:
        why = "; ".join(f"{w} ({n:,} file{'s' if n != 1 else ''})" for w, n in Counter(w for _, w in failed).most_common(3))
        raise PipelineError(f"No text to read: none of the {n_rld:,} .rld files was converted. {why}." if failed else "No SymphoniePRO text exports were found in this folder.")

    say(f"Reading {len(txt_files)} export files ...")
    try:
        ds = read_dataset(txt_files, log=say, progress=progress)
    except ValueError as e:
        raise PipelineError(str(e)) from e
    if failed and conversion is None:           # nobody converted here: a day that another export covers is not missing
        there = set(ds.data.index.strftime("%Y-%m-%d"))
        failed = [(f, why) for f, why in failed if not any(f"{d:%Y-%m-%d}" in there for d in _unopened.days_in(f.name)[:1])]
    shut = _unopened.rows([*shut, *failed, *ds.unread])
    if shut:
        _unopened.save(run_dir, shut)
        say(f"  {_unopened.finding(shut)}")
    say(f"  {len(ds.data):,} records, {ds.data.index[0]:%Y-%m-%d} to {ds.data.index[-1]:%Y-%m-%d}; "
        f"{len(ds.columns)} data columns; {ds.duplicates_removed:,} repeated records merged.")
    if len(ds.conflict_times):
        say(f"  {len(ds.conflict_times):,} timestamps where overlapping files disagree ({ds.conflict_rows:,} records): "
            "quarantined, flagged 'conflict'.")
    chk = ds.site_checks
    if chk.get("coordinates"):
        lat, lon, n = chk["coordinates"][0]
        where = (f"{'all ' if n > 1 else ''}{n:,} file{'s' if n != 1 else ''} with coordinates: {lat:.6f}, {lon:.6f}"
                 if len(chk["coordinates"]) == 1 else
                 f"{len(chk['coordinates'])} positions in the files, up to {chk['spread_m']:,.0f} m apart")
        zones = ", ".join(z for z, _ in chk.get("time_zones", [])) or "not given"
        say(f"  Location: {where}; logger time zone {zones}.")
    settings_file = Path(settings_path) if settings_path else default_settings(input_dir, output_root)
    if settings_path or settings_file.is_file():
        try:
            notes = site_settings.apply(ds, site_settings.load(settings_file), settings_file)
        except site_settings.SettingsError as e:
            raise PipelineError(str(e)) from e
        say(f"Site settings from {settings_file}:")
        for n in notes:
            say(f"  {n}")
    say("Fingerprinting input files ...")
    inputs = write_inventory(run_dir / "inputs.csv", input_dir, converted_dir, txt_files, output_root, ([("site settings", settings_file)] if settings_file else [])
                             + ([("exclusions decided by an engineer", exclusions)] if exclusions else []))
    say(f"  {inputs['files']:,} file{'s' if inputs['files'] != 1 else ''}, SHA-256 in inputs.csv; "
        f"input set fingerprint {inputs['inventory_sha256'][:16]}.")
    sensors = build_sensors(ds)
    say("Measurement points: " + ", ".join(s.label for s in sensors if s.kind != "other"))
    pts = ds.points
    for a, b, n in pts.get("visits", []):
        when = (f"at {a + VISIT_PAD:%Y-%m-%d %H:%M}" if b - a <= 2 * VISIT_PAD else
                f"between {a + VISIT_PAD:%Y-%m-%d %H:%M} and {b - VISIT_PAD:%Y-%m-%d %H:%M}")
        say(f"  Site visit: {n} channel setting change{'s' if n != 1 else ''} {when}; records from "
            f"{a:%Y-%m-%d %H:%M} to {b:%Y-%m-%d %H:%M} flagged as maintenance.")
    if pts.get("moved"):
        say("  Sensors that changed logger channel, merged by serial number: " + ", ".join(pts["moved"]))
    if pts.get("rescaled"):
        say(f"  {pts['rescaled']} earlier configurations re-expressed with the latest calibration of the same sensor.")
    if pts.get("excluded"):
        say("  Not analysed (temporary configurations, under a day of data): " + ", ".join(pts["excluded"]))
    say("Running quality checks ...")
    qcr = run_qc(ds, sensors)
    from .loggers.toa5_mast import still_spells  # noqa: PLC0415
    spells = still_spells(ds.data, sensors, qcr)                    # a dead cup in a calm hour too: every reader has this check
    for r in spells[spells["days"] >= 1.0].to_dict("records") if len(spells) else []:
        say(f"  {r['sensor']}: dead or fixed for {r['days']:.1f} days from {r['from']:%d %b %Y}, reading {r['reading']}")
    odd = odd_cup.flag(ds.data, sensors, qcr, on=other_heights)     # a cup that the other heights speak against
    for n in odd_cup.told(odd):
        say(f"  {n}")
    layer = None
    if exclusions:                                                  # what an engineer decided, after the automatic checks (exclusions.py)
        from . import exclusions as _exclusions  # noqa: PLC0415
        try:
            layer = _exclusions.apply(exclusions, ds, qcr, sensors)
        except _exclusions.ExclusionError as e:
            raise PipelineError(str(e)) from e
        ds, qcr, sensors = layer.ds, layer.qc, layer.sensors
        _exclusions.write(layer, run_dir)
        for n in layer.notes + layer.cautions:
            say(f"  {n}")
    say("Analysing wind statistics ...")
    an = analyse(ds, qcr, sensors)
    advice = {}
    if an.get("heights"):
        try:
            advice = _heights.assess(an["heights"], qcr["time"], _heights.chosen(an["heights"], work_height), _heights.lost_to_faults(qcr, sensors))
        except ValueError as e:
            raise PipelineError(str(e)) from e
        if advice["warning"]:
            say(f"  {advice['warning']}")
    name = (site_name or ds.settings.get("values", {}).get("site_name") or ds.site.get("Site Description")
            or ds.site.get("Site Number") or input_dir.name)
    ctx = {"ds": ds, "qc": qcr, "an": an, "sensors": sensors, "site_name": name, "input": input_dir, "inputs": inputs,
           "generated": f"{datetime.now():%Y-%m-%d %H:%M}", "conversion": conversion,
           "recovery": recovery_by_month(qcr, sensors), "flag_summary": flag_summary(qcr),
           "flag_periods": flag_periods(qcr), "changes": channel_changes(ds.channel_history),
           "log_path": log_path, "height_advice": advice, "unopened": shut, "other_heights": odd, **({"exclusions": layer.record()} if layer else {})}
    say("Writing report ...")
    out = {"run_dir": run_dir, "report": run_dir / "report.html", "excel": run_dir / "summary.xlsx"}
    write_html(out["report"], ctx)
    write_excel(out["excel"], ctx)
    if export_timeseries:
        from . import checked as _checked  # noqa: PLC0415
        out["timeseries"] = run_dir / _checked.FLAGS
        write_timeseries(out["timeseries"], ctx)
        if an.get("heights"):                                       # and in the shape every tool reads, as for any other logger
            _checked.write(run_dir / _checked.NAME, _checked.table(ds.data, an["heights"], sensors, qcr["valid"]))
    write_meta(run_dir / "run.json", ctx)
    (run_dir / "flags.json").write_text(ctx["flag_summary"].to_json(orient="records"), encoding="utf-8")
    try:  # hand-off for the later steps (long-term, maps, layout, yield); never stops a run
        from . import climate as _climate  # noqa: PLC0415
        _climate.save(run_dir / "climate.json", _climate.from_analysis(
            an, qcr["time"], {"name": name, "lat": ds.site.get("Latitude"), "lon": ds.site.get("Longitude"),
                              "elevation_m": ds.site.get("Elevation")}, source_format=ds.source_format or "NRG SymphoniePRO", height=work_height,
            faults=_heights.lost_to_faults(qcr, sensors)))
    except Exception as e:  # noqa: BLE001
        say(f"Wind climate file not written: {e}")
    say(f"Done in {time.time() - t0:.0f} s. Report: {out['report']}")
    out["context"] = ctx
    return out
