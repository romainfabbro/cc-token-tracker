from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import plotly.graph_objects as go

from cc_track.analysis import build_insights, classify_session, compact_advice, score_session
from cc_track.history import SessionSummary
from cc_track.models import Session, fmt_dur, fmt_n, short_model

_BG = "#0d1117"
_PANEL = "#161b22"
_BORDER = "#21262d"
_ACCENT = "#e94560"
_TEXT = "#c9d1d9"
_SUBTEXT = "#8b949e"
_GRIDLINE = "#21262d"

GRADE_COLORS: dict[str, str] = {
    "A": "#3fb950",
    "B": "#84cc16",
    "C": "#d29922",
    "D": "#db6d28",
    "F": "#f85149",
}

_CHART_COLORS = ["#6366f1", "#22c55e", "#f59e0b", "#06b6d4", "#e94560", "#a855f7"]


def _empty_fig(title: str) -> go.Figure:
    fig = go.Figure()
    fig.update_layout(
        title=dict(text=title, font=dict(color=_TEXT, size=14)),
        **_layout(),
    )
    return fig


def _layout(**extra: object) -> dict:
    base: dict = dict(
        paper_bgcolor=_PANEL,
        plot_bgcolor=_PANEL,
        font=dict(color=_TEXT, family="'Inter','Segoe UI',system-ui,sans-serif", size=12),
        margin=dict(l=50, r=20, t=45, b=40),
    )
    base.update(extra)
    return base


# ── Per-session chart builders ───────────────────────────────────────────────


def _fig_token_donut(session: Session) -> go.Figure:
    tt = session.total
    labels = ["Input", "Output", "Cache Written", "Cache Read"]
    values = [tt.inp, tt.out, tt.cache_w, tt.cache_r]
    colors = ["#6366f1", "#22c55e", "#f59e0b", "#06b6d4"]

    fig = go.Figure(go.Pie(
        labels=labels,
        values=values,
        hole=0.55,
        marker=dict(colors=colors, line=dict(color=_PANEL, width=2)),
        textinfo="percent+label",
        textfont=dict(color=_TEXT, size=11),
        hovertemplate="%{label}: %{value:,} (%{percent})<extra></extra>",
    ))
    fig.update_layout(
        title=dict(text="Token Breakdown", font=dict(color=_TEXT, size=14)),
        showlegend=False,
        **_layout(),
    )
    return fig


def _fig_tokens_by_model(session: Session) -> go.Figure:
    if not session.models:
        return _empty_fig("Tokens by Model")
    fig = go.Figure()

    names = [short_model(m) for m in session.models]
    toks_list = list(session.models.values())

    for label, color, attr in [
        ("Input", "#6366f1", "inp"),
        ("Output", "#22c55e", "out"),
        ("Cache Written", "#f59e0b", "cache_w"),
        ("Cache Read", "#06b6d4", "cache_r"),
    ]:
        fig.add_trace(go.Bar(
            name=label,
            x=names,
            y=[getattr(t, attr) for t in toks_list],
            marker_color=color,
        ))

    fig.update_layout(
        barmode="stack",
        title=dict(text="Tokens by Model", font=dict(color=_TEXT, size=14)),
        xaxis=dict(gridcolor=_GRIDLINE, linecolor=_GRIDLINE),
        yaxis=dict(gridcolor=_GRIDLINE, linecolor=_GRIDLINE),
        legend=dict(font=dict(color=_TEXT, size=11)),
        **_layout(),
    )
    return fig


def _fig_context_growth(session: Session) -> go.Figure:
    tl = session.turns_timeline
    if not tl:
        return _empty_fig("Context Growth")
    fig = go.Figure()

    x = [t.index for t in tl]
    y = [t.cumulative_input for t in tl]

    fig.add_trace(go.Scatter(
        x=x, y=y,
        mode="lines+markers",
        name="Cumulative Input",
        line=dict(color="#6366f1", width=2),
        marker=dict(color="#6366f1", size=5),
        fill="tozeroy",
        fillcolor="rgba(99,102,241,0.1)",
        hovertemplate="Turn %{x}: %{y:,} tokens<extra></extra>",
    ))

    advice = compact_advice(tl)
    if advice:
        m = re.match(r"Turn (\d+)", advice)
        if m:
            turn_num = int(m.group(1))
            if 1 <= turn_num <= len(tl):
                fig.add_vline(
                    x=turn_num,
                    line_width=1.5,
                    line_dash="dash",
                    line_color=_ACCENT,
                    annotation_text="⚡ /compact",
                    annotation_font_color=_ACCENT,
                    annotation_font_size=11,
                )

    fig.update_layout(
        title=dict(text="Context Growth per Turn", font=dict(color=_TEXT, size=14)),
        xaxis=dict(title="Turn", gridcolor=_GRIDLINE, linecolor=_GRIDLINE),
        yaxis=dict(title="Cumulative Input Tokens", gridcolor=_GRIDLINE, linecolor=_GRIDLINE),
        **_layout(),
    )
    return fig


