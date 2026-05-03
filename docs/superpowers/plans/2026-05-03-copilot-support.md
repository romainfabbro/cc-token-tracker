# Copilot Support Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `--copilot` flag to all cc-track CLI commands to parse GitHub Copilot CLI session data from `~/.copilot/session-state/`, mapping it into the existing `Session` model so every feature (show, list, live, trends, report, live-report) works identically.

**Architecture:** A new `copilot_parser.py` reads Copilot `events.jsonl` files and maps event data to the existing `Session` dataclass. The CLI conditionally calls copilot_parser functions when `--copilot` is present. Zero changes to the display, analysis, history, or dashboard layers — they just receive a `Session` object as before.

**Tech Stack:** Python 3.11+, existing cc-track stack (typer, rich, plotly), no new dependencies.

---

## Key Data Source Facts

Copilot session files live at: `~/.copilot/session-state/<uuid>/events.jsonl`

Each file is JSONL. Relevant event types:

| Event type | Key fields used |
|---|---|
| `session.start` | `data.sessionId`, `data.startTime`, `data.context.repository`, `data.context.cwd` |
| `assistant.message` | `data.outputTokens`, `data.toolRequests[].name`, `data.turnId`, `timestamp` |
| `tool.execution_start` | `data.toolName` (used to count tool calls) |
| `session.shutdown` | `data.modelMetrics` (per-model inputTokens, outputTokens, cacheReadTokens, cacheWriteTokens), `data.currentModel` |

**Token strategy:**
- Per-model aggregates → from `session.shutdown.data.modelMetrics` (present in completed sessions)
- Per-turn output tokens → from `assistant.message.data.outputTokens` → used as `cumulative_input` proxy in `Turn` for the context-growth chart
- If no shutdown event (session still live) → use only output tokens collected per turn; input/cache = 0

**Model name format:** Copilot uses dots: `"claude-sonnet-4.6"` vs Claude Code's dashes: `"claude-sonnet-4-6"`. Both map to the same display name.

**Sub-agents:** Copilot has no subagent files → `session.agents` will always be `[]`.

---

## File Map

| Action | File | What changes |
|---|---|---|
| **Create** | `src/cc_track/copilot_parser.py` | New module — all Copilot file I/O and event parsing |
| **Create** | `tests/test_copilot_parser.py` | Tests for copilot_parser |
| **Create** | `tests/fixtures/copilot_session.jsonl` | Minimal representative fixture |
| **Modify** | `src/cc_track/models.py` | Add dot-format Copilot model names to `MODEL_SHORT` |
| **Modify** | `src/cc_track/cli.py` | Add `--copilot` flag to all subcommands; swap data source |
| **Modify** | `tests/test_cli.py` | Add `--copilot` flag smoke tests |

---

## Chunk 1: Copilot Parser

### Task 1: Create test fixture

**Files:**
- Create: `tests/fixtures/copilot_session.jsonl`

- [ ] **Step 1: Create the fixture file**

This represents a minimal completed Copilot session with 2 assistant turns using one model.

```jsonl
{"type":"session.start","data":{"sessionId":"aabbccdd-1234-5678-abcd-000000000001","startTime":"2026-05-03T10:00:00.000Z","context":{"cwd":"/home/user/my-project","gitRoot":"/home/user/my-project","branch":"main","repository":"user/my-project"}},"id":"e1","timestamp":"2026-05-03T10:00:00.100Z","parentId":null}
{"type":"assistant.message","data":{"messageId":"msg-1","content":"","toolRequests":[{"toolCallId":"call-1","name":"bash","type":"function"},{"toolCallId":"call-2","name":"view","type":"function"}],"interactionId":"inter-1","turnId":"0","outputTokens":223,"requestId":"req-1"},"id":"e2","timestamp":"2026-05-03T10:01:00.000Z","parentId":"e1"}
{"type":"tool.execution_start","data":{"toolCallId":"call-1","toolName":"bash","arguments":{},"turnId":"0"},"id":"e3","timestamp":"2026-05-03T10:01:01.000Z","parentId":"e2"}
{"type":"tool.execution_start","data":{"toolCallId":"call-2","toolName":"view","arguments":{},"turnId":"0"},"id":"e4","timestamp":"2026-05-03T10:01:02.000Z","parentId":"e2"}
{"type":"assistant.message","data":{"messageId":"msg-2","content":"Done.","toolRequests":[],"interactionId":"inter-2","turnId":"1","outputTokens":150,"requestId":"req-2"},"id":"e5","timestamp":"2026-05-03T10:02:00.000Z","parentId":"e4"}
{"type":"session.shutdown","data":{"shutdownType":"routine","totalPremiumRequests":1,"totalApiDurationMs":60000,"sessionStartTime":1746266400000,"codeChanges":{"linesAdded":5,"linesRemoved":0,"filesModified":[]},"modelMetrics":{"claude-sonnet-4.6":{"requests":{"count":2,"cost":1},"usage":{"inputTokens":5000,"outputTokens":373,"cacheReadTokens":12000,"cacheWriteTokens":3000,"reasoningTokens":0}}},"currentModel":"claude-sonnet-4.6","currentTokens":8000,"systemTokens":2000,"conversationTokens":3000,"toolDefinitionsTokens":2000},"id":"e6","timestamp":"2026-05-03T10:03:00.000Z","parentId":"e5"}
```

