"""The rights register: for every set of measurement data on this computer, whose it is and what it may be used for.

The register is one file in the user's own folder (~/.bohemian-wind/data_rights.json). It is private: it is never
written into a project, a report or anything the program shares. Data without an entry may be used for the assignment
it came with and nothing else; testing, case studies, publication, the training of any model, learning from several
owners' data together, passing on the records and passing on a trained model need a recorded consent each. One does not
carry another: data that may train a model may still not be shared, nor may the model.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

USES = ("assignment", "internal testing", "case study", "publication", "model training", "pooled learning", "input sharing", "model weights")
SAYS = {"model training": "training a model on this data alone, kept on this computer", "pooled learning": "training one model on this data together with that of other owners",
        "input sharing": "giving the records themselves to somebody else", "model weights": "passing on a model that was trained on this data"}
ALWAYS = "assignment"


class RightsError(ValueError):
    pass


def register_path() -> Path:
    return Path.home() / ".bohemian-wind" / "data_rights.json"


def load(path=None) -> list:
    p = Path(path) if path else register_path()
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return list(data["entries"])
    except (ValueError, KeyError, TypeError) as e:
        raise RightsError(f"The rights register {p} could not be read ({e}). It is kept as it is; correct or move it.") from e


def _same(a, b) -> bool:
    try:
        return Path(a).expanduser().resolve() == Path(b).expanduser().resolve()
    except OSError:
        return False


def find(folder, entries: list | None = None) -> dict | None:
    """The entry for a data folder: the one that names it, or names a folder above it."""
    entries = load() if entries is None else entries
    f = Path(folder).expanduser().resolve()
    best = None
    for e in entries:
        if not e.get("folder"):
            continue
        g = Path(e["folder"]).expanduser().resolve()
        if f == g or g in f.parents:
            if best is None or len(str(g)) > len(str(Path(best["folder"]).expanduser().resolve())):
                best = e
    return best


def add(name: str, owner: str, uses, folder="", consent_by: str = "", consent_date: str = "", consent_document: str = "",
        expires: str = "", notes: str = "", path=None, today: date | None = None) -> dict:
    """Add or replace the entry of that name. uses: the uses the owner agreed to, from USES."""
    name, owner = str(name or "").strip(), str(owner or "").strip()
    if not name or not owner:
        raise RightsError("An entry needs the name of the data and its owner.")
    if isinstance(uses, str):
        uses = [u.strip().lower() for u in uses.replace(";", ",").split(",") if u.strip()]
    uses = list(dict.fromkeys([ALWAYS] + [str(u).lower() for u in uses or []]))
    bad = [u for u in uses if u not in USES]
    if bad:
        raise RightsError(f"'{bad[0]}' is not a use the register knows. The uses are: {', '.join(USES)}.")
    beyond = [u for u in uses if u != ALWAYS]
    if beyond and not (str(consent_by).strip() and str(consent_date).strip()):
        raise RightsError(f"A use beyond the assignment ({', '.join(beyond)}) needs who consented and when: written consent, not an assumption.")
    for label, v in (("consent date", consent_date), ("expiry date", expires)):
        if str(v or "").strip():
            try:
                date.fromisoformat(str(v).strip())
            except ValueError:
                raise RightsError(f"The {label} must be written YYYY-MM-DD, not {v!r}.") from None
    p = Path(path) if path else register_path()
    entries = [e for e in load(p) if e.get("name", "").lower() != name.lower()]
    entry = {"name": name, "owner": owner, "folder": str(Path(folder).expanduser().resolve()) if folder else "", "uses": uses,
             "consent_by": str(consent_by).strip(), "consent_date": str(consent_date).strip(), "consent_document": str(consent_document).strip(),
             "expires": str(expires).strip(), "notes": str(notes).strip(), "recorded": f"{datetime.now():%Y-%m-%d %H:%M}"}
    entries.append(entry)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"format": "bohemian-wind-data-rights/1", "note": "Private: never copy this file into a project or a repository.",
                             "entries": sorted(entries, key=lambda e: e["name"].lower())}, indent=1), encoding="utf-8")
    return entry


def allowed(entry: dict | None, use: str, today: date | None = None) -> tuple:
    """(may the data be used this way, why)."""
    use = str(use).lower()
    if use not in USES:
        raise RightsError(f"'{use}' is not a use the register knows. The uses are: {', '.join(USES)}.")
    if entry is None:
        return (use == ALWAYS, "No entry in the rights register: the data may be used for the assignment it came with and nothing else."
                if use == ALWAYS else "No entry in the rights register: this use needs the owner's written consent, recorded first.")
    if entry.get("expires") and date.fromisoformat(entry["expires"]) < (today or date.today()) and use != ALWAYS:
        return False, f"The consent recorded for {entry['name']} ran out on {entry['expires']}."
    if use in entry.get("uses", []):
        who = f" (consent: {entry['consent_by']}, {entry['consent_date']})" if use != ALWAYS and entry.get("consent_by") else ""
        return True, f"{entry['owner']} agreed to this use of {entry['name']}{who}."
    return False, f"{entry['owner']} has not agreed to this use of {entry['name']}: the register records {', '.join(entry.get('uses', []))} only."
