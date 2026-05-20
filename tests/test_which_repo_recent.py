from team_activity_monitor.query_router import QueryInterpretation, refresh_interpretation_entities
from team_activity_monitor.response_generator import _template_which_repo_recent_answer
from team_activity_monitor.bitbucket_client import BitbucketCommit, BitbucketPullRequest
from team_activity_monitor.service import _question_asks_which_repo_recent, _try_coerce_which_repo_recent


def test_which_repo_recent_heuristic():
    q = "In which repo is the most recent work happening"
    assert _question_asks_which_repo_recent(q) is True
    assert _question_asks_which_repo_recent("What is Kumar working on?") is False


def test_coerce_which_repo_recent_from_direct_reply():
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
        message="I can only help with specific tickets.",
        source="llm",
    )
    assert _try_coerce_which_repo_recent("In which repo is the most recent work happening", interp) is True
    assert interp.intent == "team_activity"
    assert interp.requested_sources == ["bitbucket"]
    assert interp.subintent == "bitbucket_workspace"
    refresh_interpretation_entities(interp)
    assert interp.entities.get("requested_sources") == ["bitbucket"]


def test_template_which_repo_recent_picks_newest():
    commits = [
        BitbucketCommit(repo="sympai-skinbot", message="fix", date="2026-05-01T10:00:00Z", hash="abc", html_url=""),
        BitbucketCommit(repo="sympai-healthqna", message="feat", date="2026-05-19T12:00:00Z", hash="def", html_url=""),
    ]
    answer = _template_which_repo_recent_answer(bb_commits=commits, bb_prs=[], workspace_name="apollo247")
    assert answer is not None
    assert "sympai-healthqna" in answer
    assert "sympai-skinbot" in answer
