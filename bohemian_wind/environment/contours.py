"""Lines of equal value on a map (noise, visibility) as GeoJSON, in latitude and longitude, for any GIS program."""
from __future__ import annotations

import numpy as np


def isolines(grid, values, levels, prop: str = "level", name: str = "{:g}") -> dict:
    """A GeoJSON FeatureCollection: one line for each stretch where values on the grid cross a level. name: how a line is
    called, with the level in it. Cells without a value break the line."""
    from contourpy import contour_generator  # noqa: PLC0415  (comes with matplotlib)
    gen = contour_generator(grid.x, grid.y, np.ma.masked_invalid(np.asarray(values, dtype=float)))
    feats = []
    for lv in levels:
        for line in gen.lines(float(lv)):
            lat, lon = grid.to_latlon(line[:, 0], line[:, 1])
            feats.append({"type": "Feature", "properties": {prop: float(lv), "name": name.format(lv)},
                          "geometry": {"type": "LineString", "coordinates": np.round(np.column_stack([lon, lat]), 6).tolist()}})
    return {"type": "FeatureCollection", "features": feats}
