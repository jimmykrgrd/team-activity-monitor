"""Bitbucket client unit tests."""

from unittest.mock import MagicMock, patch

from team_activity_monitor.bitbucket_client import BitbucketClient, BitbucketMember, _canonical_repo_hint
from team_activity_monitor.config import Settings


def _settings():
    return Settings(
        jira_base_url="https://x.atlassian.net",
        jira_email="a@b.com",
        jira_api_token="t",
        bitbucket_workspace="workspace",
        bitbucket_email="a@b.com",
        bitbucket_api_token="t",
        bitbucket_max_repos_scan=5,
        bitbucket_commits_per_repo=10,
        bitbucket_pagination_max_pages=2,
        openai_api_key="k",
        openai_model="gpt-4o-mini",
        openai_answer_max_tokens=1024,
        response_cache_ttl_seconds=0,
        response_cache_max_entries=0,
        response_cache_db_path=None,
        cors_origins="*",
        max_body_bytes=262144,
        app_env="development",
        require_auth=False,
        allow_registration=True,
        api_rate_limit_per_minute=0,
    )


def test_pick_best_member_exact_match():
    client = BitbucketClient(_settings())
    members = [
        BitbucketMember(uuid="{1}", display_name="Jimmy Smith", nickname="jimmy", account_id="a1"),
        BitbucketMember(uuid="{2}", display_name="Sarah", nickname="sarah", account_id="a2"),
    ]
    with patch.object(client, "list_workspace_members", return_value=members):
        member, note = client.pick_best_member("Jimmy Smith")
    assert member is not None
    assert member.display_name == "Jimmy Smith"


def test_verify_connection_ok():
    client = BitbucketClient(_settings())
    with patch.object(client, "_get", return_value={"username": "bot"}):
        result = client.verify_connection()
    assert result["ok"] is True


def test_repo_alias_typos():
    assert _canonical_repo_hint("symapi-skinbot") == "sympai-skinbot"
    assert _canonical_repo_hint("sympai-heathqna") == "sympai-healthqna"
    assert _canonical_repo_hint("sympai-skinbot") == "sympai-skinbot"
    assert _canonical_repo_hint("sympai-healthqna") == "sympai-healthqna"

