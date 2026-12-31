"""RLD to TXT conversion through NRG's SymphoniePRO Desktop command line.

RLD is NRG's own raw format and only NRG software can read it. This module drives
the SymPRO Desktop converter the same way NRG's open-source nrgpy library does
(nrgpy.convert_rld.local, MIT licence): one call per folder of RLD files.

What was made is kept in the output folder, in converted/<name of the data folder>/, and with it from what (.made_from.json: each raw
file by its content). A later run reads only what was made from files that lie in its own data folder. A second mast whose folder has
the same name gets a folder of its own, and what belongs to a raw file that is gone, or that has another content now, stays out.
Conversions of 0.8.0-dev and before have no such record: the lists of inputs of the runs then say which raw file each came from, and
where they do not, its name does.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from . import paths, stopping

RECORD = ".made_from.json"
CANDIDATE_PATHS = [
    r"C:\Program Files (x86)\Renewable NRG Systems\SymPRO Desktop\SymPRODesktop.exe",
    r"C:\Program Files\Renewable NRG Systems\SymPRO Desktop\SymPRODesktop.exe",
]
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW


def find_sympro(user_path: str | None = None) -> str | None:
    """Return the SymPRO Desktop executable, or None if it is not installed."""
    for p in ([user_path] if user_path else []) + CANDIDATE_PATHS:
        if p and os.path.isfile(p):
            return p
    return None


def is_sympro_running() -> bool:
    """The command-line converter fails while the SymPRO Desktop window is open."""
    if os.name != "nt":
        return False
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq SymPRODesktop.exe"],
            capture_output=True, text=True, creationflags=_NO_WINDOW,
        ).stdout
        return "SymPRODesktop.exe" in out
    except Exception:
        return False


def find_rld_folders(root: str | Path) -> dict[Path, list[Path]]:
    """Group every .rld file under root by the folder it sits in."""
    groups: dict[Path, list[Path]] = {}
    for here, _dirs, files in paths.walk(root):
        rlds = sorted(here / f for f in files if f.lower().endswith(".rld"))
        if rlds:
            groups[here] = rlds
    return dict(sorted(groups.items()))


def expected_txt(rld: Path) -> str:
    return rld.stem + "_meas.txt"


# ---------- what was made, and from what ----------

_MARKS: dict = {}


def content(path) -> str:
    """The SHA-256 of a file, worked out once for each state of it."""
    p = Path(path)
    st = p.stat()
    key = (str(p), st.st_size, st.st_mtime_ns)
    if key not in _MARKS:
        h = hashlib.sha256()
        with open(p, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        if len(_MARKS) > 200_000:
            _MARKS.clear()
        _MARKS[key] = h.hexdigest()
    return _MARKS[key]


def _here(folder) -> str:
    return os.path.normcase(os.path.abspath(paths.shown(folder)))


def _record(out_dir) -> dict | None:
    if out_dir is None:
        return None
    try:
        d = json.loads((Path(out_dir) / RECORD).read_text(encoding="utf-8"))
        return {"folder": str(d.get("folder") or ""), "made": dict(d.get("made") or {})}
    except (OSError, ValueError, AttributeError):
        return None


def _save(out_dir, rec: dict) -> None:
    (Path(out_dir) / RECORD).write_text(json.dumps(rec, indent=1), encoding="utf-8")


def _made(out_dir) -> dict:
    """{name in lower case: path} of the texts and the refusals that the converter left."""
    if out_dir is None:
        return {}
    out_dir = Path(out_dir)
    return {p.name.lower(): p for ext in ("txt", "log") for p in out_dir.rglob(f"*_meas.{ext}")} if out_dir.is_dir() else {}


def _of_file(f: Path) -> dict:
    st = f.stat()
    return {"rld": f.name, "bytes": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": content(f)}


def _same(was: dict, f: Path) -> bool:
    """Whether a raw file is the one that a conversion was made from."""
    st = f.stat()
    if was.get("bytes") not in (None, st.st_size):
        return False
    return was.get("mtime_ns") == st.st_mtime_ns or was.get("sha256") == content(f)


def _by_the_runs(out_dir, names: dict) -> dict:
    """{name of a conversion: the content of its raw file} by the lists of inputs that earlier runs kept beside this folder: the newest run
    that read this very conversion, together with a raw file of its name."""
    out: dict = {}
    for f in sorted((Path(out_dir).parent.parent / "runs").glob("*/inputs.csv"), reverse=True):
        if len(out) == len(names):
            break
        try:
            rows = list(csv.reader(f.read_text(encoding="utf-8").splitlines()))[1:]
        except (OSError, UnicodeDecodeError, csv.Error):
            continue
        raw = {re.split(r"[\\/]", r[1])[-1].lower(): r[3] for r in rows if len(r) == 4 and r[0] == "data folder" and r[1].lower().endswith(".rld")}
        for r in rows:
            name = re.split(r"[\\/]", r[1])[-1].lower() if len(r) == 4 and r[0] == "converted export" else ""
            stem = name[: -len("_meas.txt")]
            if name in names and name not in out and f"{stem}.rld" in raw and r[2] == str(names[name].stat().st_size):
                out[name] = raw[f"{stem}.rld"]
    return out


def belonging(out_dir, files: list) -> dict:
    """{raw file: {"txt": its text or None, "log": its refusal or None}} for the raw files of a data folder. Only what was made from this very
    content belongs to it. Two raw files of one name in the folder share what was made of either."""
    made, rec = _made(out_dir), _record(out_dir) or {"folder": "", "made": {}}
    known = rec["made"]
    bare = {n: p for n, p in made.items() if n not in known}
    runs = _by_the_runs(out_dir, {n: p for n, p in bare.items() if n.endswith(".txt")}) if bare else {}
    alike: dict = {}
    for f in files:
        alike.setdefault(f.stem.lower(), []).append(f)

    def mine(name: str, stem: str) -> Path | None:
        if name not in made:
            return None
        if name in known:
            return made[name] if any(_same(known[name], f) for f in alike[stem]) else None
        return made[name] if name not in runs or any(runs[name] == content(f) for f in alike[stem]) else None
    of_stem = {stem: {ext: mine(f"{stem}_meas.{ext}", stem) for ext in ("txt", "log")} for stem in alike}
    return {f: of_stem[f.stem.lower()] for f in files}


def _refused(log: Path | None) -> str:
    """What the converter wrote beside a raw file that it did not take."""
    try:
        return log.read_text(encoding="utf-8", errors="replace").strip()[:200] if log is not None else ""
    except OSError:
        return ""


def _waits(got: dict) -> bool:
    """Whether a raw file still has to be converted: it has no text, and no reason that a second attempt would not change. A failure to
    decrypt is tried again, in case the password has been corrected."""
    return got["txt"] is None and (got["log"] is None or "decrypt" in _refused(got["log"]).lower())


def pending_rld(root, out_dir) -> list[Path]:
    """RLD files under root that still need converting."""
    files = [f for group in find_rld_folders(root).values() for f in group]
    got = belonging(out_dir, files)
    return [f for f in files if _waits(got[f])]


def home(output_root, data, name: str, make: bool = True) -> Path | None:
    """The folder under converted/ for what is made of this data folder (or of this one archive): the one that was made from it before, also
    after it was moved, else a new one. make=False: None where there is none yet."""
    from .intake import unpack  # noqa: PLC0415
    root, data = Path(output_root) / "converted", Path(data)
    try:
        if data.resolve().is_relative_to(root.resolve()):           # what an archive held is the data folder itself
            return data
    except OSError:
        pass
    archives = [data] if data.is_file() else unpack.find(data)
    raw = [] if data.is_file() else [f for group in find_rld_folders(data).values() for f in group]
    state = {(a.name, a.stat().st_size, a.stat().st_mtime_ns) for a in archives}
    n = 1
    while True:
        here = root / (name if n == 1 else f"{name}-{n}")
        n += 1
        if not here.is_dir() or not any(here.iterdir()):
            if not make:
                return None
            here.mkdir(parents=True, exist_ok=True)
            _save(here, {"folder": str(paths.shown(data)), "made": {}})
            return here
        rec = _record(here)
        if rec is None or _here(rec["folder"]) != _here(data):       # of another folder, unless something in it was made from these files
            if not (state & set(_unpacked(here)) or any(v["txt"] or v["log"] for v in belonging(here, raw).values())):
                continue
            if make:
                _save(here, {"folder": str(paths.shown(data)), "made": (rec or {}).get("made") or {}})
        return here


def _unpacked(out_dir) -> dict:
    """{(archive, bytes, time): the folder its files were unpacked to}."""
    from .intake import unpack  # noqa: PLC0415
    out = {}
    for f in Path(out_dir).glob(f"*/{unpack.MARK}"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            out[d["archive"], d["size"], d["mtime_ns"]] = f.parent
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def unpacked_of(out_dir, data) -> list:
    """The folders of the archives that lie in this data folder as they did when they were unpacked."""
    from .intake import unpack  # noqa: PLC0415
    data = Path(data)
    have = _unpacked(out_dir)
    return [have[k] for a in ([data] if data.is_file() else unpack.find(data) if data.is_dir() else []) if (k := (a.name, a.stat().st_size, a.stat().st_mtime_ns)) in have]


def texts(out_dir, data, files: list) -> list:
    """The text files in a folder of conversions that belong to this data folder: of its raw files, and of its archives."""
    got = {v["txt"] for v in belonging(out_dir, files).values() if v["txt"] is not None}
    for d in unpacked_of(out_dir, data):
        got |= set(d.rglob("*.txt"))
    return sorted(got)


def not_converted(out_dir, files: list, why: str | dict = "") -> list:
    """[(raw file, the real reason)] of the raw files that have no text: what the converter wrote beside the file, else what it said or what
    kept it from running. why: that reason, for all of them or by folder."""
    out = []
    for f, got in belonging(out_dir, files).items():
        if got["txt"] is None:
            said = why.get(f.parent, "") if isinstance(why, dict) else why
            told = " ".join(_refused(got["log"]).split())
            out.append((f, f"SymPRO Desktop: {told}" if told else said or "SymPRO Desktop made no text of it and gave no reason"))
    return out


def build_command(exe: str, folder: Path, out_dir: Path, password: str = "", hex_key: str = "") -> str:
    folder_s = str(folder).rstrip("\\/")
    out_s = str(out_dir).rstrip("\\/")  # a trailing backslash would escape the closing quote
    parts = [f'"{exe}"', "/cmd", "convert", "/file", f'"{folder_s}\\*.rld"']
    if password:
        parts += ["/pass", f'"{password}"']
    if hex_key:
        parts += ["/key", f'"{hex_key}"']
    parts += ["/type", '"meas"', "/outputdir", f'"{out_s}"']
    return " ".join(parts)


def _marks(folder: Path) -> dict:
    return {f: (f.stat().st_size, f.stat().st_mtime_ns) for f in folder.rglob("*") if f.is_file()}


def _said(msg: str, code) -> str:
    """The reason in the converter's own words, short enough to show."""
    lines = [ln.strip() for ln in msg.splitlines() if ln.strip()]
    told = [ln for ln in lines if re.search(r"error|fail|cannot|could not|unable|exception|denied|invalid|not (?:found|exist|supported)|licen", ln, re.I)] or lines[-1:]
    if told:
        return f"SymPRO Desktop said: {told[-1][:200]}"
    return f"SymPRO Desktop ended with code {code} and gave no reason" if code else "SymPRO Desktop made no text of it and gave no reason"


