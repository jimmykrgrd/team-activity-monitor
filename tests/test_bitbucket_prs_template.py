"""Repository PR list template and scope coercion."""

from team_activity_monitor.bitbucket_client import BitbucketPullRequest
from team_activity_monitor.query_router import QueryInterpretation, refresh_interpretation_entities
from team_activity_monitor.response_generator import template_bitbucket_prs_answer
from team_activity_monitor.service import (
    _coerce_person_pr_list_scope,
    _coerce_repo_pr_list_scope,
    _question_asks_open_prs_only,
    _question_is_pr_only,
)


def test_pr_only_question_detected():
    assert _question_is_pr_only("What are the Bitbucket PRs for the sympai-healthqna repo?")


def test_person_pr_list_includes_merged_by_default():
    interp = QueryInterpretation(
        intent="team_activity",
        person_name="Abdussamad GM",
        week_scope=False,
        repo_name=None,
        target_branch=None,
        pr_states=None,
        time_window_days=None,
        include_non_open_prs=False,
        subintent=None,
        requested_sources=["bitbucket"],
        entities={},
        message="",
        source="llm",
    )
    _coerce_person_pr_list_scope("What are the Bitbucket PRs for Abdussamad GM?", interp)
    assert interp.include_non_open_prs is True


def test_repo_pr_list_includes_merged_by_default():
    interp = QueryInterpretation(
        intent="team_activity",
        person_name=None,
        week_scope=False,
        repo_name="sympai-healthqna",
        target_branch=None,
        pr_states=None,
        time_window_days=None,
        include_non_open_prs=False,
        subintent=None,
        requested_sources=["bitbucket"],
        entities={},
        message="",
        source="llm",
    )
    _coerce_repo_pr_list_scope("What are the Bitbucket PRs for the sympai-healthqna repo?", interp)
    assert interp.include_non_open_prs is True


def test_open_prs_only_not_widened():
    assert _question_asks_open_prs_only("What are the open PRs in sympai-healthqna?")


def test_template_lists_prs_with_links():
    prs = [
        BitbucketPullRequest(
            repo="sympai-healthqna",
            title="Add feature X",
            state="OPEN",
            created_on="2026-05-14T00:00:00+00:00",
            updated_on="2026-05-14T00:00:00+00:00",
            html_url="https://bitbucket.org/w/r/pull-requests/1",
        ),
    ]
    answer = template_bitbucket_prs_answer(repo_name="sympai-healthqna", bb_prs=prs)
    assert "Add feature X" in answer
    assert "View PR" in answer
    assert "sympai-healthqna" in answer
