"""Preliminary electrical works: cables, the collector network, the substation and the line to the grid.

Pure calculations, with no files and no downloads. The tools that use them are in the toolbox.

[COMPLIANCE] First sizes and losses for comparing options. Not a design, and not a grid study: short circuit, protection,
stability, harmonics, earthing and the capacity of the grid are left out."""


class ElectricalError(ValueError):
    """An input no calculation can use; the message says which and why."""
