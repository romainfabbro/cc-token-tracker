import pytest

from cc_track.analysis import (
    _context_control_score,
    build_insights,
    classify_session,
    compact_advice,
    detect_patterns,
    score_session,
)
from cc_track.history import SessionSummary
from cc_track.models import AgentInfo, Session, Toks, Turn


# ── helpers ───────────────────────────────────────────────────────────────────

def make_session(
    inp=0, out=0, cache_w=0, cache_r=0,
    tools=None, agents=None, timeline=None,
) -> Session:
    s = Session(sid="test", project="-home-user-test")
    s.total = Toks(inp=inp, out=out, cache_w=cache_w, cache_r=cache_r)
    s.models = {"claude-sonnet-4-6": s.total}
    s.tools = tools or {}
    s.agents = agents or []
    s.turns_timeline = timeline or []
    s.turn_count = len(timeline) if timeline else 0
    return s


def make_timeline(inputs: list[int]) -> list[Turn]:
    cum = 0
    turns = []
    for i, v in enumerate(inputs, 1):
        cum += v
        turns.append(Turn(index=i, cumulative_input=cum))
    return turns


def make_summary(
    score=70, cache_rate=0.35, sub_agent_pct=0.20, total_tokens=30000
) -> SessionSummary:
    return SessionSummary(
        sid="x", date="2026-04-30", project="p",
        score=score, grade="B", session_type="coding",
        total_tokens=total_tokens, cache_rate=cache_rate,
        sub_agent_pct=sub_agent_pct, turn_count=5, duration_seconds=300.0,
    )


# ── score_session ─────────────────────────────────────────────────────────────

def test_score_empty_session():
    s = make_session()
    score, grade = score_session(s)
    assert isinstance(score, int)
    assert grade in ("A", "B", "C", "D", "F")


def test_score_perfect_cache():
    # high cache read, good output ratio, no sub-agents
    s = make_session(inp=0, out=5000, cache_w=0, cache_r=50000)
    score, grade = score_session(s)
    assert score >= 70  # cache=35, output ratio high, context 20pts, sub 15pts


def test_score_grade_a():
    s = make_session(inp=100, out=5000, cache_w=0, cache_r=50000)
    score, grade = score_session(s)
    assert grade == "A"
    assert score >= 85


def test_score_grade_boundaries():
    # All zeroes → some default score
    s = make_session()
    score, grade = score_session(s)
    # Just confirm it maps correctly
    if score >= 85:
        assert grade == "A"
    elif score >= 70:
        assert grade == "B"
    elif score >= 55:
        assert grade == "C"
    elif score >= 40:
        assert grade == "D"
    else:
        assert grade == "F"


def test_score_high_subagent_penalty():
    agents = [AgentInfo(agent_id="a1", toks=Toks(inp=900, out=100, cache_w=0, cache_r=0))]
    s = make_session(inp=100, out=10, cache_w=0, cache_r=0, agents=agents)
    s.total = Toks(inp=100, out=10, cache_w=0, cache_r=0)
    score, _ = score_session(s)
    # sub_pct = 1000/1010 ≈ 99% → heavy penalty on sub component
    s2 = make_session(inp=100, out=10, cache_w=0, cache_r=0)
    score_no_agents, _ = score_session(s2)
    assert score < score_no_agents


def test_score_is_clamped_0_100():
    s = make_session(inp=0, out=0, cache_w=0, cache_r=0)
    score, _ = score_session(s)
    assert 0 <= score <= 100


# ── _context_control_score ────────────────────────────────────────────────────

def test_context_score_insufficient_data_few_turns():
    timeline = make_timeline([1000, 1000])  # only 2 turns
    assert _context_control_score(timeline, 10000) == 20.0


def test_context_score_insufficient_data_low_tokens():
    timeline = make_timeline([100, 200, 300])
    assert _context_control_score(timeline, 300) == 20.0  # total_inp < 5000


def test_context_score_flat_growth():
    # Uniform growth → no acceleration → high score
    timeline = make_timeline([1000, 1000, 1000, 1000, 1000, 1000])
    score = _context_control_score(timeline, 6000)
    assert score >= 20.0


def test_context_score_accelerating():
    # Second half grows 5x faster
    timeline = make_timeline([500, 500, 500, 2500, 2500, 2500])
    score = _context_control_score(timeline, 9000)
    flat_timeline = make_timeline([1000, 1000, 1000, 1000, 1000, 1000])
    flat_score = _context_control_score(flat_timeline, 6000)
    assert score < flat_score


# ── classify_session ──────────────────────────────────────────────────────────

def test_classify_coding():
    tools = {"Bash": 10, "Edit": 5, "Write": 2}
    assert classify_session(tools) == "coding"


def test_classify_research():
    tools = {"WebSearch": 8, "WebFetch": 4, "Read": 2}
    assert classify_session(tools) == "research"