- [ ] **Step 2: Verify fixture is valid JSONL**

```bash
python3 -c "
import json
from pathlib import Path
lines = Path('tests/fixtures/copilot_session.jsonl').read_text().strip().split('\n')
for i, line in enumerate(lines, 1):
    obj = json.loads(line)
    print(f'Line {i}: type={obj[\"type\"]}')
print('All lines valid')
"
```
Expected: 6 lines printed, all valid.

---

### Task 2: Write failing tests for copilot_parser

**Files:**
- Create: `tests/test_copilot_parser.py`
- Read: `tests/conftest.py` (to follow fixture patterns)

- [ ] **Step 1: Write the test file**

```python
from __future__ import annotations

import json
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
    # execution_start has an extra tool ("grep") that is NOT in toolRequests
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
    import os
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
```

- [ ] **Step 2: Run tests to confirm they all fail (module missing)**

```bash
uv run pytest tests/test_copilot_parser.py -v 2>&1 | head -20
```
Expected: `ModuleNotFoundError: No module named 'cc_track.copilot_parser'`

---

### Task 3: Implement copilot_parser.py

**Files:**
- Create: `src/cc_track/copilot_parser.py`

- [ ] **Step 1: Write the implementation**

```python
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from cc_track.models import Session, Toks, Turn

COPILOT_DIR = Path.home() / ".copilot" / "session-state"


def _read_jsonl(path: Path) -> list[dict]:
    rows: list[dict] = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                stripped = line.strip()
                if stripped:
                    try:
                        rows.append(json.loads(stripped))
                    except json.JSONDecodeError:
                        pass
    except (OSError, PermissionError):
        pass
    return rows


def _parse_copilot_events(
    events: list[dict],
) -> tuple[
    str,               # session_id
    str,               # project
    dict[str, Toks],   # models
    dict[str, int],    # tools
    int,               # turn_count
    list[Turn],        # turns_timeline
    Optional[datetime],  # t_start
    Optional[datetime],  # t_end
]:
    session_id = ""
    project = ""
    models: dict[str, Toks] = {}
    tools: dict[str, int] = {}
    turns: list[Turn] = []
    turn_count = 0
    cumulative_output = 0
    t_start: Optional[datetime] = None
    t_end: Optional[datetime] = None
    shutdown_models: Optional[dict] = None

    for event in events:
        ts = event.get("timestamp")
        if ts:
            try:
                t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                if t_start is None or t < t_start:
                    t_start = t
                if t_end is None or t > t_end:
                    t_end = t
            except ValueError:
                pass

        etype = event.get("type", "")
        data = event.get("data", {})

        if etype == "session.start":
            session_id = data.get("sessionId", "")
            ctx = data.get("context", {})
            repo = ctx.get("repository", "")
            if repo and "/" in repo:
                project = repo.split("/", 1)[1]
            elif repo:
                project = repo
            else:
                project = Path(ctx.get("cwd", "")).name or "unknown"

        elif etype == "assistant.message":
            out_tokens = data.get("outputTokens", 0)
            turn_count += 1
            cumulative_output += out_tokens
            turns.append(Turn(index=turn_count, cumulative_input=cumulative_output))
            # Count tool invocations from toolRequests
            for req in data.get("toolRequests", []):
                name = req.get("name", "unknown")
                tools[name] = tools.get(name, 0) + 1

        elif etype == "session.shutdown":
            shutdown_models = data.get("modelMetrics", {})

    # Build models from shutdown metrics (full token breakdown)
    if shutdown_models:
        for model_name, metrics in shutdown_models.items():
            usage = metrics.get("usage", {})
            models[model_name] = Toks(
                inp=usage.get("inputTokens", 0),
                out=usage.get("outputTokens", 0),
                cache_w=usage.get("cacheWriteTokens", 0),
                cache_r=usage.get("cacheReadTokens", 0),
            )
    else:
        # No shutdown: build from per-turn output only
        # Collect output per model from turns (model unknown without shutdown)
        # Use a single "__copilot__" model bucket with only output tokens
        total_out = sum(t.cumulative_input - (turns[i - 1].cumulative_input if i > 0 else 0)
                        for i, t in enumerate(turns))
        if total_out:
            models["__copilot__"] = Toks(out=total_out)

    return session_id, project, models, tools, turn_count, turns, t_start, t_end


def load_copilot_session(path: Path, project: str) -> Session:
    events = _read_jsonl(path)
    sid, detected_project, models, tools, turn_count, turns, t_start, t_end = (
        _parse_copilot_events(events)
    )

    session = Session(
        sid=sid or path.parent.name,
        project=project,
        models=models,
        tools=tools,
        turn_count=turn_count,
        turns_timeline=turns,
        t_start=t_start,
        t_end=t_end,
    )
    for t in models.values():
        session.total += t

    return session


def _project_from_events_file(path: Path) -> str:
    """Fast: read only the first valid line to extract project name."""
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    obj = json.loads(stripped)
                    if obj.get("type") == "session.start":
                        ctx = obj.get("data", {}).get("context", {})
                        repo = ctx.get("repository", "")
                        if repo and "/" in repo:
                            return repo.split("/", 1)[1]
                        if repo:
                            return repo
                        return Path(ctx.get("cwd", "")).name or path.parent.name
                except json.JSONDecodeError:
                    continue
    except (OSError, PermissionError):
        pass
    return path.parent.name


def find_latest_copilot(base: Optional[Path] = None) -> Optional[Path]:
    search = base or COPILOT_DIR
    if not search.exists():
        return None
    candidates = [
        d / "events.jsonl"
        for d in search.iterdir()
        if d.is_dir() and (d / "events.jsonl").is_file()
    ]
    return max(candidates, key=lambda f: f.stat().st_mtime) if candidates else None


def all_copilot_sessions(base: Optional[Path] = None) -> list[tuple[Path, str]]:
    search = base or COPILOT_DIR
    if not search.exists():
        return []
    result: list[tuple[Path, str]] = []
    for d in search.iterdir():
        if d.is_dir():
            ef = d / "events.jsonl"
            if ef.is_file():
                project = _project_from_events_file(ef)
                result.append((ef, project))
    result.sort(key=lambda x: x[0].stat().st_mtime, reverse=True)
    return result
```

