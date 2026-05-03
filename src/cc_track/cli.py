from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Annotated

import typer

from cc_track.analysis import classify_session, score_session
from cc_track.copilot_parser import all_copilot_sessions, find_latest_copilot, load_copilot_session
from cc_track.dashboard import build_report
from cc_track.display import (
    build_live_renderables,
    print_session,
    print_session_list,
    print_trends,
)
from cc_track.history import SessionSummary, load_history, save_summary, session_already_saved
from cc_track.live import build_live_data, build_live_html, run_live_loop, start_live_server
from cc_track.parser import all_sessions, find_latest, load_session

app = typer.Typer(
    name="cc-track",
    help="Claude Code token usage tracker — analyse sessions, track efficiency, spot context traps.",
    add_completion=False,
)

NoRich = Annotated[bool, typer.Option("--no-rich", help="Plain text output")]
CopilotFlag = Annotated[
    bool, typer.Option("--copilot", help="Use Copilot CLI session data instead of Claude Code")
]


@app.command(name="show")
def cmd_show(
    session_id: Annotated[
        str | None,
        typer.Option("--session", "-s", help="Session ID prefix to analyse"),
    ] = None,
    no_rich: NoRich = False,
    copilot: CopilotFlag = False,
) -> None:
    """Show token metrics for the latest (or specified) session."""
    use_rich = not no_rich

    if copilot:
        if session_id:
            matches = [s for s in all_copilot_sessions() if s.sid.startswith(session_id)]
            if not matches:
                typer.echo(f"Session not found: {session_id}", err=True)
                raise typer.Exit(1)
            session = matches[0]
        else:
            path = find_latest_copilot()
            if path is None:
                typer.echo("No sessions found in ~/.copilot/session-state/", err=True)
                raise typer.Exit(1)
            session = load_copilot_session(path)
    else:
        if session_id:
            matches = [(p, proj) for p, proj in all_sessions() if p.stem.startswith(session_id)]
            if not matches:
                typer.echo(f"Session not found: {session_id}", err=True)
                raise typer.Exit(1)
            path, proj = matches[0]
        else:
            path = find_latest()
            if path is None:
                typer.echo("No sessions found in ~/.claude/projects/", err=True)
                raise typer.Exit(1)
            proj = path.parent.name
        session = load_session(path, proj)

    history = load_history()
    print_session(session, history, use_rich=use_rich)

    if not session_already_saved(session.sid):
        _save_session_summary(session, copilot=copilot)


@app.command(name="list")
def cmd_list(
    no_rich: NoRich = False,
    copilot: CopilotFlag = False,
) -> None:
    """List recent sessions."""
    if copilot:
        sessions = all_copilot_sessions()
        if not sessions:
            print("No sessions found.")
            return
        print(f"\n{'#':<3} {'Session':<36} {'Project':<30} {'Start'}")
        print("─" * 80)
        for i, s in enumerate(sessions[:25], 1):
            date_str = s.t_start.strftime("%m-%d %H:%M") if s.t_start else "unknown"
            print(f"{i:<3} {s.sid[:36]:<36} {s.project:<30} {date_str}")
    else:
        sessions_list = all_sessions()
        print_session_list(sessions_list, use_rich=not no_rich)


