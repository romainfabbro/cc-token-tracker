# cc-track — Technical Specification

## 1. Overview

`cc-track` is a Python CLI tool that reads Claude Code session JSONL files from `~/.claude/projects/` and produces structured reports on token usage, model distribution, tool invocations, sub-agent costs, efficiency scoring, and session trends.

**Goals:**
- Surface where tokens are being spent (models, tools, sub-agents)
- Detect context trap risk before it becomes a problem
- Score each session for efficiency and track improvement over time
- Classify sessions by type and detect recurring inefficiency patterns

---

## 2. Project structure

```
tools/token-tracker/
├── pyproject.toml
├── install.sh
├── src/
│   └── cc_track/
│       ├── __init__.py        version constant
│       ├── models.py          dataclasses: Toks, Turn, AgentInfo, Session
│       ├── parser.py          JSONL reading, session loading, file discovery
│       ├── history.py         persistent summary store (~/.local/share/cc-track/)
│       ├── analysis.py        scoring, classification, patterns, compact advice
│       ├── display.py         rich + plain-text renderers
│       └── cli.py             typer entry-points
└── tests/
    ├── conftest.py            shared pytest fixtures
    ├── fixtures/
    │   ├── main_session.jsonl  sample main-session data (2 assistant turns)
    │   └── subagent.jsonl      sample subagent data (1 assistant turn, raw API format)
    ├── test_models.py
    ├── test_parser.py
    ├── test_history.py
    └── test_analysis.py
```

---

## 3. Toolchain

| Tool | Purpose |
|------|---------|
| `uv` | package manager, virtual env, script runner |
| `ruff` | linting + formatting (replaces flake8 + isort + black) |
| `pytest` | unit + integration tests |
| `rich` | terminal UI (tables, panels, live) |
| `typer` | CLI framework built on click |

**pyproject.toml key sections:**
```toml
[project]
name = "cc-track"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["rich>=13.0", "typer>=0.12"]

[project.scripts]
cc-track = "cc_track.cli:main"

[tool.uv]
dev-dependencies = ["pytest>=8.0", "pytest-cov>=5.0", "ruff>=0.4"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP"]
line-length = 100

[tool.pytest.ini_options]
testpaths = ["tests"]
```

---

## 4. Data sources

### 4.1 Claude Code session files

```
~/.claude/projects/
└── [encoded-project-path]/           e.g. -home-user-my-llm-wiki
    ├── [sessionId].jsonl             main session log
    └── [sessionId]/
        └── subagents/
            ├── agent-[id].jsonl      subagent log (raw API format)
            └── agent-[id].meta.json  {"agentType":"Explore","description":"..."}
```

Project directory name encoding: `/home/user/my-llm-wiki` → `-home-user-my-llm-wiki` (slashes replaced by dashes, leading dash prepended).

### 4.2 Persistent history

```
~/.local/share/cc-track/history.jsonl   one JSON object per line, appended after each analysis
```

---

## 5. JSONL formats

Two distinct formats exist and both must be handled.

### Format A — Main session (wrapper)

```json
{
  "type": "assistant",
  "message": {
    "model": "claude-sonnet-4-6",
    "role": "assistant",
    "content": [
      {"type": "tool_use", "name": "Bash", "id": "toolu_...", "input": {}}
    ],
    "usage": {
      "input_tokens": 1500,
      "output_tokens": 420,
      "cache_creation_input_tokens": 22000,
      "cache_read_input_tokens": 8500
    }
  },
  "timestamp": "2026-04-30T22:57:32.453Z"
}
```

Extraction path: `row["message"]["model"]`, `row["message"]["usage"]`, `row["message"]["content"]`

### Format B — Subagent raw API (flat)

```json
{
  "type": "message",
  "role": "assistant",
  "model": "claude-haiku-4-5-20251001",
  "content": [
    {"type": "tool_use", "name": "Read", "id": "toolu_...", "input": {}}
  ],
  "usage": {
    "input_tokens": 3,
    "output_tokens": 8,
    "cache_creation_input_tokens": 22838,
    "cache_read_input_tokens": 0
  },
  "timestamp": "2026-04-30T23:01:12.100Z"
}
```

