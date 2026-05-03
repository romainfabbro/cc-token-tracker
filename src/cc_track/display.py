from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from cc_track.analysis import build_insights, classify_session, compact_advice, detect_patterns
from cc_track.history import SessionSummary
from cc_track.models import Session, bar, fmt_dur, fmt_n, short_model

try:
    from rich import box
    from rich.console import Console, Group
    from rich.live import Live
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text

    _RICH_AVAILABLE = True
except ImportError:
    _RICH_AVAILABLE = False

_console: Any = None


def _get_console() -> Any:
    global _console
    if _console is None and _RICH_AVAILABLE:
        from rich.console import Console

        _console = Console()
    return _console


def _use_rich(use_rich: bool) -> bool:
    return use_rich and _RICH_AVAILABLE


# ── Context growth chart ──────────────────────────────────────────────────────

def _growth_chart_lines(session: Session, bar_width: int = 35) -> list[str]:
    tl = session.turns_timeline
    if not tl:
        return []

    advice_turn = None
    result = compact_advice(tl)
    if result:
        try:
            advice_turn = int(result.split("Turn ")[1].split(" ")[0])
        except (IndexError, ValueError):
            pass

    max_val = max(t.cumulative_input for t in tl) or 1
    lines = []
    for t in tl:
        filled = round(t.cumulative_input / max_val * bar_width)
        b = "█" * filled + "░" * (bar_width - filled)
        label = f"T{t.index:<3} {b} {fmt_n(t.cumulative_input):>7}"
        if advice_turn and t.index == advice_turn:
            label += "  ← /compact here"
        lines.append(label)
    return lines


# ── Plain text display ────────────────────────────────────────────────────────

def _plain_header(session: Session, score: int, grade: str, session_type: str) -> None:
    sid = session.sid[:8]
    proj = session.display_project()
    dur = fmt_dur(session.duration_seconds()) if session.duration_seconds() else "—"
    started = session.t_start.strftime("%Y-%m-%d %H:%M") if session.t_start else "—"
    print(f"\n{'='*70}")
    print(f"  Session: {sid}…  |  Project: {proj}")
    print(f"  Started: {started}  |  Duration: {dur}  |  Turns: {session.turn_count}")
    print(f"  Score: {score}/100 [{grade}]  |  Type: {session_type}")
    print(f"{'='*70}")


def _plain_token_table(session: Session) -> None:
    tt = session.total
    col = 28
    print(f"\n{'─'*70}")
    print(f"  {'Model':<{col}} {'Input':>8} {'Output':>8} {'Cache↑':>8} {'Cache↓':>8} {'Total':>8}")
    sep = "─" * col
    print(f"  {sep} {'─'*8} {'─'*8} {'─'*8} {'─'*8} {'─'*8}")
    for model, t in sorted(session.models.items()):
        print(
            f"  {short_model(model):<{col}} {fmt_n(t.inp):>8} {fmt_n(t.out):>8}"
            f" {fmt_n(t.cache_w):>8} {fmt_n(t.cache_r):>8} {fmt_n(t.total):>8}"
        )
    print(f"  {sep} {'─'*8} {'─'*8} {'─'*8} {'─'*8} {'─'*8}")
    print(
        f"  {'TOTAL':<{col}} {fmt_n(tt.inp):>8} {fmt_n(tt.out):>8}"
        f" {fmt_n(tt.cache_w):>8} {fmt_n(tt.cache_r):>8} {fmt_n(tt.total):>8}"
    )
    rate = tt.hit_rate()
    print(f"\n  Cache hit rate: {rate*100:.1f}%  [{bar(rate, 30)}]")


def _plain_context_chart(session: Session) -> None:
    lines = _growth_chart_lines(session, bar_width=30)
    if not lines:
        return
    print(f"\n{'─'*70}")
    print("  Context growth (processed input per turn)")
    for line in lines:
        print(f"  {line}")


def _plain_tools(session: Session) -> None:
    if not session.tools:
        return
    sorted_tools = sorted(session.tools.items(), key=lambda x: -x[1])
    other = [(n, c) for n, c in sorted_tools if not n.startswith("mcp__")]
    mcp = [(n, c) for n, c in sorted_tools if n.startswith("mcp__")]
    print(f"\n{'─'*70}")
    print(f"  Tools used ({len(session.tools)} unique):")
    if other:
        print("  " + "  ".join(f"{n}({c})" for n, c in other))
    if mcp:
        print("  [MCP] " + "  ".join(f"{n.split('__')[-1]}({c})" for n, c in mcp))


