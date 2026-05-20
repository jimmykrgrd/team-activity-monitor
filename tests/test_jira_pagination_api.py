from unittest.mock import patch

from team_activity_monitor.jira_client import JiraIssue, JiraUser
from team_activity_monitor.query_router import QueryInterpretation


def _issue(n: int) -> JiraIssue:
    return JiraIssue(
        key=f"APP-{n}",
        summary=f"Issue {n}",
        status="To Do",
        issue_type="Task",
        priority="Medium",
        updated="2026-01-01",
        url=f"https://jira.example/APP-{n}",
    )


def test_jira_pagination_followup_shows_ten(client):
    issues = [_issue(i) for i in range(68)]
    interp = QueryInterpretation(
        intent="team_activity",
        person_name="Ankush Patel",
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
    )
    jira_user = JiraUser(account_id="a1", display_name="Ankush Patel", email="a@example.com")

    with (
        patch("team_activity_monitor.service.interpret_query_with_llm", return_value=interp),
        patch("team_activity_monitor.service.JiraClient.pick_best_user", return_value=(jira_user, None)),
        patch("team_activity_monitor.service.JiraClient.get_assigned_issues", return_value=issues),
    ):
        r1 = client.post(
            "/api/ask",
            json={"question": "What Jira tickets is Ankush Patel working on?", "conversation_id": "c1"},
        )
        r2 = client.post(
            "/api/ask",
            json={"question": "view the next 10 issues", "conversation_id": "c1"},
        )
    assert r1.status_code == 200
    assert r2.status_code == 200
    body = r2.json().get("answer") or ""
    assert body.count("\n- [APP-") == 10
    assert "APP-5" in body
    assert "APP-14" in body
    assert "**53** more" in body
    assert "all matching" not in body.lower()
