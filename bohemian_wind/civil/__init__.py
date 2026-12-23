"""Preliminary civil works: road geometry over the terrain, earthworks, foundation size and quantities.

Pure calculations on a terrain grid, with no files and no downloads. The tools that use them are in the toolbox.

[COMPLIANCE] First sizes and quantities for comparing options, on public 30 m terrain and typed values. No survey, no
soil investigation and no design stands behind them."""


class CivilError(ValueError):
    """An input no calculation can use; the message says which and why."""
