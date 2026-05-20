"""Query router heuristic tests."""

from team_activity_monitor.query_router import _coerce_jira_filters, _reconcile_repo_slug_vs_merge_target
from team_activity_monitor.query_router import QueryInterpretation


def test_reconcile_repo_slug():
    q = "My PRs in Feb in sympai-healthqna branch"
    r, t = _reconcile_repo_slug_vs_merge_target(q, None, "sympai-healthqna")
    assert r == "sympai-healthqna"


def test_coerce_jira_filters_done_clears_category():
    interp = QueryInterpretation(
        intent="team_activity",
        person_name="Sarah",
        week_scope=False,
        repo_name=None,
        target_branch=None,
        pr_states=None,
        time_window_days=None,
        include_non_open_prs=False,
        subintent="jira_issues",
        requested_sources=["jira"],
        entities={},
        message="",
        source="llm",
        jira_issue_set="done",
        jira_status_category="Done",
    )
    _coerce_jira_filters(interp)
    assert interp.jira_status_category is None
