from __future__ import annotations

import json
import re
import socket
import time
from datetime import UTC, datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
from socketserver import TCPServer
from threading import Thread

from cc_track.analysis import build_insights, compact_advice, score_session
from cc_track.copilot_parser import find_latest_copilot, load_copilot_session
from cc_track.dashboard import GRADE_COLORS
from cc_track.models import Session, fmt_dur, fmt_n
from cc_track.parser import find_latest, load_session

# ── Data builder ──────────────────────────────────────────────────────────────


def build_live_data(session: Session) -> dict:
    """Compute the lightweight JSON payload for the live dashboard."""
    score, grade = score_session(session)
    tt = session.total
    sub_total = session.agents_total().total
    sub_pct = sub_total / max(tt.total, 1)
    dur = session.duration_seconds()
    dur_str = fmt_dur(dur) if dur is not None else "—"

    alerts = {
        "compact_now": tt.inp > 100_000,
        "compact_soon": 50_000 < tt.inp <= 100_000,
        "agent_overload": sub_pct > 0.60,
        "cache_warn": tt.total > 10_000 and tt.hit_rate() < 0.15,
    }

    insights = build_insights(session, [])

    tl = session.turns_timeline
    growth_x = [t.index for t in tl]
    growth_y = [t.cumulative_input for t in tl]

    compact_turn = None
    advice = compact_advice(tl)
    if advice:
        m = re.match(r"Turn (\d+)", advice)
        if m:
            compact_turn = int(m.group(1))

    rate_x = [tl[i].index for i in range(1, len(tl))]
    rate_y = [tl[i].cumulative_input - tl[i - 1].cumulative_input for i in range(1, len(tl))]

    return {
        "score": score,
        "grade": grade,
        "grade_color": GRADE_COLORS.get(grade, "#6366f1"),
        "cache_pct": round(tt.hit_rate() * 100, 1),
        "total_tokens_fmt": fmt_n(tt.total),
        "inp_tokens": tt.inp,
        "sub_pct": round(sub_pct * 100, 1),
        "turn_count": session.turn_count,
        "duration": dur_str,
        "alerts": alerts,
        "insights": [{"icon": icon, "msg": msg} for icon, msg in insights],
        "growth_x": growth_x,
        "growth_y": growth_y,
        "compact_turn": compact_turn,
        "rate_x": rate_x,
        "rate_y": rate_y,
        "agent_names": [
            f"{a.agent_type or 'agent'} · {a.agent_id[:6]}" for a in session.agents
        ],
        "agent_values": [a.toks.total for a in session.agents],
        "ts": datetime.now(UTC).isoformat(),
    }


# ── HTML / CSS / JS templates ─────────────────────────────────────────────────

