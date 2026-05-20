"""FastAPI /api/ask tests (migrated from Flask unittest)."""

from unittest.mock import patch

from team_activity_monitor.service import _question_refers_to_authenticated_self
from team_activity_monitor.bitbucket_client import BitbucketCommit, BitbucketMember, BitbucketPullRequest
from team_activity_monitor.jira_client import JiraIssue, JiraUser
from team_activity_monitor.query_router import QueryInterpretation


def test_team_activity_uses_llm_entities(client):
    interp = QueryInterpretation(
        intent="team_activity",
        person_name="Jimmy",
        week_scope=False,
        repo_name="sympai-healthqna",
        target_branch=None,
        pr_states=None,
        time_window_days=None,
        include_non_open_prs=False,
        subintent="bitbucket_commits",
        requested_sources=["bitbucket"],
        entities={"person_name": "Jimmy", "repo_name": "sympai-healthqna"},
        message="",
        source="llm",
    )
    bb_member = BitbucketMember(uuid="{123}", display_name="Jimmy", nickname="jimmy", account_id="acc-1")

    with (
        patch("team_activity_monitor.service.interpret_query_with_llm", return_value=interp),
        patch("team_activity_monitor.service.BitbucketClient.pick_best_member", return_value=(bb_member, None)),
        patch("team_activity_monitor.service.BitbucketClient.collect_activity", return_value=([], [])),
        patch("team_activity_monitor.service.generate_answer", return_value="Answer body"),
    ):
        resp = client.post("/api/ask", json={"question": "When did Jimmy last worked on this repo sympai-healthqna?"})

    assert resp.status_code == 200
    data = resp.json()
    assert data["routing"] == "team_activity"
    assert data["parsed_name"] == "Jimmy"
    assert data["user_found"] is True


def test_out_of_scope(client):
    interp = QueryInterpretation(
        intent="out_of_scope",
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
        message="Weather is out of scope.",
        source="llm",
    )
    with patch("team_activity_monitor.service.interpret_query_with_llm", return_value=interp):
        resp = client.post("/api/ask", json={"question": "What's the weather?"})
    assert resp.status_code == 200
    assert resp.json()["routing"] == "out_of_scope"


def test_router_unavailable(client):
    with patch("team_activity_monitor.service.interpret_query_with_llm", return_value=None):
        resp = client.post("/api/ask", json={"question": "What is Sarah working on?"})
    assert resp.status_code == 503
    assert resp.json()["routing"] == "router_unavailable"


def test_user_not_found(client):
    interp = QueryInterpretation(
        intent="team_activity",
        person_name="NobodyHere",
        week_scope=False,
        repo_name=None,
        target_branch=None,
        pr_states=None,
        time_window_days=None,
        include_non_open_prs=False,
        subintent="team_activity_summary",
        requested_sources=["jira", "bitbucket"],
        entities={"person_name": "NobodyHere"},
        message="",
        source="llm",
    )
    with (
        patch("team_activity_monitor.service.interpret_query_with_llm", return_value=interp),
        patch("team_activity_monitor.service.JiraClient.pick_best_user", return_value=(None, None)),
        patch("team_activity_monitor.service.BitbucketClient.pick_best_member", return_value=(None, None)),
    ):
        resp = client.post("/api/ask", json={"question": "What is NobodyHere working on?"})
    assert resp.status_code == 200
    assert resp.json()["user_found"] is False


def test_recent_repositories(client):
    interp = QueryInterpretation(
        intent="team_activity",
        person_name="Sarah",
        week_scope=False,
        repo_name=None,
        target_branch=None,
        pr_states=None,
        time_window_days=None,
        include_non_open_prs=False,
        subintent="team_activity_summary",
        requested_sources=["bitbucket"],
        entities={"person_name": "Sarah"},
        message="",
        source="llm",
    )
    bb_member = BitbucketMember(uuid="{1}", display_name="Sarah", nickname="sarah", account_id="a1")
    commits = [BitbucketCommit(repo="repo-a", message="fix", date="2026-01-01", hash="abc", html_url="http://x")]
    prs = [BitbucketPullRequest(repo="repo-b", title="PR", state="OPEN", created_on="", updated_on="", html_url="http://y")]

    with (
        patch("team_activity_monitor.service.interpret_query_with_llm", return_value=interp),
        patch("team_activity_monitor.service.BitbucketClient.pick_best_member", return_value=(bb_member, None)),
        patch("team_activity_monitor.service.BitbucketClient.collect_activity", return_value=(commits, prs)),
        patch("team_activity_monitor.service.generate_answer", return_value="Summary"),
    ):
        resp = client.post("/api/ask", json={"question": "Show recent activity for Sarah"})
    data = resp.json()
    assert "repo-a" in data.get("recent_repositories", [])
    assert "repo-b" in data.get("recent_repositories", [])


def test_authenticated_self_heuristic():
    assert _question_refers_to_authenticated_self("What am I working on?") is True
    assert _question_refers_to_authenticated_self("What are the JIRAs for me which are in To do state?") is True
    assert _question_refers_to_authenticated_self("What are the JIRAs which are assigned to me and are in To do state?") is True
    assert _question_refers_to_authenticated_self("What is Sarah working on?") is False


def test_self_jira_todo_query_routes_to_authenticated_user(client):
    interp = QueryInterpretation(
        intent="unclear",
        person_name=None,
        week_scope=False,
        repo_name=None,
        target_branch=None,
        pr_states=None,
        time_window_days=None,
        include_non_open_prs=False,
        subintent=None,
        requested_sources=None,
        entities={},
        message="Who did you mean?",
        source="llm",
    )
    jira_user = JiraUser(account_id="a1", display_name="Jimmy Kumar", email="jimmy@example.com")
    issues = [
        JiraIssue(
            key="SYM-1",
            summary="Todo item",
            status="To Do",
            issue_type="Task",
            priority="Medium",
            updated="2026-01-01",
            url="https://jira.example/SYM-1",
        )
    ]
    with (
        patch("team_activity_monitor.service.interpret_query_with_llm", return_value=interp),
        patch("team_activity_monitor.service.JiraClient.get_myself", return_value=jira_user),
        patch("team_activity_monitor.service.JiraClient.pick_best_user", return_value=(jira_user, None)),
        patch("team_activity_monitor.service.JiraClient.get_assigned_issues", return_value=issues) as get_issues,
        patch("team_activity_monitor.service.generate_answer", return_value="You have one To Do ticket."),
    ):
        resp = client.post(
            "/api/ask",
            json={"question": "What are the JIRAs which are assigned to me and are in To do state?"},
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data.get("routing") == "team_activity"
    assert data.get("parsed_name") == "Jimmy Kumar"
    assert "Sarah" not in (data.get("answer") or "")
    get_issues.assert_called_once()
    assert get_issues.call_args.kwargs.get("status_category") == "To Do"


def test_ask_persists_conversation_for_authenticated_user(client, auth_headers):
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
        resp = client.post("/api/ask", json={"question": "Hi there"}, headers=auth_headers)
    assert resp.status_code == 200
    conv_id = resp.json().get("conversation_id")
    assert conv_id
    msgs = client.get(f"/api/conversations/{conv_id}/messages", headers=auth_headers)
    assert msgs.status_code == 200
    assert len(msgs.json()) >= 2