@app.command(name="live")
def cmd_live(
    no_rich: NoRich = False,
    copilot: CopilotFlag = False,
) -> None:
    """Live dashboard — auto-refreshes every 3 seconds. Press Ctrl+C to exit."""
    use_rich = not no_rich

    if copilot:
        watched = find_latest_copilot()
        if watched is None:
            typer.echo("No sessions found in ~/.copilot/session-state/", err=True)
            raise typer.Exit(1)
        def _load(p: Path) -> object:
            return load_copilot_session(p)
        def _find_new() -> Path | None:
            return find_latest_copilot()
    else:
        watched = find_latest()
        if watched is None:
            typer.echo("No sessions found in ~/.claude/projects/", err=True)
            raise typer.Exit(1)
        def _load(p: Path) -> object:
            return load_session(p, p.parent.name)
        def _find_new() -> Path | None:
            return find_latest()

    last_mtime = 0.0

    try:
        from rich.console import Console, Group  # noqa: F401
        from rich.live import Live  # noqa: F401

        _rich_ok = use_rich
    except ImportError:
        _rich_ok = False

    if _rich_ok:
        from rich.console import Console, Group
        from rich.live import Live

        console = Console()
        console.print("[dim]Watching session… Ctrl+C to exit[/]")

        with Live(console=console, refresh_per_second=0.5, screen=False) as live:
            while True:
                try:
                    new_latest = _find_new()
                    if new_latest and new_latest != watched:
                        watched = new_latest
                        last_mtime = 0.0

                    mtime = watched.stat().st_mtime
                    if mtime != last_mtime:
                        last_mtime = mtime
                        session = _load(watched)
                        renderables = build_live_renderables(session)
                        if renderables:
                            live.update(Group(*renderables))

                    time.sleep(3)
                except KeyboardInterrupt:
                    break
    else:
        import os

        print("Watching session… Ctrl+C to exit")
        while True:
            try:
                new_latest = _find_new()
                if new_latest and new_latest != watched:
                    watched = new_latest
                    last_mtime = 0.0

                mtime = watched.stat().st_mtime
                if mtime != last_mtime:
                    last_mtime = mtime
                    os.system("clear")
                    session = _load(watched)
                    print_session(session, load_history(), use_rich=False)
                    print("(Refreshing every 3s — Ctrl+C to exit)")

                time.sleep(3)
            except KeyboardInterrupt:
                break


@app.command(name="report")
def cmd_report(
    session_id: Annotated[
        str | None,
        typer.Option("--session", "-s", help="Session ID prefix to analyse"),
    ] = None,
    no_open: Annotated[
        bool, typer.Option("--no-open", help="Generate report without opening browser")
    ] = False,
    copilot: CopilotFlag = False,
) -> None:
    """Generate an HTML dashboard and open it in the browser."""
    if copilot:
        if session_id:
            matches = [s for s in all_copilot_sessions() if s.sid.startswith(session_id)]
            if not matches:
                typer.echo(f"Session not found: {session_id}", err=True)
                raise typer.Exit(1)
            session = matches[0]
        else:
            path = find_latest_copilot()
            if path is None:
                typer.echo("No sessions found in ~/.copilot/session-state/", err=True)
                raise typer.Exit(1)
            session = load_copilot_session(path)
    else:
        if session_id:
            matches = [(p, proj) for p, proj in all_sessions() if p.stem.startswith(session_id)]
            if not matches:
                typer.echo(f"Session not found: {session_id}", err=True)
                raise typer.Exit(1)
            path, proj = matches[0]
        else:
            path = find_latest()
            if path is None:
                typer.echo("No sessions found in ~/.claude/projects/", err=True)
                raise typer.Exit(1)
            proj = path.parent.name
        session = load_session(path, proj)

    import shutil
    import tempfile
    import webbrowser

    _backfill_history(copilot=copilot)

    history = load_history()

    serve_dir = Path(tempfile.mkdtemp(prefix="cc-track-report-"))
    try:
        output_path = build_report(session, history, output_path=serve_dir / "index.html")
        typer.echo(f"Report saved to: {output_path}")

        srv, port = start_live_server(serve_dir)
        url = f"http://localhost:{port}"
        typer.echo(f"Report served at {url}")
        typer.echo("Press Ctrl+C to stop.")

        if not no_open:
            webbrowser.open(url)

        try:
            while True:
                import time
                time.sleep(1)
        except KeyboardInterrupt:
            pass

        srv.shutdown()
        typer.echo("Stopped.")
    finally:
        shutil.rmtree(serve_dir, ignore_errors=True)


def _save_session_summary(session: object, copilot: bool = False) -> None:
    s = session  # type: ignore[assignment]
    score, grade = score_session(s)
    session_type = classify_session(s.tools)
    sub_total = s.agents_total().total
    sub_pct = sub_total / max(s.total.total, 1)
    project = s.project if copilot else s.display_project()
    save_summary(SessionSummary(
        sid=s.sid,
        date=s.t_start.strftime("%Y-%m-%d") if s.t_start else "unknown",
        project=project,
        score=score,
        grade=grade,
        session_type=session_type,
        total_tokens=s.total.total,
        cache_rate=s.total.hit_rate(),
        sub_agent_pct=sub_pct,
        turn_count=s.turn_count,
        duration_seconds=s.duration_seconds(),
    ))


