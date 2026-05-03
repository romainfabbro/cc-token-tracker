import json
import shutil
from pathlib import Path

import pytest

from cc_track.models import Toks
from cc_track.parser import _parse_usage, _read_jsonl, digest, find_latest, load_session


# ── _parse_usage ──────────────────────────────────────────────────────────────

def test_parse_usage_full():
    u = {
        "input_tokens": 100,
        "output_tokens": 200,
        "cache_creation_input_tokens": 300,
        "cache_read_input_tokens": 400,
    }
    assert _parse_usage(u) == Toks(inp=100, out=200, cache_w=300, cache_r=400)


def test_parse_usage_partial():
    assert _parse_usage({"input_tokens": 50}) == Toks(inp=50)


def test_parse_usage_empty():
    assert _parse_usage({}) == Toks()


# ── _read_jsonl ───────────────────────────────────────────────────────────────

def test_read_jsonl_valid(fixtures_dir):
    rows = _read_jsonl(fixtures_dir / "main_session.jsonl")
    assert len(rows) == 3
    assert rows[0]["type"] == "user"


def test_read_jsonl_skips_bad_lines(tmp_path):
    f = tmp_path / "bad.jsonl"
    f.write_text('{"ok":1}\nnot json\n{"ok":2}\n')
    rows = _read_jsonl(f)
    assert len(rows) == 2
    assert all(r["ok"] in (1, 2) for r in rows)


def test_read_jsonl_missing_file(tmp_path):
    rows = _read_jsonl(tmp_path / "nonexistent.jsonl")
    assert rows == []


def test_read_jsonl_empty_file(tmp_path):
    f = tmp_path / "empty.jsonl"
    f.write_text("")
    assert _read_jsonl(f) == []


# ── digest — Format A (main session fixture) ──────────────────────────────────

def test_digest_format_a(fixtures_dir):
    rows = _read_jsonl(fixtures_dir / "main_session.jsonl")
    models, tools, turn_count, timeline, t_start, t_end = digest(rows)

    assert models["claude-sonnet-4-6"] == Toks(inp=1700, out=730, cache_w=22000, cache_r=22000)
    assert tools == {"Bash": 1, "Read": 1, "Edit": 1}
    assert turn_count == 2
    assert len(timeline) == 2

    # turn 1: cumulative = 1500 (inp) + 22000 (cache_w) = 23500
    assert timeline[0].index == 1
    assert timeline[0].cumulative_input == 23500

    # turn 2: 23500 + 200 (inp) + 0 (cache_w) = 23700
    assert timeline[1].index == 2
    assert timeline[1].cumulative_input == 23700

    assert t_start is not None
    assert t_end is not None
    assert t_end > t_start


# ── digest — Format B (subagent fixture) ──────────────────────────────────────

def test_digest_format_b(fixtures_dir):
    rows = _read_jsonl(fixtures_dir / "subagent.jsonl")
    models, tools, turn_count, timeline, _, _ = digest(rows)

    assert models["claude-haiku-4-5-20251001"] == Toks(inp=3, out=8, cache_w=22838, cache_r=0)
    assert tools == {"Read": 1}
    assert turn_count == 1
    assert len(timeline) == 1
    # cumulative = 3 (inp) + 22838 (cache_w) = 22841
    assert timeline[0].cumulative_input == 22841


def test_digest_empty_rows():
    models, tools, turn_count, timeline, t_start, t_end = digest([])
    assert models == {}
    assert tools == {}
    assert turn_count == 0
    assert timeline == []
    assert t_start is None
    assert t_end is None


def test_digest_ignores_non_assistant_rows():
    rows = [
        {"type": "user", "message": {"role": "user", "content": "hi"}},
        {"type": "queue-operation", "operation": "enqueue"},
    ]
    models, _, turn_count, _, _, _ = digest(rows)
    assert models == {}
    assert turn_count == 0


def test_digest_tool_use_counts_accumulate(fixtures_dir):
    # main_session has Bash(1), Read(1), Edit(1)
    rows = _read_jsonl(fixtures_dir / "main_session.jsonl")
    _, tools, _, _, _, _ = digest(rows)
    assert tools["Bash"] == 1
    assert tools["Read"] == 1
    assert tools["Edit"] == 1


