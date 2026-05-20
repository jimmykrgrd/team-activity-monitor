from unittest.mock import patch

from team_activity_monitor.follow_up_suggestions import (
    SuggestionContext,
    _heuristic_suggestions,
    generate_follow_up_suggestions,
)
from team_activity_monitor.config import load_settings


def test_heuristic_suggests_jira_pagination():
    ctx = SuggestionContext(
        question="What Jira tickets is Ankush Patel working on?",
        answer="Here are 5 of 68 issues",
        routing="team_activity",
        person_name="Ankush Patel",
        requested_sources=["jira"],
        jira_issues_total=68,
        jira_issues_shown=5,
        jira_skip=5,
    )
    items = _heuristic_suggestions(ctx)
    assert any("next" in q.lower() for q in items)


def test_heuristic_uses_workspace_teammates_not_hardcoded_name():
    ctx = SuggestionContext(
        question="What's the weather?",
        answer="Out of scope",
        routing="out_of_scope",
        teammate_names=["Abhishek Joshi", "Jigar Patel", "Kumar Shubham"],
    )
    items = _heuristic_suggestions(ctx)
    assert not any("Ankush Patel" in q for q in items)
    assert any("Abhishek Joshi" in q for q in items)
    assert any("Jigar Patel" in q for q in items)


def test_generate_follow_up_uses_heuristic_without_openai():
    settings = load_settings()
    settings.openai_api_key = ""
    ctx = SuggestionContext(
        question="What am I working on?",
        answer="Your Jira tickets…",
        routing="team_activity",
        answer_for_self=True,
    )
    out = generate_follow_up_suggestions(settings, ctx)
    assert 1 <= len(out) <= 5
