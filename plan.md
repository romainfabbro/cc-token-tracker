# cc-track — Implementation Plan

Each task ends with a `pytest` green-light gate before the next task starts.  
Reference: `spec.md` for all schemas, formulas, and format details.

---

## Task 0 — Project scaffold

**Goal:** Runnable project skeleton; `uv sync`, `ruff check`, `pytest` all succeed on empty test suite.

**Files to create:**
```
tools/token-tracker/
├── pyproject.toml
└── src/
    └── cc_track/
        └── __init__.py
tests/
    ├── __init__.py
    ├── conftest.py
    └── fixtures/
        ├── main_session.jsonl
        └── subagent.jsonl
```

**`pyproject.toml` content:**
```toml
[project]
name = "cc-track"
version = "0.1.0"
description = "Claude Code token usage tracker"
requires-python = ">=3.11"
dependencies = [
    "rich>=13.0",
    "typer>=0.12",
]

[project.scripts]
cc-track = "cc_track.cli:main"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.uv]
dev-dependencies = [
    "pytest>=8.0",
    "pytest-cov>=5.0",
    "ruff>=0.4",
]

[tool.ruff]
line-length = 100
target-version = "py311"

[tool.ruff.lint]
select = ["E", "F", "I", "UP"]

[tool.pytest.ini_options]
testpaths = ["tests"]
```

**`src/cc_track/__init__.py`:**
```python
__version__ = "0.1.0"
```

**`tests/conftest.py`:**
```python
from pathlib import Path
import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"

@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES_DIR
```

**Fixture files** — exact JSONL content per spec §14.

`tests/fixtures/main_session.jsonl` (3 lines):
```jsonl
{"type":"user","message":{"role":"user","content":"hello"},"timestamp":"2026-04-30T10:00:00.000Z"}
{"type":"assistant","message":{"model":"claude-sonnet-4-6","role":"assistant","content":[{"type":"tool_use","name":"Bash","id":"t1","input":{}}],"usage":{"input_tokens":1500,"output_tokens":420,"cache_creation_input_tokens":22000,"cache_read_input_tokens":0}},"timestamp":"2026-04-30T10:00:05.000Z"}
{"type":"assistant","message":{"model":"claude-sonnet-4-6","role":"assistant","content":[{"type":"tool_use","name":"Read","id":"t2","input":{}},{"type":"tool_use","name":"Edit","id":"t3","input":{}}],"usage":{"input_tokens":200,"output_tokens":310,"cache_creation_input_tokens":0,"cache_read_input_tokens":22000}},"timestamp":"2026-04-30T10:01:00.000Z"}
```

`tests/fixtures/subagent.jsonl` (1 line):
```jsonl
{"type":"message","role":"assistant","model":"claude-haiku-4-5-20251001","content":[{"type":"tool_use","name":"Read","id":"t1","input":{}}],"usage":{"input_tokens":3,"output_tokens":8,"cache_creation_input_tokens":22838,"cache_read_input_tokens":0},"timestamp":"2026-04-30T10:00:10.000Z"}
```

**Gate:** `cd tools/token-tracker && uv sync && ruff check src/ tests/ && pytest` — all pass (0 tests collected is OK).

---

## Task 1 — Core data models

**Goal:** `models.py` complete, fully tested.

**File:** `src/cc_track/models.py`

**Implement:**
- `Toks` dataclass: `inp`, `out`, `cache_w`, `cache_r`; `.total` property; `.hit_rate()` method; `__add__`, `__iadd__`
- `Turn` dataclass: `index`, `cumulative_input`
- `AgentInfo` dataclass: `agent_id`, `description`, `agent_type`, `model`, `toks`, `tools`, `turn_count`
- `Session` dataclass: all fields from spec §6; `.duration_seconds()`, `.agents_total()`, `.display_project()` methods
- `fmt_n()`, `fmt_dur()`, `bar()`, `MODEL_SHORT` in `models.py` (shared formatting helpers)

**File:** `tests/test_models.py`

**Tests to write:**

```python
# Toks arithmetic
test_toks_add()               # Toks(1,2,3,4) + Toks(10,20,30,40) == Toks(11,22,33,44)
test_toks_iadd()              # in-place addition
test_toks_total()             # 1+2+3+4 == 10
test_toks_hit_rate_zero()     # returns 0.0 when denom==0
test_toks_hit_rate_value()    # cache_r=50, inp=30, cache_w=20 → 50/100 == 0.5

# Turn
test_turn_fields()

# Session
test_session_display_project_strips_prefix()  # "-home-user-my-llm-wiki" → "my-llm-wiki"
test_session_display_project_empty_fallback()
test_session_agents_total_sums_correctly()
test_session_duration_none_when_no_times()
test_session_duration_seconds()

# Formatting helpers
test_fmt_n_small()    # fmt_n(500) == "500"
test_fmt_n_kilo()     # fmt_n(1500) == "1.5k"
test_fmt_n_mega()     # fmt_n(1_500_000) == "1.5M"
test_fmt_dur_seconds()
test_fmt_dur_minutes()
test_fmt_dur_hours()
test_bar_empty()      # bar(0.0) == "░" * 25
test_bar_full()       # bar(1.0) == "█" * 25
test_bar_half()       # bar(0.5, 10) == "█████░░░░░"
```

