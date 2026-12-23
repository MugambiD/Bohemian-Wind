"""PDF copies of the Word reports, made by a program the computer already has.

Bohemian Wind writes Word files and does not lay out pages itself. For a PDF it asks, in this order:
LibreOffice (any system, when it is installed), then Microsoft Word (Windows, through PowerShell). With neither,
there is no PDF and the step says so; the Word files are complete without it. Nothing is installed or downloaded.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

TIMEOUT_S = 180
ON_WINDOWS = os.name == "nt"


def find_libreoffice() -> str | None:
    for name in ("soffice", "libreoffice"):
        p = shutil.which(name)
        if p:
            return p
    roots = [os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)")] if os.name == "nt" else ["/Applications/LibreOffice.app/Contents/MacOS"]
    for r in roots:
        if r:
            for cand in (Path(r) / "LibreOffice" / "program" / "soffice.exe", Path(r) / "soffice"):
                if cand.is_file():
                    return str(cand)
    return None


def _fresh(pdf: Path, since: float) -> bool:
    return pdf.is_file() and pdf.stat().st_size > 1000 and pdf.stat().st_mtime >= since - 2


def _reason(out: str, code: int | None = None) -> str:
    """What a converter's own error output says, in a few plain words."""
    text = " ".join((out or "").split())
    low = text.lower()
    if any(k in low for k in ("80040154", "class not registered", "cannot create activex", "invalid class string")):
        return "Microsoft Word is not installed for other programs to use (Windows does not know its automation name)"
    if any(k in low for k in ("80070005", "access is denied", "access denied", "0x80070005")):
        return "Windows refused this program access to Word (access denied)"
    if any(k in low for k in ("being used by another", "is locked", "file in use", "already open", "800a1066")):
        return "a report is open in Word, which blocks its PDF: close it and run the step again"
    if text:
        line = text.split(" At line:")[0].strip()
        return (line[:197] + "...") if len(line) > 200 else line
    return f"it ended with code {code} and said nothing" if code not in (None, 0) else ""


def _with_libreoffice(exe: str, files: list) -> str:
    """Convert with LibreOffice; returns what went wrong, or "" ."""
    why = ""
    with tempfile.TemporaryDirectory() as profile:           # a profile of its own: an open LibreOffice window is left alone
        for f in files:
            r = subprocess.run([exe, f"-env:UserInstallation={Path(profile).as_uri()}", "--headless", "--convert-to", "pdf",  # noqa: S603
                                "--outdir", str(f.parent), str(f)], capture_output=True, timeout=TIMEOUT_S, check=False,
                               text=True, errors="replace")
            if r.returncode or "error" in (r.stderr or "").lower():
                why = why or _reason(r.stderr, r.returncode)
    return why


def word_script(files: list) -> str:
    """The PowerShell text that has Word save each file as PDF beside it (read-only, no window, Word closed again)."""
    paths = ",".join("'" + str(f).replace("'", "''") + "'" for f in files)
    return ("$ErrorActionPreference='Stop';$w=New-Object -ComObject Word.Application;$w.Visible=$false;$w.DisplayAlerts=0;"
            f"try{{foreach($p in @({paths})){{$d=$w.Documents.Open($p,$false,$true);"
            "$d.ExportAsFixedFormat([System.IO.Path]::ChangeExtension($p,'.pdf'),17);$d.Close(0)}}finally{$w.Quit()}")


def _with_word(files: list) -> str:
    """Have Word save the files as PDF; returns what Word or PowerShell said went wrong, or "" ."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", word_script(files)],  # noqa: S603, S607
                       capture_output=True, timeout=TIMEOUT_S, check=False, creationflags=flags, text=True, errors="replace")
    return _reason(r.stderr, r.returncode) if (r.returncode or (r.stderr or "").strip()) else ""


# A Word that cannot be used (not installed for automation, or access refused) is not asked again in this session:
# every step makes reports, and asking each time only makes the steps slower.
_WORD_UNUSABLE: dict = {}


def convert(files: list, log=print) -> list:
    """PDF copies beside the given .docx files. Returns the PDFs that were made (possibly none); never raises."""
    import time  # noqa: PLC0415
    files = [Path(f) for f in files if Path(f).is_file()]
    if not files or os.environ.get("BW_NO_PDF"):             # BW_NO_PDF=1: Word reports only (the test suite sets it)
        return []
    t0 = time.time()
    tried, why = [], {}
    try:
        exe = find_libreoffice()
        if exe:
            tried.append("LibreOffice")
            why["LibreOffice"] = _with_libreoffice(exe, files) or ""
        if ON_WINDOWS and not all(_fresh(f.with_suffix(".pdf"), t0) for f in files):
            if _WORD_UNUSABLE.get("why"):
                tried.append("Microsoft Word")
                why["Microsoft Word"] = _WORD_UNUSABLE["why"] + " (found earlier in this session; not asked again)"
            else:
                tried.append("Microsoft Word")
                w = _with_word([f for f in files if not _fresh(f.with_suffix(".pdf"), t0)]) or ""
                why["Microsoft Word"] = w
                if w.startswith(("Microsoft Word is not installed", "Windows refused")):
                    _WORD_UNUSABLE["why"] = w
    except subprocess.TimeoutExpired:
        why[tried[-1] if tried else "the converter"] = f"it did not finish within {TIMEOUT_S // 60} minutes"
    except (OSError, subprocess.SubprocessError) as e:
        name = tried[-1] if tried else "the converter"
        why[name] = "PowerShell was not found on this computer" if isinstance(e, FileNotFoundError) and name == "Microsoft Word" else \
            "this computer names it, but the program is not there" if isinstance(e, FileNotFoundError) else str(e)
    made = [f.with_suffix(".pdf") for f in files if _fresh(f.with_suffix(".pdf"), t0)]
    if len(made) < len(files):
        head = "PDF copies not made" + (f" for {len(files) - len(made)} of {len(files)} reports" if made else "") + ": "
        if tried:
            parts = [f"{n} did not write them ({why[n]})" if why.get(n) else
                     f"{n} did not write them and gave no reason"
                     + (" (a report open in Word is one possible cause)" if n == "Microsoft Word" else "") for n in tried]
            log(head + "; ".join(parts) + ". The Word reports are complete; save them as PDF from Word when needed.")
        else:
            log(head + "neither LibreOffice nor Microsoft Word was found on this computer. The Word reports are complete; "
                "save them as PDF from Word when needed.")
    return made
