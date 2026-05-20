"""Response cache normalization and eligibility."""

from unittest.mock import patch

from team_activity_monitor.query_router import QueryInterpretation
from team_activity_monitor.service import (
    _normalize_question_for_cache,
    _question_cacheable,
)


def test_normalize_case_and_punctuation():
    a = _normalize_question_for_cache("Show merged PRs in sympai-healthqna last 30 days?")
    b = _normalize_question_for_cache("show merged prs in sympai-healthqna last 30 days")
    assert a == b


def test_normalize_similar_self_questions():
    a = _normalize_question_for_cache("What am I working on?")
    b = _normalize_question_for_cache("What am I working on lately?")
    c = _normalize_question_for_cache("Can you tell me what am I working on please?")
    assert a == b == c


def test_pagination_followup_not_cacheable():
    assert _question_cacheable("Show merged PRs in sympai-healthqna last 30 days")
    assert not _question_cacheable("Can we get the next set of PRs of sympai-healthqna repo?")


def test_implicit_followup_not_cacheable():
    assert not _question_cacheable("What about the same repo?")


def test_short_name_reply_not_cacheable():
    assert not _question_cacheable("Jimmy")


def test_api_cache_hit_on_repeat_and_similar(client):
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
        message="Cached answer body",
        source="llm",
    )
    with patch("team_activity_monitor.service.interpret_query_with_llm", return_value=interp) as mock_interp:
        q1 = "Show merged PRs in sympai-healthqna last 30 days"
        r1 = client.post("/api/ask", json={"question": q1})
        assert r1.status_code == 200
        assert r1.json().get("cached") is not True

        r2 = client.post("/api/ask", json={"question": "show merged prs in sympai-healthqna last 30 days?"})
        assert r2.status_code == 200
        assert r2.json().get("cached") is True
        assert mock_interp.call_count == 1

        r3 = client.post("/api/ask", json={"question": "What am I working on lately?"})
        assert r3.status_code == 200
        assert mock_interp.call_count == 2

        r4 = client.post("/api/ask", json={"question": "Can you tell me what am I working on please?"})
        assert r4.status_code == 200
        assert r4.json().get("cached") is True
        assert mock_interp.call_count == 2
