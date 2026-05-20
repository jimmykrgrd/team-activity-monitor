"""Additional FastAPI route tests for coverage."""

from unittest.mock import patch

from team_activity_monitor.query_router import QueryInterpretation


def test_missing_question(client):
    resp = client.post("/api/ask", json={"question": ""})
    assert resp.status_code == 422 or resp.status_code == 400


def test_list_conversations_empty(client, auth_headers):
    resp = client.get("/api/conversations", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json() == []


def test_verify_endpoint(client, monkeypatch):
    import app.main as main_mod

    svc = main_mod.get_question_service()
    monkeypatch.setattr(svc.jira, "verify_connection", lambda: {"ok": True})
    monkeypatch.setattr(svc.bitbucket, "verify_connection", lambda: {"ok": True})
    monkeypatch.setattr(main_mod, "verify_openai_connection", lambda _s: {"ok": True})
    resp = client.get("/api/verify")
    assert resp.status_code == 200
    assert resp.json()["all_ok"] is True


def test_register_duplicate_email(client):
    payload = {"email": "dup@example.com", "password": "password123"}
    assert client.post("/api/auth/register", json=payload).status_code == 201
    assert client.post("/api/auth/register", json=payload).status_code == 400


def test_conversation_messages_not_found(client, auth_headers):
    resp = client.get("/api/conversations/does-not-exist/messages", headers=auth_headers)
    assert resp.status_code == 404


def test_direct_reply(client):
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
        message="Hello!",
        source="llm",
    )
    with patch("team_activity_monitor.service.interpret_query_with_llm", return_value=interp):
        resp = client.post("/api/ask", json={"question": "Hi"})
    assert resp.status_code == 200
    assert resp.json()["routing"] == "direct_reply"
