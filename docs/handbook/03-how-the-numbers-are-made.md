# How the numbers are made

The way from a cup on a mast to a cost of energy, one formula at a time. The numbers in this chapter are read from the program when the handbook is built, so they are the ones it uses. Each step names the place in the code. The page of each method says more, with its sources and its limits.

> **[COMPLIANCE]** Screening methods. Most starting values are provisional engineering assumptions. None is a requirement of any country.

## 1. The wind at the mast

**Recovery** is valid records divided by the records that the period should hold. A gap counts as missing.

**The mean of a year** is the mean of twelve calendar months, not the mean of all records. A campaign that holds two winters and one summer would lean to the winter otherwise. A month counts when at least {{climate.MIN_MONTH_SHARE|pct}} of its records are valid.

**The distribution.** The records are divided into direction sectors. Each sector gets its frequency and a Weibull distribution with scale A and shape k, fitted by maximum likelihood:

`share of the time below a speed u  =  1 − exp( −(u / A)^k )`

**The profile.** The wind grows with height by a power law. The exponent α comes from the two top heights that are at least {{climate.MIN_PAIR_RATIO}} times apart:

`u(h)  =  u(h_mast) · (h / h_mast)^α`

In the code: `analysis.weibull_fit`, `analysis.momm`, `analysis.shear`, `climate.speed_scale`.

## 2. The wind of the long term

One or two years are weather. A reference series of twenty years says how windy they were:

`u_long  =  u_measured · R_long / R_same_months`

R_long is the mean of the reference over the long term. R_same_months is its mean over the months that the mast measured. With fewer than twelve calendar months the result is marked as indicative. A reference that moves against the mast is never applied.

Ten other ways stand in *Long-term methods and references compared*. Each is tested on months it has not seen.

In the code: `longterm.monthly_index`, `longterm.mcp.fit`, `longterm.testing.out_of_time`.

## 3. The wind at every point

A flow model gives the speed-up S of every point for every direction. The mast ties it to the measurement:

`u(point)  =  u(mast) · (1 + S(point)) / (1 + S(mast))`

The program's own model takes the terrain apart into waves and works out what each does to the air (Jackson and Hunt 1975, and Hunt, Leibovich and Richards 1988). It is made for low hills. Over slopes above about 17 degrees it gives too much. The other models stand beside it on the same grid.

In the code: `flow.linear.speedup`, `flow.fields.wind_field`, `flow.several.join`.

## 4. The energy of one turbine

`E  =  hours · Σ over directions  f(direction) · Σ over speeds  p(u) · P(u)`

A year has {{energy.wakes.HOURS|thousands}} hours: the average year with its leap days. P(u) is the power curve in the air of the site. Thin air carries less energy, so each speed of the curve is moved:

`u_site  =  u_table · (ρ_table / ρ_site)^(1/3)`

In the code: `energy.assess.sector_energy_tables`, `turbines.density.at_density`, `energy.assess.density_factor`.

## 5. The wakes

Behind each turbine the wind is slower. The starting model is the one of Niayifar and Porté-Agel (2016): a wake shaped like a bell, that widens faster in turbulent air. Two others run beside it as a check. If they are far apart, the wake loss is not well known.

`wake loss  =  1 − (energy with wakes) / (energy of the same turbines in free wind)`

In the code: `energy.wakes.simulate`, `energy.wakes.wake_model`.

## 6. The losses and the P50

Losses multiply. A loss of 3 % and one of 2.5 % leave 0.97 · 0.975 of the energy:

`P50  =  energy after the wakes · Π (1 − loss)`

The table starts with {{count.losses}} losses, together {{losses.total}} %. The electrical one is either the assumed share or the one worked out from your own cables, transformers and line. It is never both. See [One source for every quantity](04-one-source.md).

In the code: `energy.budget.loss_factor`, `energy.record.of`.

## 7. The uncertainty

Each part of the wind speed has its own uncertainty: the measurement, the long term, the way up to the hub, the way across to the turbine. The layout itself says by how many per cent the energy changes for one per cent of wind. Independent parts are added as squares:

