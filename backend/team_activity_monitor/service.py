"""Question pipeline service for the Team Activity Monitor."""

from __future__ import annotations

import copy
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, Callable

from .bitbucket_client import BitbucketClient, BitbucketMember
from .config import load_settings
from .logging_config import configure_logging
from .jira_client import JiraClient, JiraIssue, JiraUser
from .query_router import (
    QueryInterpretation,
    _coerce_jira_filters,
    interpret_query_with_llm,
    refresh_interpretation_entities,
)
from .follow_up_suggestions import SuggestionContext, generate_follow_up_suggestions
from .response_cache_store import PersistentResponseCache
from .response_generator import (
    _MAX_ANSWER_BULLETS_BITBUCKET,
    _MAX_ANSWER_BULLETS_JIRA,
    generate_answer,
    generate_answer_stream,
    template_bitbucket_commits_answer,
    template_bitbucket_prs_answer,
    template_jira_issues_answer,
)

logger = logging.getLogger(__name__)


def _preview_question(text: str, max_chars: int = 96) -> str:
    """Single-line preview for logs (no newlines)."""
    collapsed = " ".join((text or "").split())
    if not collapsed:
        return "(empty)"
    if len(collapsed) <= max_chars:
        return collapsed
    return collapsed[: max_chars - 1] + "…"


def _ms_since(start: float) -> float:
    return (time.perf_counter() - start) * 1000


def _friendly_fetch_error(system: str, exc: BaseException) -> str:
    """User-facing message for Jira/Bitbucket failures (permissions stay verbatim)."""
    if isinstance(exc, PermissionError):
        return str(exc)
    if isinstance(exc, RuntimeError):
        return str(exc)
    return f"Unable to fetch {system} data currently ({type(exc).__name__})."


_CACHE_FILLER_RE = re.compile(
    r"\b(please|thanks|thank you|can you|could you|would you|tell me|show me|"
    r"lately|right now|currently|for me|to me)\b",
    re.I,
)


def _normalize_question_for_cache(question: str) -> str:
    """Canonical cache key: case/whitespace/punctuation/filler insensitive."""
    s = re.sub(r"\s+", " ", (question or "").strip().lower())
    s = s.strip("?.!,;:")
    s = _CACHE_FILLER_RE.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _question_cacheable(question: str) -> bool:
    """Standalone questions are cacheable; session-dependent follow-ups are not."""
    if not _normalize_question_for_cache(question):
        return False
    if _looks_like_pagination_followup(question):
        return False
    if _looks_like_short_person_reply(question):
        return False
    if _looks_like_implicit_followup(question):
        return False
    return True


_ROUTER_FAILED_MSG = (
    "I could not interpret that question (the routing service did not return valid data). "
    "Please try again in a moment."
)
_UNCLEAR_PERSON_MSG = (
    "I couldn't tell who you meant. Name a teammate, or ask about your own work "
    "(for example: **What are my Jira tickets in To Do?**)."
)
_DIRECT_REPLY_DEFAULT = (
    "Hi! I can answer questions about **Jira** tickets, **pull requests**, and **commits** "
    "for you or your teammates. Ask in plain English to get started."
)


@dataclass
class ConversationContext:
    """Compact per-conversation memory for natural follow-up questions."""

    last_person_name: str | None = None
    last_question: str | None = None
    last_answer: str | None = None
    last_requested_sources: list[str] | None = None
    last_subintent: str | None = None
    last_repo_name: str | None = None
    last_target_branch: str | None = None
    last_pr_states: list[str] | None = None
    last_include_non_open_prs: bool = False
    last_time_window_days: int | None = None
    last_week_scope: bool = False
    last_jira_issue_set: str | None = None
    last_jira_status_category: str | None = None
    last_jira_status_names: list[str] | None = None
    last_jira_priority_names: list[str] | None = None
    last_jira_error: str | None = None
    last_bitbucket_error: str | None = None
    last_bb_pr_skip: int = 0
    last_jira_skip: int = 0
    updated_at: float = 0.0


def conversation_context_to_dict(ctx: ConversationContext) -> dict[str, Any]:
    return {
        "last_person_name": ctx.last_person_name,
        "last_question": ctx.last_question,
        "last_answer": ctx.last_answer,
        "last_requested_sources": ctx.last_requested_sources,
        "last_subintent": ctx.last_subintent,
        "last_repo_name": ctx.last_repo_name,
        "last_target_branch": ctx.last_target_branch,
        "last_pr_states": ctx.last_pr_states,
        "last_include_non_open_prs": ctx.last_include_non_open_prs,
        "last_time_window_days": ctx.last_time_window_days,
        "last_week_scope": ctx.last_week_scope,
        "last_jira_issue_set": ctx.last_jira_issue_set,
        "last_jira_status_category": ctx.last_jira_status_category,
        "last_jira_status_names": ctx.last_jira_status_names,
        "last_jira_priority_names": ctx.last_jira_priority_names,
        "last_jira_error": ctx.last_jira_error,
        "last_bitbucket_error": ctx.last_bitbucket_error,
        "last_bb_pr_skip": ctx.last_bb_pr_skip,
        "last_jira_skip": ctx.last_jira_skip,
        "updated_at": ctx.updated_at,
    }


def conversation_context_from_dict(data: dict[str, Any]) -> ConversationContext:
    return ConversationContext(
        last_person_name=data.get("last_person_name"),
        last_question=data.get("last_question"),
        last_answer=data.get("last_answer"),
        last_requested_sources=data.get("last_requested_sources"),
        last_subintent=data.get("last_subintent"),
        last_repo_name=data.get("last_repo_name"),
        last_target_branch=data.get("last_target_branch"),
        last_pr_states=data.get("last_pr_states"),
        last_include_non_open_prs=bool(data.get("last_include_non_open_prs")),
        last_time_window_days=data.get("last_time_window_days"),
        last_week_scope=bool(data.get("last_week_scope")),
        last_jira_issue_set=data.get("last_jira_issue_set"),
        last_jira_status_category=data.get("last_jira_status_category"),
        last_jira_status_names=data.get("last_jira_status_names"),
        last_jira_priority_names=data.get("last_jira_priority_names"),
        last_jira_error=data.get("last_jira_error"),
        last_bitbucket_error=data.get("last_bitbucket_error"),
        last_bb_pr_skip=int(data.get("last_bb_pr_skip") or 0),
        last_jira_skip=int(data.get("last_jira_skip") or 0),
        updated_at=float(data.get("updated_at") or 0.0),
    )


def conversation_context_to_json(ctx: ConversationContext) -> str:
    return json.dumps(conversation_context_to_dict(ctx))


def conversation_context_from_json(raw: str) -> ConversationContext | None:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    return conversation_context_from_dict(data)


def _looks_like_pagination_followup(question: str) -> bool:
    """User wants the next page of PRs, commits, or Jira issues from the prior answer."""
    ql = question.lower()
    phrases = (
        "next set",
        "next batch",
        "next page",
        "more pr",
        "more pull request",
        "more issue",
        "more ticket",
        "more jira",
        "show more",
        "show the next",
        "view the next",
        "view next",
        "see the next",
        "see next",
        "show the rest",
        "rest of",
        "remaining",
        "continue",
        "another set",
        "other pr",
        "additional pr",
        "next group",
    )
    if any(p in ql for p in phrases):
        return True
    if re.search(r"\bnext\b.*\b(prs?|pull requests?|issues?|tickets?|jiras?)\b", ql):
        return True
    return bool(re.search(r"\b(\d{1,2})\s+more\b.*\b(issues?|tickets?|jiras?)\b", ql))


def _extract_issue_page_size(question: str) -> int | None:
    """Parse explicit counts like 'next 4 issues' or 'view the next 10 issues'."""
    ql = (question or "").lower()
    m = re.search(
        r"\b(?:next|show|list|give me|get|view|see)\s+(?:the\s+)?(\d{1,2})\s+(?:more\s+)?(?:issues?|tickets?|jiras?)\b",
        ql,
    )
    if m:
        return max(1, min(int(m.group(1)), 20))
    m = re.search(
        r"\b(?:view|see|show)\s+(?:the\s+)?next\s+(\d{1,2})\s+(?:issues?|tickets?|jiras?)\b",
        ql,
    )
    if m:
        return max(1, min(int(m.group(1)), 20))
    m = re.search(r"\b(\d{1,2})\s+(?:more\s+)?(?:issues?|tickets?|jiras?)\b", ql)
    if m and any(w in ql for w in ("next", "more", "rest", "remaining", "continue", "view", "see")):
        return max(1, min(int(m.group(1)), 20))
    return None


def _looks_like_implicit_followup(question: str) -> bool:
    """Heuristic: user is likely referring to prior session (pronouns, same repo, etc.)."""
    ql = question.lower()
    if re.search(r"\b(he|him|his|she|her|hers|they|them|their|theirs)\b", ql):
        return True
    phrases = (
        "same repo",
        "that repo",
        "this repo",
        "same branch",
        "that branch",
        "same project",
        "that project",
        " there",
        " again",
        "last time",
        "what about",
        "same timeframe",
        "same window",
    )
    if _looks_like_pagination_followup(question):
        return True
    return any(p in ql for p in phrases)