Extraction path: `row["model"]`, `row["usage"]`, `row["content"]`

### Detection rule

```python
if row.get("type") == "assistant":
    msg_data = row["message"]            # Format A
elif row.get("type") == "message" and row.get("role") == "assistant":
    msg_data = row                        # Format B
```

---

## 6. Data model

### `Toks`

```python
@dataclass
class Toks:
    inp: int = 0       # input_tokens (fresh, not cached)
    out: int = 0       # output_tokens
    cache_w: int = 0   # cache_creation_input_tokens
    cache_r: int = 0   # cache_read_input_tokens

    @property
    def total(self) -> int: ...          # inp + out + cache_w + cache_r

    def hit_rate(self) -> float: ...     # cache_r / (inp + cache_w + cache_r), 0 if denom==0

    def __add__(self, other) -> "Toks": ...
    def __iadd__(self, other) -> "Toks": ...
```

### `Turn`

Represents one assistant reply, used for context growth tracking.

```python
@dataclass
class Turn:
    index: int             # 1-based turn number within the session
    cumulative_input: int  # running total of (inp + cache_w) up to and including this turn
```

### `AgentInfo`

```python
@dataclass
class AgentInfo:
    agent_id: str
    description: str = ""
    agent_type: str = ""        # from meta.json "agentType"
    model: str = ""
    toks: Toks = field(default_factory=Toks)
    tools: dict[str, int] = field(default_factory=dict)   # tool_name -> call_count
    turn_count: int = 0
```

### `Session`

```python
@dataclass
class Session:
    sid: str                                    # full UUID session ID
    project: str                                # raw encoded dir name
    t_start: datetime | None = None
    t_end: datetime | None = None
    models: dict[str, Toks] = field(...)        # model_name -> aggregated Toks
    tools: dict[str, int] = field(...)          # tool_name -> call_count (main agent only)
    agents: list[AgentInfo] = field(...)
    total: Toks = field(...)                    # sum across all models
    turns_timeline: list[Turn] = field(...)     # ordered by turn index
    turn_count: int = 0

    def duration_seconds(self) -> float | None: ...
    def agents_total(self) -> Toks: ...         # sum of all agent toks
    def display_project(self) -> str: ...       # human-readable project name
```

---

## 7. Parser

### `parser.py` public API

```python
def load_session(path: Path, project: str) -> Session
def find_latest(base: Path | None = None) -> Path | None
def all_sessions() -> list[tuple[Path, str]]   # (path, project_dir_name), sorted by mtime desc
```

### `digest(rows)` — internal

```python
def digest(
    rows: list[dict],
) -> tuple[
    dict[str, Toks],   # models
    dict[str, int],    # tools
    int,               # turn_count
    list[Turn],        # turns_timeline
    datetime | None,   # t_start
    datetime | None,   # t_end
]
```

Iterates rows once. For each assistant message:
1. Identify format (A or B) and extract `msg_data`
2. Extract `model`, `usage`, `content`
3. Accumulate `models[model] += parse_usage(usage)`
4. Increment `turn_count`, compute `cumulative_input += inp + cache_w`, append `Turn`
5. Scan `content` for `{"type":"tool_use"}` blocks, accumulate `tools[name]++`
6. Track `t_start`/`t_end` from `row["timestamp"]`

### `load_session` — internal flow

1. `digest(read_jsonl(path))` → populate main session fields
2. Sum `models` values into `session.total`
3. Scan `path.parent / path.stem / "subagents" / "agent-*.meta.json"`
4. For each meta: load `{"agentType":..., "description":...}`, create `AgentInfo`
5. Load corresponding `.jsonl`, call `digest()`, populate `AgentInfo.toks/tools/turn_count`
6. If `agent_type` empty, infer from first assistant message model field