- [ ] **Step 2: Refactor the no-shutdown output calculation for clarity**

The Step 1 implementation is correct but uses a one-liner that is hard to follow. Replace with the clearer explicit loop version (same logic, easier to read):

```python
    else:
        # No shutdown: reconstruct total output from cumulative Turn values
        if turns:
            prev = 0
            total_out = 0
            for turn in turns:
                total_out += turn.cumulative_input - prev
                prev = turn.cumulative_input
            if total_out:
                models["__copilot__"] = Toks(out=total_out)
```

- [ ] **Step 3: Run the tests**

```bash
uv run pytest tests/test_copilot_parser.py -v
```
Expected: all tests pass.

- [ ] **Step 4: Run full test suite to check for regressions**

```bash
uv run pytest -v 2>&1 | tail -20
```
Expected: all existing tests still pass.

- [ ] **Step 5: Lint**

```bash
uv run ruff check src/cc_track/copilot_parser.py tests/test_copilot_parser.py
```
Expected: no errors.

- [ ] **Step 6: Commit**

```bash
git add src/cc_track/copilot_parser.py tests/test_copilot_parser.py tests/fixtures/copilot_session.jsonl
git commit -m "feat: add copilot_parser module with full test coverage

Reads ~/.copilot/session-state/<uuid>/events.jsonl and maps
Copilot CLI session events to the existing Session model.

- _parse_copilot_events: extracts models, tools, turns, timestamps
- load_copilot_session: assembles a Session object
- find_latest_copilot / all_copilot_sessions: discovery helpers
- Graceful degraded mode when session.shutdown is absent

Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

---

## Chunk 2: Model Names + CLI Wiring

### Task 4: Add Copilot model names to MODEL_SHORT

**Files:**
- Modify: `src/cc_track/models.py` (MODEL_SHORT dict, lines 8–16)

Copilot uses dot-format model names (e.g., `"claude-sonnet-4.6"`). These need to map to the same short labels as the dash-format names used by Claude Code.

- [ ] **Step 1: Write the failing test**

In `tests/test_models.py`, add to the existing `short_model` tests:

```python
def test_short_model_copilot_dot_format():
    assert short_model("claude-sonnet-4.6") == "Sonnet 4.6"
    assert short_model("claude-haiku-4.5") == "Haiku 4.5"
    assert short_model("claude-opus-4.7") == "Opus 4.7"