def _looks_like_short_person_reply(question: str) -> bool:
    """1–4 word lines that look like a person's name (answers 'who do you mean?')."""
    q = (question or "").strip()
    if not q or len(q) > 48 or "\n" in q or "?" in q:
        return False
    words = q.split()
    if not words or len(words) > 4:
        return False
    return all(re.fullmatch(r"(?i)[a-z][a-z\-'.]*", w) for w in words)


def _question_is_pr_only(question: str) -> bool:
    """True when the question is only about pull requests (no Jira/issues/commits)."""
    ql = (question or "").lower()
    if not ql:
        return False
    has_pr = "pull request" in ql or re.search(r"\bprs?\b", ql)
    if not has_pr:
        return False
    if "commit" in ql:
        return False
    if "jira" in ql or "issue" in ql or "ticket" in ql:
        return False
    return True


def _question_is_jira_only(question: str) -> bool:
    """True when the question is only about Jira issues/tickets (no PRs/commits)."""
    ql = (question or "").lower()
    if not ql:
        return False
    if _question_is_pr_only(question) or _question_is_commit_only(question):
        return False
    if "pull request" in ql or re.search(r"\bprs?\b", ql):
        return False
    if "commit" in ql:
        return False
    return bool(re.search(r"\b(jira|jiras|ticket|tickets|issue|issues)\b", ql))


def _question_is_commit_only(question: str) -> bool:
    """True when about commits/authorship, not PR lists or Jira (Bitbucket SCM focus)."""
    ql = (question or "").lower()
    if not ql:
        return False
    if "commit" not in ql:
        return False
    if _question_is_pr_only(question):
        return False
    if "pull request" in ql or re.search(r"\bprs?\b", ql):
        return False
    if "jira" in ql or "issue" in ql or "ticket" in ql:
        return False
    return True


def _question_wants_most_recent_pr(question: str) -> bool:
    ql = (question or "").lower()
    return any(
        phrase in ql
        for phrase in (
            "most recent pr",
            "latest pr",
            "last pr",
            "most recent pull request",
            "latest pull request",
            "last pull request",
        )
    )


def _question_implies_recent_commits(question: str) -> bool:
    ql = (question or "").lower()
    return "commit" in ql and bool(re.search(r"\brecent\b", ql))


def _question_wants_all_commits(question: str) -> bool:
    """User asked for a full commit list, not a single latest item."""
    ql = (question or "").lower()
    if not ql or "commit" not in ql:
        return False
    return any(
        phrase in ql
        for phrase in (
            "all commits",
            "all commit",
            "every commit",
            "each commit",
            "show me all",
            "list all",
            "list every",
            "all bitbucket commit",
        )
    )


def _question_wants_most_recent_commit(question: str) -> bool:
    """Singular-commit focus: last/latest/most recent/newest (not 'all commits')."""
    if _question_wants_all_commits(question):
        return False
    ql = (question or "").lower()
    return any(
        phrase in ql
        for phrase in (
            "last commit",
            "latest commit",
            "most recent commit",
            "newest commit",
            "most recent commits",
            "latest commits",
        )
    )


def _question_asks_which_repo_recent(question: str) -> bool:
    """Workspace-wide: which repository has the newest commits/PR activity."""
    ql = (question or "").lower()
    if not re.search(r"\brepos?(?:itory|itories)?\b", ql):
        return False
    recency_markers = (
        "most recent",
        "latest",
        "newest",
        "recent work",
        "recent activity",
        "last activity",
        "happening",
        "active",
        "hot",
    )
    which_markers = (
        "which repo",
        "what repo",
        "in which repo",
        "where is the",
        "where is work",
        "where's the",
        "where is most",
    )
    if any(w in ql for w in which_markers) and any(r in ql for r in recency_markers):
        return True
    if re.search(r"\b(which|what)\s+repo\b.*\b(recent|latest|newest|most recent|active|happening)\b", ql):
        return True
    if re.search(r"\b(in which|which)\s+repo\b.*\b(work|activity|commits?|changes?)\b", ql):
        return True
    return False


def _try_coerce_which_repo_recent(question: str, interp: QueryInterpretation) -> bool:
    """Route 'which repo has the most recent work' to a workspace Bitbucket scan."""
    if not _question_asks_which_repo_recent(question):
        return False
    interp.intent = "team_activity"
    interp.message = ""
    interp.person_name = None
    interp.repo_name = None
    interp.target_branch = None
    interp.requested_sources = ["bitbucket"]
    interp.subintent = "bitbucket_workspace"
    interp.include_non_open_prs = True
    if interp.time_window_days is None:
        interp.time_window_days = 30
    refresh_interpretation_entities(interp)
    return True


def _question_mentions_person_name(question: str, person_name: str) -> bool:
    """True when the question explicitly includes a person's name."""
    ql = (question or "").lower()
    pn = (person_name or "").strip().lower()
    if not ql or not pn:
        return False
    if pn in ql:
        return True
    tokens = [t for t in re.split(r"\s+", pn) if len(t) >= 3]
    return any(t in ql for t in tokens)


def _should_send_session_snippet_to_router(question: str, prior: ConversationContext | None) -> bool:
    """Include prior session JSON for the router when a follow-up likely depends on it."""
    if prior is None or not (prior.last_question or "").strip():
        return False
    if _looks_like_implicit_followup(question):
        return True
    if _looks_like_short_person_reply(question):
        return True
    return False


def _apply_short_person_name_followup(
    question: str,
    interp: QueryInterpretation,
    prior_ctx: ConversationContext | None,
) -> bool:
    """Turn a lone name (e.g. 'Jimmy') into person_name using the prior user question as context."""
    if (interp.person_name or "").strip():
        return False
    if interp.intent not in ("unclear", "team_activity"):
        return False
    if prior_ctx is None or not (prior_ctx.last_question or "").strip():
        return False
    if not _looks_like_short_person_reply(question):
        return False
    token = (question or "").strip().strip(".,!?")
    if not token:
        return False
    low = token.lower()
    if low in {"both", "jira", "bitbucket", "yes", "ok", "sure", "no", "none", "all", "thanks", "thank you"}:
        return False
    interp.person_name = token
    if interp.intent == "unclear":
        interp.intent = "team_activity"
    interp.message = ""
    if not interp.requested_sources:
        interp.requested_sources = ["jira", "bitbucket"]
    if not (interp.subintent or "").strip():
        interp.subintent = "team_activity_summary"
    refresh_interpretation_entities(interp)
    return True


def _compact_session_for_router(ctx: ConversationContext) -> str:
    """Small JSON blob for the router only (token-budget friendly)."""
    d: dict[str, Any] = {}
    if ctx.last_person_name:
        d["person"] = ctx.last_person_name
    if ctx.last_requested_sources:
        d["requested_sources"] = ctx.last_requested_sources
    if ctx.last_subintent:
        d["subintent"] = ctx.last_subintent
    if ctx.last_repo_name:
        d["repo_name"] = ctx.last_repo_name
    if ctx.last_target_branch:
        d["target_branch"] = ctx.last_target_branch
    if ctx.last_pr_states:
        d["pr_states"] = ctx.last_pr_states
    if ctx.last_include_non_open_prs:
        d["include_non_open_prs"] = True
    if ctx.last_time_window_days is not None:
        d["time_window_days"] = ctx.last_time_window_days
    if ctx.last_week_scope:
        d["week_scope"] = True
    if ctx.last_jira_issue_set:
        d["jira_issue_set"] = ctx.last_jira_issue_set
    if ctx.last_jira_status_category:
        d["jira_status_category"] = ctx.last_jira_status_category
    if ctx.last_jira_status_names:
        d["jira_status_names"] = ctx.last_jira_status_names
    if ctx.last_jira_priority_names:
        d["jira_priority_names"] = ctx.last_jira_priority_names
    if ctx.last_bb_pr_skip:
        d["bb_pr_skip"] = ctx.last_bb_pr_skip
    if ctx.last_question:
        d["prior_user_message"] = ctx.last_question[:320]
    raw = json.dumps(d, separators=(",", ":"))
    return raw[:650]