**Gate:** `pytest tests/test_models.py -v` — all green.

---

## Task 2 — JSONL parser

**Goal:** `parser.py` complete; correctly handles both JSONL formats.

**File:** `src/cc_track/parser.py`

**Implement:**
- `_parse_usage(usage: dict) -> Toks`
- `_read_jsonl(path: Path) -> list[dict]` — silently skips malformed lines
- `digest(rows: list[dict]) -> tuple[dict[str,Toks], dict[str,int], int, list[Turn], datetime|None, datetime|None]`
- `load_session(path: Path, project: str) -> Session`
- `find_latest(base: Path | None = None) -> Path | None`
- `all_sessions() -> list[tuple[Path, str]]`

**File:** `tests/test_parser.py`

**Tests to write:**

```python
# _parse_usage
test_parse_usage_full()       # all four fields correctly mapped
test_parse_usage_partial()    # missing fields default to 0

# _read_jsonl
test_read_jsonl_valid(fixtures_dir)        # reads main_session.jsonl, returns 3 dicts
test_read_jsonl_skips_bad_lines(tmp_path)  # file with one bad line returns only good ones
test_read_jsonl_missing_file(tmp_path)     # non-existent path returns []

# digest — Format A (main session fixture)
test_digest_format_a(fixtures_dir):
    rows = _read_jsonl(fixtures_dir / "main_session.jsonl")
    models, tools, turn_count, timeline, t_start, t_end = digest(rows)
    assert models["claude-sonnet-4-6"] == Toks(inp=1700, out=730, cache_w=22000, cache_r=22000)
    assert tools == {"Bash": 1, "Read": 1, "Edit": 1}
    assert turn_count == 2
    assert len(timeline) == 2
    assert timeline[0].cumulative_input == 23500   # 1500+22000
    assert timeline[1].cumulative_input == 23700   # 23500+200
    assert t_start is not None and t_end is not None

# digest — Format B (subagent fixture)
test_digest_format_b(fixtures_dir):
    rows = _read_jsonl(fixtures_dir / "subagent.jsonl")
    models, tools, turn_count, timeline, _, _ = digest(rows)
    assert models["claude-haiku-4-5-20251001"] == Toks(inp=3, out=8, cache_w=22838, cache_r=0)
    assert tools == {"Read": 1}
    assert turn_count == 1
    assert timeline[0].cumulative_input == 22841   # 3+22838

# digest — empty input
test_digest_empty_rows()      # all zero/empty, no crash

# load_session — uses tmp_path + fixture copies
test_load_session_no_subagents(tmp_path, fixtures_dir)
    # copy main_session.jsonl, assert session.turn_count==2, session.agents==[]

test_load_session_with_subagent(tmp_path, fixtures_dir)
    # create main + subagent dirs/files + meta.json
    # assert len(session.agents)==1, agent.toks correct, agent.agent_type=="Explore"

# find_latest + all_sessions
test_find_latest_returns_most_recent(tmp_path)
test_find_latest_ignores_subagent_dir(tmp_path)
test_find_latest_none_on_empty_dir(tmp_path)
test_all_sessions_sorted_by_mtime(tmp_path)
```

**Gate:** `pytest tests/test_parser.py -v` — all green.

---

## Task 3 — History persistence

**Goal:** `history.py` complete; round-trip save/load tested in isolation.

**File:** `src/cc_track/history.py`

**Implement:**
- `SessionSummary` dataclass (all fields from spec §8)
- `HISTORY_FILE` path constant
- `save_summary(summary: SessionSummary, history_file: Path = HISTORY_FILE) -> None`
- `load_history(limit: int = 50, history_file: Path = HISTORY_FILE) -> list[SessionSummary]`
- `session_already_saved(sid: str, history_file: Path = HISTORY_FILE) -> bool`

Note: functions accept optional `history_file` parameter so tests can use `tmp_path`.

**File:** `tests/test_history.py`

**Tests to write:**

```python
test_save_and_load_roundtrip(tmp_path)
    # save 3 summaries, load_history returns all 3 in order

test_load_history_limit(tmp_path)
    # save 10, load with limit=3 returns last 3

test_load_history_missing_file(tmp_path)
    # non-existent file returns []

test_session_already_saved_true(tmp_path)
test_session_already_saved_false(tmp_path)

test_save_creates_parent_dirs(tmp_path)
    # history_file in a nested non-existent path still works

test_load_skips_malformed_lines(tmp_path)
    # file with one bad JSON line → only good entries returned

test_summary_fields_preserved(tmp_path)
    # verify all fields survive JSON round-trip (esp. duration_seconds=None)
```