def _fig_growth_rate(session: Session) -> go.Figure:
    tl = session.turns_timeline
    if len(tl) < 2:
        return _empty_fig("Growth Rate")
    fig = go.Figure()

    x = [tl[i].index for i in range(1, len(tl))]
    y = [tl[i].cumulative_input - tl[i - 1].cumulative_input for i in range(1, len(tl))]
    avg_y = sum(y) / len(y) if y else 0
    colors = [_ACCENT if v > avg_y * 1.5 else "#6366f1" for v in y]

    fig.add_trace(go.Bar(
        x=x, y=y,
        marker_color=colors,
        showlegend=False,
        hovertemplate="Turn %{x}: +%{y:,} tokens<extra></extra>",
    ))
    fig.update_layout(
        title=dict(text="Token Growth Rate per Turn", font=dict(color=_TEXT, size=14)),
        xaxis=dict(title="Turn", gridcolor=_GRIDLINE, linecolor=_GRIDLINE),
        yaxis=dict(title="Tokens Added", gridcolor=_GRIDLINE, linecolor=_GRIDLINE),
        **_layout(),
    )
    return fig


def _score_components(session: Session) -> tuple[float, float, float, float]:
    tt = session.total
    cache_s = min(tt.hit_rate() / 0.6, 1.0) * 35
    processed = tt.inp + tt.cache_w
    output_s = min((tt.out / max(processed, 1)) / 0.25, 1.0) * 25

    tl = session.turns_timeline
    if tt.inp < 5000 or len(tl) < 3:
        context_s = 20.0
    else:
        growths = [tl[i].cumulative_input - tl[i - 1].cumulative_input for i in range(1, len(tl))]
        mid = max(len(growths) // 2, 1)
        first_half = growths[:mid]
        second_half = growths[mid:] if growths[mid:] else growths
        fa = sum(first_half) / len(first_half)
        sa = sum(second_half) / len(second_half)
        penalty = min(max(sa / max(fa, 1) - 1.0, 0.0), 2.0) / 2.0
        context_s = (1.0 - penalty) * 25.0

    sub_pct = session.agents_total().total / max(tt.total, 1)
    sub_s = max(0.0, 1.0 - max(0.0, sub_pct - 0.4)) * 15
    return cache_s, output_s, context_s, sub_s


def _fig_score_radar(session: Session) -> go.Figure:
    cache_s, output_s, context_s, sub_s = _score_components(session)
    maxvals = [35.0, 25.0, 25.0, 15.0]
    raw = [cache_s, output_s, context_s, sub_s]
    norm = [(v / m) * 100 for v, m in zip(raw, maxvals)]

    cats = [
        "Cache Efficiency (35)",
        "Output Ratio (25)",
        "Context Control (25)",
        "Sub-agent Cost (15)",
    ]
    cats_closed = cats + [cats[0]]
    vals_closed = norm + [norm[0]]

    fig = go.Figure(go.Scatterpolar(
        r=vals_closed,
        theta=cats_closed,
        fill="toself",
        fillcolor="rgba(99,102,241,0.25)",
        line=dict(color="#6366f1", width=2),
        name="Score",
    ))
    fig.update_layout(
        polar=dict(
            bgcolor=_PANEL,
            angularaxis=dict(
                tickcolor=_TEXT,
                linecolor=_GRIDLINE,
                tickfont=dict(color=_TEXT, size=10),
            ),
            radialaxis=dict(
                range=[0, 100],
                tickcolor=_SUBTEXT,
                linecolor=_GRIDLINE,
                gridcolor=_GRIDLINE,
                tickfont=dict(color=_SUBTEXT, size=9),
            ),
        ),
        title=dict(text="Score Components", font=dict(color=_TEXT, size=14)),
        showlegend=False,
        **_layout(),
    )
    return fig


def _fig_tool_bar(session: Session) -> go.Figure:
    if not session.tools:
        return _empty_fig("Tool Usage")
    fig = go.Figure()

    sorted_tools = sorted(session.tools.items(), key=lambda x: x[1], reverse=True)[:15]
    names = [t[0] for t in sorted_tools]
    counts = [t[1] for t in sorted_tools]
    colors = [_ACCENT if "mcp__" in n else "#6366f1" for n in names]

    fig.add_trace(go.Bar(
        x=counts[::-1],
        y=names[::-1],
        orientation="h",
        marker_color=colors[::-1],
        showlegend=False,
        hovertemplate="%{y}: %{x} calls<extra></extra>",
    ))
    fig.update_layout(
        title=dict(text="Tool Usage (top 15)", font=dict(color=_TEXT, size=14)),
        xaxis=dict(title="Calls", gridcolor=_GRIDLINE, linecolor=_GRIDLINE),
        yaxis=dict(gridcolor=_GRIDLINE, linecolor=_GRIDLINE, tickfont=dict(size=10)),
        **_layout(margin=dict(l=190, r=20, t=45, b=40)),
    )
    return fig


def _fig_tool_split(session: Session) -> go.Figure:
    builtin = sum(v for k, v in session.tools.items() if not k.startswith("mcp__"))
    mcp = sum(v for k, v in session.tools.items() if k.startswith("mcp__"))
    if builtin + mcp == 0:
        return _empty_fig("Tool Split")
    fig = go.Figure()

    fig.add_trace(go.Pie(
        labels=["Built-in", "MCP"],
        values=[builtin, mcp],
        hole=0.5,
        marker=dict(colors=["#6366f1", _ACCENT], line=dict(color=_PANEL, width=2)),
        textfont=dict(color=_TEXT),
    ))
    fig.update_layout(
        title=dict(text="Built-in vs MCP Tools", font=dict(color=_TEXT, size=14)),
        legend=dict(font=dict(color=_TEXT)),
        **_layout(),
    )
    return fig


def _fig_agent_bar(session: Session) -> go.Figure:
    if not session.agents:
        return _empty_fig("Sub-agent Costs")
    fig = go.Figure()

    names = [f"{a.agent_type or 'agent'} · {a.agent_id[:6]}" for a in session.agents]
    totals = [a.toks.total for a in session.agents]

    fig.add_trace(go.Bar(
        x=totals[::-1],
        y=names[::-1],
        orientation="h",
        marker_color=_ACCENT,
        showlegend=False,
        hovertemplate="%{y}: %{x:,} tokens<extra></extra>",
    ))
    fig.update_layout(
        title=dict(text="Sub-agent Token Cost", font=dict(color=_TEXT, size=14)),
        xaxis=dict(title="Total Tokens", gridcolor=_GRIDLINE, linecolor=_GRIDLINE),
        yaxis=dict(gridcolor=_GRIDLINE, linecolor=_GRIDLINE),
        **_layout(),
    )
    return fig


# ── Cross-session trend charts ───────────────────────────────────────────────


def _fig_history_score(history: list[SessionSummary]) -> go.Figure:
    dates = [s.date for s in history]
    scores = [s.score for s in history]
    grade_colors = [GRADE_COLORS.get(s.grade, "#6366f1") for s in history]

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=dates, y=scores,
        mode="lines",
        line=dict(color="#6366f1", width=2),
        showlegend=False,
    ))
    fig.add_trace(go.Scatter(
        x=dates, y=scores,
        mode="markers",
        marker=dict(color=grade_colors, size=10, line=dict(width=1, color=_PANEL)),
        text=[f"Grade {s.grade}" for s in history],
        hovertemplate="%{x}: %{y} (%{text})<extra></extra>",
        showlegend=False,
    ))
    fig.update_layout(
        title=dict(text="Efficiency Score over Time", font=dict(color=_TEXT, size=14)),
        xaxis=dict(gridcolor=_GRIDLINE, linecolor=_GRIDLINE),
        yaxis=dict(range=[0, 100], title="Score", gridcolor=_GRIDLINE, linecolor=_GRIDLINE),
        **_layout(),
    )
    return fig