def _carry_session_entities_into_interp(
    *,
    interp: QueryInterpretation,
    question: str,
    prior: ConversationContext | None,
    used_context_person: bool,
) -> bool:
    """Fill missing Bitbucket/Jira slots from prior session when safe."""
    if prior is None or interp.intent != "team_activity":
        return False
    cur_p = (interp.person_name or "").strip().lower()
    prev_p = (prior.last_person_name or "").strip().lower()
    if prev_p and cur_p and cur_p != prev_p:
        return False
    if not (
        _looks_like_implicit_followup(question)
        or _looks_like_pagination_followup(question)
        or used_context_person
    ):
        return False

    changed = False
    if not (interp.repo_name or "").strip() and prior.last_repo_name:
        interp.repo_name = prior.last_repo_name
        changed = True
    if not (interp.target_branch or "").strip() and prior.last_target_branch:
        interp.target_branch = prior.last_target_branch
        changed = True
    if interp.time_window_days is None and prior.last_time_window_days is not None:
        interp.time_window_days = prior.last_time_window_days
        changed = True
    if not interp.week_scope and prior.last_week_scope:
        interp.week_scope = True
        changed = True
    if interp.jira_issue_set is None and prior.last_jira_issue_set:
        interp.jira_issue_set = prior.last_jira_issue_set
        changed = True
    if interp.jira_status_category is None and prior.last_jira_status_category:
        interp.jira_status_category = prior.last_jira_status_category
        changed = True
    if interp.jira_status_names is None and prior.last_jira_status_names:
        interp.jira_status_names = list(prior.last_jira_status_names)
        changed = True
    if interp.jira_priority_names is None and prior.last_jira_priority_names:
        interp.jira_priority_names = list(prior.last_jira_priority_names)
        changed = True
    if not interp.pr_states and prior.last_pr_states:
        interp.pr_states = list(prior.last_pr_states)
        changed = True
    if not interp.include_non_open_prs and prior.last_include_non_open_prs:
        interp.include_non_open_prs = True
        changed = True
    if _looks_like_pagination_followup(question):
        if prior.last_requested_sources and not interp.requested_sources:
            interp.requested_sources = list(prior.last_requested_sources)
            changed = True
        if not (interp.subintent or "").strip() and prior.last_subintent:
            interp.subintent = prior.last_subintent
            changed = True
        if _question_is_jira_only(question) and prior.last_requested_sources == ["jira"]:
            interp.requested_sources = ["jira"]
            if not (interp.subintent or "").strip():
                interp.subintent = prior.last_subintent or "jira_issues"
            changed = True
        if not (interp.person_name or "").strip() and prior.last_person_name:
            interp.person_name = prior.last_person_name
            changed = True
    return changed


def _router_asks_source_scope_only(message: str | None) -> bool:
    """Router `message` is only asking Jira vs Bitbucket (not a real missing-person case)."""
    if not message or not message.strip():
        return False
    m = message.lower()
    if "?" not in message:
        return False
    j = "jira" in m
    b = "bitbucket" in m or "pull request" in m or " pr" in m or "commit" in m
    return j and b


def _mentions_both_jira_and_bitbucket_in_question(q: str) -> bool:
    ql = q.lower()
    if "jira" in ql and "bitbucket" in ql:
        return True
    if "both" in ql and "jira" in ql and ("bitbucket" in ql or "pr" in ql or "pull" in ql):
        return True
    if "both" in ql and "ticket" in ql and ("pr" in ql or "bitbucket" in ql):
        return True
    return False


def _is_generic_team_work_question(q: str) -> bool:
    ql = q.lower()
    needles = (
        "working on",
        "worked on",
        "work on",
        "been working",
        "what did ",
        "what has ",
        "what have ",
        "what are ",
        "show activity",
        "recent activity",
        "currently",
        "lately",
        "recently",
        "last week",
        "this week",
        "lastly",
    )
    return any(n in ql for n in needles)


def _looks_like_person_name_only_followup(q: str, prior_person: str) -> bool:
    if not prior_person.strip():
        return False
    return q.strip().lower() == prior_person.strip().lower()


def _question_refers_to_authenticated_self(question: str) -> bool:
    """True when the user likely means themselves (API credentials), not a named teammate."""
    if not (question or "").strip():
        return False
    ql = question.lower()
    patterns = (
        r"\b(myself|my work|my tickets|my issues|my prs|my commits|my activity)\b",
        r"\bmy\s+open\b",
        r"\bmy\s+jira\b",
        r"\bmy\s+assigned\b",
        r"\b(show|list|get|see|find|display)\s+my\b",
        r"\b(was|were|have|had|did|am|is)\s+i\b",
        r"\b(i|i'm|i've|i'd|i'll)\s+(was|were|am|have|had|did|worked|been|doing|working)\b",
        r"\b(what|which|how|where|when)\s+(have|has|did|do|was|were)\s+i\b",
        r"\b(what|which)\s+i\s+(was|were|have|had|did|worked|been|doing)\b",
        r"\b(for|to|by)\s+me\b",
        r"\bmade\s+by\s+me\b",
        r"\bauthored\s+by\s+me\b",
        r"\bassigned\s+to\s+me\b",
        r"\babout\s+me\b",
        r"\bme\b.*\b(jira|jiras|ticket|tickets|issue|issues|assigned)\b",
        r"\b(jira|jiras|ticket|tickets|issue|issues|assigned)\b.*\bme\b",
    )
    return any(re.search(p, ql) for p in patterns)


def _apply_self_query_defaults(question: str, interp: QueryInterpretation) -> None:
    """After routing, normalize Jira-only / status filters for first-person self questions."""
    if not _question_refers_to_authenticated_self(question):
        return
    if _question_is_jira_only(question):
        interp.requested_sources = ["jira"]
        interp.subintent = "jira_issues"
    ql = question.lower()
    if re.search(r"\bto[\s-]?do\b", ql):
        interp.jira_status_category = "To Do"
        interp.jira_status_names = None
    elif re.search(r"\bin[\s-]?progress\b", ql):
        interp.jira_status_category = "In Progress"
        interp.jira_status_names = None
    refresh_interpretation_entities(interp)


def _try_coerce_unclear_to_team_activity(
    interp: QueryInterpretation,
    question: str,
    prior_person: str,
) -> bool:
    """Turn mis-routed `unclear` into `team_activity` when we already know who and what they mean."""
    if interp.intent != "unclear":
        return False
    person = (interp.person_name or "").strip() or (prior_person or "").strip()
    if not person:
        return False
    msg = interp.message or ""
    if (
        _is_generic_team_work_question(question)
        or _mentions_both_jira_and_bitbucket_in_question(question)
        or _router_asks_source_scope_only(msg)
        or _looks_like_person_name_only_followup(question, prior_person)
    ):
        interp.person_name = person
        interp.intent = "team_activity"
        interp.message = ""
        force_both = _mentions_both_jira_and_bitbucket_in_question(question) or _router_asks_source_scope_only(msg)
        if force_both:
            interp.requested_sources = ["jira", "bitbucket"]
        elif not interp.requested_sources:
            if _is_generic_team_work_question(question) or _looks_like_person_name_only_followup(question, prior_person):
                interp.requested_sources = ["jira", "bitbucket"]
        if not (interp.subintent or "").strip():
            interp.subintent = "team_activity_summary"
        return True
    return False


def _omit_none_values(obj: dict[str, Any]) -> dict[str, Any]:
    """Drop keys whose value is None so clients never see null fields."""
    return {k: v for k, v in obj.items() if v is not None}


def _normalized_requested_sources(interp: QueryInterpretation) -> list[str]:
    raw = list(interp.requested_sources or ["jira", "bitbucket"])
    allowed = {"jira", "bitbucket"}
    out: list[str] = []
    for src in raw:
        s = str(src).strip().lower()
        if s in allowed and s not in out:
            out.append(s)
    if not out:
        return ["jira", "bitbucket"]
    return out


def _question_asks_open_prs_only(question: str) -> bool:
    ql = (question or "").lower()
    return bool(
        re.search(r"\bopen\s+(pull\s+requests?|prs?)\b", ql)
        or re.search(r"\b(pull\s+requests?|prs?)\s+(that\s+are\s+)?open\b", ql)
    )


def _coerce_person_pr_list_scope(question: str, interp: QueryInterpretation) -> None:
    """Person PR questions: include merged/declined unless user asked for open only."""
    if interp.intent != "team_activity":
        return
    if not (interp.person_name or "").strip():
        return
    ql = (question or "").lower()
    if "pull request" not in ql and not re.search(r"\bprs?\b", ql):
        return
    if not _question_asks_open_prs_only(question):
        interp.include_non_open_prs = True
    refresh_interpretation_entities(interp)


def _coerce_repo_pr_list_scope(question: str, interp: QueryInterpretation) -> None:
    """Repo-wide PR listing: include merged/declined unless user asked for open only."""
    if interp.intent != "team_activity":
        return
    if (interp.person_name or "").strip():
        return
    if not (interp.repo_name or "").strip():
        return
    ql = (question or "").lower()
    if "pull request" not in ql and not re.search(r"\bprs?\b", ql):
        return
    interp.requested_sources = ["bitbucket"]
    if not (interp.subintent or "").strip() or interp.subintent == "team_activity_summary":
        interp.subintent = "bitbucket_repo_team"
    if not _question_asks_open_prs_only(question):
        interp.include_non_open_prs = True
    refresh_interpretation_entities(interp)