_LIVE_CSS = """\
:root{
  --bg:#0d1117;--panel:#161b22;--border:#21262d;--accent:#e94560;
  --text:#c9d1d9;--subtext:#8b949e;--radius:8px
}
*,*::before,*::after{box-sizing:border-box}
body{
  margin:0;background:var(--bg);color:var(--text);font-size:14px;
  font-family:'Inter','Segoe UI',system-ui,sans-serif
}
.alert-bar{
  position:sticky;top:0;z-index:100;
  background:var(--panel);border-bottom:2px solid var(--border);
  padding:10px 20px;display:flex;align-items:center;gap:12px;
  font-size:14px;font-weight:500;flex-wrap:wrap
}
.live-dot{
  width:10px;height:10px;border-radius:50%;flex-shrink:0;
  animation:pulse 2s infinite
}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.4}}
.badge{padding:3px 10px;border-radius:4px;font-size:12px;font-weight:600}
.badge-danger{
  background:rgba(248,81,73,.15);color:#f85149;
  border:1px solid rgba(248,81,73,.3)
}
.badge-warn{
  background:rgba(245,158,11,.15);color:#f59e0b;
  border:1px solid rgba(245,158,11,.3)
}
.badge-caution{
  background:rgba(210,153,34,.15);color:#d29922;
  border:1px solid rgba(210,153,34,.3)
}
header{
  background:var(--panel);border-bottom:1px solid var(--border);
  padding:10px 20px;display:flex;align-items:center;gap:16px;flex-wrap:wrap
}
.brand{font-size:17px;font-weight:700;color:#fff;letter-spacing:-.3px}
.live-badge{
  font-size:11px;font-weight:700;letter-spacing:1px;color:var(--accent);
  border:1px solid var(--accent);border-radius:3px;padding:1px 6px
}
.sep{color:var(--border)}
.sid{font-family:monospace;font-size:13px;color:var(--subtext)}
.proj{font-size:13px;color:var(--subtext)}
.container{max-width:1200px;margin:0 auto;padding:0 20px 40px}
.kpi-grid{
  display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));
  gap:12px;margin:20px 0
}
.kpi-card{
  background:var(--panel);border:1px solid var(--border);
  border-radius:var(--radius);padding:14px 16px;
  display:flex;flex-direction:column;gap:4px
}
.kpi-label{font-size:11px;text-transform:uppercase;letter-spacing:.5px;color:var(--subtext)}
.kpi-value{font-size:24px;font-weight:700;line-height:1.1}
.kpi-sub{font-size:11px;color:var(--subtext)}
.grid-2{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:12px}
.card{
  background:var(--panel);border:1px solid var(--border);
  border-radius:var(--radius);overflow:hidden;margin-bottom:12px
}
.card-title{
  font-size:12px;font-weight:600;color:var(--subtext);
  padding:10px 14px 2px;text-transform:uppercase;letter-spacing:.5px
}
.section-sep{
  margin:20px 0 12px;display:flex;align-items:center;gap:12px;
  color:var(--subtext);font-size:11px;text-transform:uppercase;letter-spacing:1px
}
.section-sep::before,.section-sep::after{
  content:'';flex:1;height:1px;background:var(--border)
}
.insights-grid{display:flex;flex-direction:column;gap:8px;margin-bottom:12px}
.insight-card{
  display:flex;align-items:flex-start;gap:10px;padding:10px 14px;
  border-radius:var(--radius);border:1px solid var(--border);
  font-size:13px;line-height:1.5
}
.insight-ok{background:rgba(63,185,80,.08);border-color:rgba(63,185,80,.25)}
.insight-warn{background:rgba(233,69,96,.08);border-color:rgba(233,69,96,.25)}
.insight-tip{background:rgba(99,102,241,.08);border-color:rgba(99,102,241,.25)}
.insight-icon{font-size:15px;flex-shrink:0;margin-top:1px}
.ts-label{
  font-size:12px;color:var(--subtext);text-align:center;
  padding:12px;border-top:1px solid var(--border)
}
@media(max-width:768px){.grid-2{grid-template-columns:1fr}}
"""

