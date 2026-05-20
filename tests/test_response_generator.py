"""Response generator tests."""

from team_activity_monitor.bitbucket_client import BitbucketPullRequest
from team_activity_monitor.response_generator import _strip_nulls, _template_answer


def test_strip_nulls():
    assert _strip_nulls({"a": 1, "b": None, "c": {"d": None, "e": 2}}) == {"a": 1, "c": {"e": 2}}


def test_template_fallback():
    pr = BitbucketPullRequest(repo="r", title="t", state="OPEN", created_on="", updated_on="", html_url="http://x")
    answer = _template_answer(
        person_label="Sarah",
        jira_user=None,
        jira_issues=[],
        bb_commits=[],
        bb_prs=[pr],
        recent_repositories=["r"],
        requested_sources=["bitbucket"],
    )
    assert "Sarah" in answer
    assert "r" in answer
