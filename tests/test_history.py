from pathlib import Path

import pytest

from cc_track.history import SessionSummary, load_history, save_summary, session_already_saved


def make_summary(sid: str, score: int = 70) -> SessionSummary:
    return SessionSummary(
        sid=sid,
        date="2026-04-30",
        project="my-llm-wiki",
        score=score,
        grade="B",
        session_type="coding",
        total_tokens=50000,
        cache_rate=0.35,
        sub_agent_pct=0.20,
        turn_count=8,
        duration_seconds=600.0,
    )


# ── save / load round-trip ────────────────────────────────────────────────────

def test_save_and_load_roundtrip(tmp_path):
    hf = tmp_path / "history.jsonl"
    s1 = make_summary("aaa")
    s2 = make_summary("bbb", score=80)
    s3 = make_summary("ccc", score=60)

    for s in (s1, s2, s3):
        save_summary(s, history_file=hf)

    loaded = load_history(history_file=hf)
    assert len(loaded) == 3
    assert loaded[0].sid == "aaa"
    assert loaded[1].sid == "bbb"
    assert loaded[2].sid == "ccc"


def test_load_history_limit(tmp_path):
    hf = tmp_path / "history.jsonl"
    for i in range(10):
        save_summary(make_summary(f"sid-{i:02d}"), history_file=hf)

    loaded = load_history(limit=3, history_file=hf)
    assert len(loaded) == 3
    assert loaded[-1].sid == "sid-09"


def test_load_history_missing_file(tmp_path):
    hf = tmp_path / "nonexistent.jsonl"
    assert load_history(history_file=hf) == []


def test_save_creates_parent_dirs(tmp_path):
    hf = tmp_path / "deep" / "nested" / "history.jsonl"
    save_summary(make_summary("xyz"), history_file=hf)
    assert hf.exists()


def test_load_skips_malformed_lines(tmp_path):
    hf = tmp_path / "history.jsonl"
    save_summary(make_summary("good1"), history_file=hf)
    with open(hf, "a") as f:
        f.write("not json\n")
    save_summary(make_summary("good2"), history_file=hf)

    loaded = load_history(history_file=hf)
    assert len(loaded) == 2
    assert {s.sid for s in loaded} == {"good1", "good2"}


def test_summary_fields_preserved(tmp_path):
    hf = tmp_path / "history.jsonl"
    original = SessionSummary(
        sid="test-123",
        date="2026-04-30",
        project="my-project",
        score=85,
        grade="A",
        session_type="research",
        total_tokens=120000,
        cache_rate=0.612,
        sub_agent_pct=0.444,
        turn_count=15,
        duration_seconds=None,
    )
    save_summary(original, history_file=hf)
    loaded = load_history(history_file=hf)

    assert len(loaded) == 1
    r = loaded[0]
    assert r.sid == "test-123"
    assert r.grade == "A"
    assert r.session_type == "research"
    assert r.total_tokens == 120000
    assert abs(r.cache_rate - 0.612) < 1e-9
    assert r.duration_seconds is None


# ── session_already_saved ─────────────────────────────────────────────────────

def test_session_already_saved_true(tmp_path):
    hf = tmp_path / "history.jsonl"
    save_summary(make_summary("exists"), history_file=hf)
    assert session_already_saved("exists", history_file=hf) is True


def test_session_already_saved_false(tmp_path):
    hf = tmp_path / "history.jsonl"
    save_summary(make_summary("other"), history_file=hf)
    assert session_already_saved("nope", history_file=hf) is False


def test_session_already_saved_missing_file(tmp_path):
    hf = tmp_path / "nonexistent.jsonl"
    assert session_already_saved("any", history_file=hf) is False