# ── load_session — no subagents ───────────────────────────────────────────────

def _copy_fixture(fixtures_dir: Path, tmp_path: Path, filename: str) -> Path:
    project_dir = tmp_path / "-home-user-test"
    project_dir.mkdir(parents=True)
    dest = project_dir / "session-abc123.jsonl"
    shutil.copy(fixtures_dir / filename, dest)
    return dest


def test_load_session_no_subagents(tmp_path, fixtures_dir):
    session_path = _copy_fixture(fixtures_dir, tmp_path, "main_session.jsonl")
    s = load_session(session_path, "-home-user-test")

    assert s.sid == "session-abc123"
    assert s.project == "-home-user-test"
    assert s.turn_count == 2
    assert s.agents == []
    assert s.total == Toks(inp=1700, out=730, cache_w=22000, cache_r=22000)
    assert len(s.turns_timeline) == 2


def test_load_session_with_subagent(tmp_path, fixtures_dir):
    project_dir = tmp_path / "-home-user-test"
    project_dir.mkdir(parents=True)
    session_path = project_dir / "session-abc123.jsonl"
    shutil.copy(fixtures_dir / "main_session.jsonl", session_path)

    sub_dir = project_dir / "session-abc123" / "subagents"
    sub_dir.mkdir(parents=True)

    shutil.copy(fixtures_dir / "subagent.jsonl", sub_dir / "agent-deadbeef.jsonl")
    (sub_dir / "agent-deadbeef.meta.json").write_text(
        json.dumps({"agentType": "Explore", "description": "Explore the codebase"})
    )

    s = load_session(session_path, "-home-user-test")

    assert len(s.agents) == 1
    a = s.agents[0]
    assert a.agent_id == "agent-deadbeef"
    assert a.agent_type == "Explore"
    assert a.description == "Explore the codebase"
    assert a.model == "claude-haiku-4-5-20251001"
    assert a.toks == Toks(inp=3, out=8, cache_w=22838, cache_r=0)
    assert a.tools == {"Read": 1}
    assert a.turn_count == 1


def test_load_session_subagent_missing_jsonl(tmp_path, fixtures_dir):
    project_dir = tmp_path / "-home-user-test"
    project_dir.mkdir(parents=True)
    session_path = project_dir / "session-abc123.jsonl"
    shutil.copy(fixtures_dir / "main_session.jsonl", session_path)

    sub_dir = project_dir / "session-abc123" / "subagents"
    sub_dir.mkdir(parents=True)
    (sub_dir / "agent-deadbeef.meta.json").write_text(
        json.dumps({"agentType": "Explore", "description": "test"})
    )
    # no .jsonl file for this agent

    s = load_session(session_path, "-home-user-test")
    assert len(s.agents) == 1
    assert s.agents[0].toks == Toks()


# ── find_latest ───────────────────────────────────────────────────────────────

def test_find_latest_returns_most_recent(tmp_path):
    p1 = tmp_path / "proj" / "old.jsonl"
    p2 = tmp_path / "proj" / "new.jsonl"
    p1.parent.mkdir(parents=True)
    p1.write_text("{}")
    p2.write_text("{}")

    import os, time
    os.utime(p1, (time.time() - 10, time.time() - 10))
    os.utime(p2, (time.time(), time.time()))

    result = find_latest(tmp_path)
    assert result == p2


def test_find_latest_ignores_subagent_dir(tmp_path):
    main = tmp_path / "proj" / "session.jsonl"
    sub = tmp_path / "proj" / "session" / "subagents" / "agent-x.jsonl"
    main.parent.mkdir(parents=True)
    sub.parent.mkdir(parents=True)
    main.write_text("{}")
    sub.write_text("{}")

    import os, time
    os.utime(sub, (time.time() + 5, time.time() + 5))

    result = find_latest(tmp_path)
    assert result == main


def test_find_latest_none_on_empty_dir(tmp_path):
    assert find_latest(tmp_path) is None