def _plain_agents(session: Session) -> None:
    if not session.agents:
        return
    print(f"\n{'─'*70}")
    print(f"  Sub-agents ({len(session.agents)}):")
    print(f"  {'Description':<48} {'Type':<14} {'Model':<14} {'Total':>8}")
    print(f"  {'─'*48} {'─'*14} {'─'*14} {'─'*8}")
    for a in session.agents:
        desc = a.description or a.agent_type or a.agent_id[:12]
        desc = (desc[:45] + "…") if len(desc) > 48 else desc
        top = sorted(a.tools.items(), key=lambda x: -x[1])[:2]
        tools_str = " ".join(f"{n}({c})" for n, c in top)
        print(
            f"  {desc:<48} {a.agent_type:<14} {short_model(a.model):<14}"
            f" {fmt_n(a.toks.total):>8}  {tools_str}"
        )


def _plain_insights(session: Session, history: list[SessionSummary]) -> None:
    insights = build_insights(session, history)
    print(f"\n{'─'*70}")
    print("  Insights:")
    for icon, msg in insights:
        print(f"  {icon}  {msg}")
    print(f"{'─'*70}\n")


def _print_session_plain(
    session: Session, history: list[SessionSummary]
) -> None:
    score, grade = __import__("cc_track.analysis", fromlist=["score_session"]).score_session(session)
    session_type = classify_session(session.tools)
    _plain_header(session, score, grade, session_type)
    _plain_token_table(session)
    _plain_context_chart(session)
    _plain_tools(session)
    _plain_agents(session)
    _plain_insights(session, history)


# ── Rich display ──────────────────────────────────────────────────────────────

def _rich_header(session: Session, score: int, grade: str, session_type: str) -> Any:
    grade_color = (
        "bright_green" if grade == "A"
        else "green" if grade == "B"
        else "yellow" if grade == "C"
        else "red"
    )
    sid = session.sid[:8]
    proj = session.display_project()
    dur = fmt_dur(session.duration_seconds()) if session.duration_seconds() else "—"
    started = session.t_start.strftime("%Y-%m-%d %H:%M") if session.t_start else "—"
    content = (
        f"[bold cyan]Session:[/] {sid}…  [bold cyan]Project:[/] {proj}  "
        f"[bold cyan]Duration:[/] {dur}  [bold cyan]Started:[/] {started}  "
        f"[bold cyan]Turns:[/] {session.turn_count}\n"
        f"[bold cyan]Score:[/] [{grade_color}]{score}/100 [{grade}][/]  "
        f"[bold cyan]Type:[/] {session_type}"
    )
    return Panel(content, title="[bold]Claude Code Token Tracker[/]", border_style="cyan")


def _rich_token_table(session: Session) -> Any:
    tt = session.total
    tbl = Table(
        title="Token Usage by Model",
        box=box.ROUNDED,
        border_style="blue",
        show_footer=True,
    )
    tbl.add_column("Model", style="cyan", footer="TOTAL")
    tbl.add_column("Input", justify="right", style="yellow", footer=fmt_n(tt.inp))
    tbl.add_column("Output", justify="right", style="green", footer=fmt_n(tt.out))
    tbl.add_column("Cache↑", justify="right", style="dim yellow", footer=fmt_n(tt.cache_w))
    tbl.add_column("Cache↓", justify="right", style="bright_green", footer=Text(fmt_n(tt.cache_r), style="bright_green"))
    tbl.add_column("Total", justify="right", style="bold white", footer=Text(fmt_n(tt.total), style="bold white"))

    for model, t in sorted(session.models.items()):
        tbl.add_row(short_model(model), fmt_n(t.inp), fmt_n(t.out), fmt_n(t.cache_w), fmt_n(t.cache_r), fmt_n(t.total))

    rate = tt.hit_rate()
    rate_color = "green" if rate > 0.4 else "yellow" if rate > 0.2 else "red"
    return tbl, f"  Cache hit rate: [{rate_color}]{rate*100:.1f}%[/] [{rate_color}]{bar(rate, 30)}[/]"


