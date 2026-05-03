from datetime import UTC, datetime

from cc_track.models import (
    AgentInfo,
    Session,
    Toks,
    Turn,
    bar,
    fmt_dur,
    fmt_n,
    short_model,
)

# ── Toks ──────────────────────────────────────────────────────────────────────

def test_toks_add():
    a = Toks(1, 2, 3, 4)
    b = Toks(10, 20, 30, 40)
    assert a + b == Toks(11, 22, 33, 44)


def test_toks_iadd():
    a = Toks(1, 2, 3, 4)
    a += Toks(10, 20, 30, 40)
    assert a == Toks(11, 22, 33, 44)


def test_toks_add_does_not_mutate():
    a = Toks(1, 2, 3, 4)
    _ = a + Toks(10, 20, 30, 40)
    assert a == Toks(1, 2, 3, 4)


def test_toks_total():
    assert Toks(1, 2, 3, 4).total == 10


def test_toks_total_zeros():
    assert Toks().total == 0


def test_toks_hit_rate_zero_denom():
    assert Toks(0, 0, 0, 0).hit_rate() == 0.0


def test_toks_hit_rate_full_cache():
    # cache_r=50, inp=0, cache_w=0 → denom=50 → 1.0
    assert Toks(inp=0, out=5, cache_w=0, cache_r=50).hit_rate() == 1.0


def test_toks_hit_rate_partial():
    # cache_r=50, inp=30, cache_w=20 → denom=100 → 0.5
    t = Toks(inp=30, out=0, cache_w=20, cache_r=50)
    assert t.hit_rate() == 0.5


def test_toks_hit_rate_no_cache():
    t = Toks(inp=100, out=50, cache_w=0, cache_r=0)
    assert t.hit_rate() == 0.0


# ── Turn ──────────────────────────────────────────────────────────────────────

def test_turn_fields():
    t = Turn(index=3, cumulative_input=15000)
    assert t.index == 3
    assert t.cumulative_input == 15000


# ── Session ───────────────────────────────────────────────────────────────────

def test_session_display_project_strips_prefix():
    s = Session(sid="abc", project="-home-user-my-llm-wiki")
    assert s.display_project() == "my-llm-wiki"


def test_session_display_project_strips_different_user():
    s = Session(sid="abc", project="-home-alice-my-project")
    assert s.display_project() == "my-project"


def test_session_display_project_empty_fallback():
    s = Session(sid="abc", project="")
    assert s.display_project() == ""


def test_session_display_project_no_home_prefix():
    s = Session(sid="abc", project="some-project")
    assert s.display_project() == "some-project"


def test_session_agents_total_empty():
    s = Session(sid="abc", project="p")
    assert s.agents_total() == Toks()


def test_session_agents_total_sums_correctly():
    s = Session(sid="abc", project="p")
    s.agents = [
        AgentInfo(agent_id="a1", toks=Toks(100, 50, 200, 0)),
        AgentInfo(agent_id="a2", toks=Toks(10, 5, 0, 80)),
    ]
    assert s.agents_total() == Toks(110, 55, 200, 80)


def test_session_duration_none_when_no_times():
    s = Session(sid="abc", project="p")
    assert s.duration_seconds() is None


def test_session_duration_none_when_only_start():
    s = Session(sid="abc", project="p")
    s.t_start = datetime(2026, 4, 30, 10, 0, 0, tzinfo=UTC)
    assert s.duration_seconds() is None


def test_session_duration_seconds():
    s = Session(sid="abc", project="p")
    s.t_start = datetime(2026, 4, 30, 10, 0, 0, tzinfo=UTC)
    s.t_end = datetime(2026, 4, 30, 10, 5, 30, tzinfo=UTC)
    assert s.duration_seconds() == 330.0


# ── fmt_n ─────────────────────────────────────────────────────────────────────

def test_fmt_n_small():
    assert fmt_n(500) == "500"


def test_fmt_n_zero():
    assert fmt_n(0) == "0"


def test_fmt_n_kilo():
    assert fmt_n(1500) == "1.5k"


def test_fmt_n_exact_kilo():
    assert fmt_n(1000) == "1.0k"


def test_fmt_n_mega():
    assert fmt_n(1_500_000) == "1.5M"


# ── fmt_dur ───────────────────────────────────────────────────────────────────

def test_fmt_dur_seconds():
    assert fmt_dur(45.0) == "45s"


def test_fmt_dur_minutes():
    assert fmt_dur(90.0) == "1m 30s"


def test_fmt_dur_hours():
    assert fmt_dur(3661.0) == "1h 1m"


# ── bar ───────────────────────────────────────────────────────────────────────

def test_bar_empty():
    assert bar(0.0, 10) == "░░░░░░░░░░"


def test_bar_full():
    assert bar(1.0, 10) == "██████████"


def test_bar_half():
    assert bar(0.5, 10) == "█████░░░░░"


def test_bar_clamps_above_one():
    assert bar(2.0, 4) == "████"


def test_bar_clamps_below_zero():
    assert bar(-0.5, 4) == "░░░░"


# ── short_model ───────────────────────────────────────────────────────────────

def test_short_model_claude_code_format():
    assert short_model("claude-sonnet-4-6") == "Sonnet 4.6"
    assert short_model("claude-opus-4-7") == "Opus 4.7"
    assert short_model("claude-haiku-4-5") == "Haiku 4.5"


def test_short_model_copilot_dot_format():
    assert short_model("claude-sonnet-4.6") == "Sonnet 4.6"
    assert short_model("claude-sonnet-4.5") == "Sonnet 4.5"
    assert short_model("claude-haiku-4.5") == "Haiku 4.5"
    assert short_model("claude-opus-4.7") == "Opus 4.7"
    assert short_model("claude-opus-4.5") == "Opus 4.5"


def test_short_model_unknown_passthrough():
    assert short_model("some-unknown-model") == "some-unknown-model"