def convert_tree(root, out_dir, sympro_exe: str, password: str = "", hex_key: str = "",
                 log=print, timeout_s: int = 3600) -> dict:
    """Convert every RLD under root into out_dir, skipping folders already converted. "not_converted": [(raw file, the real reason)]."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    folders = find_rld_folders(root)
    every = [f for group in folders.values() for f in group]
    summary = {"rld_files": 0, "already_converted": 0, "folders_run": 0, "errors": []}
    rec, why = _record(out_dir) or {"folder": str(paths.shown(root)), "made": {}}, {}
    # what an earlier version made is taken over with the raw file it came from, so that the question is settled once
    before = belonging(out_dir, every)
    rec["made"] |= {p.name.lower(): _of_file(f) for f in every for p in before[f].values() if p is not None and p.name.lower() not in rec["made"]}
    _save(out_dir, rec)
    for folder, files in folders.items():
        summary["rld_files"] += len(files)
        got = belonging(out_dir, every)
        if not any(_waits(got[f]) for f in files):
            summary["already_converted"] += len(files)
            log(f"  {folder.name}: {len(files)} files already converted")
            continue
        log(f"  {folder.name}: converting {len(files)} RLD files ...")
        cmd = build_command(sympro_exe, folder, out_dir, password, hex_key)
        stood = _marks(out_dir)
        try:
            p = stopping.run(cmd, timeout=timeout_s, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
            msg = (p.stdout or "") + (p.stderr or "")
            why[folder] = _said(msg, p.returncode)
            if "Decryption failed" in msg:
                why[folder] = "SymPRO Desktop could not decrypt it: check the data password"
                summary["errors"].append(f"{folder.name}: decryption failed. Check the data password.")
            elif "File does not" in msg:
                summary["errors"].append(f"{folder.name}: SymPRO reported missing files.")
        except stopping.Stopped:                       # the file it was writing is not whole, and nobody could tell which one that is
            for f, mark in _marks(out_dir).items():
                if stood.get(f) != mark:
                    f.unlink(missing_ok=True)
            raise
        except subprocess.TimeoutExpired:
            why[folder] = f"SymPRO Desktop took more than {timeout_s} s for its folder"
            summary["errors"].append(f"{folder.name}: conversion timed out after {timeout_s} s.")
        except OSError as e:
            why[folder] = f"SymPRO Desktop could not be started ({e.strerror or e})"
            summary["errors"].append(f"{folder.name}: could not start SymPRO Desktop ({e}).")
        by_stem = {f.stem.lower(): f for f in files}
        for path, mark in _marks(out_dir).items():     # what it wrote now, with the raw file it came from
            name = path.name.lower()
            if stood.get(path) != mark and name.endswith(("_meas.txt", "_meas.log")) and name[: -len("_meas.txt")] in by_stem:
                rec["made"][name] = _of_file(by_stem[name[: -len("_meas.txt")]])
        _save(out_dir, rec)
        summary["folders_run"] += 1
    got = belonging(out_dir, every)
    summary["txt_files"] = len({v["txt"] for v in got.values() if v["txt"] is not None})
    summary["not_converted"] = not_converted(out_dir, every, why)
    for f, reason in summary["not_converted"]:
        if not any(f.parent.name in e for e in summary["errors"]) and got[f]["log"] is None and f.parent in why:
            summary["errors"].append(f"{f.parent.name}: {reason}.")
    summary["failure_logs"] = sorted({v["log"].name for v in got.values() if v["txt"] is None and v["log"] is not None})
    return summary
