"""Bohemian Wind: free, open-source wind project development. Its mast data checks are also known as Bohemian Wind QC."""

__version__ = "0.5.0-dev"
APP_NAME = "Bohemian Wind QC"          # printed on the data-check reports
SUITE_NAME = "Bohemian Wind"
ORG = "Bohemian Renewables Kenya"           # who makes the program: About, licence, citation. Never the preparer of a user's work

# [COMPLIANCE] The notices every screen and output carries (notices.py holds them all). Do not remove or soften.
from .notices import APP_NOTICE, DISCLAIMER  # noqa: E402, F401
