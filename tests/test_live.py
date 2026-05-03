import json
import urllib.request

from cc_track.live import build_live_data, build_live_html, start_live_server
from cc_track.models import AgentInfo, Toks

# ── build_live_data ───────────────────────────────────────────────────────────


def test_build_live_data_returns_dict(sample_session):
    d = build_live_data(sample_session)
    assert isinstance(d, dict)


def test_build_live_data_required_keys(sample_session):
    d = build_live_data(sample_session)
    for key in ("score", "grade", "grade_color", "cache_pct", "total_tokens_fmt",
                "inp_tokens", "sub_pct", "turn_count", "duration",
                "alerts", "insights", "growth_x", "growth_y",
                "compact_turn", "rate_x", "rate_y",
                "agent_names", "agent_values", "ts"):
        assert key in d, f"missing key: {key}"


def test_build_live_data_alert_keys(sample_session):
    d = build_live_data(sample_session)
    assert set(d["alerts"].keys()) == {
        "compact_now", "compact_soon", "agent_overload", "cache_warn"
    }


def test_build_live_data_no_alerts_healthy(sample_session):
    # sample_session has inp=12_000, well below thresholds
    d = build_live_data(sample_session)
    assert not d["alerts"]["compact_now"]
    assert not d["alerts"]["compact_soon"]
    assert not d["alerts"]["agent_overload"]


def test_build_live_data_alert_compact_now(sample_session):
    sample_session.total = Toks(inp=150_000, out=1000, cache_w=100, cache_r=50_000)
    d = build_live_data(sample_session)
    assert d["alerts"]["compact_now"]
    assert not d["alerts"]["compact_soon"]


def test_build_live_data_alert_compact_soon(sample_session):
    sample_session.total = Toks(inp=75_000, out=1000, cache_w=100, cache_r=10_000)
    d = build_live_data(sample_session)
    assert not d["alerts"]["compact_now"]
    assert d["alerts"]["compact_soon"]


def test_build_live_data_alert_agent_overload(sample_session):
    # Make sub-agent tokens exceed 60% of total
    sample_session.agents = [
        AgentInfo(
            agent_id="heavy",
            agent_type="Explore",
            toks=Toks(inp=30_000, out=5_000, cache_w=0, cache_r=0),
        )
    ]
    sample_session.total = Toks(inp=12_000, out=3_000, cache_w=500, cache_r=100)
    d = build_live_data(sample_session)
    assert d["alerts"]["agent_overload"]


def test_build_live_data_growth_array_lengths(sample_session):
    d = build_live_data(sample_session)
    assert len(d["growth_x"]) == len(sample_session.turns_timeline)
    assert len(d["growth_y"]) == len(sample_session.turns_timeline)
    assert len(d["rate_x"]) == max(0, len(sample_session.turns_timeline) - 1)
    assert len(d["rate_y"]) == max(0, len(sample_session.turns_timeline) - 1)


def test_build_live_data_agent_arrays(sample_session):
    d = build_live_data(sample_session)
    assert len(d["agent_names"]) == len(sample_session.agents)
    assert len(d["agent_values"]) == len(sample_session.agents)


def test_build_live_data_no_agents(sample_session):
    sample_session.agents = []
    d = build_live_data(sample_session)
    assert d["agent_names"] == []
    assert d["agent_values"] == []


def test_build_live_data_insights_list(sample_session):
    d = build_live_data(sample_session)
    assert isinstance(d["insights"], list)
    for item in d["insights"]:
        assert "icon" in item
        assert "msg" in item


def test_build_live_data_empty_timeline(sample_session):
    sample_session.turns_timeline = []
    d = build_live_data(sample_session)
    assert d["growth_x"] == []
    assert d["growth_y"] == []
    assert d["rate_x"] == []
    assert d["compact_turn"] is None


def test_build_live_data_ts_is_iso(sample_session):
    import datetime
    d = build_live_data(sample_session)
    # Should parse as a valid ISO timestamp
    datetime.datetime.fromisoformat(d["ts"])


# ── build_live_html ───────────────────────────────────────────────────────────


def test_build_live_html_returns_str(sample_session):
    html = build_live_html(sample_session)
    assert isinstance(html, str)
    assert len(html) > 1000


def test_build_live_html_contains_plotly(sample_session):
    html = build_live_html(sample_session)
    assert "plotly" in html.lower()


def test_build_live_html_contains_session_id(sample_session):
    html = build_live_html(sample_session)
    assert sample_session.sid[:8] in html


def test_build_live_html_contains_live(sample_session):
    html = build_live_html(sample_session)
    assert "LIVE" in html


def test_build_live_html_contains_interval(sample_session):
    html = build_live_html(sample_session, interval_ms=5000)
    assert "5000" in html


def test_build_live_html_contains_project(sample_session):
    html = build_live_html(sample_session)
    assert sample_session.display_project() in html


def test_build_live_html_no_placeholders(sample_session):
    html = build_live_html(sample_session)
    assert "__SID_SHORT__" not in html
    assert "__PROJECT__" not in html
    assert "__CSS__" not in html
    assert "__JS__" not in html
    assert "__INTERVAL_MS__" not in html


# ── start_live_server ─────────────────────────────────────────────────────────


def test_start_live_server_serves_file(tmp_path):
    (tmp_path / "hello.txt").write_text("hello world")
    srv, port = start_live_server(tmp_path)
    try:
        resp = urllib.request.urlopen(f"http://localhost:{port}/hello.txt", timeout=3)
        assert resp.status == 200
        assert b"hello world" in resp.read()
    finally:
        srv.shutdown()


def test_start_live_server_serves_json(tmp_path):
    data = {"score": 85, "grade": "A"}
    (tmp_path / "data.json").write_text(json.dumps(data))
    srv, port = start_live_server(tmp_path)
    try:
        resp = urllib.request.urlopen(f"http://localhost:{port}/data.json", timeout=3)
        result = json.loads(resp.read())
        assert result["score"] == 85
    finally:
        srv.shutdown()