def test_classify_github():
    tools = {"mcp__github__list_pull_requests": 5, "mcp__github__add_issue_comment": 3}
    assert classify_session(tools) == "github"


def test_classify_agent_heavy():
    tools = {"Agent": 6, "Bash": 5, "Read": 4}
    assert classify_session(tools) == "agent-heavy"


def test_classify_mixed():
    # No single category dominates; each bucket below 40% threshold
    tools = {"Bash": 2, "WebSearch": 2, "mcp__github__list_prs": 2, "TodoWrite": 2, "Read": 2}
    assert classify_session(tools) == "mixed"


def test_classify_empty():
    result = classify_session({})
    assert result in ("mixed", "empty", "mixed")  # no crash


# ── compact_advice ────────────────────────────────────────────────────────────

def test_compact_advice_too_short():
    assert compact_advice(make_timeline([1000, 2000, 3000])) is None


def test_compact_advice_no_inflection():
    # Linear growth — no sudden jump
    result = compact_advice(make_timeline([1000, 1000, 1000, 1000, 1000, 1000]))
    assert result is None


def test_compact_advice_detects_inflection():
    # Growth jumps 4x at turn 5 (index 4)
    timeline = make_timeline([500, 500, 500, 500, 2000, 2000])
    result = compact_advice(timeline)
    assert result is not None
    assert "Turn" in result
    assert "tokens" in result


def test_compact_advice_returns_turn_number(tmp_path):
    # growths (deltas between cumulative inputs): [500, 500, 2000, 500]
    # i=2: avg_before = mean([500,500]) = 500, growths[2]=2000 > 750 → trigger at turn 3
    timeline = make_timeline([500, 500, 500, 2000, 500])
    result = compact_advice(timeline)
    assert result is not None
    assert "Turn 3" in result


# ── detect_patterns ───────────────────────────────────────────────────────────

def test_detect_no_patterns_insufficient_history():
    history = [make_summary() for _ in range(2)]
    assert detect_patterns(history) == []


def test_detect_low_cache():
    history = [make_summary(cache_rate=0.05) for _ in range(5)]
    patterns = detect_patterns(history)
    assert any("Cache" in p for p in patterns)


def test_detect_sub_agent_overuse():
    history = [make_summary(sub_agent_pct=0.70) for _ in range(5)]
    patterns = detect_patterns(history)
    assert any("Sub-agent" in p for p in patterns)


def test_detect_context_overload():
    history = [make_summary(total_tokens=80_000) for _ in range(5)]
    patterns = detect_patterns(history)
    assert any("50k" in p for p in patterns)


def test_detect_improving():
    history = (
        [make_summary(score=60)] * 4
        + [make_summary(score=80)]
    )
    patterns = detect_patterns(history)
    assert any("improving" in p for p in patterns)


def test_detect_declining():
    history = (
        [make_summary(score=80)] * 4
        + [make_summary(score=60)]
    )
    patterns = detect_patterns(history)
    assert any("declining" in p for p in patterns)


def test_detect_no_issue_with_good_history():
    history = [make_summary(score=75, cache_rate=0.40, sub_agent_pct=0.20, total_tokens=20000)
               for _ in range(5)]
    patterns = detect_patterns(history)
    # No negative patterns (could have improving trend if scores vary)
    negative = [p for p in patterns if "declining" in p or "consistently" in p or "regularly" in p]
    assert negative == []


# ── build_insights ────────────────────────────────────────────────────────────

def test_insights_healthy_session():
    s = make_session(inp=5000, out=2000, cache_w=0, cache_r=15000)
    icons_msgs = build_insights(s, [])
    icons = [i for i, _ in icons_msgs]
    assert "✓" in icons


def test_insights_high_input_tokens_urgent():
    s = make_session(inp=110_000, out=1000, cache_w=0, cache_r=0)
    insights = build_insights(s, [])
    assert any("⚠" == icon for icon, _ in insights)
    assert any("compact now" in msg.lower() for _, msg in insights)


def test_insights_high_input_tokens_warning():
    s = make_session(inp=60_000, out=1000, cache_w=0, cache_r=0)
    insights = build_insights(s, [])
    assert any("⚡" == icon for icon, _ in insights)


def test_insights_compact_hint_included():
    timeline = make_timeline([500, 500, 500, 2000, 500])
    s = make_session(inp=4000, out=200, cache_w=0, cache_r=0, timeline=timeline)
    insights = build_insights(s, [])
    assert any("compact" in msg.lower() for _, msg in insights)


def test_insights_no_duplicate_healthy(tmp_path):
    s = make_session(inp=5000, out=2000, cache_w=0, cache_r=15000)
    insights = build_insights(s, [])
    healthy = [(i, m) for i, m in insights if "✓" in i]
    assert len(healthy) == 1  # exactly one healthy message