---

## 8. History persistence

### `history.py` public API

```python
HISTORY_FILE: Path   # ~/.local/share/cc-track/history.jsonl

@dataclass
class SessionSummary:
    sid: str
    date: str              # ISO date "2026-04-30"
    project: str           # display_project()
    score: int
    grade: str             # A/B/C/D/F
    session_type: str
    total_tokens: int
    cache_rate: float      # 0.0–1.0
    sub_agent_pct: float   # fraction of total_tokens from sub-agents
    turn_count: int
    duration_seconds: float | None

def save_summary(summary: SessionSummary) -> None
def load_history(limit: int = 50) -> list[SessionSummary]
def session_already_saved(sid: str) -> bool
```

`save_summary` creates `HISTORY_FILE.parent` if needed and appends one JSON line.
`session_already_saved` scans history lines for matching `sid` to avoid duplicates.

---

## 9. Analysis engine

### `analysis.py` public API

```python
def score_session(session: Session) -> tuple[int, str]         # (0-100, grade)
def classify_session(tools: dict[str, int]) -> str             # session type string
def compact_advice(timeline: list[Turn]) -> str | None         # advice string or None
def detect_patterns(history: list[SessionSummary]) -> list[str]
def build_insights(session: Session, history: list[SessionSummary]) -> list[tuple[str, str]]
```

### 9.1 Efficiency score (0–100)

Four components, weighted:

| Component | Weight | Formula |
|-----------|--------|---------|
| Cache efficiency | 35 pts | `min(hit_rate / 0.6, 1.0) * 35` |
| Output ratio | 25 pts | `min(out / max(inp + cache_w, 1) / 0.25, 1.0) * 25` |
| Context control | 25 pts | `_context_score(turns_timeline, total.inp)` |
| Sub-agent cost | 15 pts | `max(0, 1.0 - max(0, sub_pct - 0.4)) * 15` |

**Context control score:**
- If `total.inp < 5000` or `len(timeline) < 3` → 20 pts (insufficient data)
- Split timeline into first/second halves; compute average growth per half
- `acceleration = second_half_avg / max(first_half_avg, 1)`
- `penalty = min(max(acceleration - 1.0, 0), 2.0) / 2.0`
- Score = `(1.0 - penalty) * 25`

**Grade mapping:** A ≥ 85, B ≥ 70, C ≥ 55, D ≥ 40, F < 40

### 9.2 Session type classification

```python
CODING   = {"Bash", "Edit", "Write"}
RESEARCH = {"WebSearch", "WebFetch"}
GITHUB   = prefix "mcp__github__"
REFACTOR = {"Edit", "Read", "TodoWrite"}
```

Rules (evaluated in order):
1. If `tools.get("Agent", 0) / total > 0.30` → `"agent-heavy"`
2. Compute weighted score for each category
3. If winner > 40% of total tool calls → return that category
4. Otherwise → `"mixed"`

### 9.3 Smart /compact advice

```python
def compact_advice(timeline: list[Turn]) -> str | None:
```

- Requires `len(timeline) >= 4`
- Compute per-turn growth: `g[i] = timeline[i].cumulative_input - timeline[i-1].cumulative_input`
- Find first index `i` (i ≥ 2) where `g[i] > 1.5 * mean(g[:i])`
- If found: return `"Turn {i+1} ({fmt_n(tokens)} tokens) — that's when context growth accelerated"`
- Else: return `None`

### 9.4 Pattern detection

Requires `len(history) >= 3`. Scans last 10 sessions.

| Pattern | Condition | Message |
|---------|-----------|---------|
| Low cache | `avg(cache_rate) < 0.20` | "Cache hit rate consistently <20% — restructure prompts for caching" |
| Sub-agent overuse | `avg(sub_agent_pct) > 0.50` | "Sub-agents consistently >50% of tokens — tighten sub-agent prompts" |
| Context overload | `>60% sessions have total_tokens > 50k` | "Context regularly exceeds 50k — use /compact more aggressively" |
| Score improving | `last_score - avg(prev_4) > 5` | "Efficiency improving (+N pts vs 4-session avg) 📈" |
| Score declining | `last_score - avg(prev_4) < -5` | "Efficiency declining (N pts vs 4-session avg)" |

