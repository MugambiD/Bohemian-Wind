# Noise at homes in octave bands

**What it does.** Works out the sound of the turbines at every home band by band, from 63 Hz to 8 kHz, by the general method of ISO 9613-2. It can follow the way the United Kingdom, Germany, Denmark, or Australian studies to the New Zealand standard apply that method to turbines, and shows what each of them gives at the same homes. CNOSSOS-EU, the common European method for noise maps, stands beside them.

> **[COMPLIANCE]** A screening estimate, not an accredited noise study. A name such as "German interim method" says how a document calculates. It does not say what an authority asks for today: check the current rule.

| | |
|---|---|
| Tool | Noise at homes in octave bands (`bohemian-wind tool run noise_bands`), module *Environmental and social screening* |
| Label | Experimental. The calculation is checked, as below; no higher label has been given. |
| Code | `bohemian_wind/environment/noise_bands.py`, `cnossos.py` and `contours.py` beside it |
| Changes a project's result | No. *Noise and shadow flicker* keeps its single band at 500 Hz |

## Method

For each turbine, home and band: level = sound power − spreading − air − ground − hills. The bands are A-weighted and added, then the turbines.

| Part | How it is worked out |
|---|---|
| Spreading | 20 log10(d) + 11, with d from the hub to the receiver |
| Air | The formula of ISO 9613-1, from temperature, humidity and pressure, at the exact middle of each band. The Danish order has a table of its own |
| Ground | Table 3 of ISO 9613-2: a stretch of 30 source heights at the turbine, one of 30 receiver heights at the home, and the rest between them, each with a ground factor from 0 (hard) to 1 (soft). Areas of water, rock or tarmac can be given as outlines |
| Hills | The shortest line over the terrain from hub to receiver, like a rubber band. How much longer it is than the straight line gives the screening. At most 20 dB over one edge and 25 dB over several. A hill counts only if it cuts the straight line |
| Valleys | +3 dB where the way runs far above the ground (+1.5 dB on hard ground), by the test of the UK guide |
| Weather over a year | Option: the correction C_met of ISO 9613-2, with a C0 you give. Off by default: the level is the one downwind |

**The named methods**

| Key | Ground | Receiver | Air | Hills | Valley | Source |
|---|---|---|---|---|---|---|
| `ioa_2013` (starting choice) | G = 0.5 | 4 m | 10 °C, 70 % | 2 dB if the blade tips are hidden | yes | Institute of Acoustics, Good Practice Guide, May 2013, section 4.3 |
| `ioa_2013_no_bands` | 3 dB louder | 4 m | 1 dB/km for all | as above | yes | the same, paragraph 4.3.3, for a turbine without a spectrum |
| `interim_2015` | 3 dB louder | 4 m | 10 °C, 70 % | thin edges | no | DIN/NALS, Interimsverfahren, version 2015-05.1 |
| `denmark_onshore` | 1.5 dB louder | 1.5 m | table for 10 °C, 80 % | none | no | Danish statutory orders 1284 of 2011 and 135 of 2019 |
| `nz_6808` | G = 0.5 | 1.5 m | 10 °C, 70 % | as the UK | yes | public Australian assessments to NZS 6808:2010 |
| `iso_1996` | G = 0.5 | 4 m | 10 °C, 70 % | thin edges | no | ISO 9613-2:1996 |
| `iso_2024` | G = 0.5 | 4 m | 10 °C, 70 % | new formula, at most 3 dB | no | ISO 9613-2:2024 |
| `cnossos_2015` | G = 0.5, by its own formulas | 4 m | 10 °C, 70 % | its own | no | Directive (EU) 2015/996 |

ISO 9613-2 leaves the ground factor, the receiver height and the air to the user. The figures in the two ISO rows and the CNOSSOS row are this program's choice, taken from the UK guide. The German document does not fix the receiver height either.

## Inputs

- Turbine and home positions, hub height, rotor diameter.
- The sound power by band, from the turbine's supplier: a CSV with `band_hz, level_db`, or one column a band. Third octaves are read too.
- Without a file, a generic spectrum scaled to the total you type: the mean of 56 turbines from 250 kW to 2 MW, as the German LAI guidance of 30 June 2016 prints it. It is no turbine's own, and large turbines often have more low sound.

## Limits