```

- [ ] **Step 2: Run test to confirm it fails**

```bash
uv run pytest tests/test_models.py::test_short_model_copilot_dot_format -v
```
Expected: FAIL — model names not yet in dict.

- [ ] **Step 3: Add dot-format names to MODEL_SHORT in models.py**

```python
MODEL_SHORT: dict[str, str] = {
    # Claude Code dash-format names
    "claude-opus-4-7": "Opus 4.7",
    "claude-sonnet-4-6": "Sonnet 4.6",
    "claude-haiku-4-5-20251001": "Haiku 4.5",
    "claude-haiku-4-5": "Haiku 4.5",
    "claude-sonnet-3-5-20241022": "Sonnet 3.5",
    "claude-sonnet-3-5": "Sonnet 3.5",
    "claude-opus-3": "Opus 3",
    # Copilot dot-format names
    "claude-sonnet-4.6": "Sonnet 4.6",
    "claude-haiku-4.5": "Haiku 4.5",
    "claude-opus-4.7": "Opus 4.7",
    "claude-opus-4.5": "Opus 4.5",
    "claude-sonnet-4.5": "Sonnet 4.5",
}
```

- [ ] **Step 4: Run test to confirm it passes**

```bash
uv run pytest tests/test_models.py -v
```
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/cc_track/models.py tests/test_models.py
git commit -m "feat: add Copilot dot-format model names to MODEL_SHORT

Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

---

### Task 5: Add --copilot flag to CLI

**Files:**
- Modify: `src/cc_track/cli.py`
- Modify: `tests/test_cli.py`

- [ ] **Step 1: Write failing CLI tests**

First, read `tests/test_cli.py` to find how `cli_runner` and `app` are imported — follow the exact same import pattern in the new tests.

Add to `tests/test_cli.py`:

```python
from unittest.mock import patch
from cc_track.models import Session, Toks
from pathlib import Path


def _make_mock_session() -> Session:
    return Session(
        sid="aabbccdd-1234",
        project="my-project",
        models={"claude-sonnet-4.6": Toks(inp=5000, out=373, cache_w=3000, cache_r=12000)},
        tools={"bash": 1},
        turn_count=2,
    )


# ── show --copilot ────────────────────────────────────────────────────────────

def test_show_copilot_flag(cli_runner):
    mock_session = _make_mock_session()
    with (
        patch("cc_track.cli.find_latest_copilot", return_value=Path("/fake/events.jsonl")),
        patch("cc_track.cli._project_from_events_file", return_value="my-project"),
        patch("cc_track.cli.load_copilot_session", return_value=mock_session),
        patch("cc_track.cli.load_history", return_value=[]),
        patch("cc_track.cli.print_session"),
        patch("cc_track.cli.session_already_saved", return_value=True),
    ):
        result = cli_runner.invoke(app, ["show", "--copilot"])
        assert result.exit_code == 0


def test_show_copilot_no_sessions(cli_runner):
    with patch("cc_track.cli.find_latest_copilot", return_value=None):
        result = cli_runner.invoke(app, ["show", "--copilot"])
        assert result.exit_code != 0


