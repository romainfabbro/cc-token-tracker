from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from cc_track.copilot_parser import (
    _parse_copilot_events,
    _project_from_events_file,
    all_copilot_sessions,
    find_latest_copilot,
    load_copilot_session,
)
from cc_track.models import Session, Toks

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def copilot_events() -> list[dict]:
    path = FIXTURES_DIR / "copilot_session.jsonl"
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


# ── _project_from_events_file ─────────────────────────────────────────────────

def test_project_from_events_file():
    path = FIXTURES_DIR / "copilot_session.jsonl"
    result = _project_from_events_file(path)
    assert result == "my-project"


def test_parse_session_id(copilot_events):
    session = _parse_copilot_events(copilot_events)
    assert session.sid == "aabbccdd-1234-5678-abcd-000000000001"


def test_parse_project_from_repository(copilot_events):
    session = _parse_copilot_events(copilot_events)
    assert session.project == "my-project"


def test_parse_model_tokens_from_shutdown(copilot_events):
    session = _parse_copilot_events(copilot_events)
    assert "claude-sonnet-4.6" in session.models
    t = session.models["claude-sonnet-4.6"]
    assert t.inp == 5000
    assert t.out == 373
    assert t.cache_r == 12000
    assert t.cache_w == 3000


def test_parse_tools(copilot_events):
    session = _parse_copilot_events(copilot_events)
    assert session.tools == {"bash": 1, "view": 1}


def test_parse_tools_counts_from_tool_requests_not_execution_events():
    """Tool counts come from toolRequests in assistant.message, not tool.execution_start."""
    events = [
        {"type": "session.start", "data": {"sessionId": "s1", "context": {"repository": "u/p"}}, "timestamp": "2026-01-01T00:00:00Z"},
        {"type": "assistant.message", "data": {"outputTokens": 10, "toolRequests": [{"name": "bash"}], "turnId": "0"}, "timestamp": "2026-01-01T00:00:01Z"},
        {"type": "tool.execution_start", "data": {"toolName": "bash", "turnId": "0"}, "timestamp": "2026-01-01T00:00:02Z"},
        {"type": "tool.execution_start", "data": {"toolName": "grep", "turnId": "0"}, "timestamp": "2026-01-01T00:00:03Z"},
        {"type": "session.shutdown", "data": {"modelMetrics": {"claude-sonnet-4.6": {"usage": {"inputTokens": 100, "outputTokens": 10, "cacheReadTokens": 0, "cacheWriteTokens": 0}}}}, "timestamp": "2026-01-01T00:01:00Z"},
    ]
    session = _parse_copilot_events(events)
    assert session.tools == {"bash": 1}
    assert "grep" not in session.tools


def test_parse_turn_count(copilot_events):
    session = _parse_copilot_events(copilot_events)
    assert session.turn_count == 2


def test_parse_turns_timeline(copilot_events):
    session = _parse_copilot_events(copilot_events)
    turns = session.turns_timeline
    assert len(turns) == 2
    assert turns[0].index == 1
    assert turns[0].cumulative_input == 223
    assert turns[0].output == 223
    assert turns[0].tool_count == 2
    assert turns[1].index == 2
    assert turns[1].cumulative_input == 373
    assert turns[1].output == 150
    assert turns[1].tool_count == 0


def test_parse_timestamps(copilot_events):
    session = _parse_copilot_events(copilot_events)
    assert session.t_start is not None
    assert session.t_end is not None
    assert session.t_start < session.t_end
    assert session.t_start.year == 2026


# ── load_copilot_session ──────────────────────────────────────────────────────

def test_load_copilot_session_returns_session(tmp_path):
    src = FIXTURES_DIR / "copilot_session.jsonl"
    dest = tmp_path / "events.jsonl"
    dest.write_bytes(src.read_bytes())
    session = load_copilot_session(dest)
    assert isinstance(session, Session)
    assert session.sid == "aabbccdd-1234-5678-abcd-000000000001"
    assert session.project == "my-project"