def _coerce_repo_team_bitbucket_only(interp: QueryInterpretation) -> None:
    """
    A named repository without a Jira/Bitbucket person cannot use Jira assignee search;
    use Bitbucket repository-wide activity only.
    """
    if interp.intent != "team_activity":
        return
    if (interp.person_name or "").strip():
        return
    if not (interp.repo_name or "").strip():
        return
    interp.requested_sources = ["bitbucket"]
    si = (interp.subintent or "").strip()
    if not si or si == "team_activity_summary":
        interp.subintent = "bitbucket_repo_team"
    refresh_interpretation_entities(interp)


def _bitbucket_workspace_scan_allowed(interp: QueryInterpretation) -> bool:
    """
    Bitbucket-only questions about PRs/commits across the workspace (no named person, no single repo).
    Example: "What merged pull requests are there from last week?"
    """
    if (interp.repo_name or "").strip():
        return False
    rs = _normalized_requested_sources(interp)
    if rs != ["bitbucket"]:
        return False
    si = (interp.subintent or "").strip().lower()
    if si in ("bitbucket_prs", "bitbucket_commits", "bitbucket_workspace"):
        return True
    if interp.pr_states:
        return True
    return False


def create_question_service():
    configure_logging()
    settings = load_settings()

    jira = JiraClient(settings)
    bitbucket = BitbucketClient(settings)
    logger.info(
        "Startup │ Jira=%s │ Bitbucket workspace=%s │ OpenAI model=%s │ log_level=%s │ max_body=%s bytes",
        settings.jira_base_url,
        settings.bitbucket_workspace,
        settings.openai_model,
        logging.getLevelName(logging.getLogger().level),
        settings.max_body_bytes,
    )
    conversation_store: dict[str, ConversationContext] = {}
    store_lock = threading.Lock()
    context_ttl_seconds = 60 * 60  # 1 hour

    identity_lock = threading.Lock()
    identity_cache: dict[str, Any] = {"at": 0.0, "jira": None, "bb": None}
    identity_ttl_seconds = 300.0

    teammates_lock = threading.Lock()
    teammates_cache: dict[str, Any] = {"at": 0.0, "names": []}
    teammates_ttl_seconds = 300.0

    def get_workspace_teammate_names() -> list[str]:
        """Bitbucket workspace members — used for dynamic follow-up suggestions."""
        now = time.time()
        with teammates_lock:
            age = now - float(teammates_cache["at"])
            if teammates_cache["at"] > 0 and age < teammates_ttl_seconds:
                return list(teammates_cache["names"])
        names: list[str] = []
        try:
            for member in bitbucket.list_workspace_members():
                dn = (member.display_name or "").strip()
                if dn:
                    names.append(dn)
        except Exception as e:
            logger.debug("Workspace member list for suggestions skipped: %s: %s", type(e).__name__, e)
        deduped = sorted({n for n in names}, key=str.lower)
        with teammates_lock:
            teammates_cache["names"] = deduped
            teammates_cache["at"] = now
        return deduped

    cache_ttl_seconds = settings.response_cache_ttl_seconds
    cache_max_entries = settings.response_cache_max_entries
    cache_db = Path(settings.response_cache_db_path) if settings.response_cache_db_path else None
    response_cache = PersistentResponseCache(
        cache_db,
        ttl_seconds=cache_ttl_seconds,
        max_entries=cache_max_entries,
    )

    def get_cached_api_identities() -> tuple[JiraUser | None, BitbucketMember | None]:
        """Resolve Jira/Bitbucket users behind API tokens (short TTL cache)."""
        now = time.time()
        with identity_lock:
            age = now - float(identity_cache["at"])
            if identity_cache["at"] > 0 and age < identity_ttl_seconds:
                return identity_cache["jira"], identity_cache["bb"]
        ju = None
        bm = None
        try:
            ju = jira.get_myself()
        except Exception as e:
            logger.debug("Jira get_myself skipped: %s: %s", type(e).__name__, e)
        try:
            bm = bitbucket.get_current_user()
        except Exception as e:
            logger.debug("Bitbucket get_current_user skipped: %s: %s", type(e).__name__, e)
        with identity_lock:
            identity_cache["jira"] = ju
            identity_cache["bb"] = bm
            identity_cache["at"] = now
        return ju, bm

    def api_identity_hint_for_router() -> str | None:
        ju, bm = get_cached_api_identities()
        lines: list[str] = []
        if ju and (ju.display_name or "").strip():
            lines.append(f"- **Jira** (API token user): **{ju.display_name.strip()}**")
        if bm and (bm.display_name or "").strip():
            nick = f" — nickname **{bm.nickname}**" if bm.nickname else ""
            lines.append(f"- **Bitbucket** (API token user): **{bm.display_name.strip()}**{nick}")
        return "\n".join(lines) if lines else None

    def apply_authenticated_self_person(question: str, interp: QueryInterpretation) -> bool:
        """If the user means I/me/my, set person_name from API identity. Returns True if updated."""
        if not _question_refers_to_authenticated_self(question):
            return False
        if (interp.person_name or "").strip():
            return False
        ju, bm = get_cached_api_identities()
        label = ""
        if ju and (ju.display_name or "").strip():
            label = ju.display_name.strip()
        elif bm and (bm.display_name or "").strip():
            label = bm.display_name.strip()
        if not label:
            return False
        interp.person_name = label
        if interp.intent in ("unclear", "team_activity"):
            interp.intent = "team_activity"
        interp.message = ""
        if not interp.requested_sources:
            interp.requested_sources = ["jira", "bitbucket"]
        if not (interp.subintent or "").strip():
            interp.subintent = "team_activity_summary"
        refresh_interpretation_entities(interp)
        return True

    def _cache_key(question: str, _conversation_id: str | None = None) -> str | None:
        if not _question_cacheable(question):
            return None
        return _normalize_question_for_cache(question)

    def _get_cached_response(key: str | None) -> tuple[int, dict[str, Any]] | None:
        if not key:
            return None
        hit = response_cache.get(key)
        if not hit:
            return None
        status, body = hit
        return status, copy.deepcopy(body)

    def _store_cached_response(key: str | None, status: int, body: dict[str, Any]) -> None:
        if not key:
            return
        response_cache.set(key, status, copy.deepcopy(body))

    def run_question(
        question: str,
        progress: Callable[[str, str, dict[str, Any] | None], None] | None = None,
        answer_token: Callable[[str], None] | None = None,
        conversation_id: str | None = None,
        context_loader: Callable[[str], ConversationContext | None] | None = None,
        context_saver: Callable[[str, ConversationContext], None] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """Core `/api/ask` pipeline shared with CLI and streaming.

        Stages (simplified): optional response-cache hit → load session context → OpenAI routing
        (with session/identity hints) → coerce or short-circuit intents → parallel Jira/Bitbucket
        fetches where needed → summarize via OpenAI (or template fallback) → persist session.

        ``progress`` receives ``(stage, message, meta)`` for telemetry; ``answer_token`` is used by
        the streaming route to forward body tokens incrementally."""
        t_pipeline = time.perf_counter()
        logger.info(
            "Ask │ start │ session=%s │ preview=%s",
            conversation_id or "—",
            _preview_question(question),
        )
        if question:
            logger.debug(
                "Ask │ raw_question │ conversation_id=%s │ excerpt=%r",
                conversation_id,
                question[:400],
            )

        def emit(stage: str, message: str, meta: dict[str, Any] | None = None) -> None:
            if progress:
                progress(stage, message, meta)

        def load_context(cid: str | None) -> ConversationContext | None:
            if not cid:
                return None
            with store_lock:
                ctx = conversation_store.get(cid)
                if ctx:
                    if (time.time() - ctx.updated_at) > context_ttl_seconds:
                        conversation_store.pop(cid, None)
                        ctx = None
                    else:
                        return ctx
            if context_loader:
                try:
                    ctx = context_loader(cid)
                except Exception:
                    logger.warning("Ask │ context_load_failed │ conversation_id=%s", cid, exc_info=True)
                    ctx = None
                if ctx and (time.time() - ctx.updated_at) <= context_ttl_seconds:
                    with store_lock:
                        conversation_store[cid] = ctx
                    return ctx
            return None

        def persist_context(cid: str | None) -> None:
            if not cid or not context_saver:
                return
            with store_lock:
                ctx = conversation_store.get(cid)
            if not ctx:
                return
            try:
                context_saver(cid, ctx)
            except Exception:
                logger.warning("Ask │ context_save_failed │ conversation_id=%s", cid, exc_info=True)

        def save_session_state(
            cid: str | None,
            *,
            interp: QueryInterpretation,
            parsed_name: str,
            answer: str,
            requested_sources: list[str],
            days_hint: int | None,
            repo_hint: str | None,
            target_branch: str | None,
            pr_states: list[str] | None,
            include_non_open_prs: bool,
            jira_err: str | None,
            bb_err: str | None,
            bb_pr_skip: int = 0,
            jira_skip: int = 0,
        ) -> None:
            if not cid:
                return
            with store_lock:
                conversation_store[cid] = ConversationContext(
                    last_person_name=parsed_name.strip() or None,
                    last_question=question[:2000],
                    last_answer=(answer or "")[:4000],
                    last_requested_sources=list(requested_sources) if requested_sources else None,
                    last_subintent=interp.subintent,
                    last_repo_name=repo_hint,
                    last_target_branch=target_branch,
                    last_pr_states=list(pr_states) if pr_states else None,
                    last_include_non_open_prs=include_non_open_prs,
                    last_time_window_days=days_hint,
                    last_week_scope=interp.week_scope,
                    last_jira_issue_set=interp.jira_issue_set,
                    last_jira_status_category=interp.jira_status_category,
                    last_jira_status_names=list(interp.jira_status_names) if interp.jira_status_names else None,
                    last_jira_priority_names=list(interp.jira_priority_names) if interp.jira_priority_names else None,
                    last_jira_error=(jira_err or "")[:500] or None,
                    last_bitbucket_error=(bb_err or "")[:500] or None,
                    last_bb_pr_skip=max(0, int(bb_pr_skip)),
                    last_jira_skip=max(0, int(jira_skip)),
                    updated_at=time.time(),
                )
            persist_context(cid)

        def remember_person_for_session(person: str) -> None:
            """Persist last person name even on clarification turns so follow-ups can resolve."""
            if not conversation_id or not person.strip():
                return
            with store_lock:
                prev = conversation_store.get(conversation_id)
                if prev:
                    prev.last_person_name = person.strip()
                    prev.last_question = question[:2000]
                    prev.updated_at = time.time()
                else:
                    conversation_store[conversation_id] = ConversationContext(
                        last_person_name=person.strip(),
                        last_question=question[:2000],
                        updated_at=time.time(),
                    )

        prior_ctx = load_context(conversation_id)
        prior_person = (prior_ctx.last_person_name or "").strip() if prior_ctx else ""
        used_context_person = False
        used_session_carryover = False
        sug_state: dict[str, Any] = {"answer_for_self": _question_refers_to_authenticated_self(question)}

        def respond(status: int, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            if status == 200 and (payload.get("answer") or "").strip():
                ctx = SuggestionContext(
                    question=question,
                    answer=str(payload.get("answer") or ""),
                    routing=str(payload.get("routing") or ""),
                    person_name=(payload.get("parsed_name") or sug_state.get("person_name") or None),
                    requested_sources=sug_state.get("requested_sources"),
                    repo_name=sug_state.get("repo_name"),
                    jira_issues_total=int(sug_state.get("jira_issues_total") or 0),
                    jira_issues_shown=int(sug_state.get("jira_issues_shown") or 0),
                    jira_skip=int(sug_state.get("jira_skip") or 0),
                    bb_prs_shown=int(sug_state.get("bb_prs_shown") or 0),
                    bb_prs_total=int(sug_state.get("bb_prs_total") or 0),
                    bb_pr_skip=int(sug_state.get("bb_pr_skip") or 0),
                    answer_for_self=bool(sug_state.get("answer_for_self")),
                    jira_status_category=sug_state.get("jira_status_category"),
                    teammate_names=get_workspace_teammate_names(),
                )
                suggestions = generate_follow_up_suggestions(settings, ctx)
                if suggestions:
                    payload["suggested_questions"] = suggestions
            _store_cached_response(cache_key, status, payload)
            return status, payload

        cache_key = _cache_key(question, conversation_id)
        cached = _get_cached_response(cache_key)
        if cached:
            emit("cache_hit", "Using cached response", None)
            status, cached_body = cached
            if isinstance(cached_body, dict):
                cached_body = copy.deepcopy(cached_body)
                cached_body["cached"] = True
                answer = str(cached_body.get("answer") or "")
                if answer_token and answer:
                    answer_token(answer)
                sug_state.setdefault("person_name", cached_body.get("parsed_name"))
                sug_state.setdefault("routing", cached_body.get("routing"))
                logger.info("Ask │ done │ cache_hit │ key=%r │ %.0fms", cache_key, _ms_since(t_pipeline))
                return respond(status, cached_body)
            logger.info("Ask │ done │ cache_hit │ key=%r │ %.0fms", cache_key, _ms_since(t_pipeline))
            return status, cached_body if isinstance(cached_body, dict) else cached[1]

        def bump_session_user_question(cid: str | None, q: str) -> None:
            """Always store the latest user message so the next turn can use it as dialogue context."""
            if not cid or not (q or "").strip():
                return
            with store_lock:
                prev = conversation_store.get(cid)
                if prev:
                    prev.last_question = q[:2000]
                    prev.updated_at = time.time()
                else:
                    conversation_store[cid] = ConversationContext(last_question=q[:2000], updated_at=time.time())

        emit("routing", "Understanding what you need", None)
        session_snippet: str | None = None
        if _should_send_session_snippet_to_router(question, prior_ctx):
            session_snippet = _compact_session_for_router(prior_ctx)
            logger.debug("Ask │ router │ including prior-session snippet for follow-up resolution")
        api_hint = api_identity_hint_for_router() if _question_refers_to_authenticated_self(question) else None
        if api_hint:
            logger.debug("Ask │ router │ authenticated-user hint attached (first-person query)")
        t_route = time.perf_counter()
        interp = interpret_query_with_llm(settings, question, session_snippet, api_hint)
        if interp is None:
            logger.warning(
                "Ask │ router_failed │ %.0fms — Query router LLM returned no interpretation; refusing regex fallback.",
                _ms_since(t_route),
            )
            logger.info("Ask │ done │ router_unavailable │ HTTP=503 │ %.0fms", _ms_since(t_pipeline))
            bump_session_user_question(conversation_id, question)
            return respond(
                503,
                _omit_none_values({"answer": _ROUTER_FAILED_MSG, "routing": "router_unavailable", "router_source": "none"}),
            )

        rs0 = interp.requested_sources or []
        logger.info(
            "Ask │ routed │ intent=%s │ sources=%s │ person=%s │ repo=%s │ %.0fms",
            interp.intent,
            ",".join(rs0) if rs0 else "—",
            (interp.person_name or "—"),
            (interp.repo_name or "—"),
            _ms_since(t_route),
        )

        if apply_authenticated_self_person(question, interp):
            emit(
                "context_applied",
                "Using your signed-in account for first-person references.",
                {"person_name": interp.person_name, "self_query": True},
            )
            _apply_self_query_defaults(question, interp)

        if _try_coerce_which_repo_recent(question, interp):
            emit(
                "routing_normalized",
                "Scanning repositories for the most recent activity.",
                {"intent": "team_activity", "subintent": "bitbucket_workspace"},
            )

        original_person = (interp.person_name or "").strip()
        if (
            not original_person
            and prior_person
            and interp.intent in ("team_activity", "unclear")
            and not _question_refers_to_authenticated_self(question)
        ):
            repo_hint_raw = (interp.repo_name or "").strip()
            explicit_name = _question_mentions_person_name(question, prior_person)
            if not (repo_hint_raw and not explicit_name):
                interp.person_name = prior_person
                if interp.intent == "unclear":
                    interp.intent = "team_activity"
                used_context_person = True
                emit("context_applied", "Carrying over a name from your last message.", {"person_name": prior_person})

        if _apply_short_person_name_followup(question, interp, prior_ctx):
            emit("routing_normalized", "Linking your reply to the previous question.", {"person_name": interp.person_name})

        if interp.intent in ("team_activity", "unclear"):
            pn_mem = (interp.person_name or "").strip()
            if pn_mem:
                remember_person_for_session(pn_mem)

        if interp.intent == "out_of_scope":
            answer = interp.message or (
                "I can only help with **Jira** and **Bitbucket** team activity "
                "(who is working on what, tickets, PRs, commits). Please keep questions in that area."
            )
            bump_session_user_question(conversation_id, question)
            logger.info("Ask │ done │ intent=out_of_scope │ %.0fms", _ms_since(t_pipeline))
            return respond(200, _omit_none_values({"answer": answer, "routing": "out_of_scope", "router_source": interp.source}))

        if interp.intent == "direct_reply":
            text = interp.message or _DIRECT_REPLY_DEFAULT
            bump_session_user_question(conversation_id, question)
            logger.info("Ask │ done │ intent=direct_reply │ %.0fms", _ms_since(t_pipeline))
            return respond(200, _omit_none_values({"answer": text, "routing": "direct_reply", "router_source": interp.source}))

        if interp.intent == "unclear":
            if apply_authenticated_self_person(question, interp):
                _apply_self_query_defaults(question, interp)
                interp.intent = "team_activity"
            elif _try_coerce_unclear_to_team_activity(interp, question, prior_person):
                refresh_interpretation_entities(interp)
                emit("routing_normalized", "Treating this as a question about recent activity.", {"intent": "team_activity"})
            else:
                bump_session_user_question(conversation_id, question)
                logger.info("Ask │ done │ intent=unclear │ %.0fms", _ms_since(t_pipeline))
                return respond(
                    200,
                    _omit_none_values(
                        {
                            "answer": interp.message or _UNCLEAR_PERSON_MSG,
                            "routing": "unclear",
                            "router_source": interp.source,
                        }
                    ),
                )

        name = (interp.person_name or "").strip()
        is_self_query = _question_refers_to_authenticated_self(question)
        if is_self_query and not name:
            if apply_authenticated_self_person(question, interp):
                name = (interp.person_name or "").strip()
                emit(
                    "context_applied",
                    "Using your signed-in account for first-person references.",
                    {"person_name": interp.person_name, "self_query": True},
                )
        _coerce_repo_team_bitbucket_only(interp)
        if not name:
            rs = _normalized_requested_sources(interp)
            has_repo_team = bool((interp.repo_name or "").strip()) and rs == ["bitbucket"]
            has_workspace_bb = _bitbucket_workspace_scan_allowed(interp)
            if not (has_repo_team or has_workspace_bb):
                bump_session_user_question(conversation_id, question)
                logger.info("Ask │ done │ intent=unclear │ missing teammate │ %.0fms", _ms_since(t_pipeline))
                return respond(
                    200,
                    _omit_none_values(
                        {
                            "answer": interp.message or _UNCLEAR_PERSON_MSG,
                            "routing": "unclear",
                            "router_source": interp.source,
                        }
                    ),
                )

        sug_state["routing"] = interp.intent
        sug_state["person_name"] = (interp.person_name or "").strip() or None
        sug_state["requested_sources"] = _normalized_requested_sources(interp) if interp.intent == "team_activity" else interp.requested_sources
        sug_state["repo_name"] = (interp.repo_name or "").strip() or None
        sug_state["jira_status_category"] = interp.jira_status_category

        if interp.intent == "team_activity":
            used_session_carryover = _carry_session_entities_into_interp(
                interp=interp, question=question, prior=prior_ctx, used_context_person=used_context_person
            )
            if used_session_carryover:
                emit("context_applied", "Reusing settings from your previous message.", {"session": True})
        if interp.intent == "team_activity":
            _coerce_jira_filters(interp)
        refresh_interpretation_entities(interp)

        pr_only_question = _question_is_pr_only(question)
        commit_only_question = _question_is_commit_only(question)
        all_commits_requested = commit_only_question and _question_wants_all_commits(question)
        deep_commit_scan = commit_only_question and bool(name) and (
            all_commits_requested or _question_implies_recent_commits(question)
        )
        if pr_only_question and interp.intent == "team_activity":
            interp.subintent = "bitbucket_prs"
            interp.requested_sources = ["bitbucket"]
            refresh_interpretation_entities(interp)
        elif commit_only_question and interp.intent == "team_activity":
            interp.subintent = "bitbucket_commits"
            interp.requested_sources = ["bitbucket"]
            refresh_interpretation_entities(interp)
        if interp.intent == "team_activity":
            _coerce_person_pr_list_scope(question, interp)
            _coerce_repo_pr_list_scope(question, interp)

        days_hint = interp.time_window_days
        if days_hint is None and interp.week_scope:
            days_hint = 7
        if commit_only_question and days_hint is None and _question_implies_recent_commits(question):
            days_hint = 90
        repo_hint = (interp.repo_name or "").strip() or None
        target_branch = (interp.target_branch or "").strip() or None
        pr_states = interp.pr_states
        include_non_open_prs = bool(interp.include_non_open_prs)
        requested_sources = _normalized_requested_sources(interp)
        query_jira = "jira" in requested_sources
        query_bitbucket = "bitbucket" in requested_sources

        emit(
            "routing_done",
            "Loading data from connected sources",
            {"requested_sources": requested_sources, "person_name": name or None, "repo_team_only": bool((not name) and repo_hint)},
        )

        issue_set = interp.jira_issue_set or "open_unresolved"
        if issue_set not in ("open_unresolved", "done", "any"):
            issue_set = "open_unresolved"

        def run_jira_lookup() -> tuple[Any, list[JiraIssue], str | None, str | None]:
            if not query_jira:
                return None, [], None, None
            emit("jira_start", "Querying a connected source", None)
            try:
                jira_user, jira_pick_note = jira.pick_best_user(name)
                if jira_user:
                    updated_days = None if issue_set == "done" else days_hint
                    resolved_days = days_hint if issue_set == "done" else None
                    jira_issues = jira.get_assigned_issues(
                        jira_user.account_id,
                        issue_set=issue_set,
                        status_category=interp.jira_status_category,
                        status_names=interp.jira_status_names,
                        priority_names=interp.jira_priority_names,
                        updated_within_days=updated_days,
                        resolved_within_days=resolved_days,
                    )
                else:
                    jira_issues = []
                emit("jira_done", "Finished querying a source", {"matched": jira_user is not None})
                return jira_user, jira_issues, None, jira_pick_note
            except Exception as e:
                err = _friendly_fetch_error("Jira", e)
                logger.error("Jira lookup failed | person=%r | %s: %s", name, type(e).__name__, e, exc_info=True)
                emit("jira_error", "A connected source request failed.", {"error": err})
                return None, [], err, None

        def run_bitbucket_lookup() -> tuple[Any, list[Any], list[Any], list[str], str | None, str | None]:
            if not query_bitbucket:
                return None, [], [], [], None, None
            if (not name) and repo_hint and not is_self_query:
                emit("bitbucket_start", "Scanning repository activity", None)
                try:
                    bb_commits, bb_prs, display_repo = bitbucket.collect_repo_activity(
                        repo_hint=repo_hint,
                        since_days=days_hint,
                        target_branch=target_branch,
                        pr_states=pr_states,
                        include_non_open_prs=include_non_open_prs,
                        include_commits=not pr_only_question,
                    )
                    recent_repositories = [display_repo]
                    emit("bitbucket_done", "Repository scan complete", {"mode": "repository", "repo": display_repo})
                    return None, bb_commits, bb_prs, recent_repositories, None, None
                except LookupError as e:
                    err = str(e)
                    emit("bitbucket_error", "Repository scan failed", {"error": err})
                    return None, [], [], [], err, None
                except Exception as e:
                    err = _friendly_fetch_error("Bitbucket", e)
                    logger.error("Bitbucket collect_repo_activity failed | %s: %s", type(e).__name__, e, exc_info=True)
                    emit("bitbucket_error", "Repository scan failed", {"error": err})
                    return None, [], [], [], err, None
            if (not name) and (not repo_hint) and _bitbucket_workspace_scan_allowed(interp):
                emit("bitbucket_start", "Scanning repositories (this may take a while)…", None)
                try:
                    si = (interp.subintent or "").strip().lower()
                    if si == "bitbucket_commits":
                        inc_prs, inc_commits = False, True
                    elif _question_asks_which_repo_recent(question):
                        inc_prs, inc_commits = True, True
                    else:
                        inc_prs, inc_commits = True, False
                    bb_commits, bb_prs, recent_repositories = bitbucket.collect_workspace_activity(
                        since_days=days_hint,
                        target_branch=target_branch,
                        pr_states=pr_states,
                        include_non_open_prs=include_non_open_prs,
                        include_prs=inc_prs,
                        include_commits=inc_commits,
                    )
                    emit(
                        "bitbucket_done",
                        "Workspace scan complete",
                        {"mode": "workspace", "repositories_touched": len(recent_repositories)},
                    )
                    return None, bb_commits, bb_prs, recent_repositories, None, None
                except Exception as e:
                    err = _friendly_fetch_error("Bitbucket", e)
                    logger.error("Bitbucket workspace scan failed | %s: %s", type(e).__name__, e, exc_info=True)
                    emit("bitbucket_error", "Workspace scan failed", {"error": err})
                    return None, [], [], [], err, None
            emit("bitbucket_start", "Loading version control activity", None)
            try:
                bb_member, bb_pick_note = bitbucket.pick_best_member(name)
                if bb_member:
                    bb_commits, bb_prs = bitbucket.collect_activity(
                        bb_member,
                        since_days=days_hint,
                        repo_hint=repo_hint,
                        target_branch=target_branch,
                        pr_states=pr_states,
                        include_non_open_prs=include_non_open_prs,
                        fetch_all_commits=deep_commit_scan,
                    )
                    repo_names = [c.repo for c in bb_commits] + [p.repo for p in bb_prs]
                    recent_repositories = sorted({r.strip() for r in repo_names if r and r.strip()})
                else:
                    bb_commits, bb_prs, recent_repositories = [], [], []
                emit("bitbucket_done", "Finished querying a source", {"matched": bb_member is not None})
                return bb_member, bb_commits, bb_prs, recent_repositories, None, bb_pick_note
            except LookupError as e:
                logger.warning(
                    "Bitbucket lookup could not resolve activity (repo/user scope) | person=%r | %s",
                    name,
                    e,
                )
                err = str(e)
                emit("bitbucket_error", "A connected source request failed.", {"error": err})
                return None, [], [], [], err, None
            except Exception as e:
                err = _friendly_fetch_error("Bitbucket", e)
                logger.error("Bitbucket lookup failed | person=%r | %s: %s", name, type(e).__name__, e, exc_info=True)
                emit("bitbucket_error", "A connected source request failed.", {"error": err})
                return None, [], [], [], err, None

        t_fetch = time.perf_counter()
        with ThreadPoolExecutor(max_workers=2) as pool:
            jf = pool.submit(run_jira_lookup)
            bf = pool.submit(run_bitbucket_lookup)
            jira_result = jf.result()
            bb_result = bf.result()
        jira_user, jira_issues, jira_err, jira_pick_note = jira_result
        bb_member, bb_commits, bb_prs, recent_repositories, bb_err, bb_pick_note = bb_result
        emit("lookups_done", "Consolidating results", None)

        pagination_followup = bool(prior_ctx and _looks_like_pagination_followup(question))
        bb_pr_page_start = 0
        bb_prs_fetched_count = len(bb_prs)
        jira_page_start = 0
        jira_issues_fetched_count = len(jira_issues)
        jira_answer_cap = _extract_issue_page_size(question) or _MAX_ANSWER_BULLETS_JIRA
        repo_scoped_bb = (not name) and bool(repo_hint) and query_bitbucket and not is_self_query
        if pagination_followup and repo_hint and query_bitbucket and bb_prs_fetched_count:
            bb_pr_page_start = prior_ctx.last_bb_pr_skip or 0 if prior_ctx else 0
            if bb_pr_page_start:
                bb_prs = bb_prs[bb_pr_page_start:]
        if pagination_followup and query_jira and jira_issues_fetched_count and prior_ctx:
            jira_page_start = prior_ctx.last_jira_skip or 0
            if jira_page_start:
                jira_issues = jira_issues[jira_page_start:]
        bb_prs_page_count = len(bb_prs)
        jira_issues_for_answer = jira_issues
        if pagination_followup and query_jira:
            jira_issues_for_answer = jira_issues[:jira_answer_cap]
        elif query_jira and jira_issues_fetched_count > _MAX_ANSWER_BULLETS_JIRA:
            jira_issues_for_answer = jira_issues[:_MAX_ANSWER_BULLETS_JIRA]

        logger.info(
            "Ask │ fetched │ jira_issues=%d │ bb_prs=%d │ bb_commits=%d │ %.0fms",
            len(jira_issues),
            len(bb_prs),
            len(bb_commits),
            _ms_since(t_fetch),
        )

        workspace_scoped_bb = (not name) and (not repo_hint) and query_bitbucket and _bitbucket_workspace_scan_allowed(interp)
        most_recent_pr_only = pr_only_question and _question_wants_most_recent_pr(question)
        most_recent_commit_only = commit_only_question and _question_wants_most_recent_commit(question)
        if pr_only_question:
            bb_commits = []
            if most_recent_pr_only and bb_prs:
                bb_prs = bb_prs[:1]
            if bb_prs:
                recent_repositories = sorted({p.repo for p in bb_prs if p.repo})
        elif commit_only_question:
            bb_prs = []
            if most_recent_commit_only and bb_commits:
                bb_commits = bb_commits[:1]
            if bb_commits:
                recent_repositories = sorted({c.repo for c in bb_commits if c.repo})

        if (
            pagination_followup
            and query_jira
            and jira_page_start > 0
            and not jira_issues
            and not jira_err
            and not (query_bitbucket and (bb_prs or bb_commits))
        ):
            answer = "There are no more Jira issues to show with the current filters."
            save_session_state(
                conversation_id,
                interp=interp,
                parsed_name=name,
                answer=answer,
                requested_sources=requested_sources,
                days_hint=days_hint,
                repo_hint=repo_hint,
                target_branch=target_branch,
                pr_states=pr_states,
                include_non_open_prs=include_non_open_prs,
                jira_err=jira_err,
                bb_err=bb_err,
                bb_pr_skip=bb_pr_page_start,
                jira_skip=jira_page_start,
            )
            return respond(
                200,
                _omit_none_values(
                    {
                        "answer": answer,
                        "parsed_name": name,
                        "user_found": True,
                        "routing": "team_activity",
                        "router_source": interp.source,
                        "requested_sources": requested_sources,
                        "entities": interp.entities,
                        "context_session_used": True,
                    }
                ),
            )

        if (
            pagination_followup
            and bb_pr_page_start > 0
            and not bb_prs
            and not bb_commits
            and not jira_issues
            and not bb_err
            and not jira_err
        ):
            rlabel = (recent_repositories[0] if recent_repositories else None) or (repo_hint or "that repository")
            answer = (
                f"There are no more pull requests to show for **{rlabel}** "
                f"with the current filters and time window."
            )
            save_session_state(
                conversation_id,
                interp=interp,
                parsed_name=name,
                answer=answer,
                requested_sources=requested_sources,
                days_hint=days_hint,
                repo_hint=repo_hint,
                target_branch=target_branch,
                pr_states=pr_states,
                include_non_open_prs=include_non_open_prs,
                jira_err=jira_err,
                bb_err=bb_err,
                bb_pr_skip=bb_pr_page_start,
                jira_skip=jira_page_start,
            )
            return respond(
                200,
                _omit_none_values(
                    {
                        "answer": answer,
                        "parsed_name": name,
                        "user_found": True,
                        "routing": "team_activity",
                        "router_source": interp.source,
                        "requested_sources": requested_sources,
                        "entities": interp.entities,
                        "context_session_used": True,
                    }
                ),
            )

        new_bb_pr_skip = 0
        new_jira_skip = 0
        if query_jira and jira_issues_fetched_count:
            if pagination_followup:
                new_jira_skip = jira_page_start + len(jira_issues_for_answer)
            else:
                shown = min(jira_issues_fetched_count, _MAX_ANSWER_BULLETS_JIRA)
                if shown < jira_issues_fetched_count:
                    new_jira_skip = shown
        if repo_hint and query_bitbucket and bb_prs_fetched_count and not most_recent_pr_only:
            page_len = min(bb_prs_page_count, _MAX_ANSWER_BULLETS_BITBUCKET)
            if pagination_followup:
                new_bb_pr_skip = bb_pr_page_start + page_len
            elif bb_prs_fetched_count > _MAX_ANSWER_BULLETS_BITBUCKET:
                new_bb_pr_skip = page_len

        if repo_scoped_bb or workspace_scoped_bb:
            source_found = not bb_err
        else:
            source_found = (query_jira and jira_user is not None) or (query_bitbucket and bb_member is not None)
        if not source_found:
            logger.info(
                "Ask │ done │ user_not_found │ person=%r │ sources=%s │ repo_scope=%s │ workspace_scope=%s │ total=%.0fms │ fetch=%.0fms",
                name,
                requested_sources,
                repo_scoped_bb,
                workspace_scoped_bb,
                _ms_since(t_pipeline),
                _ms_since(t_fetch),
            )
            if repo_scoped_bb and bb_err:
                msg = f"I could not load that repository. {bb_err}"
            elif workspace_scoped_bb and bb_err:
                msg = f"I could not scan the Bitbucket workspace. {bb_err}"
            else:
                sources = []
                if query_jira:
                    sources.append("Jira")
                if query_bitbucket:
                    sources.append("Bitbucket")
                sources_text = " and ".join(sources) if sources else "Jira/Bitbucket"
                msg = f"**User not found** — I could not match **{name}** to a user in {sources_text}."
                if bb_member is None and query_bitbucket and not repo_scoped_bb and not workspace_scoped_bb:
                    msg += f" (Bitbucket workspace: `{settings.bitbucket_workspace}`)"
                if jira_err:
                    msg += f" (Jira: {jira_err})"
                if bb_err:
                    msg += f" (Bitbucket: {bb_err})"
            err_payload = _omit_none_values(
                {
                    "answer": msg,
                    "parsed_name": name,
                    "user_found": False,
                    "routing": "team_activity",
                    "router_source": interp.source,
                    "requested_sources": requested_sources,
                    "entities": interp.entities,
                }
            )
            save_session_state(
                conversation_id,
                interp=interp,
                parsed_name=name,
                answer=msg,
                requested_sources=requested_sources,
                days_hint=days_hint,
                repo_hint=repo_hint,
                target_branch=target_branch,
                pr_states=pr_states,
                include_non_open_prs=include_non_open_prs,
                jira_err=jira_err,
                bb_err=bb_err,
                bb_pr_skip=0,
                jira_skip=0,
            )
            return respond(200, err_payload)

        if repo_scoped_bb:
            rlabel = (recent_repositories[0] if recent_repositories else None) or (repo_hint or "repository")
            display = f"Team activity in {rlabel}"
            activity_label = rlabel
        elif workspace_scoped_bb:
            wsl = settings.bitbucket_workspace
            display = f"Bitbucket workspace `{wsl}`"
            activity_label = wsl
        else:
            display = (jira_user.display_name if jira_user else None) or (bb_member.display_name if bb_member else None) or name
            activity_label = None

        synth_ms = 0.0
        if not jira_issues_for_answer and not bb_commits and not bb_prs and not jira_err and not bb_err:
            if (pr_only_question or repo_scoped_bb) and query_bitbucket and requested_sources == ["bitbucket"]:
                rlabel = (recent_repositories[0] if recent_repositories else None) or repo_hint or "repository"
                answer = template_bitbucket_prs_answer(
                    repo_name=rlabel,
                    bb_prs=[],
                    open_only=not include_non_open_prs,
                )
            elif repo_scoped_bb:
                rlabel = (recent_repositories[0] if recent_repositories else None) or (repo_hint or "that repository")
                answer = (
                    f"I did not find pull requests or commits in **{rlabel}** that match your filters and time window "
                    f"in workspace `{settings.bitbucket_workspace}`."
                )
            elif workspace_scoped_bb:
                answer = (
                    f"I did not find pull requests or commits in the scanned repositories in workspace "
                    f"`{settings.bitbucket_workspace}` that match your filters and time window."
                )
            else:
                parts: list[str] = []
                if query_jira:
                    if (interp.jira_issue_set or "").lower() == "done":
                        parts.append("no completed assigned Jira issues matched the query")
                    elif interp.jira_status_names or interp.jira_priority_names or interp.jira_status_category or days_hint:
                        parts.append("no Jira issues matched the filters (status/priority/time)")
                    else:
                        parts.append("no active assigned Jira issues")
                if query_bitbucket:
                    scan_n = settings.bitbucket_max_repos_scan
                    tw_note = f" in the last **{days_hint}** days" if days_hint else ""
                    if commit_only_question:
                        parts.append(
                            f"no Bitbucket commits authored by them on the **default branch**{tw_note} "
                            f"in the **{scan_n}** most recently updated repositories in workspace "
                            f"`{settings.bitbucket_workspace}` "
                            "(commits on unmerged feature branches may be missing). "
                            "Try adding a **repo name** (e.g. `sympai-healthqna`) for a deeper scan."
                        )
                    else:
                        pr_scope_text = "recent/open/merged/closed PRs" if include_non_open_prs else "open PRs"
                        parts.append(f"no recent Bitbucket commits or {pr_scope_text} in scanned repositories")
                answer = f"I found **{display}** but " + " and ".join(parts) + "."
            logger.info(
                "Ask │ answer │ heuristic │ empty_activity │ synth skipped │ total=%.0fms │ fetch=%.0fms",
                _ms_since(t_pipeline),
                _ms_since(t_fetch),
            )
        else:
            if answer_token is None:
                emit("synthesis", "Generating your answer…", None)
            _self = _question_refers_to_authenticated_self(question)
            _am = "repository" if repo_scoped_bb else ("workspace" if workspace_scoped_bb else None)
            _which_repo = _question_asks_which_repo_recent(question)
            t_synth = time.perf_counter()
            _jira_only_list = query_jira and requested_sources == ["jira"] and not bb_prs and not bb_commits
            _commit_list_template = (
                commit_only_question
                and query_bitbucket
                and requested_sources == ["bitbucket"]
                and bb_commits
                and (deep_commit_scan or len(bb_commits) > 1)
            )
            _pr_list_template = (
                pr_only_question
                and query_bitbucket
                and requested_sources == ["bitbucket"]
                and bb_prs
                and not pagination_followup
            ) or (
                repo_scoped_bb
                and query_bitbucket
                and requested_sources == ["bitbucket"]
                and not pagination_followup
            )
            if (pagination_followup and query_jira and jira_issues_for_answer) or (
                _jira_only_list and jira_issues_for_answer
            ):
                answer = template_jira_issues_answer(
                    person_label=display,
                    jira_issues=jira_issues_for_answer,
                    bullet_cap=jira_answer_cap if pagination_followup else _MAX_ANSWER_BULLETS_JIRA,
                    total_count=jira_issues_fetched_count,
                    page_offset=jira_page_start,
                    answer_for_self=_self,
                    is_pagination_page=bool(pagination_followup and jira_page_start > 0),
                )
                if answer_token is not None:
                    answer_token(answer)
            elif _commit_list_template:
                answer = template_bitbucket_commits_answer(
                    person_label=display,
                    bb_commits=bb_commits,
                    repo_name=repo_hint,
                    answer_for_self=_self,
                )
                if answer_token is not None:
                    answer_token(answer)
            elif _pr_list_template:
                rlabel = (recent_repositories[0] if recent_repositories else None) or repo_hint or "repository"
                answer = template_bitbucket_prs_answer(
                    repo_name=rlabel,
                    bb_prs=bb_prs,
                    open_only=not include_non_open_prs,
                    page_offset=bb_pr_page_start if pagination_followup else 0,
                    person_label=display if pr_only_question and not repo_scoped_bb else None,
                )
                if answer_token is not None:
                    answer_token(answer)
            elif answer_token is not None:
                answer = generate_answer_stream(
                    settings,
                    person_label=display,
                    jira_user=jira_user,
                    jira_issues=jira_issues_for_answer,
                    bb_commits=bb_commits,
                    bb_prs=bb_prs,
                    recent_repositories=recent_repositories,
                    requested_sources=requested_sources,
                    on_token=answer_token,
                    answer_for_self=_self,
                    activity_mode=_am,
                    activity_repository=activity_label if (repo_scoped_bb or workspace_scoped_bb) else None,
                    original_question=question,
                    emphasize_single_latest_commit=most_recent_commit_only,
                    emphasize_repo_recency=_which_repo,
                )
            else:
                answer = generate_answer(
                    settings,
                    person_label=display,
                    jira_user=jira_user,
                    jira_issues=jira_issues_for_answer,
                    bb_commits=bb_commits,
                    bb_prs=bb_prs,
                    recent_repositories=recent_repositories,
                    requested_sources=requested_sources,
                    answer_for_self=_self,
                    activity_mode=_am,
                    activity_repository=activity_label if (repo_scoped_bb or workspace_scoped_bb) else None,
                    original_question=question,
                    emphasize_single_latest_commit=most_recent_commit_only,
                    emphasize_repo_recency=_which_repo,
                )
            synth_ms = _ms_since(t_synth)
            pick_notes = [n for n in (jira_pick_note, bb_pick_note) if n]
            if pick_notes:
                answer += "\n\n" + "\n\n".join(pick_notes)
            if jira_err:
                answer += f"\n\n_Note: Jira: {jira_err}_"
            if bb_err:
                answer += f"\n\n_Note: Bitbucket: {bb_err}_"
            logger.info(
                "Ask │ answer │ llm_or_template │ synth=%.0fms │ chars=%d │ total=%.0fms │ fetch=%.0fms",
                synth_ms,
                len(answer or ""),
                _ms_since(t_pipeline),
                _ms_since(t_fetch),
            )

        body = {
            "answer": answer,
            "parsed_name": name,
            "user_found": True,
            "routing": "team_activity",
            "router_source": interp.source,
            "requested_sources": requested_sources,
            "entities": interp.entities,
        }
        if query_jira:
            body["jira_matched"] = jira_user is not None
        if query_bitbucket:
            body["bitbucket_matched"] = (bb_member is not None) or bool(repo_scoped_bb)
            body["recent_repositories"] = recent_repositories
            body["repo_filter"] = repo_hint
            body["target_branch_filter"] = target_branch
            body["pr_states_filter"] = pr_states
            body["include_non_open_prs"] = include_non_open_prs
        if days_hint is not None:
            body["time_window_days"] = days_hint
        if interp.subintent:
            body["subintent"] = interp.subintent
        if used_context_person:
            body["context_person_used"] = True
        if used_session_carryover:
            body["context_session_used"] = True

        sug_state.update(
            person_name=name or None,
            requested_sources=requested_sources,
            repo_name=repo_hint,
            jira_issues_total=jira_issues_fetched_count,
            jira_issues_shown=len(jira_issues_for_answer),
            jira_skip=new_jira_skip,
            bb_prs_shown=len(bb_prs) if query_bitbucket else 0,
            bb_prs_total=bb_prs_fetched_count,
            bb_pr_skip=new_bb_pr_skip,
            routing="team_activity",
        )
        save_session_state(
            conversation_id,
            interp=interp,
            parsed_name=name,
            answer=answer,
            requested_sources=requested_sources,
            days_hint=days_hint,
            repo_hint=repo_hint,
            target_branch=target_branch,
            pr_states=pr_states,
            include_non_open_prs=include_non_open_prs,
            jira_err=jira_err,
            bb_err=bb_err,
            bb_pr_skip=new_bb_pr_skip,
            jira_skip=new_jira_skip,
        )
        emit("done", "Response ready.", None)
        logger.info(
            "Ask │ done │ OK │ total=%.0fms │ route=%.0fms │ fetch=%.0fms │ synth=%.0fms",
            _ms_since(t_pipeline),
            _ms_since(t_route),
            _ms_since(t_fetch),
            synth_ms,
        )
        return respond(200, _omit_none_values(body))

    return SimpleNamespace(
        run_question=run_question,
        jira=jira,
        bitbucket=bitbucket,
        settings=settings,
    )

