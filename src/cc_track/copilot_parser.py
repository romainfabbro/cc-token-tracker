from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from cc_track.models import Session, Toks, Turn

COPILOT_DIR: Path = Path.home() / ".copilot" / "session-state"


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
    str,
    str,
    dict[str, Toks],
    dict[str, int],
    int,
    list[Turn],
    datetime | None,
    datetime | None,
]:
    session_id = ""
    project = ""
    models: dict[str, Toks] = {}
    tools: dict[str, int] = {}
    turn_count = 0
    cumulative_output = 0
    turns: list[Turn] = []
    t_start: datetime | None = None
    t_end: datetime | None = None
    shutdown_models: dict | None = None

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

        event_type = event.get("type")
        data = event.get("data") or {}

        if event_type == "session.start":
            session_id = data.get("sessionId", "")
            ctx = data.get("context") or {}
            repo = ctx.get("repository", "")
            if repo and "/" in repo:
                project = repo.split("/", 1)[1]
            else:
                cwd = ctx.get("cwd", "")
                project = Path(cwd).name if cwd else ""

        elif event_type == "assistant.message":
            turn_count += 1
            cumulative_output += data.get("outputTokens", 0)
            turns.append(Turn(index=turn_count, cumulative_input=cumulative_output))
            for req in data.get("toolRequests") or []:
                name = req.get("name", "unknown")
                tools[name] = tools.get(name, 0) + 1

        elif event_type == "session.shutdown":
            shutdown_models = data.get("modelMetrics")

    if shutdown_models:
        for model_name, metrics in shutdown_models.items():
            usage = metrics.get("usage", {})
            models[model_name] = Toks(
                inp=usage.get("inputTokens", 0),
                out=usage.get("outputTokens", 0),
                cache_w=usage.get("cacheWriteTokens", 0),
                cache_r=usage.get("cacheReadTokens", 0),
            )
    elif turns:
        prev = 0
        total_out = 0
        for turn in turns:
            total_out += turn.cumulative_input - prev
            prev = turn.cumulative_input
        if total_out:
            models["__copilot__"] = Toks(out=total_out)

    return session_id, project, models, tools, turn_count, turns, t_start, t_end


def _project_from_events_file(path: Path) -> str:
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    row = json.loads(stripped)
                except json.JSONDecodeError:
                    continue
                if row.get("type") == "session.start":
                    data = row.get("data") or {}
                    ctx = data.get("context") or {}
                    repo = ctx.get("repository", "")
                    if repo and "/" in repo:
                        return repo.split("/", 1)[1]
                    cwd = ctx.get("cwd", "")
                    if cwd:
                        return Path(cwd).name
                    break
    except (OSError, PermissionError):
        pass
    return path.parent.name


def load_copilot_session(path: Path, project: str) -> Session:
    events = _read_jsonl(path)
    parsed = _parse_copilot_events(events)
    sid, detected_project, models, tools, turn_count, turns, t_start, t_end = parsed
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


def find_latest_copilot(base: Path | None = None) -> Path | None:
    search = base or COPILOT_DIR
    if not search.exists():
        return None
    candidates = [
        d / "events.jsonl"
        for d in search.iterdir()
        if d.is_dir() and (d / "events.jsonl").is_file()
    ]
    return max(candidates, key=lambda f: f.stat().st_mtime) if candidates else None


def all_copilot_sessions(base: Path | None = None) -> list[tuple[Path, str]]:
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