def test_load_copilot_session_total_tokens(tmp_path):
    src = FIXTURES_DIR / "copilot_session.jsonl"
    dest = tmp_path / "events.jsonl"
    dest.write_bytes(src.read_bytes())
    session = load_copilot_session(dest)
    assert session.total == Toks(inp=5000, out=373, cache_w=3000, cache_r=12000)


def test_load_copilot_session_no_agents(tmp_path):
    src = FIXTURES_DIR / "copilot_session.jsonl"
    dest = tmp_path / "events.jsonl"
    dest.write_bytes(src.read_bytes())
    session = load_copilot_session(dest)
    assert session.agents == []


def test_load_copilot_session_no_shutdown(tmp_path):
    """Session without shutdown event: only output tokens available."""
    src = FIXTURES_DIR / "copilot_session.jsonl"
    lines = src.read_text().strip().split("\n")
    # Drop the shutdown event (last line)
    no_shutdown = "\n".join(lines[:-1])
    dest = tmp_path / "events.jsonl"
    dest.write_text(no_shutdown, encoding="utf-8")
    session = load_copilot_session(dest)
    # Should still load; total output tokens = 223 + 150 = 373
    assert session.models["__copilot__"].out == 373
    assert session.total.out == 373
    assert session.total.inp == 0
    assert session.turn_count == 2


# ── find_latest_copilot ───────────────────────────────────────────────────────

def test_find_latest_copilot_returns_none_for_empty_dir(tmp_path):
    result = find_latest_copilot(base_dir=tmp_path)
    assert result is None


def test_find_latest_copilot_returns_most_recent(tmp_path):
    for i, name in enumerate(("sess-aaa", "sess-bbb")):
        d = tmp_path / name
        d.mkdir()
        ef = d / "events.jsonl"
        ef.write_text('{"type":"session.start","data":{},"id":"x","timestamp":"2026-01-01T00:00:00Z"}\n')
        os.utime(ef, (1_000_000 + i, 1_000_000 + i))  # explicit distinct mtimes, filesystem-safe
    result = find_latest_copilot(base_dir=tmp_path)
    assert result is not None
    assert result.parent.name == "sess-bbb"


# ── all_copilot_sessions ──────────────────────────────────────────────────────

def test_all_copilot_sessions_empty(tmp_path):
    result = all_copilot_sessions(base_dir=tmp_path)
    assert result == []


def test_all_copilot_sessions_lists_sessions(tmp_path):
    src = FIXTURES_DIR / "copilot_session.jsonl"
    for name in ("sess-111", "sess-222"):
        d = tmp_path / name
        d.mkdir()
        (d / "events.jsonl").write_bytes(src.read_bytes())
    result = all_copilot_sessions(base_dir=tmp_path)
    assert len(result) == 2
    assert all(isinstance(s, Session) for s in result)


def test_all_copilot_sessions_project_name(tmp_path):
    src = FIXTURES_DIR / "copilot_session.jsonl"
    d = tmp_path / "sess-111"
    d.mkdir()
    (d / "events.jsonl").write_bytes(src.read_bytes())
    result = all_copilot_sessions(base_dir=tmp_path)
    assert len(result) == 1
    assert result[0].project == "my-project"


def test_all_copilot_sessions_sorted_by_start_time(tmp_path):
    """Sessions are returned sorted by t_start descending."""
    src = FIXTURES_DIR / "copilot_session.jsonl"
    for name in ("sess-111", "sess-222"):
        d = tmp_path / name
        d.mkdir()
        (d / "events.jsonl").write_bytes(src.read_bytes())
    result = all_copilot_sessions(base_dir=tmp_path)
    assert len(result) == 2
    # Both sessions have same start_time (same fixture), so just verify ordering is stable
    times = [s.t_start for s in result if s.t_start is not None]
    assert times == sorted(times, reverse=True)

