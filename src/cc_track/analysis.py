from __future__ import annotations

from typing import Optional

from cc_track.history import SessionSummary
from cc_track.models import Session, Toks, Turn, fmt_n

_CODING_TOOLS = {"Bash", "Edit", "Write"}
_RESEARCH_TOOLS = {"WebSearch", "WebFetch"}
_REFACTOR_TOOLS = {"Edit", "Read", "TodoWrite"}


def _context_control_score(timeline: list[Turn], total_inp: int) -> float:
    if total_inp < 5000 or len(timeline) < 3:
        return 20.0

    growths = [
        timeline[i].cumulative_input - timeline[i - 1].cumulative_input
        for i in range(1, len(timeline))
    ]
    if not growths:
        return 20.0

    mid = max(len(growths) // 2, 1)
    first_half = growths[:mid]
    second_half = growths[mid:]

    if not second_half:
        return 20.0

    first_avg = sum(first_half) / len(first_half)
    second_avg = sum(second_half) / len(second_half)

    acceleration = second_avg / max(first_avg, 1)
    penalty = min(max(acceleration - 1.0, 0.0), 2.0) / 2.0
    return (1.0 - penalty) * 25.0


def score_session(session: Session) -> tuple[int, str]:
    tt = session.total

    cache_score = min(tt.hit_rate() / 0.6, 1.0) * 35

    processed_inp = tt.inp + tt.cache_w
    output_ratio = tt.out / max(processed_inp, 1)
    output_score = min(output_ratio / 0.25, 1.0) * 25

    context_score = _context_control_score(session.turns_timeline, tt.inp)

    sub_total = session.agents_total().total
    sub_pct = sub_total / max(tt.total, 1)
    sub_score = max(0.0, 1.0 - max(0.0, sub_pct - 0.4)) * 15

    total = int(cache_score + output_score + context_score + sub_score)
    total = max(0, min(100, total))
    grade = "A" if total >= 85 else "B" if total >= 70 else "C" if total >= 55 else "D" if total >= 40 else "F"
    return total, grade


def classify_session(tools: dict[str, int]) -> str:
    if not tools:
        return "mixed"

    total = sum(tools.values())
    if total == 0:
        return "mixed"

    agent_calls = tools.get("Agent", 0)
    if agent_calls / total > 0.30:
        return "agent-heavy"

    coding = sum(tools.get(t, 0) for t in _CODING_TOOLS)
    research = sum(tools.get(t, 0) for t in _RESEARCH_TOOLS)
    github = sum(v for k, v in tools.items() if k.startswith("mcp__github__"))
    refactor = sum(tools.get(t, 0) for t in _REFACTOR_TOOLS)

    scores: dict[str, int] = {
        "coding": coding,
        "research": research,
        "github": github,
        "refactor": refactor,
    }
    best = max(scores, key=lambda k: scores[k])
    if scores[best] / total > 0.40:
        return best
    return "mixed"


def compact_advice(timeline: list[Turn]) -> Optional[str]:
    if len(timeline) < 4:
        return None

    growths = [
        timeline[i].cumulative_input - timeline[i - 1].cumulative_input
        for i in range(1, len(timeline))
    ]

    for i in range(2, len(growths)):
        avg_before = sum(growths[:i]) / i
        if avg_before > 0 and growths[i] > 1.5 * avg_before:
            turn_num = i + 1
            tokens_at = timeline[i].cumulative_input
            return f"Turn {turn_num} ({fmt_n(tokens_at)} tokens) — that's when context growth accelerated"

    return None


def detect_patterns(history: list[SessionSummary]) -> list[str]:
    if len(history) < 3:
        return []

    recent = history[-10:]
    patterns: list[str] = []

    avg_cache = sum(s.cache_rate for s in recent) / len(recent)
    if avg_cache < 0.20:
        patterns.append("Cache hit rate is consistently <20% — restructure prompts to enable better caching")

    avg_sub = sum(s.sub_agent_pct for s in recent) / len(recent)
    if avg_sub > 0.50:
        patterns.append("Sub-agents consistently consume >50% of tokens — tighten sub-agent prompts")

    high_volume = sum(1 for s in recent if s.total_tokens > 50_000)
    if high_volume > len(recent) * 0.6:
        patterns.append("Context regularly exceeds 50k tokens — use /compact more aggressively")

    if len(history) >= 5:
        prev_avg = sum(s.score for s in history[-5:-1]) / 4
        trend = history[-1].score - prev_avg
        if trend > 5:
            patterns.append(f"Efficiency improving (+{trend:.0f} pts vs 4-session avg) 📈")
        elif trend < -5:
            patterns.append(f"Efficiency declining ({trend:.0f} pts vs 4-session avg)")

    return patterns


def build_insights(
    session: Session,
    history: list[SessionSummary],
) -> list[tuple[str, str]]:
    insights: list[tuple[str, str]] = []
    tt = session.total

    if tt.inp > 100_000:
        insights.append(("⚠", f"Very high input tokens ({fmt_n(tt.inp)}) — run /compact now"))
    elif tt.inp > 50_000:
        insights.append(("⚡", f"High input tokens ({fmt_n(tt.inp)}) — consider /compact"))

    if tt.total > 10_000 and tt.hit_rate() < 0.15:
        insights.append(("💡", f"Low cache hit rate ({tt.hit_rate()*100:.0f}%) — restructure prompts for caching"))

    sub_total = session.agents_total().total
    if tt.total > 0:
        sub_pct = sub_total / tt.total
        if sub_pct > 0.60:
            insights.append(("⚠", f"Sub-agents used {sub_pct*100:.0f}% of tokens — tighten sub-agent prompts"))

    advice = compact_advice(session.turns_timeline)
    if advice:
        insights.append(("💡", f"/compact tip: {advice}"))

    for msg in detect_patterns(history):
        insights.append(("💡", msg))

    if not insights:
        insights.append(("✓", "Session looks healthy — no major inefficiencies detected"))

    return insights
