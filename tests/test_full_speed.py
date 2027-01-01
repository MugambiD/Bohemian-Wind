"""The program asks Windows for the full speed of the processor, for itself alone: it has no window of its own, and Windows takes it for a program in the background."""
import os
import subprocess
import sys
from pathlib import Path

from bohemian_wind import pace

REPO = Path(__file__).resolve().parents[1]
SEE = "import sys; from bohemian_wind import __main__ as m, pace; a = pace.asked(); m.main(['tasks']); print('PACE', a, pace.asked())"


def said(**env) -> str:
    r = subprocess.run([sys.executable, "-c", SEE], cwd=REPO, env={**os.environ, **env}, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    assert r.returncode == 0, r.stderr[-1500:]
    return next(x for x in r.stdout.splitlines() if x.startswith("PACE"))


def test_every_command_of_the_program_asks_for_full_speed_and_the_user_can_leave_it_to_windows():
    if os.name == "nt":
        assert said(BOHEMIAN_WIND_PACE="") == "PACE False True"
        assert said(BOHEMIAN_WIND_PACE="windows") == "PACE False False"
    else:
        assert said() == "PACE None None" and pace.full() is False


def test_a_system_that_does_not_know_the_request_is_no_reason_to_stop(monkeypatch):
    monkeypatch.setattr(pace.os, "name", "nt")

    def older():
        raise AttributeError("function 'SetProcessInformation' not found")
    monkeypatch.setattr(pace, "_windows", older)
    assert pace.full() is False and pace.asked() is None
