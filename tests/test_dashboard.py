from pathlib import Path

import plotly.graph_objects as go

from cc_track.dashboard import (
    _fig_agent_bar,
    _fig_context_growth,
    _fig_growth_rate,
    _fig_history_cache,
    _fig_history_score,
    _fig_history_subagent_area,
    _fig_history_tokens,
    _fig_history_type_pie,
    _fig_score_radar,
    _fig_token_donut,
    _fig_tokens_by_model,
    _fig_tool_bar,
    _fig_tool_split,
    build_report,
)

# ── Per-session chart smoke tests ─────────────────────────────────────────────


def test_token_donut_returns_figure(sample_session):
    fig = _fig_token_donut(sample_session)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 1
    assert fig.data[0].type == "pie"


def test_tokens_by_model_returns_figure(sample_session):
    fig = _fig_tokens_by_model(sample_session)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 4  # inp, out, cache_w, cache_r


def test_tokens_by_model_empty(sample_session):
    sample_session.models = {}
    fig = _fig_tokens_by_model(sample_session)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 0


def test_context_growth_returns_figure(sample_session):
    fig = _fig_context_growth(sample_session)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) >= 1


def test_context_growth_empty_timeline(sample_session):
    sample_session.turns_timeline = []
    fig = _fig_context_growth(sample_session)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 0


def test_growth_rate_returns_figure(sample_session):
    fig = _fig_growth_rate(sample_session)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 1
    assert fig.data[0].type == "bar"


def test_growth_rate_insufficient_turns(sample_session):
    sample_session.turns_timeline = sample_session.turns_timeline[:1]
    fig = _fig_growth_rate(sample_session)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 0


def test_score_radar_returns_figure(sample_session):
    fig = _fig_score_radar(sample_session)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 1
    assert fig.data[0].type == "scatterpolar"


def test_tool_bar_returns_figure(sample_session):
    fig = _fig_tool_bar(sample_session)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 1
    assert fig.data[0].type == "bar"


def test_tool_bar_empty(sample_session):
    sample_session.tools = {}
    fig = _fig_tool_bar(sample_session)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 0


def test_tool_split_returns_figure(sample_session):
    fig = _fig_tool_split(sample_session)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 1
    assert fig.data[0].type == "pie"


def test_tool_split_empty(sample_session):
    sample_session.tools = {}
    fig = _fig_tool_split(sample_session)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 0


def test_agent_bar_returns_figure(sample_session):
    fig = _fig_agent_bar(sample_session)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 1
    assert fig.data[0].type == "bar"


def test_agent_bar_no_agents(sample_session):
    sample_session.agents = []
    fig = _fig_agent_bar(sample_session)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 0


# ── Cross-session chart smoke tests ──────────────────────────────────────────


def test_history_score_returns_figure(sample_history):
    fig = _fig_history_score(sample_history)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 2  # line + markers


def test_history_tokens_returns_figure(sample_history):
    fig = _fig_history_tokens(sample_history)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 1


def test_history_cache_returns_figure(sample_history):
    fig = _fig_history_cache(sample_history)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 1


def test_history_type_pie_returns_figure(sample_history):
    fig = _fig_history_type_pie(sample_history)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 1
    assert fig.data[0].type == "pie"


def test_history_subagent_area_returns_figure(sample_history):
    fig = _fig_history_subagent_area(sample_history)
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 1


# ── build_report integration tests ───────────────────────────────────────────


def test_build_report_creates_file(tmp_path, sample_session, sample_history):
    out = tmp_path / "report.html"
    result = build_report(sample_session, sample_history, output_path=out)
    assert result == out
    assert out.exists()


def test_build_report_contains_session_id(tmp_path, sample_session, sample_history):
    out = tmp_path / "report.html"
    build_report(sample_session, sample_history, output_path=out)
    content = out.read_text()
    assert "75604f95" in content


def test_build_report_contains_plotly(tmp_path, sample_session, sample_history):
    out = tmp_path / "report.html"
    build_report(sample_session, sample_history, output_path=out)
    content = out.read_text()
    assert "plotly" in content.lower()


def test_build_report_no_history_omits_trends(tmp_path, sample_session):
    out = tmp_path / "report_no_hist.html"
    build_report(sample_session, [], output_path=out)
    content = out.read_text()
    assert "Historical Trends" not in content


def test_build_report_with_history_includes_trends(tmp_path, sample_session, sample_history):
    out = tmp_path / "report_hist.html"
    build_report(sample_session, sample_history, output_path=out)
    content = out.read_text()
    assert "Historical Trends" in content


def test_build_report_default_path(tmp_path, sample_session, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    result = build_report(sample_session, [])
    assert result.exists()
    assert result.name == f"report-{sample_session.sid[:8]}.html"