# ── list --copilot ────────────────────────────────────────────────────────────

def test_list_copilot_flag(cli_runner):
    with patch("cc_track.cli.all_copilot_sessions", return_value=[]):
        result = cli_runner.invoke(app, ["list", "--copilot"])
        assert result.exit_code == 0


# ── live --copilot ────────────────────────────────────────────────────────────

def test_live_copilot_no_sessions(cli_runner):
    with patch("cc_track.cli.find_latest_copilot", return_value=None):
        result = cli_runner.invoke(app, ["live", "--copilot"])
        assert result.exit_code != 0


# ── report --copilot ──────────────────────────────────────────────────────────

def test_report_copilot_flag(cli_runner):
    mock_session = _make_mock_session()
    with (
        patch("cc_track.cli.find_latest_copilot", return_value=Path("/fake/events.jsonl")),
        patch("cc_track.cli._project_from_events_file", return_value="my-project"),
        patch("cc_track.cli.load_copilot_session", return_value=mock_session),
        patch("cc_track.cli._backfill_history"),
        patch("cc_track.cli.load_history", return_value=[]),
        patch("cc_track.cli.build_report", return_value=Path("/fake/report.html")),
    ):
        result = cli_runner.invoke(app, ["report", "--copilot", "--no-open"])
        assert result.exit_code == 0


def test_report_copilot_no_sessions(cli_runner):
    with patch("cc_track.cli.find_latest_copilot", return_value=None):
        result = cli_runner.invoke(app, ["report", "--copilot"])
        assert result.exit_code != 0


# ── live-report --copilot ─────────────────────────────────────────────────────

def test_live_report_copilot_no_sessions(cli_runner):
    with patch("cc_track.cli.find_latest_copilot", return_value=None):
        result = cli_runner.invoke(app, ["live-report", "--copilot"])
        assert result.exit_code != 0


# ── trends --copilot ──────────────────────────────────────────────────────────

def test_trends_copilot_flag(cli_runner):
    with patch("cc_track.cli.load_history", return_value=[]):
        result = cli_runner.invoke(app, ["trends", "--copilot"])
        assert result.exit_code == 0


# ── default subcommand with --copilot flag ────────────────────────────────────

def test_copilot_flag_does_not_break_list_subcommand(cli_runner):
    """cc-track --copilot list must route to list, not show."""
    with patch("cc_track.cli.all_copilot_sessions", return_value=[]) as mock_all:
        result = cli_runner.invoke(app, ["--copilot", "list"])
        # Typer sees 'list' subcommand — this must work; if it errors the routing is broken
        assert result.exit_code == 0
        mock_all.assert_called_once()
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
uv run pytest tests/test_cli.py::test_show_copilot_flag tests/test_cli.py::test_list_copilot_flag -v
```
Expected: FAIL — `--copilot` option not yet defined.

- [ ] **Step 3: Add imports to cli.py**

At the top of `cli.py`, after the existing parser imports, add a single consolidated block:

```python
from cc_track.copilot_parser import (
    _project_from_events_file,
    all_copilot_sessions,
    find_latest_copilot,
    load_copilot_session,
)
```

- [ ] **Step 4: Add --copilot to cmd_show**

Replace the `cmd_show` signature:

```python
CopilotFlag = Annotated[bool, typer.Option("--copilot", help="Use GitHub Copilot CLI sessions")]

