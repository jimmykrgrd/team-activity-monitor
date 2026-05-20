"""Generate up to 5 safe, clickable follow-up questions after each answer."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from openai import OpenAI

from .config import Settings

logger = logging.getLogger(__name__)

_MAX_SUGGESTIONS = 5

# Repos verified in this deployment (keep suggestions answerable).
_KNOWN_REPOS = ("sympai-healthqna", "sympai-skinbot")


@dataclass
class SuggestionContext:
    """Inputs for follow-up question generation."""

    question: str
    answer: str
    routing: str
    person_name: str | None = None
    requested_sources: list[str] | None = None
    repo_name: str | None = None
    jira_issues_total: int = 0
    jira_issues_shown: int = 0
    jira_skip: int = 0
    bb_prs_shown: int = 0
    bb_prs_total: int = 0
    bb_pr_skip: int = 0
    answer_for_self: bool = False
    jira_status_category: str | None = None
    teammate_names: list[str] | None = None


def _parse_suggestions_json(raw: str) -> list[str]:
    t = (raw or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*", "", t, flags=re.I)
        t = re.sub(r"\s*```\s*$", "", t)
    try:
        data = json.loads(t)
    except json.JSONDecodeError:
        return []
    if isinstance(data, dict) and isinstance(data.get("suggestions"), list):
        data = data["suggestions"]
    if not isinstance(data, list):
        return []
    out: list[str] = []
    for item in data:
        if isinstance(item, str) and item.strip():
            out.append(item.strip())
        if len(out) >= _MAX_SUGGESTIONS:
            break
    return out


def _alternate_teammates(
    names: list[str] | None,
    *,
    exclude: str = "",
    limit: int = 3,
) -> list[str]:
    """Pick other workspace members for example follow-ups (not hardcoded names)."""
    ex = re.sub(r"\s+", " ", (exclude or "").strip().lower())
    out: list[str] = []
    for raw in names or []:
        n = (raw or "").strip()
        if not n:
            continue
        if ex and n.lower() == ex:
            continue
        if n.lower() in {x.lower() for x in out}:
            continue
        out.append(n)
        if len(out) >= limit:
            break
    return out


def _dedupe_limit(items: list[str], limit: int = _MAX_SUGGESTIONS) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for q in items:
        key = re.sub(r"\s+", " ", q.strip().lower())
        if not key or key in seen or len(q) > 200:
            continue
        seen.add(key)
        out.append(q.strip())
        if len(out) >= limit:
            break
    return out


def _heuristic_suggestions(ctx: SuggestionContext) -> list[str]:
    """Deterministic fallbacks — only patterns the pipeline supports."""
    out: list[str] = []
    person = (ctx.person_name or "").strip()
    repo = (ctx.repo_name or "").strip() or _KNOWN_REPOS[0]
    rs = list(ctx.requested_sources or [])
    routing = (ctx.routing or "").strip()

    if routing in ("out_of_scope", "unclear", "router_unavailable", "direct_reply"):
        out = ["What am I working on lately?"]
        for teammate in _alternate_teammates(ctx.teammate_names, exclude=person, limit=3):
            out.append(f"What Jira tickets is {teammate} working on?")
            out.append(f"What is {teammate} working on lately?")
        out.append(f"Show merged PRs in {_KNOWN_REPOS[0]} last 30 days")
        out.append(f"What has the team been working on in {_KNOWN_REPOS[1]} lately?")
        out.append("In which repo is the most recent work happening?")
        return _dedupe_limit(out)

    jira_remaining = max(0, ctx.jira_issues_total - ctx.jira_skip - ctx.jira_issues_shown)
    if jira_remaining > 0 and person:
        n = min(10, jira_remaining)
        out.append(f"view the next {n} issues")

    if person and "jira" not in rs and routing == "team_activity":
        out.append(f"What Jira tickets is {person} working on?")

    if person and ctx.answer_for_self:
        out.append("What are my Jira tickets in To Do?")
        out.append("Show my open Jira issues")
    elif person:
        out.append(f"What is {person} working on lately?")

    bb_remaining = max(0, ctx.bb_prs_total - ctx.bb_pr_skip - ctx.bb_prs_shown)
    if bb_remaining > 0 and (ctx.repo_name or repo):
        r = ctx.repo_name or repo
        out.append(f"Can we get the next set of PRs of {r} repo?")

    if not ctx.repo_name:
        out.append(f"Show merged PRs in {_KNOWN_REPOS[0]} last 30 days")
        out.append("In which repo is the most recent work happening?")

    for teammate in _alternate_teammates(ctx.teammate_names, exclude=person, limit=2):
        if teammate.lower() != (person or "").lower():
            out.append(f"What is {teammate} working on lately?")

    if ctx.jira_status_category == "To Do" and person and ctx.answer_for_self:
        out.append("What are the JIRAs assigned to me in To Do state?")

    return _dedupe_limit(out)


def generate_follow_up_suggestions(settings: Settings, ctx: SuggestionContext) -> list[str]:
    """Return up to 5 follow-up questions safe for this app's Jira/Bitbucket scope."""
    fallback = _heuristic_suggestions(ctx)
    if not settings.openai_api_key:
        return fallback

    person = (ctx.person_name or "").strip() or "—"
    repos = ", ".join(_KNOWN_REPOS)
    teammates = ", ".join(ctx.teammate_names or []) or "(load workspace members from Bitbucket)"
    system = (
        "You suggest follow-up questions for a Team Activity Monitor chatbot.\n"
        "The app ONLY answers: Jira assigned issues for a named person or the logged-in user; "
        "Bitbucket PRs/commits for a person, a named repo, or workspace-wide scans.\n"
        "NEVER suggest: weather, news, coding help, Slack, GitHub, comparing two people, "
        "exact calendar months without a rolling window, or questions needing unknown repo/person names.\n"
        "Use real repo slugs when naming repos: " + repos + ".\n"
        "When suggesting questions about a teammate, use ONLY names from this workspace member list "
        f"(do not invent people): {teammates}.\n"
        "Vary suggestions across different teammates when appropriate — not only one person.\n"
        "Output exactly one JSON object: {\"suggestions\": [\"question1\", ...]} with exactly 5 strings, "
        "no markdown, no commentary. Each question must be a complete sentence the user can click."
    )
    user = (
        f"Last user question: {ctx.question[:400]}\n"
        f"Routing: {ctx.routing}\n"
        f"Person context: {person}\n"
        f"Requested sources: {ctx.requested_sources}\n"
        f"Repo filter: {ctx.repo_name or 'none'}\n"
        f"Jira: total={ctx.jira_issues_total} shown={ctx.jira_issues_shown} skip={ctx.jira_skip}\n"
        f"Bitbucket PRs: total={ctx.bb_prs_total} shown={ctx.bb_prs_shown} skip={ctx.bb_pr_skip}\n"
        f"Answer excerpt: {(ctx.answer or '')[:500]}\n"
        "Suggest natural next questions (pagination, narrower filters, related teammate/repo) "
        "that this app can answer for sure."
    )
    try:
        client = OpenAI(api_key=settings.openai_api_key)
        resp = client.chat.completions.create(
            model=settings.openai_model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=0.4,
            max_tokens=400,
        )
        raw = (resp.choices[0].message.content or "").strip()
        parsed = _parse_suggestions_json(raw)
        if parsed:
            return _dedupe_limit(parsed + [q for q in fallback if q not in parsed])
    except Exception as e:
        logger.debug("Follow-up suggestions LLM failed: %s: %s", type(e).__name__, e)
    return fallback
