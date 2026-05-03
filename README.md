# cc-track

A terminal tool that reads AI coding assistant session files and surfaces token usage metrics, cache efficiency scores, and actionable insights.

Supports **Claude Code** (`~/.claude/projects/`) and **GitHub Copilot CLI** (`~/.copilot/session-state/`) session formats.

```
Session: 75604f95…  Project: my-llm-wiki  Duration: 14m 32s
Started: 2026-04-30 22:57  Turns: 8  Score: 72/100 [B]  Type: coding

Model         │ Input  │ Output │ Cache↑ │ Cache↓ │ Total
Sonnet 4.6    │ 12.4k  │  3.2k  │ 45.0k  │ 23.1k  │ 83.7k
Haiku 4.5     │  5.2k  │  1.8k  │ 12.0k  │  8.9k  │ 27.9k
TOTAL         │ 17.6k  │  5.0k  │ 57.0k  │ 32.0k  │ 111.6k

Cache hit rate: 28.7% [████████░░░░░░░░░░░░░░░░░]

💡 Turn 4 (13.2k tokens) — that's when context growth accelerated
⚠  High input tokens (83.7k) — approaching context trap
```

---

## Install

```bash
bash install.sh
```

Or manually with [uv](https://docs.astral.sh/uv/):

```bash
uv sync
uv run cc-track
```

**Requirements:** Python ≥ 3.11, `uv` (recommended) or `pip`.  
Optional: `rich` for coloured terminal output (installed automatically).

---

## CLI Reference

All commands accept `--copilot` to read Copilot CLI sessions instead of Claude Code sessions, and `--no-rich` for plain-text output (useful for piping or terminals without colour support).

---

### `show` — Analyse a session

```bash
cc-track show
cc-track show --session <ID_PREFIX>
cc-track show --copilot
cc-track show --copilot --session <ID_PREFIX>
cc-track show --no-rich
```

Displays a full report for the most recent session (or the session matching `--session`):

- **Header** — session ID, project name, duration, turn count, efficiency score (0–100) and grade (A–F), session type
- **Token table** — input / output / cache-write / cache-read / total, broken down by model
- **Cache bar** — visual hit rate indicator
- **Context growth chart** — per-turn context growth with `/compact` inflection marker
- **Tools used** — call counts per tool, MCP tools grouped separately
- **Sub-agents** — token breakdown per sub-agent (Claude Code only)
- **Insights** — actionable warnings and tips based on this session and historical patterns

`show` is the default command — `cc-track` alone is equivalent to `cc-track show`.

---

### `list` — Browse recent sessions

```bash
cc-track list
cc-track list --copilot
cc-track list --no-rich
```

Lists recent sessions sorted by most recent first, showing date, project, score, grade, total tokens, and duration.

---

### `live` — Terminal live dashboard

```bash
cc-track live
cc-track live --copilot
cc-track live --no-rich
```

Watches the most recent session file and auto-refreshes the terminal display every 3 seconds as tokens accumulate. Automatically switches to a newer session if one starts. Press **Ctrl+C** to exit.

Uses `rich.live.Live` if available; falls back to `clear` + plain text.

---

### `report` — HTML dashboard

```bash
cc-track report
cc-track report --session <ID_PREFIX>
cc-track report --copilot
cc-track report --no-open          # generate without opening browser
```

Generates a standalone HTML report (Plotly charts) and opens it in your default browser. The file is saved to a temp directory and the path is printed.

---

### `live-report` — Live browser dashboard

```bash
cc-track live-report
cc-track live-report --session <ID_PREFIX>
cc-track live-report --copilot
cc-track live-report --no-open
cc-track live-report --interval 5.0    # refresh every 5s (default: 3s)
```

Starts a local HTTP server and opens an auto-refreshing Plotly dashboard in your browser. The page polls for new data as the session grows. Press **Ctrl+C** to stop.

---

### `trends` — Historical efficiency trends

```bash
cc-track trends
cc-track trends --copilot
cc-track trends --no-rich
```

Shows a table of the last 10 sessions with score, grade, token count, cache rate, and sub-agent percentage, followed by pattern-detection messages:

- Consistently low cache hit rate
- Sub-agent token overuse
- Context regularly exceeding 50k tokens
- Score improving or declining vs. recent average

---

## Efficiency Score

Each session receives a score from 0–100 (grade A–F) based on four components:

| Component | Weight | What it measures |
|---|---|---|
| Cache hit rate | 35 pts | How much of input came from cache reads |
| Output ratio | 25 pts | Useful output relative to total input cost |
| Context control | 25 pts | Whether context growth is accelerating (trap risk) |
| Sub-agent cost | 15 pts | Fraction of total tokens spent on sub-agents |

**Grade thresholds:** A ≥ 85 · B ≥ 70 · C ≥ 55 · D ≥ 40 · F < 40

---

## Data Sources

### Claude Code
```
~/.claude/projects/
└── -home-user-my-project/
    ├── <session-id>.jsonl          main session
    └── <session-id>/subagents/
        ├── agent-<id>.jsonl        sub-agent turns
        └── agent-<id>.meta.json    type, description, model
```

### GitHub Copilot CLI
```
~/.copilot/session-state/
└── <uuid>/
    └── events.jsonl                session events (start, turns, shutdown)
```

### History
```
~/.local/share/cc-track/history.jsonl   one summary record per analysed session
```

---

## Development

```bash
uv sync                              # install dependencies
uv run python -m pytest              # run all tests (204 tests)
uv run python -m pytest tests/test_parser.py   # single file
uv run ruff check src tests          # lint
uv run ruff check --fix src tests    # lint + autofix
```

> **Note:** Use `uv run python -m pytest` rather than `uv run pytest` to avoid a stale shebang issue with the pytest binary.

### Architecture

```
parser.py / copilot_parser.py  →  analysis.py  →  display.py / dashboard.py / live.py
```

| Module | Role |
|---|---|
| `models.py` | `Toks`, `Turn`, `AgentInfo`, `Session` dataclasses |
| `parser.py` | Reads Claude Code JSONL → `Session` |
| `copilot_parser.py` | Reads Copilot CLI events JSONL → `Session` |
| `analysis.py` | Scoring, classification, insight generation |
| `history.py` | Persists `SessionSummary` to `~/.local/share/cc-track/history.jsonl` |
| `display.py` | Rich terminal output with plain-text fallback |
| `dashboard.py` | Standalone Plotly HTML report |
| `live.py` | Local HTTP server + polling loop for browser dashboard |
| `cli.py` | Typer app; `show` is the default subcommand |
