from __future__ import annotations

import json
from datetime import UTC, datetime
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


def _project_from_events_file(path: Path) -> str:
    """Extract project name from events.jsonl by finding first session.start event.
    
    Fast path that stops after finding the first session.start event.
    Returns project name from repository field (last part after /) or cwd basename.
    Falls back to "unknown" if neither is available.
    """
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("type") == "session.start":
                data = row.get("data", {})
                repo = data.get("context", {}).get("repository", "")
                if repo and "/" in repo:
                    return repo.split("/")[-1]
                cwd = data.get("context", {}).get("cwd", "")
                return Path(cwd).name if cwd else "unknown"
    return "unknown"


def _parse_copilot_events(events: list[dict]) -> Session:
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
            out_tokens = data.get("outputTokens", 0)
            cumulative_output += out_tokens
            tool_requests = data.get("toolRequests") or []
            turns.append(
                Turn(
                    index=turn_count,
                    cumulative_input=cumulative_output,
                    output=out_tokens,
                    tool_count=len(tool_requests),
                )
            )
            for req in tool_requests:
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
        total_out = sum(turn.output for turn in turns)
        if total_out:
            models["__copilot__"] = Toks(out=total_out)

    session = Session(
        sid=session_id,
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


def load_copilot_session(path: Path) -> Session:
    events = _read_jsonl(path)
    session = _parse_copilot_events(events)
    if not session.sid:
        session.sid = path.parent.name
    return session


def find_latest_copilot(base_dir: Path | None = None) -> Path | None:
    search = base_dir or COPILOT_DIR
    if not search.exists():
        return None
    candidates = [
        d / "events.jsonl"
        for d in search.iterdir()
        if d.is_dir() and (d / "events.jsonl").is_file()
    ]
    return max(candidates, key=lambda f: f.stat().st_mtime) if candidates else None


def all_copilot_sessions(base_dir: Path | None = None) -> list[Session]:
    search = base_dir or COPILOT_DIR
    if not search.exists():
        return []
    sessions: list[Session] = []
    for d in search.iterdir():
        if d.is_dir():
            ef = d / "events.jsonl"
            if ef.is_file():
                try:
                    sessions.append(load_copilot_session(ef))
                except Exception:
                    pass
    sessions.sort(
        key=lambda s: s.t_start or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    )
    return sessions