def _fig_history_tokens(history: list[SessionSummary]) -> go.Figure:
    fig = go.Figure(go.Scatter(
        x=[s.date for s in history],
        y=[s.total_tokens for s in history],
        mode="lines+markers",
        line=dict(color="#22c55e", width=2),
        marker=dict(color="#22c55e", size=6),
        fill="tozeroy",
        fillcolor="rgba(34,197,94,0.1)",
        hovertemplate="%{x}: %{y:,} tokens<extra></extra>",
    ))
    fig.update_layout(
        title=dict(text="Token Volume over Time", font=dict(color=_TEXT, size=14)),
        xaxis=dict(gridcolor=_GRIDLINE, linecolor=_GRIDLINE),
        yaxis=dict(title="Total Tokens", gridcolor=_GRIDLINE, linecolor=_GRIDLINE),
        **_layout(),
    )
    return fig


def _fig_history_cache(history: list[SessionSummary]) -> go.Figure:
    fig = go.Figure(go.Scatter(
        x=[s.date for s in history],
        y=[round(s.cache_rate * 100, 1) for s in history],
        mode="lines+markers",
        line=dict(color="#06b6d4", width=2),
        marker=dict(color="#06b6d4", size=6),
        hovertemplate="%{x}: %{y:.1f}%<extra></extra>",
    ))
    fig.add_hline(
        y=20,
        line_dash="dash",
        line_color=_ACCENT,
        annotation_text="20% threshold",
        annotation_font_color=_ACCENT,
        annotation_font_size=10,
    )
    fig.update_layout(
        title=dict(text="Cache Hit Rate Trend", font=dict(color=_TEXT, size=14)),
        xaxis=dict(gridcolor=_GRIDLINE, linecolor=_GRIDLINE),
        yaxis=dict(title="%", range=[0, 105], gridcolor=_GRIDLINE, linecolor=_GRIDLINE),
        **_layout(),
    )
    return fig


