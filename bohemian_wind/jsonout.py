"""JSON that every reader accepts: a figure that could not be given is written as null, never as NaN or Infinity,
which strict readers refuse. Where a figure is withheld, the reason stands beside it in the same file."""
from __future__ import annotations

import json
import math


def clean(value):
    """The same value with every number that is not finite replaced by None."""
    if isinstance(value, float):                     # numpy's float64 is one too
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return value


def dumps(value, **kw) -> str:
    """json.dumps, with no NaN or Infinity in what it writes. Text that holds none is exactly json.dumps's."""
    try:
        return json.dumps(value, allow_nan=False, **kw)
    except ValueError:
        return json.dumps(clean(value), allow_nan=False, **kw)