_LIVE_JS = """\
'use strict';

var PANEL = '#161b22';
var TEXT = '#c9d1d9';
var GRID = '#21262d';
var ACCENT = '#e94560';

var _cfg = {displayModeBar: false, responsive: true};
var _base = {
  paper_bgcolor: PANEL, plot_bgcolor: PANEL,
  font: {color: TEXT, size: 12},
  xaxis: {gridcolor: GRID, linecolor: GRID},
  yaxis: {gridcolor: GRID, linecolor: GRID}
};

function _ext(obj, extra) {
  return Object.assign({}, obj, extra);
}

function _growthLayout(d) {
  var shapes = [];
  if (d.compact_turn !== null && d.compact_turn !== undefined) {
    shapes.push({
      type: 'line', x0: d.compact_turn, x1: d.compact_turn, y0: 0, y1: 1,
      yref: 'paper', line: {color: ACCENT, dash: 'dash', width: 1.5}
    });
  }
  var maxY = d.growth_y.length ? Math.max.apply(null, d.growth_y) : 0;
  var maxX = d.growth_x.length ? Math.max.apply(null, d.growth_x) : 1;
  if (maxY > 40000) {
    shapes.push({
      type: 'line', x0: 0, x1: maxX + 1, y0: 50000, y1: 50000,
      line: {color: '#f59e0b', dash: 'dot', width: 1}
    });
  }
  if (maxY > 90000) {
    shapes.push({
      type: 'line', x0: 0, x1: maxX + 1, y0: 100000, y1: 100000,
      line: {color: '#f85149', dash: 'dot', width: 1}
    });
  }
  return _ext(_base, {
    margin: {l: 60, r: 20, t: 10, b: 40},
    xaxis: _ext(_base.xaxis, {title: 'Turn'}),
    yaxis: _ext(_base.yaxis, {title: 'Tokens'}),
    shapes: shapes
  });
}

function _growthTraces(d) {
  return [{
    x: d.growth_x, y: d.growth_y,
    type: 'scatter', mode: 'lines+markers',
    line: {color: '#6366f1', width: 2},
    marker: {color: '#6366f1', size: 5},
    fill: 'tozeroy', fillcolor: 'rgba(99,102,241,0.1)',
    hovertemplate: 'Turn %{x}: %{y:,} tokens<extra></extra>'
  }];
}

function _rateTraces(d) {
  var sum = d.rate_y.reduce(function(a, b) { return a + b; }, 0);
  var avg = d.rate_y.length ? sum / d.rate_y.length : 0;
  var colors = d.rate_y.map(function(v) { return v > avg * 1.5 ? ACCENT : '#6366f1'; });
  return [{
    x: d.rate_x, y: d.rate_y, type: 'bar',
    marker: {color: colors},
    showlegend: false,
    hovertemplate: 'Turn %{x}: +%{y:,} tokens<extra></extra>'
  }];
}

var _rateLayout = _ext(_base, {
  margin: {l: 60, r: 20, t: 10, b: 40},
  xaxis: _ext(_base.xaxis, {title: 'Turn'}),
  yaxis: _ext(_base.yaxis, {title: 'Tokens Added'}),
  showlegend: false
});

function _agentTraces(d) {
  var names = d.agent_names.slice().reverse();
  var vals = d.agent_values.slice().reverse();
  return [{
    x: vals, y: names, type: 'bar', orientation: 'h',
    marker: {color: ACCENT},
    showlegend: false,
    hovertemplate: '%{y}: %{x:,} tokens<extra></extra>'
  }];
}

var _agentLayout = _ext(_base, {
  margin: {l: 150, r: 20, t: 10, b: 40},
  xaxis: _ext(_base.xaxis, {title: 'Total Tokens'}),
  yaxis: _ext(_base.yaxis, {tickfont: {size: 10}})
});

function updateKPIs(d) {
  document.getElementById('kpi-score').innerHTML =
    '<span style="color:' + d.grade_color + '">' + d.score + ' (' + d.grade + ')</span>';
  document.getElementById('kpi-cache').textContent = d.cache_pct + '%';
  document.getElementById('kpi-tokens').textContent = d.total_tokens_fmt;
  document.getElementById('kpi-turns').textContent = d.turn_count + ' turns';
  var subEl = document.getElementById('kpi-sub');
  subEl.textContent = d.sub_pct + '%';
  subEl.style.color = d.alerts.agent_overload ? '#f85149' : '';
}

function updateAlertBar(d) {
  var alerts = [];
  if (d.alerts.compact_now) {
    alerts.push('<span class="badge badge-danger">⚠ /compact NOW</span>');
  } else if (d.alerts.compact_soon) {
    alerts.push('<span class="badge badge-warn">⚡ Consider /compact</span>');
  }
  if (d.alerts.agent_overload) {
    alerts.push(
      '<span class="badge badge-danger">⚠ Sub-agents: ' + d.sub_pct + '%</span>'
    );
  }
  if (d.alerts.cache_warn) {
    alerts.push('<span class="badge badge-caution">⚡ Low cache hit rate</span>');
  }
  var dot = (d.alerts.compact_now || d.alerts.agent_overload) ? '#f85149' :
    (d.alerts.compact_soon || d.alerts.cache_warn) ? '#f59e0b' : '#3fb950';
  var bar = document.getElementById('alert-bar');
  bar.innerHTML =
    '<span class="live-dot" style="background:' + dot + '"></span>' +
    '<strong>LIVE</strong>  Turn ' + d.turn_count +
    ' · ' + d.total_tokens_fmt + ' tokens' +
    (alerts.length ? '  ' + alerts.join(' ') : '');
}

function updateInsights(insights) {
  var el = document.getElementById('insights');
  if (!insights || !insights.length) {
    el.innerHTML = '<div class="insight-card insight-ok">' +
      '<span class="insight-icon">✓</span>' +
      '<span>Session looks healthy — no major inefficiencies</span></div>';
    return;
  }
  el.innerHTML = insights.map(function(i) {
    var cls = i.icon === '✓' ? 'insight-ok' :
              i.icon === '⚠' ? 'insight-warn' : 'insight-tip';
    var msg = i.msg.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    return '<div class="insight-card ' + cls + '">' +
      '<span class="insight-icon">' + i.icon + '</span>' +
      '<span>' + msg + '</span></div>';
  }).join('');
}

function timeSince(ts) {
  var sec = Math.floor((Date.now() - new Date(ts).getTime()) / 1000);
  if (sec < 5) { return 'just now'; }
  if (sec < 60) { return sec + 's ago'; }
  return Math.floor(sec / 60) + 'm ago';
}

async function refresh() {
  try {
    var r = await fetch('/data.json?' + Date.now());
    if (!r.ok) { throw new Error('HTTP ' + r.status); }
    var d = await r.json();
    updateKPIs(d);
    updateAlertBar(d);
    updateInsights(d.insights);
    if (d.growth_x && d.growth_x.length > 0) {
      Plotly.react('growth-div', _growthTraces(d), _growthLayout(d), _cfg);
    }
    if (d.rate_x && d.rate_x.length > 1) {
      Plotly.react('rate-div', _rateTraces(d), _rateLayout, _cfg);
    }
    if (d.agent_names && d.agent_names.length > 0) {
      document.getElementById('agents-section').style.display = '';
      Plotly.react('agents-div', _agentTraces(d), _agentLayout, _cfg);
    } else {
      document.getElementById('agents-section').style.display = 'none';
    }
    document.getElementById('ts').textContent = 'Updated ' + timeSince(d.ts) +
      ' · refreshing every ' + Math.round(__INTERVAL_MS__ / 1000) + 's';
  } catch(e) {
    document.getElementById('ts').textContent = 'Waiting for data... (' + e.message + ')';
  }
}

refresh();
setInterval(refresh, __INTERVAL_MS__);
"""