@app.command(name="show")
def cmd_show(
    session_id: Annotated[
        Optional[str],
        typer.Option("--session", "-s", help="Session ID prefix to analyse"),
    ] = None,
    no_rich: NoRich = False,
    copilot: CopilotFlag = False,
) -> None:
    """Show token metrics for the latest (or specified) session."""
    use_rich = not no_rich

    if copilot:
        if session_id:
            matches = [
                (p, proj) for p, proj in all_copilot_sessions()
                if p.parent.name.startswith(session_id)
            ]
            if not matches:
                typer.echo(f"Copilot session not found: {session_id}", err=True)
                raise typer.Exit(1)
            path, proj = matches[0]
        else:
            path = find_latest_copilot()
            if path is None:
                typer.echo("No Copilot sessions found in ~/.copilot/session-state/", err=True)
                raise typer.Exit(1)
            proj = _project_from_events_file(path)  # use fast reader
        session = load_copilot_session(path, proj)
    else:
        # existing Claude Code path (unchanged)
        if session_id:
            matches = [(p, proj) for p, proj in all_sessions() if p.stem.startswith(session_id)]
            if not matches:
                typer.echo(f"Session not found: {session_id}", err=True)
                raise typer.Exit(1)
            path, proj = matches[0]
        else:
            path = find_latest()
            if path is None:
                typer.echo("No sessions found in ~/.claude/projects/", err=True)
                raise typer.Exit(1)
            proj = path.parent.name
        session = load_session(path, proj)

    history = load_history()
    print_session(session, history, use_rich=use_rich)

    if not session_already_saved(session.sid):
        score, grade = score_session(session)
        session_type = classify_session(session.tools)
        sub_total = session.agents_total().total
        sub_pct = sub_total / max(session.total.total, 1)
        summary = SessionSummary(
            sid=session.sid,
            date=session.t_start.strftime("%Y-%m-%d") if session.t_start else "unknown",
            project=session.display_project(),
            score=score,
            grade=grade,
            session_type=session_type,
            total_tokens=session.total.total,
            cache_rate=session.total.hit_rate(),
            sub_agent_pct=sub_pct,
            turn_count=session.turn_count,
            duration_seconds=session.duration_seconds(),
        )
        save_summary(summary)
```

> **Note:** `_project_from_events_file` is imported in the consolidated import block added in Step 3.

- [ ] **Step 5: Add --copilot to cmd_list**

```python
@app.command(name="list")
def cmd_list(
    no_rich: NoRich = False,
    copilot: CopilotFlag = False,
) -> None:
    """List recent sessions."""
    if copilot:
        sessions = all_copilot_sessions()
    else:
        sessions = all_sessions()
    print_session_list(sessions, use_rich=not no_rich)
```

- [ ] **Step 6: Add --copilot to cmd_live**

Replace the entire `cmd_live` function body. The `_load` / `_find_latest` closures abstract the data source so both loop branches (Rich + plain-text) use them without duplication:

```python
@app.command(name="live")
def cmd_live(
    no_rich: NoRich = False,
    copilot: CopilotFlag = False,
) -> None:
    """Live dashboard — auto-refreshes every 3 seconds. Press Ctrl+C to exit."""
    use_rich = not no_rich

    if copilot:
        watched = find_latest_copilot()
        if watched is None:
            typer.echo("No Copilot sessions found in ~/.copilot/session-state/", err=True)
            raise typer.Exit(1)
        proj = _project_from_events_file(watched)
        _load = load_copilot_session
        _find_latest = find_latest_copilot
    else:
        watched = find_latest()
        if watched is None:
            typer.echo("No sessions found in ~/.claude/projects/", err=True)
            raise typer.Exit(1)
        proj = watched.parent.name
        _load = load_session
        _find_latest = find_latest

    last_mtime = 0.0

    try:
        from rich.console import Console, Group  # noqa: F401
        from rich.live import Live  # noqa: F401

        _rich_ok = use_rich
    except ImportError:
        _rich_ok = False

    if _rich_ok:
        import os

        from rich.console import Console, Group
        from rich.live import Live

        console = Console()
        console.print("[dim]Watching session… Ctrl+C to exit[/]")

        with Live(console=console, refresh_per_second=0.5, screen=False) as live:
            while True:
                try:
                    new_latest = _find_latest()
                    if new_latest and new_latest != watched:
                        watched = new_latest
                        proj = (
                            _project_from_events_file(watched)
                            if copilot
                            else watched.parent.name
                        )
                        last_mtime = 0.0

                    mtime = watched.stat().st_mtime
                    if mtime != last_mtime:
                        last_mtime = mtime
                        session = _load(watched, proj)
                        renderables = build_live_renderables(session)
                        if renderables:
                            live.update(Group(*renderables))

                    time.sleep(3)
                except KeyboardInterrupt:
                    break
    else:
        import os

        print("Watching session… Ctrl+C to exit")
        while True:
            try:
                new_latest = _find_latest()
                if new_latest and new_latest != watched:
                    watched = new_latest
                    proj = (
                        _project_from_events_file(watched)
                        if copilot
                        else watched.parent.name
                    )
                    last_mtime = 0.0

                mtime = watched.stat().st_mtime
                if mtime != last_mtime:
                    last_mtime = mtime
                    os.system("clear")
                    session = _load(watched, proj)
                    print_session(session, load_history(), use_rich=False)
                    print("(Refreshing every 3s — Ctrl+C to exit)")

                time.sleep(3)
            except KeyboardInterrupt:
                break
