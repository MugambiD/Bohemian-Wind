"""Every notice the program prints, in one place.

[COMPLIANCE] The notice says what a result is: a screening estimate by whoever ran the program, not an accredited or
bankable assessment, and not for financing decisions. It stays on every screen and in every output. Do not remove or
soften it. The company that makes the program is never named as the preparer of a user's work: who prepared a report
is the user's to say (issuer.py).
"""
from __future__ import annotations

_BY = "prepared by the user with Bohemian Wind, free open-source software"
_NOT = "It is not an accredited or bankable energy yield assessment and must not be used for financing decisions."

# printed on every data-check report
DISCLAIMER = (f"Data-quality screening {_BY}. "
              "It is not an accredited or bankable assessment and must not be used for financing decisions.")
# readable from every screen of the application
# The first words of the answer to any question about banks, loans, lenders, investors or bankability (assistant.py).
NOT_FOR_BANKS = ("No. These are screening estimates. They are not an accredited or bankable assessment and must not be used for "
                 "financing decisions.")
# and to any question that asks for a verdict: whether something is compliant, approved, permitted or lawful
NO_VERDICT = ("No verdict: Bohemian Wind does not say whether anything is compliant, approved, permitted or lawful. The authority, or the body whose rule it is, says that. "
              "The program holds what was recorded, with who said it and on which paper.")
APP_NOTICE = (f"Screening estimates {_BY}. Nothing here is an accredited or bankable assessment, and it must not be "
              "used for financing decisions.")
# on the cover and under every estimate of the Word reports, in the Google Earth file and beside the layout's energy
ESTIMATE_NOTE = f"Screening estimate {_BY}. {_NOT}"
# beside the hourly output, whose turbine is always a generic one
HOURLY_NOTE = f"Screening estimate {_BY}, for a generic turbine. {_NOT}"
UNMEASURED = ("An indication from a wind nobody measured at the site: the central figure and its range are for choosing where "
              "to measure, not for planning. ")
# at the foot of a chart or a map
FOOT = "Screening estimate, made with Bohemian Wind, free open-source software. Not an accredited or bankable assessment."
MAP_FOOT = "Screening from public maps, made with Bohemian Wind, free open-source software. Not an accredited or bankable assessment."

# what versions up to 0.3.10-dev wrote, and what it reads now: a page made from an older run is brought up to date
# when it goes into a new report, and an older project's screens show today's notice
_WAS = "prepared by Bohemian Renewables with open-source tools"
_OLD = (
    (f"Data-quality screening {_WAS}.", f"Data-quality screening {_BY}."),
    (f"Developer estimates {_WAS}.", f"Screening estimates {_BY}."),
    (f"Developer estimate {_WAS} and a generic turbine.", f"Screening estimate {_BY}, for a generic turbine."),
    (f"Developer estimate {_WAS}.", f"Screening estimate {_BY}."),
    ("Developer estimate, Bohemian Renewables, open-source tools.", "Screening estimate, made with Bohemian Wind, free open-source software."),
    ("Developer screening from public maps, Bohemian Renewables.", "Screening from public maps, made with Bohemian Wind, free open-source software."),
    (", Bohemian Renewables. Run ", ". Run "),                                  # the head of a mast data report
    ("Bohemian Renewables · Bohemian Wind QC", "Bohemian Wind QC"),
)


def refresh(text: str) -> str:
    """A text written by an earlier version, with today's notices in place of the ones it carries."""
    for was, now in _OLD:
        text = text.replace(was, now)
    return text


def is_notice(text) -> bool:
    """Is this line of a run's findings the notice, today's or an earlier version's, and not something found?"""
    t = str(text)
    return "accredited or bankable assessment" in t and t.startswith("Data-quality screening")


def estimate_note(layout: dict) -> str:
    """The notice beside a layout's energy, as it reads today, whatever the stored result says."""
    return ESTIMATE_NOTE if layout.get("uncertainty") is not None else UNMEASURED + ESTIMATE_NOTE
