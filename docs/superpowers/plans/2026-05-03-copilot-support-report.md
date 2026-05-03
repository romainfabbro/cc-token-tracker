# Session Report — Copilot CLI Support Feature
**Date:** 2026-05-03  
**Plan:** `2026-05-03-copilot-support.md`  
**Branch:** `feat/copilot-support` → merged to `main`  
**Commits:** 11 (4e68cda → 2df1ed3)  
**Final test count:** 204 passing (was 175 at session start)

---

## What Was Achieved

Added full `--copilot` flag support to `cc-track` so all 6 existing commands (`show`, `list`, `live`, `report`, `live-report`, `trends`) can analyse GitHub Copilot CLI sessions instead of Claude Code sessions.

### Files delivered
| File | Type | Purpose |
|---|---|---|
| `src/cc_track/copilot_parser.py` | New | Reads `~/.copilot/session-state/<uuid>/events.jsonl` → `Session` |
| `tests/fixtures/copilot_session.jsonl` | New | 6-line representative fixture |
| `tests/test_copilot_parser.py` | New | 19 tests for the parser |
| `tests/test_copilot_cli.py` | New | 7 tests for `--copilot` CLI paths |
| `src/cc_track/models.py` | Modified | Added `Turn.output`, `Turn.tool_count`; Copilot dot-format names to `MODEL_SHORT` |
| `src/cc_track/cli.py` | Modified | `--copilot` on all 6 commands, fixed `main()` routing, `_backfill_history(copilot=)` |
| `src/cc_track/live.py` | Modified | `run_live_loop(copilot=False)` param for live-report dispatch |
| `tests/test_models.py` | Modified | 8 new `short_model` tests |
| `progress.md` | Modified | Tasks C1–C5 tracked and ticked |

---

## Skills Used

### 1. `writing-plans`
**Triggered by:** User's initial feature request  
**What it did:** Explored codebase, discovered Copilot event schema by reading real `events.jsonl` files, produced a structured plan with code snippets for every task  
**Value:** Plan quality determined everything downstream — having exact function signatures and test assertions in the plan made subagent delegation reliable

### 2. `using-git-worktrees`
**Triggered by:** User saying "implement it in a new feature branch"  
**What it did:** Added `.worktrees/` to `.gitignore`, created isolated worktree at `.worktrees/feat-copilot` on `feat/copilot-support`  
**Value:** Kept `main` clean while work was in progress; subagents worked in isolation

### 3. `subagent-driven-development`
**Triggered by:** User saying "implement it"  
**What it did:** Dispatched one subagent per task, then a spec compliance review and a code quality review after each  
**Value:** Each task ran in a fresh context with no accumulated noise; quality gates caught real bugs before merge

### 4. `finishing-a-development-branch`
**Triggered by:** All tasks complete  
**What it did:** Verified tests, presented 4 options, merged to main, removed worktree  
**Value:** Clean handoff; worktree cleanup automated

---

## What Went Wrong and How It Was Fixed

### Problem 1 — C3 initial implementation diverged from spec
**What happened:** The C3 subagent returned a valid, internally consistent implementation but diverged from the spec in 6 ways: `_parse_copilot_events` returned an 8-tuple instead of a `Session`, `load_copilot_session` had an extra parameter, `find_latest_copilot`/`all_copilot_sessions` used `base=` not `base_dir=`, and `all_copilot_sessions` returned path tuples not `Session` objects.

**Root cause:** The tests (C2) were written before the `Session` model was studied carefully. Both the C2 tests and C3 implementation were mutually consistent but both wrong against spec. The spec reviewer caught it because it compared against the spec document, not against the tests.

**Fix:** Dispatched a fix subagent with explicit instructions on each violation. Required 2 rounds of spec review (a `_project_from_events_file` function was also found missing in round 2).

**Lesson for prompts:** In C2 (failing tests), explicitly instruct the subagent to read `models.py` first and use actual `Session`/`Turn` field names in assertions. Don't let the test author invent an API — the spec should specify it exactly.

---

### Problem 2 — `Turn.cumulative_input` populated with wrong data
**What happened:** The code quality reviewer caught that `_parse_copilot_events` set `cumulative_input=cumulative_output` — output tokens were being placed in the input-token field. This would silently corrupt scoring and charts for all Copilot sessions.

**Root cause:** Per-turn input tokens are unavailable in Copilot events (only aggregate input appears in `session.shutdown`). The implementer correctly tracked this but placed the cumulative output sum in the wrong field as a proxy. The existing test asserted the bug (`turns[0].cumulative_input == 223`) because it was written to match the implementation.

