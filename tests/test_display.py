"""Smoke tests — verify no exceptions and key content appears in output."""
import pytest

from cc_track.display import (
    build_live_renderables,
    print_session,
    print_session_list,
    print_trends,
)
from cc_track.models import Session, Turn


# ── print_session plain ───────────────────────────────────────────────────────

def test_print_session_plain_no_crash(capsys, sample_session, sample_history):
    print_session(sample_session, sample_history, use_rich=False)
    out = capsys.readouterr().out
    assert out  # something was printed


def test_print_session_plain_contains_session_id(capsys, sample_session, sample_history):
    print_session(sample_session, sample_history, use_rich=False)
    out = capsys.readouterr().out
    assert "75604f95" in out


def test_print_session_plain_contains_model(capsys, sample_session, sample_history):
    print_session(sample_session, sample_history, use_rich=False)
    out = capsys.readouterr().out
    assert "Sonnet" in out


def test_print_session_plain_contains_score(capsys, sample_session, sample_history):
    print_session(sample_session, sample_history, use_rich=False)
    out = capsys.readouterr().out
    assert "/100" in out


def test_print_session_plain_contains_cache_rate(capsys, sample_session, sample_history):
    print_session(sample_session, sample_history, use_rich=False)
    out = capsys.readouterr().out
    assert "Cache hit rate" in out


def test_print_session_plain_contains_tools(capsys, sample_session, sample_history):
    print_session(sample_session, sample_history, use_rich=False)
    out = capsys.readouterr().out
    assert "Bash" in out


def test_print_session_plain_contains_agent(capsys, sample_session, sample_history):
    print_session(sample_session, sample_history, use_rich=False)
    out = capsys.readouterr().out
    assert "Explore" in out


def test_print_session_plain_contains_context_chart(capsys, sample_session, sample_history):
    print_session(sample_session, sample_history, use_rich=False)
    out = capsys.readouterr().out
    assert "Context growth" in out


def test_print_session_plain_contains_insights(capsys, sample_session, sample_history):
    print_session(sample_session, sample_history, use_rich=False)
    out = capsys.readouterr().out
    assert "Insights" in out


# ── print_session rich ────────────────────────────────────────────────────────

def test_print_session_rich_no_crash(sample_session, sample_history):
    print_session(sample_session, sample_history, use_rich=True)


def test_print_session_rich_or_plain_graceful(sample_session, sample_history, capsys):
    # Should not raise regardless of rich availability
    print_session(sample_session, sample_history, use_rich=True)
    print_session(sample_session, sample_history, use_rich=False)


# ── empty timeline ────────────────────────────────────────────────────────────

def test_print_session_empty_timeline(capsys, sample_session, sample_history):
    sample_session.turns_timeline = []
    print_session(sample_session, sample_history, use_rich=False)
    out = capsys.readouterr().out
    assert "75604f95" in out  # still renders, just no chart


# ── no agents ─────────────────────────────────────────────────────────────────

def test_print_session_no_agents(capsys, sample_session, sample_history):
    sample_session.agents = []
    print_session(sample_session, sample_history, use_rich=False)
    out = capsys.readouterr().out
    assert "75604f95" in out


# ── print_session_list ────────────────────────────────────────────────────────

def test_print_session_list_plain_no_crash(capsys, tmp_path):
    f = tmp_path / "proj" / "session.jsonl"
    f.parent.mkdir(parents=True)
    f.write_text("")
    print_session_list([(f, "-home-user-test")], use_rich=False)
    out = capsys.readouterr().out
    assert out


def test_print_session_list_empty(capsys):
    print_session_list([], use_rich=False)
    out = capsys.readouterr().out
    assert "No sessions" in out


def test_print_session_list_rich_no_crash(tmp_path):
    f = tmp_path / "proj" / "session.jsonl"
    f.parent.mkdir(parents=True)
    f.write_text("")
    print_session_list([(f, "-home-user-test")], use_rich=True)


# ── print_trends ──────────────────────────────────────────────────────────────

def test_print_trends_empty_history(capsys):
    print_trends([], use_rich=False)
    out = capsys.readouterr().out
    assert "No session history" in out


def test_print_trends_with_history(capsys, sample_history):
    print_trends(sample_history, use_rich=False)
    out = capsys.readouterr().out
    assert "Score" in out or "score" in out.lower()


def test_print_trends_rich_empty_no_crash():
    print_trends([], use_rich=True)


def test_print_trends_rich_with_history_no_crash(sample_history):
    print_trends(sample_history, use_rich=True)


# ── build_live_renderables ────────────────────────────────────────────────────

def test_build_live_renderables_returns_list(sample_session):
    result = build_live_renderables(sample_session)
    assert isinstance(result, list)


def test_build_live_renderables_non_empty(sample_session):
    result = build_live_renderables(sample_session)
    assert len(result) > 0


def test_build_live_renderables_empty_timeline(sample_session):
    sample_session.turns_timeline = []
    result = build_live_renderables(sample_session)
    assert isinstance(result, list)
