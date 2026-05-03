from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from cc_track.models import AgentInfo, Session, Toks, Turn

CLAUDE_DIR = Path.home() / ".claude"
PROJECTS_DIR = CLAUDE_DIR / "projects"


def _parse_usage(usage: dict) -> Toks:
    return Toks(
        inp=usage.get("input_tokens", 0),
        out=usage.get("output_tokens", 0),
        cache_w=usage.get("cache_creation_input_tokens", 0),
        cache_r=usage.get("cache_read_input_tokens", 0),
    )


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


def digest(
    rows: list[dict],
) -> tuple[
    dict[str, Toks],
    dict[str, int],
    int,
    list[Turn],
    Optional[datetime],
    Optional[datetime],
]:
    """Parse a list of JSONL rows; handles both Format A (main session) and Format B (subagent)."""
    models: dict[str, Toks] = {}
    tools: dict[str, int] = {}
    turns: list[Turn] = []
    turn_count = 0
    cumulative_input = 0
    t_start: Optional[datetime] = None
    t_end: Optional[datetime] = None

    for row in rows:
        ts = row.get("timestamp")
        if ts:
            try:
                t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                if t_start is None or t < t_start:
                    t_start = t
                if t_end is None or t > t_end:
                    t_end = t
            except ValueError:
                pass

        row_type = row.get("type")
        msg_data: Optional[dict] = None

        if row_type == "assistant":
            msg_data = row.get("message")
        elif row_type == "message" and row.get("role") == "assistant":
            msg_data = row

        if msg_data:
            model = msg_data.get("model", "unknown")
            toks = _parse_usage(msg_data.get("usage", {}))

            models[model] = models.get(model, Toks()) + toks
            turn_count += 1
            cumulative_input += toks.inp + toks.cache_w
            turns.append(Turn(index=turn_count, cumulative_input=cumulative_input))

            for block in msg_data.get("content", []):
                if block.get("type") == "tool_use":
                    name = block.get("name", "unknown")
                    tools[name] = tools.get(name, 0) + 1

    return models, tools, turn_count, turns, t_start, t_end


def load_session(path: Path, project: str) -> Session:
    sid = path.stem
    session = Session(sid=sid, project=project)

    rows = _read_jsonl(path)
    models, tools, turn_count, turns, t_start, t_end = digest(rows)

    session.models = models
    session.tools = tools
    session.turn_count = turn_count
    session.turns_timeline = turns
    session.t_start = t_start
    session.t_end = t_end

    for t in models.values():
        session.total += t

    sub_dir = path.parent / sid / "subagents"
    if sub_dir.is_dir():
        for meta_path in sorted(sub_dir.glob("agent-*.meta.json")):
            agent_id = meta_path.stem.replace(".meta", "")
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                meta = {}

            agent = AgentInfo(
                agent_id=agent_id,
                description=meta.get("description", ""),
                agent_type=meta.get("agentType", ""),
                model=meta.get("model", ""),
            )

            agent_jsonl = sub_dir / f"{agent_id}.jsonl"
            if agent_jsonl.is_file():
                a_models, a_tools, a_turns, _, _, _ = digest(_read_jsonl(agent_jsonl))
                agent.tools = a_tools
                agent.turn_count = a_turns
                for m, t in a_models.items():
                    agent.toks += t
                    if not agent.model:
                        agent.model = m

            session.agents.append(agent)

    return session


def find_latest(base: Optional[Path] = None) -> Optional[Path]:
    search = base or PROJECTS_DIR
    candidates = [
        f
        for f in search.rglob("*.jsonl")
        if "subagents" not in f.parts
    ]
    return max(candidates, key=lambda f: f.stat().st_mtime) if candidates else None


def all_sessions() -> list[tuple[Path, str]]:
    if not PROJECTS_DIR.exists():
        return []
    result: list[tuple[Path, str]] = []
    for project_dir in PROJECTS_DIR.iterdir():
        if project_dir.is_dir():
            for f in project_dir.glob("*.jsonl"):
                if f.is_file():
                    result.append((f, project_dir.name))
    result.sort(key=lambda x: x[0].stat().st_mtime, reverse=True)
    return result
