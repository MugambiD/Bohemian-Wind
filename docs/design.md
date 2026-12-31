# Design: simple on the surface

The aim is software a project developer can use without a wind analyst beside them, and a wind analyst can still trust.

## What you want to do is the path

The first page asks what you would like to do. Four jobs begin right there, without a project: analyse a met mast, calculate noise, make a wind map, assess an existing layout. Under them stand [the sixteen tasks](tasks.md) of a wind developer, by workspace. Each opens by itself with a starting method that runs on any computer, and says why that one. A level at the top of every page says how much is shown: *Guided*, *Advanced*, or the *Expert toolbox* with everything in it. The guide, a tab in the right panel, shows the modules the chosen workflow touches, under the four workspaces, in the same words as the left panel: a module nobody has used asks its question, one with work in it says what came out. Nothing in it is numbered, because no module has to come before another; what cannot run yet names the calculation it waits for. *Run workflow* runs what the workflow needs that is missing or out of date, and never writes a report: reports are written from **Reports**, in Decide, each with what it holds, whether its calculations are up to date and the points still open. The overview never says a project is ready or complete: it counts the calculations up to date and, beside them, the points still open.

## One calculation per screen

Each calculation keeps its own screen. Where it has a place on the ground, the map of the project takes most of the window and one column stands beside it: where the calculation stands and the one button that runs it, what to check before relying on the figures, the figures, and the settings, folded into one line once it has run. The inputs that matter come first, and the rest is one fold further. The result can be shown as the map, a chart or a table. The side panels start folded away. A result is marked *out of date* with the reason when something it was worked out from has changed, and is never silently reused: the button runs the out-of-date steps before it first. The status line at the foot counts all of them, tools included, and opens the list with one button that runs them in order.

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
