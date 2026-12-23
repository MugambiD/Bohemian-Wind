# What the wake loss rests on

Tool: `wake_study` ("What the wake loss rests on"). Status: **Experimental**.

A layout gives one wake loss. This tool takes the same layout and wind and changes one choice at a time, so that the reader sees what the figure rests on.

| Part | How it is worked out | Source |
|---|---|---|
| Own wakes | The project's turbines alone, each in its own wind from the wind map | PyWake; Niayifar and Porté-Agel (2016) or Jensen (1983) |
| Neighbours' wakes | The same turbines with the listed turbines of other farms also standing. The difference is the external loss | As above |
| By direction | Energy and loss of each 30° sector | |
| Low and high turbulence | The whole year at 6 % and at 16 % turbulence intensity, or other values given. Low turbulence stands for stable nights and gives long wakes | Niayifar and Porté-Agel (2016): the wake widens with turbulence |
| Overlapping wakes | Added linearly, as the root of the squares, or by the deepest one only | Lissaman (1979); Katić et al. (1986) |
| Turbulence at the turbine | Site turbulence and the largest of the wakes' own, joined as squares, at 15 m/s | Crespo and Hernández (1996) |
| Blockage | Two models of the wind slowing in front of rotors, every turbine acting on every other | Troldborg and Meyer Forsting (2017) with the 2023 revision; PyWake's hybrid induction |
| Stops | A stopped turbine gives nothing and makes no wake for the directions named | |

## What to give it

A project with a layout. For neighbours, any point file; a CSV may also hold `hub_m`, `rotor_m` and `rated_kw`. Where they are missing, the project's own turbine stands in, and the result says so.

## What it assumes

- Generic thrust and power curves. The thrust sets the wake, so a real curve can move every figure here.
- The wind of the mast where a neighbour stands outside the wind map.
- Low and high turbulence are two whole years, not a mix. The year is not split between stable and unstable hours.
- Neighbours run all the time.

## Where it stops

- Wakes of whole farms beyond some 10 km are not what these models were made for. Measured wakes of large farms offshore last longer.
- No wake is bent by a hill, a change of land or the turning of the wind with height.
- Blockage: the models give the sum of slowing in front and speeding up beside, so it can come out as a gain. No agreement exists on its size. It is shown apart and never added to the layout's figure.

## What it was checked against

- With no neighbour and the layout's own choices it gives the same energy as the layout, to nine figures.
- A neighbour takes energy only from its own direction, calm air makes longer wakes, and linear adding takes more than squares, which take more than the deepest wake alone.
- The default wake model against two operating farms: [Wake models against operating wind farms](../validation/wakes-operating-farms.md). The other parts of this tool have not been set against measurements.
