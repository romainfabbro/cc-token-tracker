from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pytest

from cc_track.copilot_parser import (
    _parse_copilot_events,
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


# ── _parse_copilot_events ─────────────────────────────────────────────────────

def test_parse_session_id(copilot_events):
    sid, *_ = _parse_copilot_events(copilot_events)
    assert sid == "aabbccdd-1234-5678-abcd-000000000001"


def test_parse_project_from_repository(copilot_events):
    _, project, *_ = _parse_copilot_events(copilot_events)
    assert project == "my-project"


def test_parse_model_tokens_from_shutdown(copilot_events):
    _, _, models, *_ = _parse_copilot_events(copilot_events)
    assert "claude-sonnet-4.6" in models
    t = models["claude-sonnet-4.6"]
    assert t.inp == 5000
    assert t.out == 373
    assert t.cache_r == 12000
    assert t.cache_w == 3000


def test_parse_tools(copilot_events):
    _, _, _, tools, *_ = _parse_copilot_events(copilot_events)
    assert tools == {"bash": 1, "view": 1}


def test_parse_tools_counts_from_tool_requests_not_execution_events():
    """Tool counts come from toolRequests in assistant.message, not tool.execution_start."""
    events = [
        {"type": "session.start", "data": {"sessionId": "s1", "context": {"repository": "u/p"}}, "timestamp": "2026-01-01T00:00:00Z"},
        {"type": "assistant.message", "data": {"outputTokens": 10, "toolRequests": [{"name": "bash"}], "turnId": "0"}, "timestamp": "2026-01-01T00:00:01Z"},
        {"type": "tool.execution_start", "data": {"toolName": "bash", "turnId": "0"}, "timestamp": "2026-01-01T00:00:02Z"},
        {"type": "tool.execution_start", "data": {"toolName": "grep", "turnId": "0"}, "timestamp": "2026-01-01T00:00:03Z"},
        {"type": "session.shutdown", "data": {"modelMetrics": {"claude-sonnet-4.6": {"usage": {"inputTokens": 100, "outputTokens": 10, "cacheReadTokens": 0, "cacheWriteTokens": 0}}}}, "timestamp": "2026-01-01T00:01:00Z"},
    ]
    _, _, _, tools, *_ = _parse_copilot_events(events)
    assert tools == {"bash": 1}
    assert "grep" not in tools


def test_parse_turn_count(copilot_events):
    _, _, _, _, turn_count, *_ = _parse_copilot_events(copilot_events)
    assert turn_count == 2


def test_parse_turns_timeline(copilot_events):
    _, _, _, _, _, turns, *_ = _parse_copilot_events(copilot_events)
    assert len(turns) == 2
    assert turns[0].index == 1
    assert turns[0].cumulative_input == 223   # outputTokens from turn 0
    assert turns[1].index == 2
    assert turns[1].cumulative_input == 373   # 223 + 150


def test_parse_timestamps(copilot_events):
    *_, t_start, t_end = _parse_copilot_events(copilot_events)
    assert t_start is not None
    assert t_end is not None
    assert t_start < t_end
    assert t_start.year == 2026


# ── load_copilot_session ──────────────────────────────────────────────────────

def test_load_copilot_session_returns_session(tmp_path):
    src = FIXTURES_DIR / "copilot_session.jsonl"
    dest = tmp_path / "events.jsonl"
    dest.write_bytes(src.read_bytes())
    session = load_copilot_session(dest, "my-project")
    assert isinstance(session, Session)
    assert session.sid == "aabbccdd-1234-5678-abcd-000000000001"
    assert session.project == "my-project"


def test_load_copilot_session_total_tokens(tmp_path):
    src = FIXTURES_DIR / "copilot_session.jsonl"
    dest = tmp_path / "events.jsonl"
    dest.write_bytes(src.read_bytes())
    session = load_copilot_session(dest, "my-project")
    assert session.total == Toks(inp=5000, out=373, cache_w=3000, cache_r=12000)


def test_load_copilot_session_no_agents(tmp_path):
    src = FIXTURES_DIR / "copilot_session.jsonl"
    dest = tmp_path / "events.jsonl"
    dest.write_bytes(src.read_bytes())
    session = load_copilot_session(dest, "my-project")
    assert session.agents == []


def test_load_copilot_session_no_shutdown(tmp_path):
    """Session without shutdown event: only output tokens available."""
    src = FIXTURES_DIR / "copilot_session.jsonl"
    lines = src.read_text().strip().split("\n")
    # Drop the shutdown event (last line)
    no_shutdown = "\n".join(lines[:-1])
    dest = tmp_path / "events.jsonl"
    dest.write_text(no_shutdown, encoding="utf-8")
    session = load_copilot_session(dest, "my-project")
    # Should still load; total output tokens = 223 + 150 = 373
    assert session.total.out == 373
    assert session.total.inp == 0
    assert session.turn_count == 2


# ── find_latest_copilot ───────────────────────────────────────────────────────

def test_find_latest_copilot_returns_none_for_empty_dir(tmp_path):
    result = find_latest_copilot(base=tmp_path)
    assert result is None


def test_find_latest_copilot_returns_most_recent(tmp_path):
    for i, name in enumerate(("sess-aaa", "sess-bbb")):
        d = tmp_path / name
        d.mkdir()
        ef = d / "events.jsonl"
        ef.write_text('{"type":"session.start","data":{},"id":"x","timestamp":"2026-01-01T00:00:00Z"}\n')
        os.utime(ef, (1_000_000 + i, 1_000_000 + i))  # explicit distinct mtimes, filesystem-safe
    result = find_latest_copilot(base=tmp_path)
    assert result is not None
    assert result.parent.name == "sess-bbb"


# ── all_copilot_sessions ──────────────────────────────────────────────────────

def test_all_copilot_sessions_empty(tmp_path):
    result = all_copilot_sessions(base=tmp_path)
    assert result == []


def test_all_copilot_sessions_lists_sessions(tmp_path):
    src = FIXTURES_DIR / "copilot_session.jsonl"
    for name in ("sess-111", "sess-222"):
        d = tmp_path / name
        d.mkdir()
        (d / "events.jsonl").write_bytes(src.read_bytes())
    result = all_copilot_sessions(base=tmp_path)
    assert len(result) == 2
    paths = [p for p, _ in result]
    assert all(p.name == "events.jsonl" for p in paths)


def test_all_copilot_sessions_project_name(tmp_path):
    src = FIXTURES_DIR / "copilot_session.jsonl"
    d = tmp_path / "sess-111"
    d.mkdir()
    (d / "events.jsonl").write_bytes(src.read_bytes())
    result = all_copilot_sessions(base=tmp_path)
    assert len(result) == 1
    _, project = result[0]
    assert project == "my-project"