def _rich_context_chart(session: Session) -> Any | None:
    lines = _growth_chart_lines(session)
    if not lines:
        return None
    content = "\n".join(f"  [dim]{ln}[/]" if "compact" not in ln else f"  [yellow]{ln}[/]" for ln in lines)
    return Panel(content, title="[bold]Context Growth[/] (processed input per turn)", border_style="blue")


def _rich_tools_panel(session: Session) -> Any | None:
    if not session.tools:
        return None
    sorted_tools = sorted(session.tools.items(), key=lambda x: -x[1])
    other = [(n, c) for n, c in sorted_tools if not n.startswith("mcp__")]
    mcp = [(n, c) for n, c in sorted_tools if n.startswith("mcp__")]

    t = Text()
    for n, c in other:
        t.append(n, style="cyan")
        t.append(f"({c}) ", style="white")
    if mcp:
        t.append("\n[MCP] ", style="dim")
        for n, c in mcp:
            t.append(n.split("__")[-1], style="dim cyan")
            t.append(f"({c}) ", style="dim white")
    return Panel(t, title=f"[bold]Tools[/] [dim]({len(session.tools)} unique)[/]", border_style="yellow")


def _rich_agents_table(session: Session) -> Any | None:
    if not session.agents:
        return None
    tbl = Table(
        title=f"Sub-Agents ({len(session.agents)})",
        box=box.ROUNDED,
        border_style="magenta",
    )
    tbl.add_column("Description", style="white", max_width=48)
    tbl.add_column("Type", style="dim cyan")
    tbl.add_column("Model", style="cyan")
    tbl.add_column("In", justify="right", style="yellow")
    tbl.add_column("Out", justify="right", style="green")
    tbl.add_column("Cache↓", justify="right", style="bright_green")
    tbl.add_column("Total", justify="right", style="bold white")
    tbl.add_column("Top Tools", style="dim")

    for a in session.agents:
        desc = a.description or a.agent_type or a.agent_id[:12]
        desc = (desc[:45] + "…") if len(desc) > 48 else desc
        top = sorted(a.tools.items(), key=lambda x: -x[1])[:3]
        tools_str = " ".join(f"{n}({c})" for n, c in top)
        tbl.add_row(
            desc,
            a.agent_type or "—",
            short_model(a.model) if a.model else "—",
            fmt_n(a.toks.inp),
            fmt_n(a.toks.out),
            fmt_n(a.toks.cache_r),
            fmt_n(a.toks.total),
            tools_str or "—",
        )
    return tbl


def _rich_insights_panel(session: Session, history: list[SessionSummary]) -> Any:
    insights = build_insights(session, history)
    t = Text()
    for i, (icon, msg) in enumerate(insights):
        style = "yellow" if "⚠" in icon or "⚡" in icon else "green" if "✓" in icon else "cyan"
        suffix = "\n" if i < len(insights) - 1 else ""
        t.append(f"{icon}  {msg}{suffix}", style=style)
    return Panel(t, title="[bold]Insights[/]", border_style="green")


def _print_session_rich(session: Session, history: list[SessionSummary]) -> None:
    from cc_track.analysis import score_session

    console = _get_console()
    score, grade = score_session(session)
    session_type = classify_session(session.tools)

    console.print(_rich_header(session, score, grade, session_type))

    tbl, cache_bar = _rich_token_table(session)
    console.print(tbl)
    console.print(cache_bar)
    console.print()

    chart = _rich_context_chart(session)
    if chart:
        console.print(chart)

    tools = _rich_tools_panel(session)
    if tools:
        console.print(tools)

    agents = _rich_agents_table(session)
    if agents:
        console.print(agents)

    console.print(_rich_insights_panel(session, history))


# ── Public API ────────────────────────────────────────────────────────────────

def print_session(
    session: Session,
    history: list[SessionSummary],
    use_rich: bool = True,
) -> None:
    if _use_rich(use_rich):
        _print_session_rich(session, history)
    else:
        _print_session_plain(session, history)


