"""Streaming endpoint tests."""

from unittest.mock import patch

from team_activity_monitor.query_router import QueryInterpretation


def test_ask_stream_returns_ndjson(client):
    interp = QueryInterpretation(
        intent="direct_reply",
        person_name=None,
        week_scope=False,
        repo_name=None,
        target_branch=None,
        pr_states=None,
        time_window_days=None,
        include_non_open_prs=False,
        subintent=None,
        requested_sources=[],
        entities={},
        message="Stream hello",
        source="llm",
    )
    with patch("team_activity_monitor.service.interpret_query_with_llm", return_value=interp):
        resp = client.post("/api/ask/stream", json={"question": "Hi stream"})
    assert resp.status_code == 200
    assert "application/x-ndjson" in resp.headers.get("content-type", "")
    lines = [line for line in resp.text.strip().split("\n") if line]
    assert any('"type": "result"' in line for line in lines)
