"""Make the reference turbines that ship with the program from NREL's public turbine-models package.

    python tools/turbine_library/make_reference_turbines.py FOLDER

FOLDER is the unpacked source package turbine_models-0.2.2 from PyPI (BSD 3-Clause). Only turbines that are nobody's
product are taken. The figures are passed on as published: no value is changed, and what was added (the air density, the
documents, the credits) is listed below and in shipped/SOURCES.md.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from bohemian_wind.turbines import check, errors, formats  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "bohemian_wind" / "turbines" / "shipped"
LICENCE = "BSD 3-Clause (turbine-models)"
IEA = "BSD 3-Clause (turbine-models); original data Apache-2.0 (IEA Wind Task 37)"
CREDIT = "turbine-models 0.2.2, copyright (c) 2020 Alliance for Sustainable Energy, LLC (NREL)"
ATB = "NREL Annual Technology Baseline 2020, land-based reference turbines, as published in turbine-models 0.2.2"
TAKEN = {      # the file in turbine-models: (key, name, document, its date, licence, credit)
    "Onshore/IEA_Reference_3.4MW_130": ("iea-3.4-130", "IEA 3.4 MW, 130 m (reference, land)",
                                        "IEA Wind TCP Task 37: Systems Engineering in Wind Energy, WP2.1 Reference Wind Turbines, NREL/TP-5000-73492", "2019", IEA,
                                        CREDIT + "; Bortolotti et al., IEA Wind Task 37"),
    "Offshore/NREL_Reference_5MW_126": ("nrel-5-126", "NREL 5 MW, 126 m (reference, offshore)",
                                        "Definition of a 5-MW Reference Wind Turbine for Offshore System Development, NREL/TP-500-38060", "2009", LICENCE,
                                        CREDIT + "; Jonkman et al."),
    "Offshore/IEA_Reference_15MW_240": ("iea-15-240", "IEA 15 MW, 240 m (reference, offshore)",
                                        "IEA Wind TCP Task 37: Definition of the IEA 15-Megawatt Offshore Reference Wind Turbine, NREL/TP-5000-75698", "2020", IEA,
                                        CREDIT + "; Gaertner et al., IEA Wind Task 37"),
    "Onshore/2023NREL_Bespoke_6MW_170": ("nrel-6-170", "NREL 6 MW, 170 m (reference, land)", "2023NREL_Bespoke_6MW_170 in turbine-models 0.2.2", "2023", LICENCE, CREDIT),
    "Onshore/2020ATB_NREL_Reference_4MW_150": ("nrel-atb-4-150", "NREL ATB 4 MW, 150 m (reference, land, power only)", ATB, "2020", LICENCE, CREDIT),
    "Onshore/2020ATB_NREL_Reference_5.5MW_175": ("nrel-atb-5.5-175", "NREL ATB 5.5 MW, 175 m (reference, land, power only)", ATB, "2020", LICENCE, CREDIT),
    "Onshore/2020ATB_NREL_Reference_7MW_200": ("nrel-atb-7-200", "NREL ATB 7 MW, 200 m (reference, land, power only)", ATB, "2020", LICENCE, CREDIT),
}


def main(folder: Path) -> int:
    root = folder / "turbine_models" / "data"
    OUT.mkdir(parents=True, exist_ok=True)
    for rel, (key, name, doc, when, licence, credit) in TAKEN.items():
        t = formats.read(root / f"{rel}.csv", name=name, kind="public", document=doc, document_date=when, licence=licence, credit=credit, may_share=True,
                         air_density=1.225, entered_by="Bohemian Wind")
        t.maker = ""
        t.provenance.entered_on = "2026-12-23"
        t.provenance.notes.insert(0, "Air density 1.225 kg/m³: the sheet does not state it; the power, the power coefficient and the published efficiency agree with it (SOURCES.md).")
        found = check(t)
        assert not errors(found), (key, errors(found))
        formats.to_json(t, OUT / f"{key}.json")
        print(key, [f.text for f in found if f.level == "question"])
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(Path(sys.argv[1])))
