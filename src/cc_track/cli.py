from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Annotated, Optional

import typer

from cc_track.analysis import classify_session, score_session
from cc_track.dashboard import build_report
from cc_track.live import build_live_data, build_live_html, run_live_loop, start_live_server
from cc_track.display import (
    build_live_renderables,
    print_session,
    print_session_list,
    print_trends,
)
from cc_track.history import SessionSummary, load_history, save_summary, session_already_saved
from cc_track.parser import all_sessions, find_latest, load_session

app = typer.Typer(
    name="cc-track",
    help="Claude Code token usage tracker — analyse sessions, track efficiency, spot context traps.",
    add_completion=False,
)

NoRich = Annotated[bool, typer.Option("--no-rich", help="Plain text output")]


@app.command(name="show")
def cmd_show(
    session_id: Annotated[
        Optional[str],
        typer.Option("--session", "-s", help="Session ID prefix to analyse"),
    ] = None,
    no_rich: NoRich = False,
) -> None:
    """Show token metrics for the latest (or specified) session."""
    use_rich = not no_rich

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
        score, grade = score_session(session)
        session_type = classify_session(session.tools)
        sub_total = session.agents_total().total
        sub_pct = sub_total / max(session.total.total, 1)
        summary = SessionSummary(
            sid=session.sid,
            date=session.t_start.strftime("%Y-%m-%d") if session.t_start else "unknown",
            project=session.display_project(),
            score=score,
            grade=grade,
            session_type=session_type,
            total_tokens=session.total.total,
            cache_rate=session.total.hit_rate(),
            sub_agent_pct=sub_pct,
            turn_count=session.turn_count,
            duration_seconds=session.duration_seconds(),
        )
        save_summary(summary)


@app.command(name="list")
def cmd_list(
    no_rich: NoRich = False,
) -> None:
    """List recent sessions."""
    sessions = all_sessions()
    print_session_list(sessions, use_rich=not no_rich)


@app.command(name="live")
def cmd_live(
    no_rich: NoRich = False,
) -> None:
    """Live dashboard — auto-refreshes every 3 seconds. Press Ctrl+C to exit."""
    use_rich = not no_rich

    watched = find_latest()
    if watched is None:
        typer.echo("No sessions found in ~/.claude/projects/", err=True)
        raise typer.Exit(1)

    proj = watched.parent.name
    last_mtime = 0.0

    try:
        from rich.console import Console, Group  # noqa: F401
        from rich.live import Live  # noqa: F401

        _rich_ok = use_rich
    except ImportError:
        _rich_ok = False

    if _rich_ok:
        import os

        from rich.console import Console, Group
        from rich.live import Live

        console = Console()
        console.print("[dim]Watching session… Ctrl+C to exit[/]")

        with Live(console=console, refresh_per_second=0.5, screen=False) as live:
            while True:
                try:
                    new_latest = find_latest()
                    if new_latest and new_latest != watched:
                        watched = new_latest
                        proj = watched.parent.name
                        last_mtime = 0.0

                    mtime = watched.stat().st_mtime
                    if mtime != last_mtime:
                        last_mtime = mtime
                        session = load_session(watched, proj)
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
                new_latest = find_latest()
                if new_latest and new_latest != watched:
                    watched = new_latest
                    proj = watched.parent.name
                    last_mtime = 0.0

                mtime = watched.stat().st_mtime
                if mtime != last_mtime:
                    last_mtime = mtime
                    os.system("clear")
                    session = load_session(watched, proj)
                    print_session(session, load_history(), use_rich=False)
                    print("(Refreshing every 3s — Ctrl+C to exit)")

                time.sleep(3)
            except KeyboardInterrupt:
                break


@app.command(name="report")
def cmd_report(
    session_id: Annotated[
        Optional[str],
        typer.Option("--session", "-s", help="Session ID prefix to analyse"),
    ] = None,
    no_open: Annotated[
        bool, typer.Option("--no-open", help="Generate report without opening browser")
    ] = False,
) -> None:
    """Generate an HTML dashboard and open it in the browser."""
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

    _backfill_history()

    history = load_history()
    output_path = build_report(session, history)
    typer.echo(f"Report saved to: {output_path}")

    if not no_open:
        import webbrowser
        webbrowser.open(output_path.as_uri())


def _backfill_history() -> None:
    for path, proj in all_sessions():
        try:
            session = load_session(path, proj)
            if not session_already_saved(session.sid):
                bscore, bgrade = score_session(session)
                btype = classify_session(session.tools)
                bsub = session.agents_total().total / max(session.total.total, 1)
                save_summary(SessionSummary(
                    sid=session.sid,
                    date=session.t_start.strftime("%Y-%m-%d") if session.t_start else "unknown",
                    project=session.display_project(),
                    score=bscore,
                    grade=bgrade,
                    session_type=btype,
                    total_tokens=session.total.total,
                    cache_rate=session.total.hit_rate(),
                    sub_agent_pct=bsub,
                    turn_count=session.turn_count,
                    duration_seconds=session.duration_seconds(),
                ))
        except Exception:
            pass


@app.command(name="live-report")
def cmd_live_report(
    session_id: Annotated[
        Optional[str],
        typer.Option("--session", "-s", help="Session ID prefix to watch"),
    ] = None,
    no_open: Annotated[
        bool, typer.Option("--no-open", help="Start server without opening browser")
    ] = False,
    interval: Annotated[
        float, typer.Option("--interval", help="Refresh interval in seconds")
    ] = 3.0,
) -> None:
    """Live browser dashboard — auto-refreshes as the session grows. Ctrl+C to stop."""
    import json
    import shutil
    import tempfile
    import webbrowser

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

    serve_dir = Path(tempfile.mkdtemp(prefix="cc-track-live-"))
    try:
        session = load_session(path, proj)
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

        run_live_loop(path, serve_dir, srv, interval=interval)
        typer.echo("Stopped.")
    finally:
        shutil.rmtree(serve_dir, ignore_errors=True)


@app.command(name="trends")
def cmd_trends(
    no_rich: NoRich = False,
) -> None:
    """Show efficiency trends and patterns across recent sessions."""
    history = load_history()
    print_trends(history, use_rich=not no_rich)


def main() -> None:
    # Default to "show" when invoked with no subcommand or only flags
    _subcommands = {"show", "list", "live", "trends"}
    if len(sys.argv) < 2 or sys.argv[1].startswith("-"):
        sys.argv.insert(1, "show")
    app()


if __name__ == "__main__":
    main()
