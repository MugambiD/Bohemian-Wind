# Reference turbines that come with the program

These are public reference turbines: designs made for research, not products of any maker. They are here to try the program with, to compare methods on a curve everybody can look up, and to stand in for a turbine of their size. The program's default stays its own generic turbine.

| File | Turbine | Thrust curve | Document | Date |
|---|---|---|---|---|
| `iea-3.4-130.json` | IEA 3.4 MW, 130 m, land, class IIIA | yes | IEA Wind TCP Task 37, *Systems Engineering in Wind Energy, WP2.1 Reference Wind Turbines*, NREL/TP-5000-73492, doi 10.2172/1529216 | 2019 |
| `nrel-5-126.json` | NREL 5 MW, 126 m, offshore | yes | Jonkman, Butterfield, Musial, Scott, *Definition of a 5-MW Reference Wind Turbine for Offshore System Development*, NREL/TP-500-38060 | 2009 |
| `iea-15-240.json` | IEA 15 MW, 240 m, offshore, class IB | yes | IEA Wind TCP Task 37, *Definition of the IEA 15-Megawatt Offshore Reference Wind Turbine*, NREL/TP-5000-75698, doi 10.2172/1603478 | 2020 |
| `nrel-6-170.json` | NREL 6 MW, 170 m, land | yes | `2023NREL_Bespoke_6MW_170` in turbine-models | 2023 |
| `nrel-atb-4-150.json`, `nrel-atb-5.5-175.json`, `nrel-atb-7-200.json` | NREL Annual Technology Baseline, land | no | *Annual Technology Baseline 2020*, as published in turbine-models | 2020 |

**Taken from** the Python package turbine-models 0.2.2 on PyPI (source archive SHA-256 `d6fb1733ef993ef10886b9f6f7a2f46dc9cadd822c741110923cc3c936c948d6`), github.com/NatLabRockies/turbine-models, copyright (c) 2020 Alliance for Sustainable Energy, LLC, BSD 3-Clause (`LICENSE-turbine-models.txt`). The two IEA turbines are published by IEA Wind Task 37 under the Apache License 2.0 (`LICENSE-IEA-Wind-Task-37.txt`), github.com/IEAWindTask37. The names of NREL, of the Alliance and of IEA Wind are used to say where the figures come from, and endorse nothing.

**Changes.** The wind speeds, powers and thrust coefficients are the published figures, unchanged; the layout of the files is the program's (made by `tools/turbine_library/make_reference_turbines.py`). Added: the air density, 1.225 kg/m³, which the source's sheets do not state. It follows from their own figures: power over (half the density x area x wind speed cubed) gives the published power coefficient at 1.225. The ratio is 1.00 for the three ATB turbines and the 6 MW, and 0.99 for the IEA 3.4 MW. For the NREL 5 MW the published coefficient is the rotor's, and the ratio of 0.942 is close to its generator efficiency of 0.944. For the IEA 15 MW the check was made on the electrical columns of Task 37's own table, which give 1.225.

**Things to know**

- The IEA 3.4 MW sheet gives a cut-in of 4 m/s and its table starts at 3 m/s. The cut-in is followed: no energy is counted below it.
- The NREL 5 MW has a thrust coefficient of 1.13 at 3 m/s, as published. Wake models take it as 0.999.
- The three turbines without a thrust curve cannot be used for wakes.
- The IEA 10 MW is left out: the published table goes up to 10,638 kW, which is 10,000 kW divided by 0.94 and so looks like the power before the generator's losses. Its energy would come out some 6 % too high.

[COMPLIANCE] No figure here describes a turbine that can be bought. For a project, take the maker's own document.
