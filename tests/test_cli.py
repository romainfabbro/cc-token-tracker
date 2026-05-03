import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from cc_track.cli import app

runner = CliRunner()


def test_help():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "cc-track" in result.output.lower() or "Usage" in result.output


def test_show_help():
    result = runner.invoke(app, ["show", "--help"])
    assert result.exit_code == 0


def test_list_help():
    result = runner.invoke(app, ["list", "--help"])
    assert result.exit_code == 0


def test_trends_help():
    result = runner.invoke(app, ["trends", "--help"])
    assert result.exit_code == 0


def test_list_no_sessions(monkeypatch):
    monkeypatch.setattr("cc_track.cli.all_sessions", lambda: [])
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 0
    assert "No sessions" in result.output


def test_trends_empty_history(monkeypatch):
    monkeypatch.setattr("cc_track.cli.load_history", lambda: [])
    result = runner.invoke(app, ["trends"])
    assert result.exit_code == 0
    assert "No session history" in result.output


def test_show_no_sessions(monkeypatch):
    monkeypatch.setattr("cc_track.cli.find_latest", lambda: None)
    result = runner.invoke(app, ["show"])
    assert result.exit_code != 0


def test_show_bad_session_id(monkeypatch):
    monkeypatch.setattr("cc_track.cli.all_sessions", lambda: [])
    result = runner.invoke(app, ["show", "--session", "nonexistent"])
    assert result.exit_code != 0


def test_show_with_fixture(tmp_path, fixtures_dir, monkeypatch):
    project_dir = tmp_path / "-home-user-test"
    project_dir.mkdir()
    session_path = project_dir / "abcdef12-0000-0000-0000-000000000000.jsonl"
    shutil.copy(fixtures_dir / "main_session.jsonl", session_path)

    monkeypatch.setattr("cc_track.cli.find_latest", lambda: session_path)
    monkeypatch.setattr("cc_track.cli.load_history", lambda: [])
    monkeypatch.setattr("cc_track.cli.session_already_saved", lambda sid: True)

    result = runner.invoke(app, ["show", "--no-rich"])
    assert result.exit_code == 0
    assert "abcdef12" in result.output


def test_show_no_rich_flag(tmp_path, fixtures_dir, monkeypatch):
    project_dir = tmp_path / "-home-user-test"
    project_dir.mkdir()
    session_path = project_dir / "abcdef12-0000-0000-0000-000000000000.jsonl"
    shutil.copy(fixtures_dir / "main_session.jsonl", session_path)

    monkeypatch.setattr("cc_track.cli.find_latest", lambda: session_path)
    monkeypatch.setattr("cc_track.cli.load_history", lambda: [])
    monkeypatch.setattr("cc_track.cli.session_already_saved", lambda sid: True)

    result = runner.invoke(app, ["show", "--no-rich"])
    assert result.exit_code == 0
    # Plain output contains ASCII separator
    assert "===" in result.output or "──" in result.output


def test_list_with_sessions(tmp_path, fixtures_dir, monkeypatch):
    project_dir = tmp_path / "-home-user-test"
    project_dir.mkdir()
    session_path = project_dir / "session-abc.jsonl"
    session_path.write_text("")

    monkeypatch.setattr("cc_track.cli.all_sessions", lambda: [(session_path, "-home-user-test")])
    result = runner.invoke(app, ["list", "--no-rich"])
    assert result.exit_code == 0
    assert "session-" in result.output


def test_save_summary_called_for_new_session(tmp_path, fixtures_dir, monkeypatch):
    project_dir = tmp_path / "-home-user-test"
    project_dir.mkdir()
    session_path = project_dir / "abcdef12-0000-0000-0000-000000000000.jsonl"
    shutil.copy(fixtures_dir / "main_session.jsonl", session_path)

    saved = []
    monkeypatch.setattr("cc_track.cli.find_latest", lambda: session_path)
    monkeypatch.setattr("cc_track.cli.load_history", lambda: [])
    monkeypatch.setattr("cc_track.cli.session_already_saved", lambda sid: False)
    monkeypatch.setattr("cc_track.cli.save_summary", lambda s: saved.append(s))

    runner.invoke(app, ["show", "--no-rich"])
    assert len(saved) == 1
    assert saved[0].sid == "abcdef12-0000-0000-0000-000000000000"


def test_report_no_open(tmp_path, fixtures_dir, monkeypatch):
    project_dir = tmp_path / "-home-user-test"
    project_dir.mkdir()
    session_path = project_dir / "abcdef12-0000-0000-0000-000000000000.jsonl"
    shutil.copy(fixtures_dir / "main_session.jsonl", session_path)

    report_path = tmp_path / "report.html"
    report_path.write_text("<html>mock report</html>")

    monkeypatch.setattr("cc_track.cli.find_latest", lambda: session_path)
    monkeypatch.setattr("cc_track.cli.all_sessions", lambda: [])
    monkeypatch.setattr("cc_track.cli.load_history", lambda: [])
    monkeypatch.setattr("cc_track.cli.build_report", lambda s, h: report_path)

    result = runner.invoke(app, ["report", "--no-open"])
    assert result.exit_code == 0
    assert str(report_path) in result.output


def test_save_summary_skipped_for_existing_session(tmp_path, fixtures_dir, monkeypatch):
    project_dir = tmp_path / "-home-user-test"
    project_dir.mkdir()
    session_path = project_dir / "abcdef12-0000-0000-0000-000000000000.jsonl"
    shutil.copy(fixtures_dir / "main_session.jsonl", session_path)

    saved = []
    monkeypatch.setattr("cc_track.cli.find_latest", lambda: session_path)
    monkeypatch.setattr("cc_track.cli.load_history", lambda: [])
    monkeypatch.setattr("cc_track.cli.session_already_saved", lambda sid: True)
    monkeypatch.setattr("cc_track.cli.save_summary", lambda s: saved.append(s))

    runner.invoke(app, ["show", "--no-rich"])
    assert saved == []