### 9.5 `build_insights` — combined list

Returns `list[tuple[str, str]]` where first element is an icon (`"⚠"`, `"✓"`, `"💡"`).

Threshold-based (per-session):
- `total.inp > 100_000` → ⚠ very high input, urgent compact
- `total.inp > 50_000` → ⚡ high input, consider compact
- `hit_rate < 0.15` and `total.total > 10_000` → 💡 low cache efficiency
- `sub_pct > 0.60` → ⚠ sub-agents dominant
- `compact_advice(timeline)` result → 💡 smart compact hint
- If no warnings → ✓ "Session looks healthy"

History-based (appended from `detect_patterns`): icon = 💡

---

## 10. Display layer

### `display.py` public API

```python
def print_session(session: Session, history: list[SessionSummary], use_rich: bool) -> None
def print_session_list(sessions: list[tuple[Path, str]], use_rich: bool) -> None
def print_trends(history: list[SessionSummary], use_rich: bool) -> None
def build_live_renderables(session: Session) -> list   # for rich Live updates
```

### 10.1 Full session report layout

**Header panel:**
```
Session: 75604f95…  Project: my-llm-wiki  Duration: 14m 32s
Started: 2026-04-30 22:57  Turns: 8  Score: 72/100 [B]  Type: coding
```

**Token table** (rich: `box.ROUNDED`, footer row = TOTAL):
```
Model          │ Input  │ Output │ Cache↑ │ Cache↓ │ Total
Sonnet 4.6     │ 12.4k  │  3.2k  │ 45.0k  │ 23.1k  │ 83.7k
Haiku 4.5      │  5.2k  │  1.8k  │ 12.0k  │  8.9k  │ 27.9k
TOTAL          │ 17.6k  │  5.0k  │ 57.0k  │ 32.0k  │ 111.6k
```

**Cache bar:**
```
Cache hit rate: 28.7% [████████░░░░░░░░░░░░░░░░░]
```

**Context growth chart** (horizontal bar, max bar = 40 chars, mark inflection with `← /compact`):
```
Context growth (processed input per turn)
T1  ████          2.3k
T2  ████████      5.1k
T3  ████████████  7.8k
T4  ████████████████████  13.2k  ← /compact here
T5  ████████████████████████████  19.1k
```

**Tools panel** (non-MCP on one line, MCP on second line prefixed with `[MCP]`):
```
Bash(18)  Read(12)  Agent(4)  Edit(3)  TodoWrite(2)
[MCP] add_issue_comment(2)  list_pull_requests(1)
```

**Sub-agents table:**
```
Description                    │ Type    │ Model      │ In    │ Out  │ Cache↓ │ Total  │ Top Tools
Explore Claude Code data...    │ Explore │ Haiku 4.5  │  3    │  8   │  0     │ 22.8k  │ Read(5) Bash(3)
```

**Insights panel** (coloured by severity):

```
⚠  High input tokens (67k) — approaching context trap
💡 Sub-agents used 46% of tokens — review efficiency
💡 Turn 4 (13.2k tokens) — that's when context growth accelerated
```

### 10.2 Trends display

Table of last 10 sessions:
```
Date       │ Project        │ Score │ Grade │ Type         │ Tokens │ Cache% │ Sub%
2026-04-30 │ my-llm-wiki    │  72   │  B    │ coding       │ 111.6k │  28.7% │ 30%
2026-04-29 │ my-llm-wiki    │  65   │  C    │ agent-heavy  │  87.2k │  18.1% │ 62%
```

Below table: pattern detection messages (if any).

### 10.3 Plain text fallback

All the same sections, rendered with `=== headers ===`, ASCII bars (`█░`), and plain column alignment. No external dependencies.