def _fig_history_type_pie(history: list[SessionSummary]) -> go.Figure:
    counts = Counter(s.session_type for s in history)
    labels = list(counts.keys())
    values = list(counts.values())

    fig = go.Figure(go.Pie(
        labels=labels,
        values=values,
        hole=0.4,
        marker=dict(colors=_CHART_COLORS[: len(labels)], line=dict(color=_PANEL, width=2)),
        textfont=dict(color=_TEXT),
    ))
    fig.update_layout(
        title=dict(text="Session Type Distribution", font=dict(color=_TEXT, size=14)),
        legend=dict(font=dict(color=_TEXT)),
        **_layout(),
    )
    return fig


def _fig_history_subagent_area(history: list[SessionSummary]) -> go.Figure:
    fig = go.Figure(go.Scatter(
        x=[s.date for s in history],
        y=[round(s.sub_agent_pct * 100, 1) for s in history],
        mode="lines+markers",
        line=dict(color="#f59e0b", width=2),
        marker=dict(color="#f59e0b", size=6),
        fill="tozeroy",
        fillcolor="rgba(245,158,11,0.1)",
        hovertemplate="%{x}: %{y:.1f}%<extra></extra>",
    ))
    fig.add_hline(
        y=40,
        line_dash="dash",
        line_color=_ACCENT,
        annotation_text="40% threshold",
        annotation_font_color=_ACCENT,
        annotation_font_size=10,
    )
    fig.update_layout(
        title=dict(text="Sub-agent Overhead Trend", font=dict(color=_TEXT, size=14)),
        xaxis=dict(gridcolor=_GRIDLINE, linecolor=_GRIDLINE),
        yaxis=dict(title="%", range=[0, 105], gridcolor=_GRIDLINE, linecolor=_GRIDLINE),
        **_layout(),
    )
    return fig


# ── HTML assembly ─────────────────────────────────────────────────────────────


def _chart_html(fig: go.Figure) -> str:
    return fig.to_html(
        full_html=False,
        include_plotlyjs=False,
        config={"displayModeBar": False, "responsive": True},
    )


