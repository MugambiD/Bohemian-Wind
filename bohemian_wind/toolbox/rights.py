"""The rights register as a tool: record what each data set may be used for, and check a folder or a project."""
from __future__ import annotations

from pathlib import Path

from .. import rights
from . import Param, Tool, ToolError, register


def run(a: dict, out: Path, log) -> dict:
    try:
        added = None
        if a.get("name"):
            added = rights.add(a["name"], a.get("owner") or "", a.get("uses") or "", a.get("folder") or "", a.get("consent_by") or "",
                               a.get("consent_date") or "", a.get("consent_document") or "", a.get("expires") or "", a.get("notes") or "")
        entries = rights.load()
        checks = []
        folder = a.get("folder") or ""
        if a.get("project"):
            from .review import open_project  # noqa: PLC0415
            p = open_project(a["project"])
            folder = str(p.resolve(p.s["data"].get("folder")) or "") or folder
        if folder and not added:
            e = rights.find(folder, entries)
            for use in rights.USES:
                ok, why = rights.allowed(e, use)
                checks.append([use + (f": {rights.SAYS[use]}" if use in rights.SAYS else ""), "yes" if ok else "no", why])
    except rights.RightsError as e:
        raise ToolError(str(e)) from e
    missing = bool(checks) and "No entry" in checks[0][2]
    tables = [{"title": "The register", "head": ["Data", "Owner", "Uses agreed", "Consent", "Until", "Folder"],
               "rows": [[e["name"], e["owner"], ", ".join(e["uses"]), " ".join(x for x in (e["consent_by"], e["consent_date"]) if x), e["expires"], e["folder"]] for e in entries]}]
    if checks:
        tables.insert(0, {"title": f"What the data in {folder} may be used for", "head": ["Use", "Allowed", "Why"], "rows": checks})
    return {
        "headline": (f"Recorded: {added['name']}, owned by {added['owner']}, for {', '.join(added['uses'])}. " if added else "")
                    + (f"{len(entries)} data set{'s' if len(entries) != 1 else ''} in the register."
                       if not checks else ("This data has no entry: it may be used for its assignment only." if missing
                                           else f"Allowed for: {', '.join(c[0].split(':')[0] for c in checks if c[1] == 'yes')}.")),
        "tiles": [{"k": "Data sets recorded", "v": str(len(entries)), "s": "on this computer only"}],
        "tables": tables,
        "cautions": ["No entry for this data. Record whose it is and what the owner agreed to before using it for testing, a case study, "
                     "publication or the training of any model."] if missing else [],
        "notes": [f"The register is the file {rights.register_path()}. It is private: the program never copies it into a project, a report or a pack.",
                  "Client data serves the assignment it came with. Every other use needs written consent, recorded here with who gave it and when."],
        "files": [], "data": {"entries": len(entries), "checks": checks, "added": bool(added)}, "models_used": [],
    }


register(Tool(
    "data_rights", "Rights register for measurement data", "Measure",
    "Record whose each set of measurement data is and what its owner agreed to, and check what a data folder or a project's data may be used for. Kept on this computer only.",
    [Param("folder", "Data folder to check, or the folder of the entry being added", "folder"),
     Param("project", "Or a project, to check its data", "folder"),
     Param("name", "To add an entry: name of the data", "text", help="For example the mast's name. Leave empty to list and check only."),
     Param("owner", "Owner of the data", "text"),
     Param("uses", "Uses the owner agreed to", "text", help="Any of: " + ", ".join(rights.USES) + ". The assignment itself is always included, and no use carries another."),
     Param("consent_by", "Who consented", "text"), Param("consent_date", "When (YYYY-MM-DD)", "text"),
     Param("consent_document", "Where the written consent is kept", "text", advanced=True),
     Param("expires", "Consent runs until (YYYY-MM-DD)", "text", advanced=True), Param("notes", "Notes", "text", advanced=True)],
    run, gives="The register, and for a folder or project the uses that are allowed and why.", label="Experimental"))
