"""Turbines: what one is (definition), where it comes from (formats), where it is kept (library), its curve in the
site's air (density), its operating modes (operation) and how a site compares with its class (suitability).

Nothing here replaces the generic turbine of the energy step (bohemian_wind.energy.turbine), which stays the default.
A turbine from a maker is kept on the user's own computer, under the maker's terms; the program ships only public
reference turbines (shipped/SOURCES.md).

[COMPLIANCE] Every result is a developer-prepared screening estimate: not an accredited or bankable assessment, and not
for financing decisions. Only the manufacturer's site suitability assessment settles whether a turbine fits a site.
"""
from __future__ import annotations


class TurbineError(RuntimeError):
    """A problem with a turbine file, the library or a request, that the user can fix; the message says how."""


from .definition import Finding, Mode, Provenance, Sound, Table, Temperature, Turbine, check, errors  # noqa: E402

__all__ = ["Finding", "Mode", "Provenance", "Sound", "Table", "Temperature", "Turbine", "TurbineError", "check", "errors"]
