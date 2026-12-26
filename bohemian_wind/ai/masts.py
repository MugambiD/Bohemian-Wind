"""Public masts in one form: the raw logger archive, the checked file and the header sheet of a campaign, read the same
way each time.

A published campaign gives three things for each mast: the raw logger files in an archive, a checked file, and a header
sheet with the sensors, their heights and what was cleaned out. Tests of an instrument check need the raw records,
because the checked file no longer holds the faults. This module joins the raw files to one regular ten-minute record,
names each anemometer as the checked file does, and writes beside it where everything came from: file names,
SHA-256, licence, heights, repeated and missing times. Preparing the same files twice gives the same bytes.

Nothing is corrected and nothing is taken out. The published files are opened to be read and never changed.

  python -m bohemian_wind.ai.masts <folder of a campaign, or of one mast> --out <folder> [--roles roles.csv]

roles.csv (columns: mast, role) says which masts are for development, validation or held back. A held-back mast is
refused, header sheet included, until --open-held-back is given: the person who keeps the test opens it, once.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from ..loggers import esmap

STEP = "10min"
FORM = "1"                          # the form of the prepared files; a change here changes their fingerprint
DECIMALS = 2                        # a ten-minute mean of a pulse anemometer means nothing finer
MIN_COMMON = 500                    # records above 2 m/s that a raw column and a checked one must share to be matched
SAME = 0.011                        # m/s: the same reading, rounded
ROLES = ("development", "validation", "held back")
LICENCE = "as the publisher states it: see the campaign's page and the mast's header sheet"


class HeldBack(PermissionError):
    """A mast kept for a test that has not been run."""


class NotReadable(ValueError):
    """An archive this module has no reader for."""


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---------- who may be opened ----------

def read_roles(path) -> dict:
    """{mast: role} from a CSV with the columns mast and role."""
    out = {}
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            role = (row.get("role") or "").strip().lower()
            if role not in ROLES:
                raise ValueError(f"role of {row.get('mast')}: '{role}' is not one of {', '.join(ROLES)}")
            out[_key(row["mast"])] = role
    return out


def _key(name) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def role_of(name, roles: dict | None) -> str:
    """The role of a mast or of a file of it. The longest name that fits decides."""
    k = _key(name)
    fits = sorted((m for m in roles or {} if m and m in k), key=len)
    return roles[fits[-1]] if fits else ""


def check_open(name, roles: dict | None, open_held_back: bool = False) -> None:
    """Raises HeldBack for a mast that is held back, and for one that the roles do not name: a name spelt otherwise must not open it."""
    if not roles or open_held_back:
        return
    role = role_of(Path(str(name)).name, roles)
    if role == "held back":
        raise HeldBack(f"{Path(str(name)).name} is held back for a test. Nothing of it was read.")
    if not role:
        raise HeldBack(f"{Path(str(name)).name} has no role in the roles file, so it stays shut. Nothing of it was read.")


# ---------- the raw archives ----------

def _table(head: bytes, bodies: list, first: str | None = None) -> pd.DataFrame:
    cols = [c.strip().strip('"') for c in head.decode("utf-8-sig", "replace").split(",")]
    d = pd.read_csv(io.BytesIO(b"\n".join(bodies)), header=None, na_values=["NAN", "nan", "NaN", "INF", "-INF", "", "-"], low_memory=False)
    d = d.iloc[:, :len(cols)]
    d.columns = cols[:d.shape[1]]
    d = d.loc[:, ~d.columns.duplicated()]
    t = pd.to_datetime(d[first or d.columns[0]], errors="coerce")
    d.index = pd.DatetimeIndex(t)
    return d


def _daily_csv(z: zipfile.ZipFile, names: list) -> list:
    """Ammonit's daily CSV files: "Date/time,v80;wind_speed;Avg,...". A change of heading starts a further part."""
    parts: dict = {}
    for n in names:
        head, _, body = z.read(n).partition(b"\n")
        if body.strip():
            parts.setdefault(head.strip(), []).append(body.strip(b"\r\n"))
    out = []
    for head, bodies in parts.items():
        d = _table(head, bodies)
        speeds, spread, dirs = {}, {}, {}
        for c in d.columns:
            bits = [b.strip() for b in str(c).split(";")]
            if len(bits) != 3:
                continue
            name, what, stat = bits
            if what == "wind_speed" and stat in ("Avg", "StdDev"):
                (speeds if stat == "Avg" else spread)[name] = pd.to_numeric(d[c], errors="coerce")
            elif what == "wind_direction" and stat == "Avg":
                dirs[name] = pd.to_numeric(d[c], errors="coerce")
        out.append((speeds, spread, dirs))
    return out