**Gate:** `pytest tests/test_history.py -v` — all green.

---

## Task 4 — Analysis engine

**Goal:** `analysis.py` complete; all scoring, classification, and pattern logic tested with known inputs.

**File:** `src/cc_track/analysis.py`

**Implement (per spec §9):**
- `score_session(session: Session) -> tuple[int, str]`
- `_context_control_score(timeline: list[Turn], total_inp: int) -> float`
- `classify_session(tools: dict[str, int]) -> str`
- `compact_advice(timeline: list[Turn]) -> str | None`
- `detect_patterns(history: list[SessionSummary]) -> list[str]`
- `build_insights(session: Session, history: list[SessionSummary]) -> list[tuple[str, str]]`

**File:** `tests/test_analysis.py`

**Tests to write:**

```python
# score_session
test_score_perfect_cache()
    # hit_rate=1.0, good output ratio, flat context, no sub-agents → score ≥ 85, grade "A"

test_score_zero_tokens()
    # empty session → score is an int, no crash

test_score_cache_component()
    # isolate: only vary hit_rate, check cache component contribution

test_score_grade_boundaries()
    # confirm grade letters at 85/70/55/40 boundaries

test_score_high_subagent_penalty()
    # sub_agents_total / total > 0.8 → sub_score < 5

# _context_control_score
test_context_score_flat_growth()
    # uniform growth → acceleration ≈ 1 → high score
test_context_score_accelerating()
    # second half grows 3x faster → penalty → lower score
test_context_score_insufficient_data()
    # < 3 turns → returns 20.0

# classify_session
test_classify_coding()        # Bash(10), Edit(5), Write(2) → "coding"
test_classify_research()      # WebSearch(8), WebFetch(4) → "research"
test_classify_github()        # mcp__github__list_prs(5), mcp__github__add_comment(3) → "github"
test_classify_agent_heavy()   # Agent(6) out of 15 total → "agent-heavy"
test_classify_mixed()         # spread across many tools → "mixed"
test_classify_empty()         # {} → "mixed" or "empty", no crash

# compact_advice
test_compact_advice_detects_inflection()
    # timeline with sudden jump at turn 4 → returns string mentioning turn 4
test_compact_advice_no_inflection()
    # smooth linear growth → returns None
test_compact_advice_too_short()
    # len < 4 → returns None

# detect_patterns
test_detect_low_cache(sample_history)     # 5 sessions all cache_rate=0.05 → low cache message
test_detect_sub_agent_overuse()           # 5 sessions all sub_agent_pct=0.7 → overuse message
test_detect_context_overload()            # 5 sessions total_tokens=80k → overload message
test_detect_improving()                   # score sequence [60,62,65,68,80] → improving message
test_detect_declining()
test_detect_no_patterns()                 # 2 sessions → [] (insufficient history)

# build_insights
test_insights_high_input_tokens()
test_insights_healthy_session()   # no warnings → contains "✓"
test_insights_compact_hint_included()
```

**Gate:** `pytest tests/test_analysis.py -v` — all green.

---

## Task 5 — Display layer

**Goal:** `display.py` complete; smoke tests confirm no exceptions with controlled inputs (no visual regression testing needed).

**File:** `src/cc_track/display.py`

**Implement (per spec §10):**
- `print_session(session, history, use_rich)` — full report
- `print_session_list(sessions, use_rich)` — table of sessions
- `print_trends(history, use_rich)` — trend table + patterns
- `build_live_renderables(session)` — returns list of rich renderables
- All context growth chart logic
- Plain text fallback for every section

Key details:
- Rich is imported conditionally: `try: from rich... except ImportError: pass`
- `use_rich` flag overrides availability check
- Context growth chart: scale bars to terminal width minus label (default max 40 chars)
- Sub-agent description truncated to 48 chars with `…`
- MCP tools grouped separately in tools panel (prefix `mcp__`)

**File:** `tests/test_display.py`

**Tests (smoke only — verify no crash, check key strings in output):**

```python
test_print_session_plain_no_crash(capsys, sample_session, sample_history)
    # print_session(..., use_rich=False) runs without exception
    # captured stdout contains session sid[:8]

test_print_session_plain_contains_model(capsys, sample_session)
    # stdout contains "Sonnet" or model key

test_print_session_rich_no_crash(sample_session, sample_history)
    # print_session(..., use_rich=True) runs without exception (rich must be installed)

test_print_session_list_plain_no_crash(capsys)
test_print_trends_empty_history(capsys)
    # load_history returns [] → no crash, prints something useful

test_build_live_renderables_returns_list(sample_session)
    # returns non-empty list

test_context_chart_empty_timeline(capsys, sample_session)
    # session with turns_timeline=[] → no crash
```

