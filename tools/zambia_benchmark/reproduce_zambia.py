"""Reproduce the Bohemian Wind check against DNV GL's Zambia 24-month Site Resource Report (World Bank / ESMAP, 2019).

    python reproduce_zambia.py --inputs FOLDER --bohemian-wind PATH_TO_REPO [--out OUT] [--convert]

What it does, in order:
  1. Checks every input file against manifest.json (SHA-256). Inputs are public (CC BY 4.0) on
     https://energydata.info/dataset/zambia-wind-measurement-data . The site blocks scripted downloads, so get them
     in a browser: the seven *_wb-esmap_qc.csv files, the seven *_header.xlsx files and
     wind-measurements_zambia_malawi_wb-esmap_raw.zip, all into one folder.
  2. Gives each mast's data to Bohemian Wind.
       - Seven masts: the ESMAP QC CSV (DNV GL's cleaned data) with its header sheet beside it, read by Bohemian
         Wind's own ESMAP reader (after 0.3.8-dev). With --convert, for 0.3.8-dev, which has no such reader, each is
         converted to a Campbell TOA5 file instead (column names <sensor>_<height>m_<stat>). The public files end
         2018-12-22 23:50, before the end of the report's data period (2019-02-08 23:50).
       - Malawi: the catalogue's Malawi QC CSV is a byte-for-byte copy of Mansa's, so the raw CR1000 files are used,
         converted to TOA5 and cut at 2019-02-08 23:50.
         Cup heights were matched to the report's Appendix A monthly per-sensor means (agreement within 0.05 m/s):
         80 m = Ane_B1, Ane_C1; 60 m = Ane_D1, Ane_A1; 41 m = Ane_F1, Ane_E1; 20 m = Ane_H1, Ane_G1.
         Its position is the centre of DNV GL's Malawi turbine layout (12-month report, Appendix D), not the mast.
  3. Creates one Bohemian Wind project per mast and runs step 1 (mast data) and step 2 (long-term, NASA POWER
     MERRA-2 monthly, with the program's default settings). Step 2 needs internet access to power.larc.nasa.gov.
  4. Writes zambia_comparison.csv: report value, Bohemian Wind value and difference, per mast and statistic.

[COMPLIANCE] Developer estimates prepared with open-source tools. Not an accredited or bankable assessment; not for
financing decisions. Inputs: World Bank via ENERGYDATA.info, under a project funded by ESMAP (CC BY 4.0).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import zipfile
import io
import csv
from pathlib import Path

import numpy as np
import pandas as pd
import openpyxl

END = pd.Timestamp("2019-02-08 23:50")
MASTS = ["chanka", "choma", "lusaka", "mansa", "mpika", "mwinilunga", "petauke"]
KIND = {"S": "V", "N": "V", "SW": "V", "NE": "V", "WD": "D", "T": "TA", "P": "PA", "RH": "RH"}
UNIT = {"V": "m/s", "D": "Deg", "TA": "DegC", "PA": "hPa", "RH": "%"}
STAT = {"Mean": "Avg", "StdDev": "Std", "Max": "Max", "Min": "Min"}
MALAWI_CUPS = {"B1": "V1_80m", "C1": "V2_80m", "D1": "V3_60m", "A1": "V4_60m",
               "F1": "V5_41m", "E1": "V6_41m", "H1": "V7_20m", "G1": "V8_20m"}
# DNV GL's Malawi turbine layout, 12-month report Appendix D (UTM zone 36 south, WGS84): its centre stands in for the mast
MALAWI_E = [488449, 488391, 488251, 488047, 488469, 488880, 489195, 489316, 490547, 490853, 490898, 490936, 490983,
            491019, 491019, 490466, 491821, 492106, 492106, 492060, 493713, 493949, 494403, 494269, 494127]
MALAWI_N = [8547193, 8547880, 8548555, 8549442, 8550030, 8550401, 8550805, 8551257, 8548361, 8548851, 8549364,
            8549874, 8552399, 8552895, 8553379, 8554199, 8555470, 8556024, 8556479, 8556939, 8556152, 8556582,
            8556924, 8557743, 8558335]


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def check_inputs(folder: Path, manifest: Path) -> None:
    for m in json.loads(manifest.read_text()):
        if not m["file"].startswith("wind-measurements"):
            continue
        p = folder / m["file"]
        if not p.exists():
            sys.exit(f"Missing input: {p.name}")
        if sha256(p) != m["sha256"]:
            sys.exit(f"Input differs from the one checked: {p.name}")


def header_meta(xlsx: Path) -> dict:
    ws = openpyxl.load_workbook(xlsx, data_only=True).worksheets[0]
    d, heights = {}, {}
    for r in ws.iter_rows(values_only=True):
        r = [c for c in r if c is not None]
        if len(r) < 2 or not isinstance(r[0], str):
            continue
        k = r[0].strip()
        if k.startswith("Elevation"):
            d["elev"] = float(r[1])
        elif k.startswith("Latitude"):
            d["lat"] = float(str(r[1]).replace("°", "").strip())
        elif k.startswith("Longitude"):
            d["lon"] = float(str(r[1]).replace("°", "").strip())
        elif k.endswith(" Mean"):
            m = re.search(r"at ([\d.]+) m above ground", str(r[1]))
            if m:
                heights[k[:-5].strip()] = float(m.group(1))
    d["heights"] = heights
    return d


def write_toa5(out: pd.DataFrame, path: Path, station: str, program: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    unit = lambda c: "V" if c.startswith("U_") else UNIT.get(re.match(r"[A-Z]+", c).group(0), "")  # noqa: E731
    hdr = [f'"TOA5","{station}","converted","","","CPU:{program}","","DATA_10MIN"',
           ",".join(['"TIMESTAMP"', '"RECORD"'] + [f'"{c}"' for c in out.columns]),
           ",".join(['"TS"', '"RN"'] + [f'"{unit(c)}"' for c in out.columns]),
           ",".join(['""', '""'] + ['"Smp"'] * len(out.columns))]
    body = out.round(4).astype(object).where(out.notna(), '"NAN"')
    with open(path, "w", newline="") as fh:
        fh.write("\r\n".join(hdr) + "\r\n")
        for i, (t, row) in enumerate(zip(out.index.strftime('"%Y-%m-%d %H:%M:%S"'), body.itertuples(index=False))):
            fh.write(t + "," + str(i) + "," + ",".join(str(x) for x in row) + "\r\n")


def convert_qc(mast: str, inp: Path, dest: Path) -> dict:
    meta = header_meta(inp / f"wind-measurements_zambia_{mast}_wb-esmap_header.xlsx")
    df = pd.read_csv(inp / f"wind-measurements_zambia_{mast}_wb-esmap_qc.csv", skiprows=1)
    df.index = pd.to_datetime(df.pop("DateTime"), format="%d/%m/%Y %H:%M")
    df = df.replace(9999, np.nan)
    df = df[df.index <= END]
    sensors = sorted({c.rsplit(" ", 1)[0] for c in df.columns if c != "V Mean"},
                     key=lambda s: list(df.columns).index(s + " Mean"))
    cols, n = {}, {}
    for s in sensors:
        m = re.match(r"^(SW|NE|S|N|WD|T|P|RH)(\d+)$", s)
        if not m:
            continue
        k = KIND[m.group(1)]
        n[k] = n.get(k, 0) + 1
        h = meta["heights"].get(s, float(m.group(2)))
        base = f"{k}{n[k]}_{h:g}m"
        for st, tst in STAT.items():
            if f"{s} {st}" in df.columns:
                cols[f"{base}_{tst}"] = df[f"{s} {st}"]
    out = pd.DataFrame(cols, index=df.index)
    if "V Mean" in df.columns:
        out["U_Batt"] = df["V Mean"]
    write_toa5(out, dest / mast / f"ESMAP_{mast}_QC.dat", f"ESMAP_{mast.capitalize()}", "esmap_qc_csv")
    return {"lat": meta["lat"], "lon": meta["lon"], "elev": meta["elev"]}


def utm36s_to_ll(e: float, n: float) -> tuple:
    a, f = 6378137.0, 1 / 298.257223563
    e2 = f * (2 - f)
    k0 = 0.9996
    x, y = e - 500000, n - 10000000
    mu = y / k0 / (a * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256))
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    p = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu) + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32)
         * math.sin(4 * mu) + (151 * e1 ** 3 / 96) * math.sin(6 * mu))
    ep2 = e2 / (1 - e2)
    c1, t1 = ep2 * math.cos(p) ** 2, math.tan(p) ** 2
    n1 = a / math.sqrt(1 - e2 * math.sin(p) ** 2)
    r1 = a * (1 - e2) / (1 - e2 * math.sin(p) ** 2) ** 1.5
    d = x / (n1 * k0)
    lat = p - (n1 * math.tan(p) / r1) * (d ** 2 / 2 - (5 + 3 * t1 + 10 * c1 - 4 * c1 ** 2 - 9 * ep2) * d ** 4 / 24)
    lon = (d - (1 + 2 * t1 + c1) * d ** 3 / 6) / math.cos(p) + math.radians(33)
    return math.degrees(lat), math.degrees(lon)


def convert_malawi(inp: Path, dest: Path) -> dict:
    z = zipfile.ZipFile(inp / "wind-measurements_zambia_malawi_wb-esmap_raw.zip")
    frames = []
    for name in sorted(n for n in z.namelist() if n.lower().endswith(".dat")):
        lines = z.read(name).decode("latin-1").splitlines()
        if next(csv.reader([lines[0]]))[7] != "MetData":
            continue
        cols = next(csv.reader([lines[1]]))
        frames.append(pd.read_csv(io.StringIO("\n".join(lines[4:])), header=None, names=cols, na_values=["NAN"],
                                  low_memory=False))
    raw = pd.concat(frames)
    raw["TIMESTAMP"] = pd.to_datetime(raw["TIMESTAMP"], errors="coerce")
    raw = raw.drop_duplicates("TIMESTAMP").set_index("TIMESTAMP").sort_index()
    raw = raw[raw.index <= END]
    cols = {}
    for s, base in MALAWI_CUPS.items():
        for st in ("Avg", "Std", "Max", "Min"):
            cols[f"{base}_{st}"] = raw[f"Ane_{s}_{st}"]
    for src, base in (("Dir_A1", "D1_77m"), ("Dir_B1", "D2_58m"), ("Temp_A1", "TA1_77m"), ("Temp_B1", "TA2_4m"),
                      ("BP_A1", "PA1_4m"), ("RH_A1", "RH1_4m")):
        for st in ("Avg", "Std", "Max", "Min"):
            cols[f"{base}_{st}"] = raw[f"{src}_{st}"]
    cols["U_Batt"] = raw["Batt_Volt_Min"]
    write_toa5(pd.DataFrame(cols, index=raw.index), dest / "malawi" / "ESMAP_malawi_RAW.dat", "ESMAP_Malawi",
               "Program_Zambia_Malawi_8_Final.CR1")
    lat, lon = utm36s_to_ll(float(np.mean(MALAWI_E)), float(np.mean(MALAWI_N)))
    return {"lat": round(lat, 5), "lon": round(lon, 5), "elev": 1060.0}


def native_qc(mast: str, inp: Path, dest: Path) -> dict:
    """The QC CSV and its header sheet, copied as they are into the mast's data folder for Bohemian Wind's reader."""
    import shutil  # noqa: PLC0415
    (dest / mast).mkdir(parents=True, exist_ok=True)
    for suffix in ("qc.csv", "header.xlsx"):
        name = f"wind-measurements_zambia_{mast}_wb-esmap_{suffix}"
        shutil.copy2(inp / name, dest / mast / name)
    meta = header_meta(inp / f"wind-measurements_zambia_{mast}_wb-esmap_header.xlsx")
    return {"lat": meta["lat"], "lon": meta["lon"], "elev": meta["elev"]}


def run_bw(bw: Path, projects: Path, data: Path, meta: dict) -> None:
    env = dict(os.environ, PYTHONPATH=str(bw))
    create = ("import sys\nfrom bohemian_wind.project import Project\n"
              "f,n,la,lo,el,d=sys.argv[1:7]\np=Project.create(f,n,float(la),float(lo),float(el))\n"
              "p.s['data']['folder']=d; p.save()")
    for m, mm in meta.items():
        pf = projects / m
        if not (pf / "project.json").exists():
            subprocess.run([sys.executable, "-c", create, str(pf), f"ESMAP {m.capitalize()} (Zambia)",
                            str(mm["lat"]), str(mm["lon"]), str(mm["elev"]), str(data / m)],
                           cwd=bw, env=env, check=True)
        subprocess.run([sys.executable, "-m", "bohemian_wind", "run", str(pf), "data", "longterm"],
                       cwd=bw, env=env, check=True)


def compare(projects: Path, report_values: Path, out: Path) -> pd.DataFrame:
    rv = pd.read_csv(report_values)
    rows = []
    for mast in rv.mast.unique():
        pf = projects / mast.lower()
        run = sorted((pf / "runs").glob("ESMAP_*"))[-1]
        st = json.loads((run / "stats.json").read_text())
        lt = json.loads((pf / "longterm" / "longterm.json").read_text())
        # the exponent Bohemian Wind carries the wind upward with (climate.json: the top pair of heights at least 1.15
        # apart, here 60-80 m), not the mean of every pair in stats.json
        alpha = float(json.loads((run / "climate.json").read_text())["shear"]["alpha"])
        rec = json.loads((pf / "provenance.json").read_text())["steps"]["data"]["figures"]
        bw = {"measured_mean_80m": st["momm"]["80"], "coverage_80m": rec["recovery_pct"],
              "longterm_adjustment": 100 * (lt["factor"] - 1), "longterm_mean_80m": lt["long_term"],
              "shear_alpha": alpha, "longterm_mean_130m": lt["long_term"] * (130 / 80) ** alpha,
              # Bohemian Wind's reference is MERRA-2 (NASA POWER), so its r² is set against the report's MERRA-2 column
              "R2_MERRA2_monthly": lt["r"] ** 2, "air_density_hub": st.get("density", {}).get("80")}
        for _, r in rv[rv.mast == mast].iterrows():
            if r.statistic not in bw or bw[r.statistic] is None:
                continue
            rep = float(r.report_value)
            rows.append({"mast": mast, "statistic": r.statistic, "unit": r.unit, "report_value": rep,
                         "bohemian_wind_value": round(float(bw[r.statistic]), 3),
                         "difference": round(float(bw[r.statistic]) - rep, 3), "report_source": r.source,
                         "report_pdf_page": r.report_pdf_page})
    df = pd.DataFrame(rows)

    def outside(r) -> bool:  # tolerances: 0.1 m/s on speeds, 2 points on % values, 0.02 on shear, 0.1 on r²
        if r.unit == "m/s":
            return abs(r.difference) > 0.1
        if r.unit == "%":
            return abs(r.difference) > 2.0
        if r.statistic == "shear_alpha":
            return abs(r.difference) > 0.02
        if r.statistic.startswith("R2_"):
            return abs(r.difference) > 0.1
        return False

    df["outside_tolerance"] = df.apply(outside, axis=1)
    df = df.sort_values(["mast", "statistic"]).reset_index(drop=True)
    df.to_csv(out, index=False)
    return df


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--inputs", required=True, type=Path)
    ap.add_argument("--bohemian-wind", required=True, type=Path, help="the bohemian-wind repository at v0.3.8-dev")
    ap.add_argument("--out", type=Path, default=Path("zambia_out"))
    ap.add_argument("--convert", action="store_true", help="convert the QC CSVs to TOA5 (for 0.3.8-dev, which has no ESMAP reader)")
    a = ap.parse_args()
    here = Path(__file__).resolve().parent
    check_inputs(a.inputs, here / "manifest.json")
    data = a.out / ("toa5" if a.convert else "data")
    meta = {m: (convert_qc if a.convert else native_qc)(m, a.inputs, data) for m in MASTS}
    meta["malawi"] = convert_malawi(a.inputs, data)
    run_bw(a.bohemian_wind, a.out / "projects", data, meta)
    df = compare(a.out / "projects", here / "report_values.csv", a.out / "zambia_comparison.csv")
    print(df.to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
