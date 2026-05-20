"""Heuristics and formatting for 'all commits by person in repo' queries."""

from __future__ import annotations

from team_activity_monitor.bitbucket_client import BitbucketCommit
from team_activity_monitor.response_generator import template_bitbucket_commits_answer
from team_activity_monitor.service import (
    _question_implies_recent_commits,
    _question_wants_all_commits,
    _question_wants_most_recent_commit,
)


def test_recent_commits_heuristic():
    q = "What are the recent commits by Kumar Shubham in Bitbucket?"
    assert _question_implies_recent_commits(q)
    assert not _question_wants_all_commits(q)


def test_all_commits_heuristic():
    q = "Can you show me all Bitbucket commits by Ankush Patel in the sympai-healthqna repo?"
    assert _question_wants_all_commits(q)
    assert not _question_wants_most_recent_commit(q)


def test_latest_commit_not_all():
    assert _question_wants_most_recent_commit("What is Ankush's latest commit in sympai-healthqna?")
    assert not _question_wants_all_commits("What is Ankush's latest commit in sympai-healthqna?")


def test_template_lists_multiple_commits():
    commits = [
        BitbucketCommit(repo="sympai-healthqna", message=f"msg{i}", date=f"2026-01-{i:02d}", hash=f"abc{i}", html_url=f"http://x/{i}")
        for i in range(1, 4)
    ]
    answer = template_bitbucket_commits_answer(
        person_label="Ankush Patel",
        bb_commits=commits,
        repo_name="sympai-healthqna",
    )
    assert "3" in answer
    assert "msg1" in answer
    assert "msg2" in answer
    assert "msg3" in answer