def _toa5(z: zipfile.ZipFile, names: list) -> list:
    """Campbell TOA5 files inside an archive: four heading lines, the names on the second."""
    parts: dict = {}
    for n in names:
        lines = z.read(n).split(b"\n")
        if len(lines) > 4 and lines[0].lstrip(b'"').startswith(b"TOA5"):
            parts.setdefault(lines[1].strip(), []).append(b"\n".join(x.strip(b"\r") for x in lines[4:] if x.strip()))
    out = []
    for head, bodies in parts.items():
        d = _table(head, [b for b in bodies if b], "TIMESTAMP")
        speeds, spread, dirs = {}, {}, {}
        for c in d.columns:
            m = re.match(r"^((?:Ane|WS|V)\w*?)_(Avg|Std)$", str(c))
            if m and "sec" not in str(c):
                (speeds if m.group(2) == "Avg" else spread)[m.group(1)] = pd.to_numeric(d[c], errors="coerce")
            elif m2 := re.match(r"^((?:Dir|WD|D)\w*?)_Avg$", str(c)):
                dirs[m2.group(1)] = pd.to_numeric(d[c], errors="coerce")
        out.append((speeds, spread, dirs))
    return out


def read_archive(path) -> tuple:
    """(speeds, their standard deviations, directions, facts) of a raw archive: every record as logged, in time order."""
    with zipfile.ZipFile(path) as z:
        names = sorted(n for n in z.namelist() if not n.endswith("/"))
        kinds = {Path(n).suffix.lower() for n in names}
        if any(n.lower().endswith(".csv") for n in names):
            parts = _daily_csv(z, [n for n in names if n.lower().endswith(".csv")])
        elif ".dat" in kinds:
            parts = _toa5(z, [n for n in names if n.lower().endswith(".dat")])
        else:
            parts = []
        if not any(p[0] for p in parts):
            raise NotReadable(f"{Path(path).name}: no reader for its files ({', '.join(sorted(kinds)) or 'empty'})")
    frames = []
    for i in range(3):
        have = [pd.DataFrame(p[i]) for p in parts if p[i]]
        frames.append(pd.concat(have) if have else pd.DataFrame())
    speeds = frames[0]
    ok = speeds.index.notna()
    facts = {"files": len(names), "headings": len(parts), "rows": int(len(speeds)), "rows_without_time": int((~ok).sum()),
             "repeated_times": int(speeds.index[ok].duplicated().sum())}
    frames = [f[f.index.notna()].sort_index(kind="stable") if len(f) else f for f in frames]
    frames = [f[~f.index.duplicated(keep="last")] if len(f) else f for f in frames]
    return frames[0], frames[1], frames[2], facts


# ---------- the checked file ----------

def read_checked(path) -> tuple:
    """(speeds named as the checked file names them, its remarks per record or None)."""
    lines = esmap._lines(path)
    layout = esmap._layout(lines)
    if layout == "named":
        d = pd.read_csv(path, encoding="utf-8-sig", low_memory=False)
        d.index = pd.DatetimeIndex(pd.to_datetime(d.pop(d.columns[0]), errors="coerce"))
        cols = {c: re.sub(r"_wind_speed_mean$", "", c) for c in d.columns if c.endswith("_wind_speed_mean")}
        said = d["Comments"] if "Comments" in d.columns else None
    elif esmap._header_index(lines) is not None:
        d = pd.read_csv(path, skiprows=esmap._header_index(lines), encoding="utf-8-sig", low_memory=False)
        d.columns = [str(c).strip() for c in d.columns]
        d.index = pd.DatetimeIndex(pd.to_datetime(d.pop(d.columns[0]).astype(str).str.strip(), format="%d/%m/%Y %H:%M", errors="coerce"))
        cols = {c: c[:-5] for c in d.columns if c.endswith(" Mean") and (m := esmap.SENSOR.match(c[:-5])) and m.group("kind") not in esmap.KIND}
        said = None
    else:
        raise NotReadable(f"{Path(path).name}: not a checked mast file this module knows")
    v = d[list(cols)].apply(pd.to_numeric, errors="coerce").rename(columns=cols)
    v = v.mask(v.isin(list(esmap.MISSING)))
    keep = v.index.notna() & ~v.index.duplicated()
    return v[keep].sort_index(), (said[keep].sort_index() if said is not None else None)


