from __future__ import annotations

import sys

from typer.testing import CliRunner

from cc_track.cli import app
from cc_track.models import Session, Toks

runner = CliRunner()


def _make_session(sid: str = "copilot-session-id", project: str = "my-repo") -> Session:
    s = Session(sid=sid, project=project, models={"claude-sonnet-4.6": Toks(1000, 200, 500, 300)})
    for t in s.models.values():
        s.total += t
    return s


def test_cmd_show_copilot(monkeypatch):
    session = _make_session()

    monkeypatch.setattr("cc_track.cli.find_latest_copilot", lambda: None)
    monkeypatch.setattr("cc_track.cli.load_copilot_session", lambda p: session)
    monkeypatch.setattr("cc_track.cli.load_history", lambda: [])
    monkeypatch.setattr("cc_track.cli.session_already_saved", lambda sid: True)

    from pathlib import Path
    fake_path = Path("/fake/.copilot/session-state/abc/events.jsonl")
    monkeypatch.setattr("cc_track.cli.find_latest_copilot", lambda: fake_path)

    result = runner.invoke(app, ["show", "--copilot", "--no-rich"])
    assert result.exit_code == 0
    assert "copilot-session-id" in result.output or "my-repo" in result.output


def test_cmd_show_copilot_no_sessions(monkeypatch):
    monkeypatch.setattr("cc_track.cli.find_latest_copilot", lambda: None)
    result = runner.invoke(app, ["show", "--copilot"])
    assert result.exit_code != 0


def test_cmd_list_copilot(monkeypatch):
    sessions = [_make_session("sid-abc", "repo-alpha"), _make_session("sid-def", "repo-beta")]
    monkeypatch.setattr("cc_track.cli.all_copilot_sessions", lambda: sessions)

    result = runner.invoke(app, ["list", "--copilot"])
    assert result.exit_code == 0
    assert "sid-abc" in result.output or "repo-alpha" in result.output


def test_cmd_list_copilot_empty(monkeypatch):
    monkeypatch.setattr("cc_track.cli.all_copilot_sessions", lambda: [])
    result = runner.invoke(app, ["list", "--copilot"])
    assert result.exit_code == 0
    assert "No sessions found" in result.output


def test_main_routing_show_default(monkeypatch):
    """main() inserts 'show' when no subcommand is given."""
    inserted = []

    def fake_app():
        inserted.append(sys.argv[1])

    monkeypatch.setattr("cc_track.cli.app", fake_app)
    monkeypatch.setattr(sys, "argv", ["cc-track"])

    from cc_track.cli import main
    main()

    assert inserted == ["show"]


def test_main_routing_copilot_list(monkeypatch):
    """main() does NOT insert 'show' when args are ['--copilot', 'list']."""
    calls = []

    def fake_app():
        calls.append(list(sys.argv))

    monkeypatch.setattr("cc_track.cli.app", fake_app)
    monkeypatch.setattr(sys, "argv", ["cc-track", "--copilot", "list"])

    from cc_track.cli import main
    main()

    assert "show" not in calls[0]
    assert "list" in calls[0]


def test_main_routing_copilot_only(monkeypatch):
    """main() inserts 'show' when only '--copilot' is given (treat as show --copilot)."""
    inserted = []

    def fake_app():
        inserted.append(sys.argv[1])

    monkeypatch.setattr("cc_track.cli.app", fake_app)
    monkeypatch.setattr(sys, "argv", ["cc-track", "--copilot"])

    from cc_track.cli import main
    main()

    assert inserted == ["show"]
    assert "--copilot" in sys.argv
