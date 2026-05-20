"""Session follow-up and PR pagination heuristics."""

from team_activity_monitor.jira_client import JiraIssue
from team_activity_monitor.query_router import QueryInterpretation, refresh_interpretation_entities
from team_activity_monitor.response_generator import template_jira_issues_answer
from team_activity_monitor.service import (
    ConversationContext,
    _carry_session_entities_into_interp,
    _extract_issue_page_size,
    _looks_like_pagination_followup,
    _question_refers_to_authenticated_self,
)


def test_template_jira_pagination_shows_requested_count():
    issues = [
        JiraIssue(
            key=f"APP-{i}",
            summary=f"Issue {i}",
            status="To Do",
            issue_type="Task",
            priority="Medium",
            updated="2026-01-01",
            url=f"https://jira.example/APP-{i}",
        )
        for i in range(10)
    ]
    answer = template_jira_issues_answer(
        person_label="Ankush Patel",
        jira_issues=issues,
        bullet_cap=10,
        total_count=68,
        page_offset=5,
        is_pagination_page=True,
    )
    assert answer.count("\n- [APP-") == 10
    assert "6–15" in answer
    assert "**53** more" in answer
    assert "all matching" not in answer.lower()


def test_made_by_me_counts_as_self_query():
    q = "What are the recent commits made by me in the sympai-healthqna repo?"
    assert _question_refers_to_authenticated_self(q)


def test_pagination_followup_phrases():
    assert _looks_like_pagination_followup("Can we get the next set of PRs of sympai-healthqna repo?")
    assert _looks_like_pagination_followup("show more pull requests")
    assert _looks_like_pagination_followup("Show the next 4 issues which are in ToDo")
    assert _extract_issue_page_size("Show the next 4 issues which are in ToDo") == 4
    assert _looks_like_pagination_followup("view the next 10 issues")
    assert _extract_issue_page_size("view the next 10 issues") == 10
    assert not _looks_like_pagination_followup("Show merged PRs in sympai-healthqna last 30 days")


def test_carry_session_for_jira_pagination():
    prior = ConversationContext(
        last_person_name="Jimmy Kumar",
        last_requested_sources=["jira"],
        last_subintent="jira_issues",
        last_jira_status_category="To Do",
        last_jira_issue_set="open_unresolved",
        last_jira_skip=5,
    )
    interp = QueryInterpretation(
        intent="team_activity",
        message="",
        person_name=None,
        week_scope=False,
        repo_name=None,
        target_branch=None,
        pr_states=None,
        time_window_days=None,
        include_non_open_prs=False,
        subintent=None,
        requested_sources=["jira", "bitbucket"],
        jira_issue_set=None,
        jira_status_category=None,
        jira_status_names=None,
        jira_priority_names=None,
        entities={},
        source="test",
    )
    changed = _carry_session_entities_into_interp(
        interp=interp,
        question="Show the next 4 issues which are in ToDo",
        prior=prior,
        used_context_person=False,
    )
    assert changed is True
    assert interp.person_name == "Jimmy Kumar"
    assert interp.requested_sources == ["jira"]
    assert interp.jira_status_category == "To Do"
    assert interp.subintent == "jira_issues"


def test_carry_session_for_repo_only_pagination():
    prior = ConversationContext(
        last_repo_name="sympai-healthqna",
        last_pr_states=["MERGED"],
        last_include_non_open_prs=True,
        last_time_window_days=30,
        last_subintent="bitbucket_repo_team",
        last_requested_sources=["bitbucket"],
        last_bb_pr_skip=5,
    )
    interp = QueryInterpretation(
        intent="team_activity",
        message="",
        person_name=None,
        week_scope=False,
        repo_name="sympai-healthqna",
        target_branch=None,
        pr_states=None,
        time_window_days=None,
        include_non_open_prs=False,
        subintent=None,
        requested_sources=["bitbucket"],
        jira_issue_set=None,
        jira_status_category=None,
        jira_status_names=None,
        jira_priority_names=None,
        entities={},
        source="test",
    )
    changed = _carry_session_entities_into_interp(
        interp=interp,
        question="Can we get the next set of PRs of sympai-healthqna repo?",
        prior=prior,
        used_context_person=False,
    )
    assert changed is True
    assert interp.pr_states == ["MERGED"]
    assert interp.include_non_open_prs is True
    assert interp.time_window_days == 30
    assert interp.subintent == "bitbucket_repo_team"
    refresh_interpretation_entities(interp)
    assert interp.entities.get("pr_states") == ["MERGED"]