- ISO 9613-2 was written for sources up to about 30 m high and distances up to 1 km. Turbines are outside both. That is why the national documents change it.
- Sound downwind of every turbine at once. Upwind homes hear less.
- Trees, buildings, reflections, tones, thumping (amplitude modulation) and low-frequency noise indoors are left out.
- Sound does not go round the side of a hill here, only over it. Behind a hill the German method and ISO 9613-2:1996 can take 20 dB off, where the UK guide allows 2. The result says so when it happens.
- The UK guide compares its result, less 2 dB, with a limit in LA90. The program does not take the 2 dB off.
- The 2024 edition of ISO 9613-2 is built from formulas printed in open papers, not from the standard itself. Its test for valleys is not applied. In 2026 an amendment that takes the hill formula back to 1996 was a draft.

## CNOSSOS-EU

The method knows two states of the air. In the homogeneous one sound goes straight. In the favourable one, downwind or on a clear night, it is bent down along arcs. For each, the terrain under the path is replaced by the straight line that fits it best, the ground loss follows from the heights above that line, and hills are taken by a rubber band that is straight or bent as the air has it. The long-term level is the energy mean of the two.

The program takes the favourable air all of the time unless you give a share, to stand beside the downwind levels of the other methods. Sound round the side of a hill, reflections and the method's own sources are left out. It was made for roads, railways and industry: no document that asks for it for wind turbines is known to this program.

## How it was tested

`tests/test_noise_bands.py`, 15 tests, and `tests/test_cnossos.py`, 10 tests.

| Against | Result |
|---|---|
| ISO/TR 17534-3:2015, test cases T01, T02, T03, T04, T06 (flat and rising ground, three kinds of ground) and T08 (long wall) | every band and every total within 0.05 dB |
| The same, T05 and T07: the formula the 500 Hz screening uses | within 0.05 dB |
| ISO/TR 17534-4:2020, test cases TC01 to TC07 (flat, three kinds of ground, rising ground, an edge just under the line of sight, long wall): CNOSSOS-EU | every band and every total within 0.02 dB |
| Air table of ISO 9613-2, six climates, and the table of the Danish order | within the rounding, and 2 % |
| PyWake's ISO 9613-2 model, two turbines, flat ground, three ground factors | within 0.05 dB (4 kHz left out: PyWake interpolates it) |
| The hill formulas of 1996 and 2024 against an open article's worked table, four walls and a grazing edge | within 0.1 dB |
| German, Danish and UK methods, C_met, valley, hidden tips, two hills | hand calculations |

The other cases of the two reports (T09 to T19, TC08 to TC28) mostly hold paths round the ends of walls, or reflections, which are not in the program. They were not used.

These check the arithmetic. No result has been compared with a sound level measured near a wind farm.

## Sources

- ISO 9613-1:1993; ISO 9613-2:1996; ISO 9613-2:2024; ISO/TR 17534-3:2015. Expected levels of the test cases as printed in a public [declaration of conformity](https://www.eco-c.ru/public/noise/Declaration%20of%20conformity%20(DOC).pdf).
- Commission Directive (EU) 2015/996 of 19 May 2015, annex; ISO/TR 17534-4:2020. Expected levels as printed in a public [declaration of conformity](https://immi.woelfel.de/fileadmin/download/doc_immi/konformitaet/ISO_TR_17534-4_IMMI2025.pdf).
- Institute of Acoustics, [*A Good Practice Guide to the Application of ETSU-R-97*](https://www.ioa.org.uk/sites/default/files/IOA%20Good%20Practice%20Guide%20on%20Wind%20Turbine%20Noise%20-%20May%202013.pdf), May 2013.
- DIN/NALS, [*Interimsverfahren zur Prognose der Geräuschimmissionen von Windkraftanlagen*](https://www.din.de/resource/blob/187138/eb8abdf16f058490895cc3105f700533/interimsverfahren-data.pdf), version 2015-05.1.
- LAI, [*Hinweise zum Schallimmissionsschutz bei Windkraftanlagen*](https://www.lai-immissionsschutz.de/documents/20171201-top09_1_anlage_lai_hinweise_wka-_stand_2016_06_30_veroeffentlicht_2_1512116255.pdf), 30 June 2016.
- Danish Ministry of the Environment, [*Statutory Order on Noise from Wind Turbines*, no. 1284](https://docs.wind-watch.org/DK-statute-wind-turbine-noise.pdf), 15 December 2011, annex 1.
- O. Odeh, A. Khayyat and D. Kocsis, [*Key updates in ISO 9613-2:2024*](https://dael.euracoustics.org/confs/fa2025/data/articles/000511.pdf), Forum Acusticum 2025; S. Fante, [*ISO 9613-2:2024/DAmd 1*](https://www.stline.it/en/blog/iso-9613-2-amd1-cosa-cambia/), 2026.
