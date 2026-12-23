# Searching for a layout

**What it does.** Looks for turbine positions on the land that is open to them, for the goal you name, or for the layouts
between two or three goals. It also says how many turbines are worth it, and chooses positions together with quiet modes.

Tools (Design, Micrositing and energy): `layout_search`, `turbine_count`, `layout_quiet_modes`. The same search serves
[An owner leaves or joins](owner-change.md). Modules: `bohemian_wind/optimise/`. Label: Experimental.

    bohemian-wind tool run layout_search --project "Projects/My site"
    bohemian-wind tool run layout_search --project "Projects/My site" --second_goal "Shortest roads and cables"
    bohemian-wind tool run turbine_count --project "Projects/My site" --fewest 5 --most 40 --step 5 --least_gwh 13

The program's own placement in Layout and energy (best cells first, then swaps) is unchanged and stays the default.

> **[COMPLIANCE]** A search finds a good layout for the wind map, the costs and the rules it is given. It does not prove that no
> better one exists. Screening estimates for comparing layouts; not for financing decisions.

## Goals

| Goal | What is counted |
|---|---|
| Most net energy | after wakes and every other loss |
| Most energy before wakes | the free wind at the places alone |
| Most turbines | how many fit, then the energy |
| Least wake loss | per cent; it spreads turbines to calmer places, which the tool says |
| Least cost of energy | your own costs, rent included |
| Greatest net present value | your costs and your tariff; the number of turbines is then free |
| Shortest roads and cables | the straight tree that links the turbines (and the connection point) |
| Least noise at all homes together | the sound at every home within reach, added up |
| Farthest from the places to keep clear of | metres short of the distance you want from the points, lines or areas of a file |

There is no overall score. With two or three goals the answer is a set of layouts, none of which is better than another on every
goal. Which one to take is the developer's decision.

## Rules that are never broken

Buildable area of the last layout run; land that takes part and its setbacks; spacing ellipse; link distance, or groups of at
least so many turbines; most turbines, export limit; most turbines on one parcel or one owner's land; turbines that stay; noise
and flicker at homes. Every answer is checked against all of them again before it is shown.

## Method

1. **Places.** Every buildable cell of the wind map, and today's positions.
2. **Fast model.** The wake of one turbine is worked out once with the project's own wake model: how much the wind is slowed at
   each distance behind and beside it, averaged over a rotor. It is then read from that table. Wakes are added the way the chosen
   model adds them. Each turbine's energy comes from the site's own wind distribution, every 2 degrees of direction. A layout of
   ten turbines takes about half a millisecond.
3. **Starts.** Today's layout when it keeps the rules; the best place one by one with the wakes counted; the same with a little
   chance in it. For the most turbines: the place that shuts out the fewest others, with parts taken out and packed again.
4. **Moves.** One turbine goes near by (three in four, less and less far) or anywhere. A better layout is kept; a worse one is kept
   with a chance that shrinks (simulated annealing). The first temperature is 0.3 of the usual change of a move and falls to 0.3 %
   of that.
5. **Tidy-up.** Every turbine is tried on the windiest 512 places that could still be better, until none is.
6. **Full model.** The best of every start is worked out with the program's full wake model. The best of those is the answer.
   **Every energy shown is from the full model.**

Two goals: each alone first, then the second is searched while the first may not fall below a floor, in even steps
(epsilon-constraint); the floor is kept as the fast model counts it. Three goals: weighted sums, each goal over its own span. Layouts beaten on every goal are left out.

**Noise** at homes uses the program's own propagation over the terrain, kept for every place once worked out. **Flicker** uses a
table of the hours one turbine gives a home, by where the home stands from it, made with the program's own method for the site's
latitude on flat ground. To stay *within the limits* the table is read on the careful side. To be *no worse than today* it is read
between its cells. On eight chance layouts at a public demonstration with 1,521 homes, 41 to 121
of them over a flicker limit by the full method, the quick count was out by 8 homes or fewer seven times and by 23 once. The final layout is always worked out with the program's own noise and
flicker methods, and the tool says so when more homes are over a limit than today.