```

- [ ] **Step 7: Add --copilot to cmd_report, and fix _backfill_history**

`_backfill_history()` is hardcoded to iterate Claude Code sessions. It must be updated to iterate Copilot sessions when `copilot=True`. Replace the existing `_backfill_history` helper AND the full `cmd_report`:

```python
def _backfill_history(copilot: bool = False) -> None:
    sources = all_copilot_sessions() if copilot else all_sessions()
    _loader = load_copilot_session if copilot else load_session
    for path, proj in sources:
        try:
            session = _loader(path, proj)
            if not session_already_saved(session.sid):
                bscore, bgrade = score_session(session)
                btype = classify_session(session.tools)
                bsub = session.agents_total().total / max(session.total.total, 1)
                save_summary(SessionSummary(
                    sid=session.sid,
                    date=session.t_start.strftime("%Y-%m-%d") if session.t_start else "unknown",
                    project=session.display_project(),
                    score=bscore,
                    grade=bgrade,
                    session_type=btype,
                    total_tokens=session.total.total,
                    cache_rate=session.total.hit_rate(),
                    sub_agent_pct=bsub,
                    turn_count=session.turn_count,
                    duration_seconds=session.duration_seconds(),
                ))
        except Exception:
            pass


@app.command(name="report")
def cmd_report(
    session_id: Annotated[
        Optional[str],
        typer.Option("--session", "-s", help="Session ID prefix to analyse"),
    ] = None,
    no_open: Annotated[
        bool, typer.Option("--no-open", help="Generate report without opening browser")
    ] = False,
    copilot: CopilotFlag = False,
) -> None:
    """Generate an HTML dashboard and open it in the browser."""
    if copilot:
        if session_id:
            matches = [
                (p, proj) for p, proj in all_copilot_sessions()
                if p.parent.name.startswith(session_id)
            ]
            if not matches:
                typer.echo(f"Copilot session not found: {session_id}", err=True)
                raise typer.Exit(1)
            path, proj = matches[0]
        else:
            path = find_latest_copilot()
            if path is None:
                typer.echo("No Copilot sessions found in ~/.copilot/session-state/", err=True)
                raise typer.Exit(1)
            proj = _project_from_events_file(path)
        session = load_copilot_session(path, proj)
    else:
        if session_id:
            matches = [(p, proj) for p, proj in all_sessions() if p.stem.startswith(session_id)]
            if not matches:
                typer.echo(f"Session not found: {session_id}", err=True)
                raise typer.Exit(1)
            path, proj = matches[0]
        else:
            path = find_latest()
            if path is None:
                typer.echo("No sessions found in ~/.claude/projects/", err=True)
                raise typer.Exit(1)
            proj = path.parent.name
        session = load_session(path, proj)

    _backfill_history(copilot=copilot)
    history = load_history()
    output_path = build_report(session, history)
    typer.echo(f"Report saved to: {output_path}")
    if not no_open:
        import webbrowser
        webbrowser.open(output_path.as_uri())