`σ²  =  Σ (s · u_i)²  +  Σ (e_j)²`

`P90  =  P50 · (1 − {{energy.budget.Z90}} · σ)`   and   `P75  =  P50 · (1 − {{energy.budget.Z75}} · σ)`

A single year adds the change of the wind from year to year, {{energy.budget.DEFAULT_IAV_SPEED}} % of the speed. Ten years add a tenth of its square.

**Over complex terrain there is no P75 and no P90.** Terrain is complex where a large share of the ground within {{energy.budget.STEEP_RADIUS_M|km}} km is steeper than {{energy.budget.STEEP_LIMIT_PCT}} %. The text "needs an independent flow study" stands in their place. The P50 stays, with its caution.

In the code: `energy.budget.uncertainty`, `energy.budget.horizontal_pct`, `energy.exceedance.held_back`.

## 8. The noise at a home

For each turbine and each home, after ISO 9613-2:

`L  =  L_w + D − (20 · log10(d) + 11)  −  a · d / 1000  −  A_ground`

L_w is the sound power of the turbine, d the distance in metres and a = {{environment.noise.ALPHA_500HZ}} dB per kilometre. Turbines are added by their energy: two equal ones are 3 dB more than one. {{environment.noise.UNCERTAINTY_DB}} dB are added for a second verdict, "over with allowance".

In the code: `environment.noise.level`, `environment.noise.at_receptors`, `environment.noise_bands.transfer`.

## 9. The shadow flicker at a home

For every minute of a year the program asks: does the line from the home to the sun pass through the rotor? The worst case takes a sun that always shines and a rotor that always turns and faces the sun. The expected case takes your sunshine hours and the wind rose. The sun counts from {{environment.flicker.MIN_SUN_ELEVATION}} degrees above the horizon, and a turbine out to {{environment.flicker.MAX_DISTANCE_ROTORS}} rotor diameters.

In the code: `environment.flicker.at_receptors`, `environment.solar`.

## 10. The roads and the earth

**The way.** The search tries every way over the terrain and takes the one of least effort. What is limited is how steep the road is along its length ({{start:steepest_road}} to start with), not how steep the ground is.

**The level.** A linear programme sets the height of the road so that as little as possible is cut and filled while no stretch is steeper than the limit.

**The volume.** Cut and fill are added from cross-section to cross-section. Public heights are off by about {{civil.earthworks.SRTM_SD_M}} m. So the sum is made again on ground with such an error, {{start:redraws_of_the_terrain}} times, and the result is a range.

In the code: `civil.roads.routes`, `civil.profile.grade_line`, `civil.earthworks`, `toolbox.earthworks.compute`.

## 11. The cables and the line

Three ways to join the turbines are laid out and sized. Then the currents and voltages of the whole net are solved for each level of output, and the losses of the year added up:

`loss of a cable  =  3 · I² · R`

The line to the grid is solved the same way, with its transformers.

In the code: `electrical.collector`, `electrical.flow.solve`, `electrical.export.year`.

## 12. The battery

Hour by hour: what is left over goes in, what is missing comes out. Each way costs the square root of the round-trip efficiency ({{start:round_trip}} to start with). The program knows no market and no forecast.

In the code: `toolbox.storage.dispatch`.

## 13. The cost of energy

Money of different years is brought to one day, the start of operation. The cost of energy is the one price for every megawatt-hour of the whole life at which the project is worth exactly nothing:

`cost of energy  =  present value of all costs / present value of all energy`

*Present value* means: an amount in year n is divided by (1 + r)^n. r is the return you ask for, {{start:return_wanted}} to start with, above inflation.

In the code: `economics.cashflow.measures`, `economics.cashflow.rates`, `economics.record.of`.

## What to doubt first

1. **The months.** A missing windy month moves everything after it.
2. **The way from the mast to the turbines.** It is often the largest part of the uncertainty.
3. **The assumed losses.** They are starting values until you put your own.
4. **The volumes of earth** on gentle ground, where the error of the heights is larger than the work.
5. **The costs.** They are only as good as your prices.