_LIVE_HTML = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>cc-track LIVE &mdash; __SID_SHORT__</title>
<script src="https://cdn.plot.ly/plotly-latest.min.js"></script>
<style>
__CSS__
</style>
</head>
<body>
<div id="alert-bar" class="alert-bar">
  <span class="live-dot" style="background:#3fb950"></span>
  <strong>LIVE</strong>
</div>
<header>
  <span class="brand">cc-track</span>
  <span class="live-badge">LIVE</span>
  <span class="sid">__SID_SHORT__</span>
  <span class="sep">|</span>
  <span class="proj">__PROJECT__</span>
</header>
<div class="container">
  <div class="kpi-grid">
    <div class="kpi-card">
      <span class="kpi-label">Score</span>
      <span id="kpi-score" class="kpi-value">&mdash;</span>
      <span class="kpi-sub">efficiency</span>
    </div>
    <div class="kpi-card">
      <span class="kpi-label">Cache Hit Rate</span>
      <span id="kpi-cache" class="kpi-value">&mdash;</span>
      <span class="kpi-sub">cache read / total input</span>
    </div>
    <div class="kpi-card">
      <span class="kpi-label">Total Tokens</span>
      <span id="kpi-tokens" class="kpi-value">&mdash;</span>
      <span class="kpi-sub">all types combined</span>
    </div>
    <div class="kpi-card">
      <span class="kpi-label">Turns</span>
      <span id="kpi-turns" class="kpi-value">&mdash;</span>
      <span class="kpi-sub">conversation turns</span>
    </div>
    <div class="kpi-card">
      <span class="kpi-label">Sub-agent Cost</span>
      <span id="kpi-sub" class="kpi-value">&mdash;</span>
      <span class="kpi-sub">% of total tokens</span>
    </div>
  </div>

  <div class="card">
    <div class="card-title">Context Growth</div>
    <div id="growth-div" style="height:280px"></div>
  </div>

  <div class="grid-2">
    <div class="card">
      <div class="card-title">Growth Rate per Turn</div>
      <div id="rate-div" style="height:220px"></div>
    </div>
    <div class="card" id="agents-section" style="display:none">
      <div class="card-title">Sub-agent Costs</div>
      <div id="agents-div" style="height:220px"></div>
    </div>
  </div>

  <div class="section-sep">Insights</div>
  <div id="insights" class="insights-grid">
    <div class="insight-card insight-tip">
      <span class="insight-icon">&#x231b;</span>
      <span>Connecting to live session&hellip;</span>
    </div>
  </div>

  <div id="ts" class="ts-label">Connecting&hellip;</div>