def match_columns(raw: pd.DataFrame, checked: pd.DataFrame) -> dict:
    """{raw column: checked column}: the one whose kept readings are the same. A campaign that applied a new calibration
    leaves a nearly perfect line instead of equal readings, so that counts too."""
    out = {}
    q = checked.reindex(raw.index)
    for r in raw.columns:
        best = None
        for c in q.columns:
            a, b = raw[r].to_numpy(float), q[c].to_numpy(float)
            ok = np.isfinite(a) & np.isfinite(b) & (a > 2.0)
            if ok.sum() < MIN_COMMON:
                continue
            same = float((np.abs(a[ok] - b[ok]) <= SAME).mean())
            line = float(np.corrcoef(a[ok], b[ok])[0, 1])
            if best is None or (same, line) > best[1:]:
                best = (c, same, line)
        if best and (best[1] >= 0.5 or best[2] >= 0.9999):
            out[r] = best[0]
    return out


def height_of(name, heights: dict | None = None) -> float | None:
    if heights and name in heights:
        return float(heights[name])
    m = re.search(r"(\d+(?:\.\d+)?)", str(name))
    h = float(m.group(1)) if m else None
    return h if h is not None and 5.0 <= h <= 250.0 else None


# ---------- one form ----------

def one_form(raw, checked=None, header=None) -> tuple:
    """(speeds on a regular ten-minute clock, facts) of one mast."""
    return _one_form(raw, checked, header)[:2]


def _one_form(raw, checked=None, header=None) -> tuple:
    """As one_form, with the directions as logged on the same clock: (speeds, facts, directions)."""
    speeds, _, dirs, facts = read_archive(raw)
    head = esmap.read_header(header) if header else {}
    names, how = {}, {}
    if checked is not None:
        kept, _ = read_checked(checked)
        names = match_columns(speeds, kept)
    cols: dict = {}
    for r in speeds.columns:
        name = names.get(r) or (r if height_of(r) is not None else None)
        if name is None:
            how[r] = "left out: no height known"
            continue
        how[r] = name
        cols[name] = speeds[r] if name not in cols else cols[name].combine_first(speeds[r])      # the logger's heading changed under way
    if not cols:
        raise NotReadable(f"{Path(raw).name}: no anemometer with a known height")
    df = pd.DataFrame(cols)
    on = df.index.floor(STEP) == df.index
    facts["off_the_clock"] = int((~on).sum())
    df = df[on & (df.index >= "2000-01-01")]                      # a logger that lost its clock starts in 1990
    facts["before_2000"] = int((speeds.index < "2000-01-01").sum())
    grid = pd.date_range(df.index.min(), df.index.max(), freq=STEP)
    df = df.reindex(grid).round(DECIMALS)
    heights = {c: height_of(c, head.get("heights")) for c in df.columns}
    df = df[sorted(df.columns, key=lambda c: (-heights[c], c))]
    facts.update({"from": str(df.index[0]), "to": str(df.index[-1]), "records": int(len(df)),
                  "missing_times": int(df.isna().all(axis=1).sum()), "heights": {c: heights[c] for c in df.columns},
                  "read_as": how, "site": {k: head.get(k) for k in ("site", "lat", "lon", "elevation_m", "time_zone") if head.get(k) is not None},
                  "notes": head.get("notes", [])})
    return df, facts, dirs.reindex(grid).round(1) if len(dirs.columns) else None


def _pack(df: pd.DataFrame, path: Path, decimals: int) -> str:
    text = df.rename_axis("time").to_csv(date_format="%Y-%m-%d %H:%M", float_format=f"%.{decimals}f", lineterminator="\n").encode()
    with open(path, "wb") as fh, gzip.GzipFile(filename="", mode="wb", fileobj=fh, mtime=0, compresslevel=6) as gz:
        gz.write(text)
    return hashlib.sha256(text).hexdigest()


