"""The rights register for measurement data. Run: python -m pytest tests/test_rights.py -q"""
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import rights, toolbox  # noqa: E402


def test_every_use_beyond_the_assignment_needs_a_recorded_consent(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    data = tmp_path / "masts" / "Mast A"
    (data / "2026").mkdir(parents=True)
    (tmp_path / "masts" / "Mast B").mkdir()
    assert rights.load() == [] and rights.allowed(None, "assignment")[0] and not rights.allowed(None, "case study")[0]
    with pytest.raises(rights.RightsError, match="who consented and when"):
        rights.add("Mast A", "A client", "case study", data)
    with pytest.raises(rights.RightsError, match="not a use"):
        rights.add("Mast A", "A client", "resale", data, "J. Owner", "2026-11-01")
    with pytest.raises(rights.RightsError, match="YYYY-MM-DD"):
        rights.add("Mast A", "A client", "internal testing", data, "J. Owner", "1 Nov 2026")
    e = rights.add("Mast A", "A client", "internal testing, case study", data, "J. Owner", "2026-11-01", expires="2027-06-30")
    assert e["uses"] == ["assignment", "internal testing", "case study"] and rights.register_path().is_file()
    found = rights.find(data / "2026")                       # a folder inside the recorded one is covered by it
    assert found["name"] == "Mast A" and rights.find(tmp_path / "masts" / "Mast B") is None
    assert rights.allowed(found, "case study", date(2026, 12, 1))[0] and not rights.allowed(found, "publication", date(2026, 12, 1))[0]
    assert not rights.allowed(found, "model training")[0]
    ok, why = rights.allowed(found, "case study", date(2027, 7, 1))
    assert not ok and "ran out" in why and rights.allowed(found, "assignment", date(2027, 7, 1))[0]
    rights.add("Mast A", "A client", "", data)               # replaced: back to the assignment alone
    assert len(rights.load()) == 1 and rights.load()[0]["uses"] == ["assignment"]
    r = toolbox.run("data_rights", {"folder": str(tmp_path / "masts" / "Mast B")}, out=tmp_path / "run")["result"]
    assert "no entry" in r["headline"].lower() and r["cautions"] and [c[1] for c in r["data"]["checks"]] == ["yes"] + ["no"] * (len(rights.USES) - 1)
    r = toolbox.run("data_rights", {"name": "Mast B", "owner": "Another client", "uses": "publication", "consent_by": "K. Owner",
                                    "consent_date": "2026-12-01", "folder": str(tmp_path / "masts")}, out=tmp_path / "run2")["result"]
    assert r["data"]["added"] and r["data"]["entries"] == 2 and "private" in " ".join(r["notes"])
    assert not list((tmp_path / "run2").glob("*rights*"))    # the register itself is never copied into a run


def test_no_use_carries_another(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    e = rights.add("Mast A", "A client", "model training", tmp_path / "a", "J. Owner", "2026-11-01")
    assert rights.allowed(e, "model training")[0]
    assert not any(rights.allowed(e, u)[0] for u in ("pooled learning", "input sharing", "model weights", "publication"))
    old = {"name": "Old", "owner": "B", "folder": "", "uses": ["assignment", "model training"], "consent_by": "K", "consent_date": "2026-01-01", "expires": ""}
    assert rights.allowed(old, "model training")[0] and not rights.allowed(old, "model weights")[0]        # an entry from before says nothing about the new uses