</div>
<script>
__JS__
</script>
</body>
</html>
"""


def build_live_html(session: Session, interval_ms: int = 3000) -> str:
    """Return the HTML string for the live monitoring dashboard."""
    js = _LIVE_JS.replace("__INTERVAL_MS__", str(interval_ms))
    return (
        _LIVE_HTML.replace("__SID_SHORT__", session.sid[:8])
        .replace("__PROJECT__", session.display_project())
        .replace("__CSS__", _LIVE_CSS)
        .replace("__JS__", js)
    )


# ── HTTP server ───────────────────────────────────────────────────────────────


def _find_free_port() -> int:
    with socket.socket() as s:
        s.bind(("", 0))
        return s.getsockname()[1]


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


def start_live_server(serve_dir: Path) -> tuple[TCPServer, int]:  # type: ignore[type-arg]
    """Start a local HTTP server in a daemon thread. Returns (server, port)."""
    port = _find_free_port()
    handler = partial(_QuietHandler, directory=str(serve_dir))
    srv = TCPServer(("", port), handler)
    Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port


# ── Watch loop ────────────────────────────────────────────────────────────────


def run_live_loop(
    session_path: Path,
    serve_dir: Path,
    server: TCPServer,  # type: ignore[type-arg]
    interval: float = 3.0,
    copilot: bool = False,
) -> None:
    """Watch session_path for changes and refresh data.json. Blocks until Ctrl+C."""
    watched = session_path
    proj = watched.parent.name
    last_mtime = 0.0

    try:
        while True:
            try:
                new_latest = find_latest_copilot() if copilot else find_latest()
                if new_latest and new_latest != watched:
                    watched = new_latest
                    proj = watched.parent.name
                    last_mtime = 0.0

                mtime = watched.stat().st_mtime
                if mtime != last_mtime:
                    last_mtime = mtime
                    session = (
                        load_copilot_session(watched) if copilot else load_session(watched, proj)
                    )
                    data = build_live_data(session)
                    (serve_dir / "data.json").write_text(
                        json.dumps(data), encoding="utf-8"
                    )
            except Exception:
                pass

            time.sleep(interval)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
