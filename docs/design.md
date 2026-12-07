# Design: simple on the surface

The aim is software a project developer can use without a wind analyst beside them, and a wind analyst can still trust.

## One step per screen

Six steps, always in the same order, always in the rail on the left. Each screen opens on a bar that says where the step stands and holds the one button that runs it; the bar stays at the top while the page scrolls. Below it, the settings: open until the step has run, then folded into one line that says what the results were made with. The results fill the rest of the page. A result that an earlier step has overtaken, or whose own settings have changed since it ran, is marked *out of date* with the reason, and is never silently reused: the button runs the out-of-date steps before it first.

The whole rail, the project's own buttons included, fits a laptop window at 125 % scaling (about 550 pixels high). On a shorter window it gives up the second line of each step but the current one before it has to scroll.

## Rules

- **Defaults, not questions.** A setting is asked for only when the software cannot know it. Everything else has a default that can be changed.
- **One door for specialists.** Grid size, roughness, the loss table and the like sit behind a fold. Nothing there is needed for a normal run.
- **Say what was done.** Every result lists what it rests on, next to the number.
- **Say what was not done.** Each step states its limits where the result is shown, not in a manual.
- **Fail in plain words.** An error names what was expected and what to do next.
- **Trace everything.** Each data run stores the fingerprint of its inputs, the software version and the settings used.
- **The notice stays on screen.** The compliance line is fixed at the foot of the window and printed on every report and map.

## Look

A light, calm look by default: a soft grey plane, white cards without outlines, frosted bars over the page, and one accent, Bohemian teal. When the computer is set to dark, the application follows it with the dark green plane and signal green it had before, and the maps switch to their dark versions. The application uses the computer's own typeface (Segoe UI on Windows, San Francisco on a Mac); Lato, the Bohemian house font, stays in the reports. The rail is drawn as a met mast, a boom for each step; the anemometer at its top turns while the software works. Maps use one hue for magnitude; a home's state is shown by a shape and a label as well as a colour. Printed packs use the Bohemian house style: navy `#222952`, teal `#008781`, tint `#E6F3F2`.

## Roadmap

| Step | Next |
|---|---|
| 1 Mast data | Calibration review; mast-shadow correction; a reader for NRG Symphonie raw files |
| 2 Long-term | ERA5 and MERRA-2 hourly references; more than one method; uncertainty from the correlation |
| 3 Flow | Real-terrain tests of the linear model (Askervein, two-mast cross-prediction); roughness-change model; a second engine for steep terrain |
| 4 Layout and energy | A turbine library of public generic classes; a true optimiser (TOPFARM); curtailment |
| 5 Environment | Octave-band noise; realistic flicker with cloud statistics; a zone-of-visibility map |
| 6 Permitting | Country checklists written with local counsel |
| App | A signed setup program for Windows (it exists, unsigned: [windows-installer.md](windows-installer.md)); setup programs for macOS and Linux; a hosted version for teams |