---

## 11. CLI

### `cli.py`

Built with `typer`. Entry point: `cc_track.cli:main`.

```
cc-track [show] [--session ID_PREFIX] [--no-rich]
cc-track list
cc-track live
cc-track trends
```

**`show` (default):**
1. `find_latest()` or locate by `--session` prefix
2. `load_session(path, project)`
3. `load_history()`
4. `print_session(session, history, use_rich)`
5. `save_summary(...)` if not already saved

**`list`:**
1. `all_sessions()` → top 25
2. For each: quick parse (mtime, file size only — no full digest)
3. `print_session_list(...)`

**`live`:**
1. `find_latest()` → `watched_path`
2. Loop every 3s: if `watched_path.stat().st_mtime` changed or newer session found, reload and redisplay
3. Use `rich.live.Live` if available, else `os.system("clear")` + plain print
4. Exit on `KeyboardInterrupt`

**`trends`:**
1. `load_history()`
2. `print_trends(history, use_rich)`

---

## 12. Install script

`install.sh`:
1. Try `uv pip install rich typer --system`; fallback to `pip3 install --user rich typer`
2. `mkdir -p ~/.local/bin ~/.local/share/cc-track`
3. Write `~/.local/bin/cc-track` wrapper:
   ```bash
   #!/usr/bin/env bash
   exec uv run --project "ABSOLUTE_SCRIPT_DIR" cc-track "$@"
   ```
   Or fallback: `exec python3 "ABSOLUTE_SCRIPT_DIR/src/cc_track/cli.py" "$@"` with `PYTHONPATH` set
4. `chmod +x ~/.local/bin/cc-track`
5. Print PATH reminder if `~/.local/bin` not in `$PATH`

---

## 13. Token formatting helpers

```python
def fmt_n(n: int) -> str:
    if n >= 1_000_000: return f"{n/1_000_000:.1f}M"
    if n >= 1_000:     return f"{n/1_000:.1f}k"
    return str(n)

def fmt_dur(s: float) -> str:
    if s < 60:  return f"{s:.0f}s"
    m, sec = divmod(int(s), 60)
    if m < 60:  return f"{m}m {sec}s"
    h, mm = divmod(m, 60)
    return f"{h}h {mm}m"

def bar(p: float, w: int = 25) -> str:
    n = round(p * w)
    return "█" * n + "░" * (w - n)

MODEL_SHORT = {
    "claude-opus-4-7":           "Opus 4.7",
    "claude-sonnet-4-6":         "Sonnet 4.6",
    "claude-haiku-4-5-20251001": "Haiku 4.5",
    "claude-haiku-4-5":          "Haiku 4.5",
    "claude-sonnet-3-5-20241022":"Sonnet 3.5",
}
```

---

## 14. Test fixtures

### `tests/fixtures/main_session.jsonl`

Three lines covering: one user message, two assistant messages (Format A) with tool use.

Assistant message 1: Sonnet 4.6, `inp=1500, out=420, cache_w=22000, cache_r=0`, tool_use `Bash`  
Assistant message 2: Sonnet 4.6, `inp=200, out=310, cache_w=0, cache_r=22000`, tool_use `Read` + `Edit`

Expected after `digest`:
- `models["claude-sonnet-4-6"] = Toks(inp=1700, out=730, cache_w=22000, cache_r=22000)`
- `tools = {"Bash": 1, "Read": 1, "Edit": 1}`
- `turn_count = 2`
- `turns_timeline[0].cumulative_input = 23500` (1500+22000)
- `turns_timeline[1].cumulative_input = 23700` (23500+200+0)

### `tests/fixtures/subagent.jsonl`

One assistant message (Format B): Haiku 4.5, `inp=3, out=8, cache_w=22838, cache_r=0`, tool_use `Read`

---

## 15. Out of scope (v1)

- Cost estimation in USD (deferred — requires live model pricing)
- Exporting to CSV/JSON
- Web dashboard
- Cross-project aggregation