_CSS = """\
:root{
  --bg:#0d1117;--panel:#161b22;--border:#21262d;--accent:#e94560;
  --text:#c9d1d9;--subtext:#8b949e;--radius:8px
}
*,*::before,*::after{box-sizing:border-box}
body{
  margin:0;background:var(--bg);color:var(--text);font-size:14px;
  font-family:'Inter','Segoe UI',system-ui,sans-serif
}
.container{max-width:1400px;margin:0 auto;padding:0 20px 48px}
header{
  background:var(--panel);border-bottom:1px solid var(--border);
  padding:12px 20px;display:flex;align-items:center;gap:20px;flex-wrap:wrap
}
.brand{font-size:18px;font-weight:700;color:#fff;letter-spacing:-.3px}
.sep{color:var(--border)}
.sid{font-family:monospace;font-size:13px;color:var(--subtext)}
.proj{font-size:13px;color:var(--subtext)}
.kpi-grid{
  display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));
  gap:12px;margin:20px 0
}
.kpi-card{
  background:var(--panel);border:1px solid var(--border);
  border-radius:var(--radius);padding:16px 18px;
  display:flex;flex-direction:column;gap:4px
}
.kpi-label{font-size:11px;text-transform:uppercase;letter-spacing:.5px;color:var(--subtext)}
.kpi-value{font-size:26px;font-weight:700;line-height:1.1}
.kpi-sub{font-size:12px;color:var(--subtext)}
.grid-2{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:12px}
.grid-3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px;margin-bottom:12px}
.card{
  background:var(--panel);border:1px solid var(--border);
  border-radius:var(--radius);overflow:hidden;margin-bottom:12px
}
.section-sep{
  margin:28px 0 16px;display:flex;align-items:center;gap:12px;
  color:var(--subtext);font-size:12px;text-transform:uppercase;letter-spacing:1px
}
.section-sep::before,.section-sep::after{content:'';flex:1;height:1px;background:var(--border)}
.insights-grid{display:flex;flex-direction:column;gap:8px;margin-bottom:16px}
.insight-card{
  display:flex;align-items:flex-start;gap:10px;padding:12px 16px;
  border-radius:var(--radius);border:1px solid var(--border);
  font-size:13px;line-height:1.5
}
.insight-ok{background:rgba(63,185,80,.08);border-color:rgba(63,185,80,.25)}
.insight-warn{background:rgba(233,69,96,.08);border-color:rgba(233,69,96,.25)}
.insight-tip{background:rgba(99,102,241,.08);border-color:rgba(99,102,241,.25)}
.insight-icon{font-size:16px;flex-shrink:0;margin-top:1px}
@media(max-width:900px){.grid-2,.grid-3{grid-template-columns:1fr}}
"""

_HTML_TEMPLATE = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>cc-track &mdash; {sid_short}</title>
<script src="https://cdn.plot.ly/plotly-latest.min.js"></script>
<style>
{css}
</style>
</head>
<body>
<header>
  <span class="brand">cc-track</span>
  <span class="sep">|</span>
  <span class="sid">Session {sid_short}</span>
  <span class="sep">|</span>
  <span class="proj">{project}&nbsp;&middot;&nbsp;{date}</span>
</header>
<div class="container">
  <div class="kpi-grid">
    <div class="kpi-card">
      <span class="kpi-label">Efficiency Score</span>
      <span class="kpi-value" style="color:{grade_color}">
        {score} <span style="font-size:18px">({grade})</span></span>
      <span class="kpi-sub">{session_type}</span>
    </div>
    <div class="kpi-card">
      <span class="kpi-label">Cache Hit Rate</span>
      <span class="kpi-value">{cache_pct}%</span>
      <span class="kpi-sub">cache read / total input</span>
    </div>
    <div class="kpi-card">
      <span class="kpi-label">Total Tokens</span>
      <span class="kpi-value">{total_tokens}</span>
      <span class="kpi-sub">input + output + cache</span>
    </div>
    <div class="kpi-card">
      <span class="kpi-label">Duration</span>
      <span class="kpi-value">{duration}</span>
      <span class="kpi-sub">{turn_count} turns</span>
    </div>
    <div class="kpi-card">
      <span class="kpi-label">Sub-agent Cost</span>
      <span class="kpi-value">{sub_pct}%</span>
      <span class="kpi-sub">{agent_count} sub-agent(s)</span>
    </div>
  </div>

  <div class="grid-2">
    <div class="card">{chart_donut}</div>
    <div class="card">{chart_models}</div>
  </div>

  <div class="card">{chart_growth}</div>

  <div class="grid-2">
    <div class="card">{chart_rate}</div>
    <div class="card">{chart_radar}</div>
  </div>

  <div class="grid-2">
    <div class="card">{chart_tools}</div>
    <div class="card">{chart_split}</div>
  </div>

  <div class="card">{chart_agents}</div>

  <div class="section-sep">Insights</div>
  <div class="insights-grid">
{insights_html}
  </div>

