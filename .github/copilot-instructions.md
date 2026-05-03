# Copilot Instructions

## Commands

```bash
uv sync                              # install / set up
uv run pytest                        # all tests
uv run pytest tests/test_parser.py   # single file
uv run pytest tests/test_parser.py::test_parse_usage_full  # single test
uv run ruff check src tests          # lint
uv run ruff check --fix src tests    # lint + autofix
uv run cc-track                      # run CLI (defaults to `show`)
```

## Architecture

`cc-track` reads Claude Code's session JSONL files from `~/.claude/projects/` and surfaces token usage metrics, cache efficiency scores, and actionable insights.

**Data pipeline:** `parser.py` → `analysis.py` → `display.py` / `dashboard.py` / `live.py`

| Module | Role |
|---|---|
| `models.py` | `Toks`, `Turn`, `AgentInfo`, `Session` dataclasses + formatting helpers |
| `parser.py` | Reads JSONL → `Session`; `digest()` handles both JSONL formats |
| `analysis.py` | `score_session()`, `classify_session()`, `build_insights()` |
| `history.py` | Persists `SessionSummary` records to `~/.local/share/cc-track/history.jsonl` |
| `display.py` | Rich terminal output with silent plain-text fallback |
| `dashboard.py` | Standalone Plotly HTML report |
| `live.py` | Local HTTP server + polling loop for browser dashboard |
| `cli.py` | Typer app; injects `"show"` as default subcommand when none is given |

## Key Conventions

### Two JSONL formats
`parser.digest()` handles both transparently:
- **Format A** (main session): `type: "assistant"`, token data inside `row["message"]`
- **Format B** (subagent): `type: "message"`, `role: "assistant"`, token data at top level

Subagent files live at `~/.claude/projects/<project>/<sid>/subagents/agent-<id>.jsonl` with a companion `agent-<id>.meta.json`.

### `Toks` dataclass
`Toks(inp, out, cache_w, cache_r)` supports `+` and `+=`. Use `.hit_rate()` for cache efficiency and `.total` for the grand sum.

### Scoring weights
`score_session()` returns `(int, grade_str)` from four components: cache hit rate (35 pts), output/input ratio (25 pts), context growth acceleration (25 pts), sub-agent token share (15 pts).

### Rich / plain-text fallback
`display.py` imports Rich inside a `try/except`; all public functions accept a `use_rich: bool` parameter. Never assume Rich is available.

### Testing patterns
- Shared fixtures live in `conftest.py` (`sample_session`, `sample_toks`, `sample_history`, `fixtures_dir`).
- Real JSONL fixtures are in `tests/fixtures/` (`main_session.jsonl`, `subagent.jsonl`).
- Functions that touch the filesystem (`save_summary`, `load_history`, `session_already_saved`) accept an optional `history_file: Path` parameter — use `tmp_path` in tests instead of mocking.

### Project name encoding
Claude Code encodes project paths as directory names by replacing `/` with `-`. `Session.display_project()` strips the leading `-home-<username>-` prefix for display.
