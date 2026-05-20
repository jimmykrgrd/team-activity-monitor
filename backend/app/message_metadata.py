"""Serialize follow-up suggestions on persisted chat messages."""

from __future__ import annotations

import json

from .models import Message
from .schemas import MessageOut


def metadata_json_for_suggestions(suggested_questions: list[str] | None) -> str | None:
    if not suggested_questions:
        return None
    cleaned = [q.strip() for q in suggested_questions if isinstance(q, str) and q.strip()][:5]
    if not cleaned:
        return None
    return json.dumps({"suggested_questions": cleaned})


def suggestions_from_metadata(metadata_json: str | None) -> list[str]:
    if not metadata_json:
        return []
    try:
        data = json.loads(metadata_json)
    except json.JSONDecodeError:
        return []
    raw = data.get("suggested_questions") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        return []
    return [q.strip() for q in raw if isinstance(q, str) and q.strip()][:5]


def message_to_out(msg: Message) -> MessageOut:
    return MessageOut(
        id=msg.id,
        role=msg.role,
        content=msg.content,
        created_at=msg.created_at,
        suggested_questions=suggestions_from_metadata(msg.metadata_json),
    )
