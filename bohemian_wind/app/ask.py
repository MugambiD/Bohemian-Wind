"""The question at closing. The last window was closed while a run is going on: stop the run and close, or keep it
running?

The program has no window of its own, its screens are pages, so the question is a small window in a process of its own
(this file). Nobody answers, there is no screen for it, or its corner cross is used: the run is kept, because nothing
is lost by that. BOHEMIAN_WIND_AT_CLOSING=stop (or keep) gives the answer beforehand, for a computer without a screen.

Only the standard library is used here: the question must stand on the screen in a moment, on a computer that is busy.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

STOP, KEEP = "stop", "keep"
HEAD = "A run is still going on"
STOP_WORDS, KEEP_WORDS = "Stop the run and close", "Keep it running"


def words(what: str, minutes: float) -> tuple:
    """What the question says: what is running and since when, then what each answer does."""
    since = "less than a minute ago" if minutes < 1 else f"{minutes:.0f} minute{'s' if round(minutes) != 1 else ''} ago" if minutes < 90 else f"{minutes / 60:.1f} hours ago"
    return (f"Bohemian Wind is working on: {what}. It began {since}.",
            f"\u201c{STOP_WORDS}\u201d ends it. What is not finished is not kept, and your last completed result stays as it is.",
            f"\u201c{KEEP_WORDS}\u201d lets it go on without a window. Bohemian Wind closes by itself when the run has ended. "
            "Start Bohemian Wind again to see how far it is.")


class Question:
    """The question, asked. answer() is None until somebody has answered."""

    def __init__(self, what: str, minutes: float):
        self.p, self._given = None, None
        given = (os.environ.get("BOHEMIAN_WIND_AT_CLOSING") or "").strip().lower()
        if given in (STOP, KEEP):
            self._given = given
            return
        try:
            self.p = subprocess.Popen([sys.executable, "-I", str(Path(__file__).resolve()), *words(what, minutes)], stdin=subprocess.DEVNULL,  # noqa: S603
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, creationflags=0x08000000 if os.name == "nt" else 0)
            from ..flow import procs  # noqa: PLC0415
            procs.bind(self.p)                       # it leaves the screen with the program
        except OSError:
            self._given = KEEP

    def answer(self) -> str | None:
        if self._given is None and self.p is not None and self.p.poll() is not None:
            try:
                said = self.p.stdout.read().strip()
            except (OSError, ValueError):
                said = ""
            self._given = STOP if said == STOP else KEEP
        return self._given

    def close(self) -> None:
        """The question has settled itself: the run ended, or a window is open again."""
        if self.p is not None and self.p.poll() is None:
            self.p.kill()
            self.p.wait(5)


def window(lines, answered) -> object:
    """The window itself. answered(word) is called once, with the answer."""
    import tkinter as tk  # noqa: PLC0415
    if os.name == "nt":
        try:
            import ctypes  # noqa: PLC0415
            ctypes.windll.shcore.SetProcessDpiAwareness(1)      # sharp letters on a scaled screen
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    root.title("Bohemian Wind")
    root.resizable(False, False)
    ground, ink, soft, teal = "#FFFFFF", "#1D1D1F", "#424245", "#007A74"
    root.configure(bg=ground)
    icon = Path(__file__).resolve().parent / "static" / "img" / "icon.png"
    try:
        root.iconphoto(True, tk.PhotoImage(file=str(icon)))
    except tk.TclError:
        pass
    face = "Segoe UI" if os.name == "nt" else "TkDefaultFont"
    box = tk.Frame(root, bg=ground, padx=26, pady=22)
    box.pack()
    tk.Label(box, text=HEAD, font=(face, 14, "bold"), bg=ground, fg=ink, anchor="w").pack(fill="x")
    for line in lines:
        tk.Label(box, text=line, font=(face, 10), bg=ground, fg=soft, justify="left", anchor="w", wraplength=int(root.winfo_fpixels("120m"))).pack(fill="x", pady=(9, 0))

    def give(word):
        root.destroy()
        answered(word)
    row = tk.Frame(box, bg=ground)
    row.pack(fill="x", pady=(20, 0))
    keep = tk.Button(row, text=KEEP_WORDS, font=(face, 10, "bold"), bg=teal, fg="#FFFFFF", activebackground="#006A65", activeforeground="#FFFFFF", relief="flat",
                     padx=16, pady=7, cursor="hand2", command=lambda: give(KEEP))
    stop = tk.Button(row, text=STOP_WORDS, font=(face, 10), bg="#EFEFF1", fg=ink, activebackground="#E2E2E5", activeforeground=ink, relief="flat",
                     padx=16, pady=7, cursor="hand2", command=lambda: give(STOP))
    keep.pack(side="right")
    stop.pack(side="right", padx=(0, 10))
    root.protocol("WM_DELETE_WINDOW", lambda: give(KEEP))
    root.bind("<Escape>", lambda _e: give(KEEP))
    root.update_idletasks()
    w, h = root.winfo_reqwidth(), root.winfo_reqheight()
    root.geometry(f"+{max(0, (root.winfo_screenwidth() - w) // 2)}+{max(0, (root.winfo_screenheight() - h) // 3)}")
    try:
        root.attributes("-topmost", True)            # the window that asked has just gone: this one must not hide behind another
    except tk.TclError:
        pass
    root.lift()
    keep.focus_force()
    root.asked = {STOP: stop, KEEP: keep}
    return root


def main(argv: list) -> int:
    said = []
    try:
        window(argv, said.append).mainloop()
    except Exception:  # noqa: BLE001  (no screen, no tkinter: the run is kept)
        said = said or [KEEP]
    sys.stdout.write(said[0] if said else KEEP)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
