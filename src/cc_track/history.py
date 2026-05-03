from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

HISTORY_FILE = Path.home() / ".local" / "share" / "cc-track" / "history.jsonl"


@dataclass
class SessionSummary:
    sid: str
    date: str
    project: str
    score: int
    grade: str
    session_type: str
    total_tokens: int
    cache_rate: float
    sub_agent_pct: float
    turn_count: int
    duration_seconds: Optional[float]


def save_summary(
    summary: SessionSummary,
    history_file: Path = HISTORY_FILE,
) -> None:
    history_file.parent.mkdir(parents=True, exist_ok=True)
    with open(history_file, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(asdict(summary)) + "\n")


def load_history(
    limit: int = 50,
    history_file: Path = HISTORY_FILE,
) -> list[SessionSummary]:
    if not history_file.exists():
        return []
    rows: list[SessionSummary] = []
    with open(history_file, encoding="utf-8") as fh:
        for line in fh:
            stripped = line.strip()
            if stripped:
                try:
                    rows.append(SessionSummary(**json.loads(stripped)))
                except (json.JSONDecodeError, TypeError):
                    pass
    return rows[-limit:]


def session_already_saved(
    sid: str,
    history_file: Path = HISTORY_FILE,
) -> bool:
    if not history_file.exists():
        return False
    with open(history_file, encoding="utf-8") as fh:
        for line in fh:
            stripped = line.strip()
            if stripped:
                try:
                    if json.loads(stripped).get("sid") == sid:
                        return True
                except json.JSONDecodeError:
                    pass
    return False