**Fix:** `cumulative_input=0` (input simply unavailable per turn); test updated to assert `== 0`.

**Lesson for prompts:** In the C3 spec, explicitly state: "Set `cumulative_input=0` — per-turn input is unavailable. Do not use output tokens as a proxy." The spec was ambiguous about what to do when data is absent.

---

### Problem 3 — `_read_jsonl` duplicated from `parser.py`
**What happened:** The C3 implementer copied `_read_jsonl` verbatim from `parser.py` instead of importing it.

**Root cause:** The subagent wasn't told about the existing function. The spec said "follow `parser.py` patterns" but didn't say "import `_read_jsonl` from `parser.py`".

**Fix:** Delete duplicate, add `from cc_track.parser import _read_jsonl`.

**Lesson for prompts:** Explicitly call out shared utilities: "Import `_read_jsonl` from `parser.py` — do not duplicate it."

---

### Problem 4 — `run_live_loop` ignored `--copilot` flag
**What happened:** `cmd_live_report --copilot` correctly resolved the initial Copilot session path but then called `run_live_loop(path, ...)` which internally used the hardcoded Claude Code parser for all refresh ticks.

**Root cause:** `run_live_loop` is in `live.py` — a module the C5 spec mentioned but didn't detail. The subagent updated the call site in `cli.py` but didn't trace the function body in `live.py`.

**Fix:** Add `copilot: bool = False` to `run_live_loop`, dispatch `find_latest_copilot`/`load_copilot_session` when set, update call site.

**Lesson for prompts:** For C5, explicitly list `live.py::run_live_loop` as a file that needs changing, not just `cli.py`. Cross-file side effects must be spelled out in the spec.

---

### Problem 5 — `cmd_trends --copilot` silently ignored the flag
**What happened:** `cmd_trends` accepted `copilot: CopilotFlag = False` but never used it — history backfill wasn't called, so Copilot-only sessions were silently omitted from trend output.

**Root cause:** The C5 spec listed `_backfill_history(copilot=copilot)` as a pattern for `cmd_report` but didn't explicitly require it for `cmd_trends`.

**Fix:** Add `_backfill_history(copilot=copilot)` to `cmd_trends`.

**Lesson for prompts:** List every command that calls `_backfill_history` in the spec. When a change applies to "all N commands", enumerate them — don't rely on the subagent generalising.

---

## Token / Iteration Count

| Task | Implementation rounds | Spec review rounds | Quality review rounds | Total agent calls |
|---|---|---|---|---|
| C1 (fixture) | 1 | — | — | 1 |
| C2 (failing tests) | 1 | — | — | 1 |
| C3 (parser) | 1 impl + 3 fix rounds | 3 rounds | 2 rounds | 9 |
| C4 (model names) | Done inline (no subagent) | — | — | 0 |
| C5 (CLI flag) | 1 impl + 1 fix round | 1 round | 2 rounds | 5 |
| **Total** | | | | **~16** |

C3 was the most expensive task (9 agent calls). The three fix rounds were all caused by spec gaps (wrong return type, missing function, wrong field usage) that could have been prevented with a more precise spec.

---

## Recommendations for Future Sessions

### 1. Spec must specify exact return types and field names
The biggest driver of rework was the C3 implementation returning a tuple instead of a `Session`. The plan said "return `Session(...)`" but didn't include the actual field names from `models.py`. Always include a concrete example:
```python
return Session(sid=..., project=..., t_start=..., models={...}, turns_timeline=[...])
```

### 2. Explicitly list all files that need changing
C5 cost an extra review round because `live.py::run_live_loop` wasn't mentioned. For any task touching multiple files, enumerate every file and every function in the spec.

### 3. State what NOT to do
"Don't duplicate `_read_jsonl`" is cheaper to write than a fix round. When a shared utility exists, name it and say "import, don't copy".

### 4. Test subagent should read models before writing assertions
C2 wrote tests using invented attribute names. Instruct the C2 subagent: "Read `models.py` first. Use actual field names in all assertions."

### 5. Use inline implementation for trivial tasks
C4 (adding 5 dict entries) was done inline in ~5 minutes with no subagent. C1 (creating a fixture file) could also be done inline. Reserve subagents for tasks with >20 lines of new logic.

### 6. Spec reviewer pays off even when implementation looks correct
The quality reviewer caught the `cumulative_input` bug that the tests were actively hiding. Two-stage review (spec then quality) is worth the tokens for any new module.