**Quiet modes.** Positions are looked for with the limit held by position alone, then with 1, 2, 3 dB and more allowed over it;
each time as many turbines as needed run quieter (`environment/modes.py`) until every home is within the limit. The modes come
from you.

**How many turbines.** One search for each number, starting from the one before. What a further turbine adds is the change of the
whole farm, so the wakes it casts on the others are in it.

## Same seed, same layout

The number of moves is fixed, not the time: the same seed gives the same layout on any computer. The time limit is only a stop.
When it was reached the result says so.

| Effort | Starts | Moves of each |
|---|---|---|
| quick | 3 | 1,500 |
| normal | 4 | 5,000 |
| thorough | 6 | 15,000 |

## Reading the spread

The starts end a little apart. That spread is shown beside every answer. A difference between two layouts no larger than the
spread may be chance, and the tool says so when today's layout is as good as the search can tell. The wind map itself is far less
certain than the spread: a gain of 1 % between layouts is a reason to look closer, not a promise.

## How it was tested

`tests/test_layout_search.py` and `tests/test_owner_change.py`, on invented sites:

| Check | Result |
|---|---|
| 4 turbines on 16 places, all 1,820 combinations tried, with and without the link rule | the search finds the best one |
| 3 turbines on 9 places, every combination worked out with the **full** wake model | the search finds the best one |
| Cost of energy, net present value and shortest roads, 4 turbines on 15 places | the best of every combination |
| Net present value with the number free (1 to 12 turbines) | the best of every combination of every number |
| Two turbines on a line, all the wind along it | the two ends |
| A line of 3,000 m across the wind, 489 m apart, cells of 100 m | 7 turbines, as by hand |
| Fast against full model, 12 turbines, three wake models | within 0.6 % of the energy; the difference is the same within 0.3 % from layout to layout |
| The program's cost of energy and the search's | equal |
| The same seed twice | the same positions and record |
| Planted breaches: spacing, number, link, caps, fixed turbines, noise | never in an answer, and found by the check itself |
| Noise at a planted home | equal to the program's own within 0.01 dB |
| Quick flicker table, 124 homes round 3 turbines | read carefully, it misses no home that is over a limit by the program's own method; read between its cells, the number of homes over is within 12 % |
| Quiet modes | no home over the limit by the program's own noise calculation |

## Why TOPFARM is not used

TOPFARM (DTU Wind Energy, MIT licence, version 2.7.1 looked at) is a sound tool for the same task. It installs with pip, but
brings OpenMDAO, JupyterLab, scikit-learn and other packages with it, which would weigh on the program's installer. It knows site
boundaries and exclusion zones, not owners, agreements or rent, and it takes its wakes from PyWake, as this search does. A second
engine would add no answer the program lacks. TOPFARM has not been run against this search.

## Limits

- The search is as good as the wind map. On ground where the map is out of its range, the best place on the map may not be the
  best place on the ground.
- One turbine type at a time. Positions sit on the cells of the wind map (50 or 100 m); fine siting is done on the ground.
- The fast model leaves out the turbulence that wakes add. Two layouts closer than about 0.1 % may be ranked the wrong way round.
- Roads are straight in the search, over the ground in the tables.
- No loads: spacing rules stand in for them. Ask the turbine's maker about closely spaced turbines.
- An export limit caps the number of turbines. Building more than the limit and curtailing is not looked at.

## Sources

- Kirkpatrick, Gelatt and Vecchi (1983), Optimization by simulated annealing, *Science* 220, 671-680.
- Haimes, Lasdon and Wismer (1971), On a bicriterion formulation of the problems of integrated system identification and system
  optimization, *IEEE Transactions on Systems, Man and Cybernetics* 1, 296-297 (the epsilon-constraint method).
- Mosetti, Poloni and Diviacco (1994), Optimization of wind turbine positioning in large windfarms by means of a genetic
  algorithm, *Journal of Wind Engineering and Industrial Aerodynamics* 51, 105-116 (turbines on cells, energy against cost).
- PyWake, DTU Wind Energy, MIT licence.
- Demonstration masts: World Bank ESMAP, energydata.info, CC BY 4.0.