`sample_session` and `sample_history` fixtures go in `conftest.py`.

**Gate:** `pytest tests/test_display.py -v` — all green.

---

## Task 6 — CLI wiring

**Goal:** `cli.py` complete; `cc-track --help` works, commands run against fixture data without crashing.

**File:** `src/cc_track/cli.py`

**Implement (per spec §11):**
- `app = typer.Typer(name="cc-track", ...)`
- `@app.command("show")` — default command (invoked when no subcommand given)
- `@app.command("list")`
- `@app.command("live")`
- `@app.command("trends")`
- `def main(): app()` — entry point
- Wire `--no-rich` flag into `use_rich` bool passed to display functions
- `show`: calls `save_summary` after display (skip if `session_already_saved`)

**Integration smoke tests in `tests/test_cli.py`:**

```python
from typer.testing import CliRunner
from cc_track.cli import app

runner = CliRunner()

test_help():           assert runner.invoke(app, ["--help"]).exit_code == 0
test_show_no_args():   # no ~/.claude sessions → exits gracefully with message, not exception
test_list_empty():     assert runner.invoke(app, ["list"]).exit_code == 0
test_trends_empty():   assert runner.invoke(app, ["trends"]).exit_code == 0
test_show_bad_session(): 
    result = runner.invoke(app, ["show", "--session", "nonexistent"])
    assert result.exit_code != 0  # or prints "not found"
test_show_no_rich():
    result = runner.invoke(app, ["show", "--no-rich"])
    # exits 0 or prints "no sessions" — not an unhandled exception
```

**Gate:** `pytest tests/test_cli.py -v` — all green. Also manually run `uv run cc-track --help`.

---

## Task 7 — Install script

**Goal:** `install.sh` installs `cc-track` to `~/.local/bin/` and the tool runs.

**File:** `install.sh`

```bash
#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${HOME}/.local/bin"
SHARE_DIR="${HOME}/.local/share/cc-track"

echo "Installing cc-track dependencies..."
if command -v uv &>/dev/null; then
    uv pip install --system rich typer 2>/dev/null \
        || uv pip install rich typer 2>/dev/null \
        || pip3 install --user rich typer
else
    pip3 install --user rich typer
fi

mkdir -p "${BIN_DIR}" "${SHARE_DIR}"

cat > "${BIN_DIR}/cc-track" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="${SCRIPT_DIR}/src:\${PYTHONPATH:-}"
exec python3 "${SCRIPT_DIR}/src/cc_track/cli.py" "\$@"
EOF
chmod +x "${BIN_DIR}/cc-track"

echo "✓ cc-track installed to ${BIN_DIR}/cc-track"

if [[ ":${PATH}:" != *":${BIN_DIR}:"* ]]; then
    echo ""
    echo "  Add to ~/.bashrc or ~/.zshrc:"
    echo "  export PATH=\"\${HOME}/.local/bin:\${PATH}\""
fi

echo ""
echo "Usage:"
echo "  cc-track             # latest session"
echo "  cc-track list        # all sessions"
echo "  cc-track live        # live dashboard"
echo "  cc-track trends      # efficiency trends"
```

**Gate:** `bash install.sh` succeeds. `cc-track --help` prints usage. `cc-track` shows current session or "No sessions found."

---

## Task 8 — Vault note + final commit

**Goal:** Tolaria project note created; all files committed and pushed.

**File:** `claude-code-token-tracker.md` at vault root (`/home/user/my-llm-wiki/`)

```yaml
---
type: Project
status: Active
icon: chart-bar
---
# Claude Code Token Tracker
```

Content: overview, install instructions, all commands with examples, score formula table, session type definitions, next steps.

**Git:**
```bash
git add tools/token-tracker/ claude-code-token-tracker.md
git commit -m "feat: cc-track token usage tracker with scoring and trends"
git push -u origin claude/token-usage-tracker-vckNE
```

---

## Summary table

| Task | File(s) | Test file | Est. complexity |
|------|---------|-----------|-----------------|
| 0 — Scaffold | `pyproject.toml`, `__init__.py`, fixtures | — | Low |
| 1 — Models | `models.py` | `test_models.py` | Low |
| 2 — Parser | `parser.py` | `test_parser.py` | Medium |
| 3 — History | `history.py` | `test_history.py` | Low |
| 4 — Analysis | `analysis.py` | `test_analysis.py` | Medium-high |
| 5 — Display | `display.py` | `test_display.py` | Medium |
| 6 — CLI | `cli.py` | `test_cli.py` | Low-medium |
| 7 — Install | `install.sh` | manual | Low |
| 8 — Vault + commit | `claude-code-token-tracker.md` | — | Low |
