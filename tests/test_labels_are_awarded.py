"""An evidence label above Experimental is awarded, not claimed: a new model or tool enters as Experimental, whatever its
tests show, and the list below changes only when the label has been given (product constitution, Articles 7 and 13)."""
from bohemian_wind import models, toolbox

MODELS = {("wake", "niayifar"), ("wake", "jensen075"), ("wake", "turbopark"), ("noise", "iso9613"), ("flicker", "astronomical"), ("longterm", "monthly_index"), ("resource", "mast")}
TOOLS = {"mast", "noise", "flicker"}


def test_no_label_above_experimental_that_was_not_awarded():
    assert {(m["family"], m["key"]) for m in models.catalogue() if m["label"] not in ("Experimental", "")} == MODELS
    assert {t.key for t in toolbox.tools() if t.label not in ("Experimental", "")} == TOOLS
