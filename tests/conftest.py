from pathlib import Path

import pytest

from cc_track.history import SessionSummary
from cc_track.models import AgentInfo, Session, Toks, Turn

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES_DIR


@pytest.fixture
def sample_toks() -> Toks:
    return Toks(inp=12000, out=3000, cache_w=20000, cache_r=8000)


@pytest.fixture
def sample_session(sample_toks) -> Session:
    s = Session(sid="75604f95-16ab-4171-b55c-24cc380be5e8", project="-home-user-my-llm-wiki")
    s.total = sample_toks
    s.models = {"claude-sonnet-4-6": sample_toks}
    s.tools = {"Bash": 10, "Edit": 5, "Read": 8, "Agent": 2, "mcp__github__list_pull_requests": 1}
    s.turn_count = 6

    from datetime import datetime, timezone
    s.t_start = datetime(2026, 4, 30, 10, 0, 0, tzinfo=timezone.utc)
    s.t_end = datetime(2026, 4, 30, 10, 15, 0, tzinfo=timezone.utc)

    s.turns_timeline = [
        Turn(index=1, cumulative_input=5000),
        Turn(index=2, cumulative_input=10000),
        Turn(index=3, cumulative_input=16000),
        Turn(index=4, cumulative_input=24000),
        Turn(index=5, cumulative_input=28000),
        Turn(index=6, cumulative_input=32000),
    ]

    s.agents = [
        AgentInfo(
            agent_id="agent-abc",
            description="Explore the codebase structure",
            agent_type="Explore",
            model="claude-haiku-4-5-20251001",
            toks=Toks(inp=200, out=50, cache_w=5000, cache_r=0),
            tools={"Read": 4, "Bash": 2},
            turn_count=3,
        )
    ]
    return s


@pytest.fixture
def sample_history() -> list[SessionSummary]:
    return [
        SessionSummary(
            sid=f"sid-{i:02d}",
            date="2026-04-29",
            project="my-llm-wiki",
            score=65 + i * 2,
            grade="B",
            session_type="coding",
            total_tokens=40000,
            cache_rate=0.30,
            sub_agent_pct=0.20,
            turn_count=5,
            duration_seconds=400.0,
        )
        for i in range(5)
    ]
