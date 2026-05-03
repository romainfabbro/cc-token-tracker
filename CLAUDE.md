# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Install / set up (uses uv venv)
uv sync

# Run the CLI (via installed entry point or directly)
uv run cc-track
uv run cc-track show
uv run cc-track list
uv run cc-track live
uv run cc-track report
uv run cc-track live-report
uv run cc-track trends

# Run all tests
uv run pytest

# Run a single test file
uv run pytest tests/test_parser.py

# Lint
uv run ruff check src tests

# Lint + fix
uv run ruff check --fix src tests
```

## Architecture

`cc-track` reads Claude Code's session JSONL files from `~/.claude/projects/` and surfaces token usage metrics, cache efficiency scores, and actionable insights.

**Data pipeline:** `parser.py` → `analysis.py` → `display.py` / `dashboard.py` / `live.py`

### Core modules

| Module | Role |
|---|---|
| `models.py` | Data structures: `Toks` (token counts), `Turn`, `AgentInfo`, `Session` |
| `parser.py` | Reads JSONL files → `Session`; handles both session formats (see below) |
| `analysis.py` | Scoring (`score_session`), classification (`classify_session`), insights |
| `history.py` | Appends `SessionSummary` to `~/.local/share/cc-track/history.jsonl` |
| `display.py` | Terminal output — Rich panels/tables with plain-text fallback |
| `dashboard.py` | Plotly standalone HTML report |
| `live.py` | Local HTTP server + polling loop for live browser dashboard |
| `cli.py` | Typer app; defaults to `show` when invoked with no subcommand |

### Two JSONL formats

`parser.digest()` handles both:
- **Format A** (main session): rows have `type: "assistant"` with token data nested inside `message`
- **Format B** (subagent): rows have `role: "assistant"` with token data at the top level

Subagent JSONL files live under `~/.claude/projects/<project>/<sid>/subagents/` alongside `.meta.json` files that carry description and model metadata.

### Scoring

`score_session` returns `(score: int, grade: str)` from four weighted components:
- Cache hit rate (35 pts)
- Output/input ratio (25 pts)
- Context growth acceleration (25 pts, via `_context_control_score`)
- Sub-agent token share (15 pts)

### Key paths

- Sessions: `~/.claude/projects/<project-dir>/<session-id>.jsonl`
- Subagents: `~/.claude/projects/<project-dir>/<session-id>/subagents/`
- History: `~/.local/share/cc-track/history.jsonl`
