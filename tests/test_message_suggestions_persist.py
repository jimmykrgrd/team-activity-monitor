"""Persist and restore follow-up suggestions on assistant messages."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import patch

from app.message_metadata import (
    message_to_out,
    metadata_json_for_suggestions,
    suggestions_from_metadata,
)
from app.models import Message


def test_metadata_roundtrip():
    raw = metadata_json_for_suggestions(["  Q one?  ", "", "Q two?"])
    assert suggestions_from_metadata(raw) == ["Q one?", "Q two?"]


def test_message_to_out_includes_suggestions():
    msg = Message(
        id="m1",
        conversation_id="c1",
        role="assistant",
        content="Answer",
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        metadata_json=metadata_json_for_suggestions(["Follow up?"]),
    )
    out = message_to_out(msg)
    assert out.suggested_questions == ["Follow up?"]


def test_ask_persists_and_restores_suggested_questions(client, auth_headers):
    def fake_run(*_args, **_kwargs):
        return 200, {"answer": "Hello back", "suggested_questions": ["What am I working on lately?", "Next page?"]}

    svc = __import__("app.main", fromlist=["get_question_service"]).get_question_service()
    with patch.object(svc, "run_question", side_effect=fake_run):
        resp = client.post(
            "/api/ask",
            json={"question": "Hi"},
            headers=auth_headers,
        )
    assert resp.status_code == 200
    conv_id = resp.json()["conversation_id"]
    msgs = client.get(f"/api/conversations/{conv_id}/messages", headers=auth_headers)
    assert msgs.status_code == 200
    assistant = [m for m in msgs.json() if m["role"] == "assistant"][-1]
    assert assistant["suggested_questions"] == ["What am I working on lately?", "Next page?"]
