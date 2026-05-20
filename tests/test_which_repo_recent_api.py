from unittest.mock import patch

from team_activity_monitor.bitbucket_client import BitbucketCommit
from team_activity_monitor.query_router import QueryInterpretation


def test_which_repo_recent_api(client):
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
        message="Please ask about a particular ticket.",
        source="llm",
    )
    commits = [
        BitbucketCommit(
            repo="sympai-healthqna",
            message="Latest change",
            date="2026-05-19T12:00:00Z",
            hash="abc123",
            html_url="https://bitbucket.org/x/y/commits/abc123",
        )
    ]
    with (
        patch("team_activity_monitor.service.interpret_query_with_llm", return_value=interp),
        patch(
            "team_activity_monitor.service.BitbucketClient.collect_workspace_activity",
            return_value=(commits, [], ["sympai-healthqna"]),
        ),
    ):
        resp = client.post("/api/ask", json={"question": "In which repo is the most recent work happening"})
    assert resp.status_code == 200
    data = resp.json()
    assert data.get("routing") == "team_activity"
    assert "sympai-healthqna" in (data.get("answer") or "")
    assert "particular ticket" not in (data.get("answer") or "").lower()