def print_session_list(
    sessions: list[tuple[Path, str]],
    use_rich: bool = True,
) -> None:
    if not sessions:
        print("No sessions found.")
        return

    if _use_rich(use_rich):
        from datetime import datetime

        from rich import box
        from rich.table import Table

        console = _get_console()
        tbl = Table(title="Recent Claude Code Sessions", box=box.ROUNDED, border_style="blue")
        tbl.add_column("#", style="dim", width=3)
        tbl.add_column("Session", style="cyan", width=10)
        tbl.add_column("Project", style="white")
        tbl.add_column("Modified", style="dim")
        tbl.add_column("Size", justify="right", style="dim")

        for i, (path, proj) in enumerate(sessions[:25], 1):
            mtime = datetime.fromtimestamp(path.stat().st_mtime).strftime("%m-%d %H:%M")
            sz = path.stat().st_size
            size_str = f"{sz // 1024}k" if sz >= 1024 else f"{sz}B"
            from cc_track.models import Session as S
            proj_display = S(sid="", project=proj).display_project()
            tbl.add_row(str(i), path.stem[:8] + "…", proj_display, mtime, size_str)
        console.print(tbl)
    else:
        from datetime import datetime

        print(f"\n{'#':<3} {'Session':<10} {'Project':<30} {'Modified'}")
        print("─" * 60)
        for i, (path, proj) in enumerate(sessions[:25], 1):
            from cc_track.models import Session as S
            proj_display = S(sid="", project=proj).display_project()
            mtime = datetime.fromtimestamp(path.stat().st_mtime).strftime("%m-%d %H:%M")
            print(f"{i:<3} {path.stem[:8]:<10} {proj_display:<30} {mtime}")


def print_trends(
    history: list[SessionSummary],
    use_rich: bool = True,
) -> None:
    if not history:
        msg = "No session history yet. Run 'cc-track show' on a session to start tracking."
        if _use_rich(use_rich):
            _get_console().print(f"[dim]{msg}[/]")
        else:
            print(msg)
        return

    recent = history[-10:]
    patterns = detect_patterns(history)

    if _use_rich(use_rich):
        from rich import box
        from rich.panel import Panel
        from rich.table import Table
        from rich.text import Text

        console = _get_console()
        tbl = Table(title="Session Efficiency Trends", box=box.ROUNDED, border_style="blue")
        tbl.add_column("Date", style="dim")
        tbl.add_column("Project", style="white")
        tbl.add_column("Score", justify="right")
        tbl.add_column("Grade", justify="center")
        tbl.add_column("Type", style="cyan")
        tbl.add_column("Tokens", justify="right", style="yellow")
        tbl.add_column("Cache%", justify="right", style="bright_green")
        tbl.add_column("Sub%", justify="right", style="dim")

        for s in recent:
            grade_color = (
                "bright_green" if s.grade == "A"
                else "green" if s.grade == "B"
                else "yellow" if s.grade == "C"
                else "red"
            )
            tbl.add_row(
                s.date,
                s.project[:20],
                str(s.score),
                Text(s.grade, style=grade_color),
                s.session_type,
                fmt_n(s.total_tokens),
                f"{s.cache_rate*100:.0f}%",
                f"{s.sub_agent_pct*100:.0f}%",
            )
        console.print(tbl)

        if patterns:
            t = Text()
            for p in patterns:
                t.append(f"💡  {p}\n", style="cyan")
            console.print(Panel(t.strip(), title="[bold]Patterns[/]", border_style="yellow"))
    else:
        print(f"\n{'Date':<12} {'Project':<20} {'Score':>5} {'Grade':>5} {'Type':<14} {'Tokens':>8} {'Cache%':>7} {'Sub%':>5}")
        print("─" * 80)
        for s in recent:
            print(
                f"{s.date:<12} {s.project[:20]:<20} {s.score:>5} {s.grade:>5}"
                f" {s.session_type:<14} {fmt_n(s.total_tokens):>8}"
                f" {s.cache_rate*100:>6.0f}% {s.sub_agent_pct*100:>4.0f}%"
            )
        if patterns:
            print("\nPatterns:")
            for p in patterns:
                print(f"  💡  {p}")


def build_live_renderables(session: Session) -> list[Any]:
    if not _RICH_AVAILABLE:
        return []

    from cc_track.analysis import score_session

    score, grade = score_session(session)
    session_type = classify_session(session.tools)
    renderables: list[Any] = []

    renderables.append(_rich_header(session, score, grade, session_type))

    tbl, cache_bar = _rich_token_table(session)
    renderables.append(tbl)
    renderables.append(cache_bar)

    chart = _rich_context_chart(session)
    if chart:
        renderables.append(chart)

    tools = _rich_tools_panel(session)
    if tools:
        renderables.append(tools)

    agents = _rich_agents_table(session)
    if agents:
        renderables.append(agents)

    return renderables
