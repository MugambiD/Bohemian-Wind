"""The list of tools handed to an AI assistant stays whole however many tools there are.
Run: python -m pytest tests/test_tool_list_for_the_assistant.py -q"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import mcp, toolbox  # noqa: E402


def test_the_list_is_whole_json_and_says_what_it_left_out(monkeypatch):
    keys = [t["key"] for t in toolbox.listing()]
    for limit in (10_000_000, 60_000, 30_000):
        monkeypatch.setattr(mcp, "MAX_TEXT", limit)
        got = mcp.call("list_tools", {})
        d = json.loads(got)                                                   # never cut off in the middle
        assert [t["key"] for t in d["tools"]] == keys and d["notice"]
        assert ("shortened" in d) == (limit < 1_000_000)
        for t, full in zip(d["tools"], toolbox.listing()):                    # every input keeps its name
            assert [q["key"] for q in t["params"]] == [q["key"] for q in full["params"]]
    monkeypatch.undo()
    assert len(mcp.call("list_tools", {})) <= mcp.MAX_TEXT


def test_one_tool_is_given_in_full():
    d = json.loads(mcp.call("list_tools", {"tool": "storage"}))
    assert [t["key"] for t in d["tools"]] == ["storage"] and "shortened" not in d
    q = {p["key"]: p for p in d["tools"][0]["params"]}
    assert q["round_trip_pct"]["help"] and q["generation_utc_offset_h"]["low"] == -12
    with pytest.raises(toolbox.ToolError, match="Unknown tool"):
        mcp.call("list_tools", {"tool": "nothing"})