def _backfill_history(copilot: bool = False) -> None:
    if copilot:
        for session in all_copilot_sessions():
            try:
                if not session_already_saved(session.sid):
                    _save_session_summary(session, copilot=True)
            except Exception:
                pass
    else:
        for path, proj in all_sessions():
            try:
                session = load_session(path, proj)
                if not session_already_saved(session.sid):
                    _save_session_summary(session, copilot=False)
            except Exception:
                pass


@app.command(name="live-report")
def cmd_live_report(
    session_id: Annotated[
        str | None,
        typer.Option("--session", "-s", help="Session ID prefix to watch"),
    ] = None,
    no_open: Annotated[
        bool, typer.Option("--no-open", help="Start server without opening browser")
    ] = False,
    interval: Annotated[
        float, typer.Option("--interval", help="Refresh interval in seconds")
    ] = 3.0,
    copilot: CopilotFlag = False,
) -> None:
    """Live browser dashboard — auto-refreshes as the session grows. Ctrl+C to stop."""
    import json
    import shutil
    import tempfile
    import webbrowser

    if copilot:
        if session_id:
            matches = [s for s in all_copilot_sessions() if s.sid.startswith(session_id)]
            if not matches:
                typer.echo(f"Session not found: {session_id}", err=True)
                raise typer.Exit(1)
            from cc_track.copilot_parser import COPILOT_DIR
            session_obj = matches[0]
            path_candidates = [
                d / "events.jsonl"
                for d in COPILOT_DIR.iterdir()
                if d.is_dir()
                and (d / "events.jsonl").is_file()
                and d.name.startswith(session_obj.sid)
            ] if COPILOT_DIR.exists() else []
            path = path_candidates[0] if path_candidates else None
            if path is None:
                typer.echo(f"Session not found: {session_id}", err=True)
                raise typer.Exit(1)
        else:
            path = find_latest_copilot()
            if path is None:
                typer.echo("No sessions found in ~/.copilot/session-state/", err=True)
                raise typer.Exit(1)
        session = load_copilot_session(path)
    else:
        if session_id:
            matches = [(p, proj) for p, proj in all_sessions() if p.stem.startswith(session_id)]
            if not matches:
                typer.echo(f"Session not found: {session_id}", err=True)
                raise typer.Exit(1)
            path, proj = matches[0]
        else:
            path = find_latest()
            if path is None:
                typer.echo("No sessions found in ~/.claude/projects/", err=True)
                raise typer.Exit(1)
            proj = path.parent.name
        session = load_session(path, proj)

    serve_dir = Path(tempfile.mkdtemp(prefix="cc-track-live-"))
    try:
        interval_ms = max(1000, int(interval * 1000))

        (serve_dir / "data.json").write_text(
            json.dumps(build_live_data(session)), encoding="utf-8"
        )
        (serve_dir / "index.html").write_text(
            build_live_html(session, interval_ms), encoding="utf-8"
        )

        srv, port = start_live_server(serve_dir)
        url = f"http://localhost:{port}"
        typer.echo(f"Live dashboard at {url}")
        typer.echo("Press Ctrl+C to stop.")

        if not no_open:
            webbrowser.open(url)

        run_live_loop(path, serve_dir, srv, interval=interval, copilot=copilot)
        typer.echo("Stopped.")
    finally:
        shutil.rmtree(serve_dir, ignore_errors=True)


@app.command(name="trends")
def cmd_trends(
    no_rich: NoRich = False,
    copilot: CopilotFlag = False,
) -> None:
    """Show efficiency trends and patterns across recent sessions."""
    _backfill_history(copilot=copilot)
    history = load_history()
    print_trends(history, use_rich=not no_rich)


def main() -> None:
    _subcommands = {"show", "list", "live", "report", "live-report", "trends"}
    args = sys.argv[1:]
    if not any(a in _subcommands for a in args):
        sys.argv.insert(1, "show")
    app()


if __name__ == "__main__":
    main()