```

- [ ] **Step 8: Add --copilot to cmd_live_report**

```python
@app.command(name="live-report")
def cmd_live_report(
    session_id: Annotated[
        Optional[str],
        typer.Option("--session", "-s", help="Session ID prefix to watch"),
    ] = None,
    no_open: Annotated[
        bool, typer.Option("--no-open", help="Start server without opening browser")
    ] = False,
    interval: Annotated[
        float, typer.Option("--interval", help="Refresh interval in seconds")
    ] = 3.0,
    copilot: CopilotFlag = False,
) -> None:
    """Live browser dashboard — auto-refreshes as the session grows. Ctrl+C to stop."""
    import json
    import shutil
    import tempfile
    import webbrowser

    if copilot:
        if session_id:
            matches = [
                (p, proj) for p, proj in all_copilot_sessions()
                if p.parent.name.startswith(session_id)
            ]
            if not matches:
                typer.echo(f"Copilot session not found: {session_id}", err=True)
                raise typer.Exit(1)
            path, proj = matches[0]
        else:
            path = find_latest_copilot()
            if path is None:
                typer.echo("No Copilot sessions found in ~/.copilot/session-state/", err=True)
                raise typer.Exit(1)
            proj = _project_from_events_file(path)
        session = load_copilot_session(path, proj)
    else:
        if session_id:
            matches = [(p, proj) for p, proj in all_sessions() if p.stem.startswith(session_id)]
            if not matches:
                typer.echo(f"Session not found: {session_id}", err=True)
                raise typer.Exit(1)
            path, proj = matches[0]
        else:
            path = find_latest()
            if path is None:
                typer.echo("No sessions found in ~/.claude/projects/", err=True)
                raise typer.Exit(1)
            proj = path.parent.name
        session = load_session(path, proj)

    # rest of live-report body unchanged — uses `path`, `session`, `proj`
    serve_dir = Path(tempfile.mkdtemp(prefix="cc-track-live-"))
    try:
        interval_ms = max(1000, int(interval * 1000))
        (serve_dir / "data.json").write_text(
            json.dumps(build_live_data(session)), encoding="utf-8"
        )
        (serve_dir / "index.html").write_text(
            build_live_html(session, interval_ms), encoding="utf-8"
        )
        srv, port = start_live_server(serve_dir)
        url = f"http://localhost:{port}"
        typer.echo(f"Live dashboard at {url}")
        typer.echo("Press Ctrl+C to stop.")
        if not no_open:
            webbrowser.open(url)
        run_live_loop(path, serve_dir, srv, interval=interval)
        typer.echo("Stopped.")
    finally:
        import shutil
        shutil.rmtree(serve_dir, ignore_errors=True)
```

- [ ] **Step 9: Add --copilot to cmd_trends (pass-through; history is shared)**

```python
@app.command(name="trends")
def cmd_trends(
    no_rich: NoRich = False,
    copilot: CopilotFlag = False,  # accepted but ignored — trends use shared history
) -> None:
    """Show efficiency trends and patterns across recent sessions."""
    history = load_history()
    print_trends(history, use_rich=not no_rich)
```

- [ ] **Step 10: Update the default-command detection in main()**

The current check would transform `cc-track --copilot list` into `cc-track show --copilot list` (typer error). Fix: only insert `"show"` when no known subcommand appears anywhere in argv:

```python
def main() -> None:
    _subcommands = {"show", "list", "live", "live-report", "report", "trends"}
    has_subcommand = any(arg in _subcommands for arg in sys.argv[1:])
    if not has_subcommand:
        sys.argv.insert(1, "show")
    app()
```

This correctly handles:
- `cc-track` → `show`
- `cc-track --copilot` → `show --copilot`
- `cc-track --copilot list` → unchanged (list subcommand found)
- `cc-track --help` → unchanged (typer handles it)

- [ ] **Step 11: Run tests**

```bash
uv run pytest tests/test_cli.py -v
```
Expected: all new and existing tests pass.

- [ ] **Step 12: Run full test suite**

```bash
uv run pytest -v 2>&1 | tail -20
```
Expected: all tests pass.

- [ ] **Step 13: Lint**

```bash
uv run ruff check src/cc_track/cli.py tests/test_cli.py
uv run ruff check --fix src/cc_track/cli.py tests/test_cli.py
```
Expected: no errors after fix.

- [ ] **Step 14: Smoke test against real Copilot data**

```bash
uv run cc-track show --copilot --no-rich
uv run cc-track list --copilot --no-rich
uv run cc-track trends --no-rich
```
Expected: shows session info for the most recent Copilot session, lists available sessions, shows trends.

- [ ] **Step 15: Commit**

```bash
git add src/cc_track/cli.py tests/test_cli.py
git commit -m "feat: add --copilot flag to all CLI commands

All subcommands now accept --copilot to read from
~/.copilot/session-state/ instead of ~/.claude/projects/.
Same analysis, display, history and dashboard pipeline runs
for both data sources.

Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
```

---

## Final verification

- [ ] **Run the full test suite one last time**

```bash
uv run pytest -v
```
Expected: all tests pass (175+ tests).

- [ ] **Check help text**

```bash
uv run cc-track --help
uv run cc-track show --help
uv run cc-track list --help
```
Expected: `--copilot` flag visible in each command's help.