def write(df: pd.DataFrame, facts: dict, folder, directions: pd.DataFrame | None = None) -> dict:
    """records.csv.gz and mast.json, and directions.csv.gz where the logger had a vane. The same input gives the same bytes."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    facts = {**facts, "form": FORM, "records_sha256": _pack(df, folder / "records.csv.gz", DECIMALS)}
    if directions is not None:
        facts["directions_sha256"] = _pack(directions, folder / "directions.csv.gz", 1)
    (folder / "mast.json").write_text(json.dumps(facts, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    return facts


def _unpack(path: Path, sha: str | None) -> pd.DataFrame:
    text = gzip.decompress(path.read_bytes())
    if hashlib.sha256(text).hexdigest() != sha:
        raise ValueError(f"{path.parent.name}: {path.name} is not the file mast.json describes")
    df = pd.read_csv(io.BytesIO(text), index_col=0, parse_dates=True)
    df.index = pd.DatetimeIndex(df.index)
    return df.astype(float)


def read(folder) -> tuple:
    """(speeds, facts) of a prepared mast. A file that no longer fits its fingerprint is refused."""
    folder = Path(folder)
    facts = json.loads((folder / "mast.json").read_text(encoding="utf-8"))
    return _unpack(folder / "records.csv.gz", facts.get("records_sha256")), facts


def read_directions(folder) -> pd.DataFrame | None:
    """The directions of a prepared mast as its logger wrote them, or None for a mast prepared without."""
    folder = Path(folder)
    sha = json.loads((folder / "mast.json").read_text(encoding="utf-8")).get("directions_sha256")
    return _unpack(folder / "directions.csv.gz", sha) if sha else None


def files_of(folder) -> dict:
    """{mast: {"raw", "checked", "header"}} for the published files under a folder. A mast is named by its files."""
    out: dict = {}
    for p in sorted(Path(folder).rglob("*")):
        low = p.name.lower()
        for tag, part, ends in (("raw", "_raw", (".zip",)), ("checked", "_qc", (".csv",)), ("header", "_header", (".csv", ".xlsx"))):
            if p.is_file() and low.endswith(ends) and Path(low).stem.endswith(part):
                name = re.sub(r"^wind[-_]measurements?[-_]|_wb-esmap$", "", Path(low).stem[: -len(part)])
                out.setdefault(name, {}).setdefault(tag, p)
    return out


def prepare(name: str, files: dict, out, roles: dict | None = None, open_held_back: bool = False) -> dict:
    """One mast, prepared and written. Raises HeldBack before anything of a held-back mast is opened."""
    for p in (name, *files.values()):
        check_open(p, roles, open_held_back)
    if "raw" not in files:
        raise NotReadable(f"{name}: no raw archive")
    df, facts, dirs = _one_form(files["raw"], files.get("checked"), files.get("header"))
    facts["mast"] = name
    facts["role"] = role_of(name, roles)
    facts["licence"] = LICENCE
    facts["sources"] = {tag: {"file": Path(p).name, "bytes": Path(p).stat().st_size, "sha256": sha256(p)} for tag, p in sorted(files.items())}
    return write(df, facts, Path(out) / name, dirs)


def same_records(folders: list, least: int = 5000) -> list:
    """Pairs of prepared masts that hold the same readings: a mast published twice, or under another name."""
    seen, out = {}, []
    for f in folders:
        df, facts = read(f)
        col = df.columns[0]
        x = df[col][(df.index.to_julian_date().to_numpy() * 144).round().astype(np.int64) % 7 == 0].dropna()      # one ten minutes in seven, by the clock
        seen[Path(f).name] = {(t, v) for t, v in zip(x.index, x.to_numpy()) if v > 2.0}
    names = sorted(seen)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            both = len(seen[a] & seen[b])
            if both * 7 >= least and both > 0.5 * min(len(seen[a]), len(seen[b])):
                out.append((a, b, both * 7))
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m bohemian_wind.ai.masts", description="Public masts in one form: raw logger archives, joined and named, with where they came from.")
    p.add_argument("input", help="folder with the published files (…_raw.zip, …_qc.csv, …_header.csv or .xlsx), searched with its subfolders")
    p.add_argument("--out", required=True, help="folder for the prepared masts, one folder each")
    p.add_argument("--roles", help="CSV with the columns mast and role (development, validation, held back)")
    p.add_argument("--open-held-back", action="store_true", help="open the masts that the roles hold back: for the person who keeps the test, once")
    a = p.parse_args(argv)
    roles = read_roles(a.roles) if a.roles else None
    done, rows = 0, []
    for name, files in files_of(a.input).items():
        try:
            f = prepare(name, files, a.out, roles, a.open_held_back)
            done += 1
            rows.append([name, f["role"], f["from"][:10], f["to"][:10], f["records"], f["missing_times"], len(f["heights"]), f["records_sha256"]])
            print(f"{name}: {f['records']:,} records, {len(f['heights'])} anemometers, {f['from'][:10]} to {f['to'][:10]}", flush=True)
        except HeldBack:
            what = role_of(name, roles) or "no role"
            print(f"{name}: {what}, not opened", flush=True)
            rows.append([name, what, "", "", "", "", "", ""])
        except (NotReadable, zipfile.BadZipFile) as e:
            print(f"{name}: not prepared: {e}", flush=True)
            rows.append([name, role_of(name, roles), "", "", "", "", "", f"not prepared: {e}"])
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "masts.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["mast", "role", "from", "to", "records", "missing_times", "anemometers", "records_sha256"])
        w.writerows(rows)
    print(f"{done} of {len(rows)} masts prepared in {out}")
    ready = [out / r[0] for r in rows if r[-1] and not str(r[-1]).startswith("not prepared")]      # those of this run: a held-back mast that lies there stays shut
    for one, other, n in same_records(ready) if len(ready) > 1 else []:
        print(f"{one} and {other} hold the same readings (about {n:,}): one mast under two names. Use one of them.")
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
