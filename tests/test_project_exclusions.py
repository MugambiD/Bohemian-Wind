"""An engineer's signed exclusions inside a project: the step reads them, goes out of date with them, and refuses unsigned ones."""
import json
from datetime import date

import pytest

from bohemian_wind import demo
from bohemian_wind.project import ProjectError

HEAD = "from,to,sensor,action,factor,offset,direction_from,direction_to,reason,who,date\n"
quiet = lambda m: None  # noqa: E731


def test_a_project_uses_the_file_and_goes_out_of_date_with_it(tmp_path):
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    p.run("data", log=quiet)
    plain = p.result("data")
    assert p.status("data") == "done" and p.s["data"]["exclusions_file"] == ""
    f = tmp_path / "decisions.csv"
    f.write_text(HEAD + "2025-11-01,2026-01-31,80 m,leave out,,,,,Invented: three months left out,A. Engineer,2026-11-18\n", encoding="utf-8")
    p.update("data", {"exclusions_file": str(f)})
    assert p.status("data") == "stale"
    p.run("data", log=quiet)
    with_file = p.result("data")
    assert with_file["recovery_pct"] < plain["recovery_pct"] - 10 and with_file["mean_ws"] != plain["mean_ws"] and p.status("data") == "done"
    f.write_text(HEAD + "2025-11-01,2025-11-30,80 m,leave out,,,,,Invented: one month left out,A. Engineer,2026-11-18\n", encoding="utf-8")
    assert p.status("data") == "stale"                                            # the file changed, not its name
    f.write_text(HEAD + "2025-11-01,2025-11-30,80 m,leave out,,,,,Invented,,2026-11-18\n", encoding="utf-8")
    with pytest.raises(ProjectError, match="who"):
        p.run("data", log=quiet)
    p.update("data", {"exclusions_file": ""})
    p.run("data", log=quiet)
    again = p.result("data")
    assert {k: again[k] for k in ("mean_ws", "momm_ws", "recovery_pct", "records")} == {k: plain[k] for k in ("mean_ws", "momm_ws", "recovery_pct", "records")}
    json.dumps(p.s)
