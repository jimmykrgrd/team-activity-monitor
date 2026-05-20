import json

from team_activity_monitor.service import (
    ConversationContext,
    conversation_context_from_json,
    conversation_context_to_json,
)


def test_conversation_context_roundtrip():
    ctx = ConversationContext(
        last_person_name="Ankush Patel",
        last_question="Show merged PRs in sympai-healthqna last 30 days",
        last_repo_name="sympai-healthqna",
        last_pr_states=["MERGED"],
        last_bb_pr_skip=10,
        last_jira_skip=5,
        updated_at=1234567890.0,
    )
    raw = conversation_context_to_json(ctx)
    restored = conversation_context_from_json(raw)
    assert restored is not None
    assert restored.last_person_name == "Ankush Patel"
    assert restored.last_repo_name == "sympai-healthqna"
    assert restored.last_bb_pr_skip == 10
    assert restored.last_jira_skip == 5
    assert restored.updated_at == 1234567890.0
    assert json.loads(raw)["last_pr_states"] == ["MERGED"]