{trends_section}
</div>
</body>
</html>
"""

_TRENDS_TEMPLATE = """\
  <div class="section-sep">Historical Trends &mdash; {n_sessions} sessions</div>
  <div class="grid-3">
    <div class="card">{chart_hist_score}</div>
    <div class="card">{chart_hist_tokens}</div>
    <div class="card">{chart_hist_cache}</div>
  </div>
  <div class="grid-2">
    <div class="card">{chart_hist_type}</div>
    <div class="card">{chart_hist_sub}</div>
  </div>
"""


def _insights_html(insights: list[tuple[str, str]]) -> str:
    lines = []
    for icon, msg in insights:
        if icon == "✓":
            cls = "insight-ok"
        elif icon == "⚠":
            cls = "insight-warn"
        else:
            cls = "insight-tip"
        safe = msg.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        lines.append(
            f'    <div class="insight-card {cls}">'
            f'<span class="insight-icon">{icon}</span>'
            f"<span>{safe}</span></div>"
        )
    return "\n".join(lines)


def build_report(
    session: Session,
    history: list[SessionSummary],
    output_path: Path | None = None,
) -> Path:
    """Generate a self-contained HTML dashboard and return its path."""
    if output_path is None:
        share_dir = Path.home() / ".local" / "share" / "cc-track"
        share_dir.mkdir(parents=True, exist_ok=True)
        output_path = share_dir / f"report-{session.sid[:8]}.html"

    score, grade = score_session(session)
    session_type = classify_session(session.tools)
    insights = build_insights(session, history)

    tt = session.total
    dur = session.duration_seconds()
    dur_str = fmt_dur(dur) if dur is not None else "—"
    grade_color = GRADE_COLORS.get(grade, "#6366f1")
    sub_total = session.agents_total().total
    sub_pct_val = round(sub_total / max(tt.total, 1) * 100, 1)
    date_str = session.t_start.strftime("%Y-%m-%d") if session.t_start else "—"

    charts = {
        "donut": _chart_html(_fig_token_donut(session)),
        "models": _chart_html(_fig_tokens_by_model(session)),
        "growth": _chart_html(_fig_context_growth(session)),
        "rate": _chart_html(_fig_growth_rate(session)),
        "radar": _chart_html(_fig_score_radar(session)),
        "tools": _chart_html(_fig_tool_bar(session)),
        "split": _chart_html(_fig_tool_split(session)),
        "agents": _chart_html(_fig_agent_bar(session)),
    }

    trends_section = ""
    if len(history) >= 2:
        trend_charts = {
            "hist_score": _chart_html(_fig_history_score(history)),
            "hist_tokens": _chart_html(_fig_history_tokens(history)),
            "hist_cache": _chart_html(_fig_history_cache(history)),
            "hist_type": _chart_html(_fig_history_type_pie(history)),
            "hist_sub": _chart_html(_fig_history_subagent_area(history)),
        }
        trends_section = _TRENDS_TEMPLATE.format(
            n_sessions=len(history),
            chart_hist_score=trend_charts["hist_score"],
            chart_hist_tokens=trend_charts["hist_tokens"],
            chart_hist_cache=trend_charts["hist_cache"],
            chart_hist_type=trend_charts["hist_type"],
            chart_hist_sub=trend_charts["hist_sub"],
        )

    html = _HTML_TEMPLATE.format(
        css=_CSS,
        sid_short=session.sid[:8],
        project=session.display_project(),
        date=date_str,
        grade_color=grade_color,
        score=score,
        grade=grade,
        session_type=session_type,
        cache_pct=round(tt.hit_rate() * 100, 1),
        total_tokens=fmt_n(tt.total),
        duration=dur_str,
        turn_count=session.turn_count,
        sub_pct=sub_pct_val,
        agent_count=len(session.agents),
        chart_donut=charts["donut"],
        chart_models=charts["models"],
        chart_growth=charts["growth"],
        chart_rate=charts["rate"],
        chart_radar=charts["radar"],
        chart_tools=charts["tools"],
        chart_split=charts["split"],
        chart_agents=charts["agents"],
        insights_html=_insights_html(insights),
        trends_section=trends_section,
    )

    output_path.write_text(html, encoding="utf-8")
    return output_path
