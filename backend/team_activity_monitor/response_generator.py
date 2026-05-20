"""Turn structured activity into a conversational answer (OpenAI or template fallback)."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from typing import Any, Callable

from openai import APIConnectionError, APIStatusError, OpenAI

from .bitbucket_client import BitbucketCommit, BitbucketPullRequest
from .config import Settings
from .jira_client import JiraIssue, JiraUser

logger = logging.getLogger(__name__)

# Cap items embedded in Activity JSON (totals passed separately).
_MAX_ISSUES_FOR_PROMPT = 12
_MAX_PRS_FOR_PROMPT = 12
_MAX_COMMITS_FOR_PROMPT = 15
_MAX_REPOS_FOR_PROMPT = 12

# Answer brevity: max Markdown bullets shown per system (LLM instructed; template enforced).
_MAX_ANSWER_BULLETS_JIRA = 5
_MAX_ANSWER_BULLETS_BITBUCKET = 5


def _answer_looks_like_json_dump(text: str) -> bool:
    """True when the model echoed structured JSON instead of Markdown prose."""
    t = text.strip()
    if not t.startswith("{"):
        return False
    try:
        obj = json.loads(t)
    except json.JSONDecodeError:
        return False
    if not isinstance(obj, dict):
        return False
    keys = set(obj.keys())
    if "current_work" in keys:
        return True
    if "bitbucket" in keys or "jira" in keys:
        return True
    if "pull_requests_authored" in keys or "assigned_issues" in keys:
        return True
    if "person" in keys and "requested_sources" in keys:
        return True
    return False


def _strip_nulls(obj: Any) -> Any:
    """Remove dict keys whose value is None (recursively). Keeps empty lists."""
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if v is None:
                continue
            cleaned = _strip_nulls(v)
            if cleaned is None:
                continue
            out[k] = cleaned
        return out
    if isinstance(obj, list):
        return [_strip_nulls(x) for x in obj]
    return obj


def _newest_repo_activity(
    bb_commits: list[BitbucketCommit],
    bb_prs: list[BitbucketPullRequest],
) -> tuple[str, str, str] | None:
    """Return (repo, timestamp, kind) for the newest commit or PR in the payload."""
    best: tuple[str, str, str] | None = None
    for c in bb_commits:
        if not c.repo or not c.date:
            continue
        if best is None or c.date > best[1]:
            best = (c.repo, c.date, "commit")
    for p in bb_prs:
        ts = (p.updated_on or p.created_on or "").strip()
        if not p.repo or not ts:
            continue
        if best is None or ts > best[1]:
            best = (p.repo, ts, "pull request")
    return best


def _template_which_repo_recent_answer(
    *,
    bb_commits: list[BitbucketCommit],
    bb_prs: list[BitbucketPullRequest],
    workspace_name: str = "",
) -> str | None:
    best = _newest_repo_activity(bb_commits, bb_prs)
    if not best:
        return None
    repo, ts, kind = best
    ws = f" in workspace **{workspace_name.strip()}**" if (workspace_name or "").strip() else ""
    lines = [
        f"The most recent activity I found{ws} is in **`{repo}`** "
        f"(latest {kind} at {ts}).",
    ]
    ranked: list[tuple[str, str]] = []
    seen: set[str] = set()
    for c in sorted(bb_commits, key=lambda x: x.date or "", reverse=True):
        if c.repo and c.repo not in seen:
            seen.add(c.repo)
            ranked.append((c.repo, c.date or ""))
    for p in sorted(bb_prs, key=lambda x: x.updated_on or x.created_on or "", reverse=True):
        if p.repo and p.repo not in seen:
            seen.add(p.repo)
            ranked.append((p.repo, p.updated_on or p.created_on or ""))
    others = [r for r, _ in ranked if r != repo][:3]
    if others:
        lines.append("")
        lines.append("Other recently active repositories: " + ", ".join(f"`{r}`" for r in others) + ".")
    return "\n".join(lines)


def template_jira_issues_answer(
    *,
    person_label: str,
    jira_issues: list[JiraIssue],
    bullet_cap: int,
    total_count: int,
    page_offset: int = 0,
    answer_for_self: bool = False,
    is_pagination_page: bool = False,
) -> str:
    """Deterministic Jira list formatting — used for paginated follow-ups."""
    cap = max(1, min(int(bullet_cap), 20))
    shown = jira_issues[:cap]
    if not shown:
        return "There are no more Jira issues to show with the current filters."

    end_idx = page_offset + len(shown)
    if is_pagination_page and page_offset > 0:
        if answer_for_self:
            intro = f"Here are your next **{len(shown)}** Jira issues (**{page_offset + 1}–{end_idx}** of **{total_count}**):"
        else:
            intro = (
                f"Here are the next **{len(shown)}** Jira issues for **{person_label}** "
                f"(**{page_offset + 1}–{end_idx}** of **{total_count}**):"
            )
    elif answer_for_self:
        intro = f"Here are your assigned Jira issues (**{len(shown)}** of **{total_count}** shown):"
    else:
        intro = f"Here are **{person_label}**'s assigned Jira issues (**{len(shown)}** of **{total_count}** shown):"

    lines = [intro, "", "### Jira Activities"]
    for it in shown:
        summ = (it.summary or "").strip()
        st = (it.status or "").strip()
        lines.append(f"- [{it.key}]({it.url}) — {summ} — *{st}* — [View issue]({it.url})")

    remaining = max(0, total_count - end_idx)
    lines.append("")
    if remaining > 0:
        lines.append(
            f"_**{remaining}** more issue{'s' if remaining != 1 else ''} remaining. "
            f"Ask for the next page (e.g. *view the next 10 issues*) to see more._"
        )
    else:
        lines.append("_That is all matching issues in this list._")
    return "\n".join(lines)


def template_bitbucket_commits_answer(
    *,
    person_label: str,
    bb_commits: list[BitbucketCommit],
    repo_name: str | None = None,
    bullet_cap: int = 15,
    answer_for_self: bool = False,
) -> str:
    """Deterministic commit list for person-scoped 'all commits' queries."""
    cap = max(1, min(int(bullet_cap), 30))
    shown = bb_commits[:cap]
    total = len(bb_commits)
    if not shown:
        repo_bit = f" in **{repo_name.strip()}**" if repo_name and repo_name.strip() else ""
        if answer_for_self:
            return f"I did not find Bitbucket commits by you{repo_bit} on the default branch for the selected time window."
        return f"I did not find Bitbucket commits by **{person_label}**{repo_bit} on the default branch for the selected time window."

    repo_bit = f" in **{repo_name.strip()}**" if repo_name and repo_name.strip() else ""
    if answer_for_self:
        intro = f"Here are your Bitbucket commits{repo_bit} (**{len(shown)}** of **{total}** on the default branch):"
    else:
        intro = (
            f"Here are Bitbucket commits by **{person_label}**{repo_bit} "
            f"(**{len(shown)}** of **{total}** on the default branch):"
        )

    lines = [intro, "", "### Bitbucket Activities"]
    for c in shown:
        date_bit = f" — {c.date}" if c.date else ""
        if c.html_url:
            hash_bit = f"[`{c.hash}`]({c.html_url})" if c.hash else "[View commit]({c.html_url})"
            lines.append(f"- {c.repo}: {hash_bit}{date_bit} — {c.message}")
        else:
            lines.append(f"- {c.repo}: `{c.hash}`{date_bit} — {c.message}")

    remaining = max(0, total - len(shown))
    lines.append("")
    if remaining > 0:
        lines.append(
            f"_**{remaining}** more commit{'s' if remaining != 1 else ''} matched but are not listed here "
            f"(scanned default-branch history via the Bitbucket API)._"
        )
    elif total == 1:
        lines.append("_Only one commit matched on the default branch for this author and time window._")
    else:
        lines.append("_That is all matching commits found on the default branch for this author and time window._")
    lines.append(
        "_Note: only commits on the repository default branch are scanned; work on unmerged feature branches may be missing._"
    )
    return "\n".join(lines)


def template_bitbucket_prs_answer(
    *,
    repo_name: str,
    bb_prs: list[BitbucketPullRequest],
    open_only: bool = False,
    bullet_cap: int = 15,
    page_offset: int = 0,
    person_label: str | None = None,
) -> str:
    """Deterministic PR list for repository-wide or author-scoped PR questions."""
    cap = max(1, min(int(bullet_cap), 30))
    total = len(bb_prs)
    repo = (repo_name or "").strip() or "repository"
    author = (person_label or "").strip()
    scope = "open " if open_only else ""
    subject = f"**{author}**" if author else f"**{repo}**"
    if not bb_prs:
        if author:
            return (
                f"I did not find any {scope}pull requests authored by {subject} "
                f"that match the current filters and time window."
            )
        return (
            f"I did not find any {scope}pull requests in **{repo}** "
            f"that match the current filters and time window."
        )

    slice_prs = bb_prs[:cap]
    end_idx = page_offset + len(slice_prs)
    if page_offset > 0:
        intro = (
            f"Here are the next **{len(slice_prs)}** {scope}pull requests for {subject} "
            f"(**{page_offset + 1}–{end_idx}** of **{total}**):"
        )
    else:
        intro = (
            f"Here are {scope}pull requests for {subject} "
            f"(**{len(slice_prs)}** of **{total}** shown):"
        )

    lines = [intro, "", "### Bitbucket Activities"]
    for pr in slice_prs:
        title = (pr.title or "Untitled PR").strip()
        state = (pr.state or "OPEN").upper()
        when = pr.updated_on or pr.created_on or ""
        when_bit = f" — {when}" if when else ""
        if pr.html_url:
            lines.append(f"- [{title}]({pr.html_url}) — *{state}*{when_bit} — [View PR]({pr.html_url})")
        else:
            lines.append(f"- {title} — *{state}*{when_bit}")

    remaining = max(0, total - end_idx)
    lines.append("")
    if remaining > 0:
        lines.append(
            f"_**{remaining}** more pull request{'s' if remaining != 1 else ''} matched but are not listed here._"
        )
    else:
        lines.append("_That is all matching pull requests for this query._")
    if open_only:
        lines.append("_Note: only **OPEN** PRs were included. Ask for merged PRs to include MERGED history._")
    return "\n".join(lines)


def _template_answer(
    *,
    person_label: str,
    jira_user: JiraUser | None,
    jira_issues: list[JiraIssue],
    bb_commits: list[BitbucketCommit],
    bb_prs: list[BitbucketPullRequest],
    recent_repositories: list[str],
    requested_sources: list[str],
    repository_scope: bool = False,
    repository_name: str = "",
    workspace_scope: bool = False,
) -> str:
    if workspace_scope and (repository_name or "").strip():
        lines = [
            f"Here is **Bitbucket** activity across workspace **{repository_name.strip()}** "
            "(multiple repositories; all contributors in the data below):\n"
        ]
    elif repository_scope and (repository_name or "").strip():
        lines = [
            f"Here is **Bitbucket** activity in **{repository_name.strip()}** (all contributors in the data below):\n"
        ]
    else:
        lines = [f"Here is what I found for **{person_label}**:\n"]
    include_jira = "jira" in requested_sources
    include_bitbucket = "bitbucket" in requested_sources

    if include_jira and jira_issues:
        lines.append("**Jira (assigned issues)**")
        jcap = _MAX_ANSWER_BULLETS_JIRA
        for it in jira_issues[:jcap]:
            summ = it.summary or ""
            st = it.status or ""
            pr = (it.priority or "").strip()
            pr_part = f" — priority *{pr}*" if pr else ""
            est_parts = []
            if it.remaining_estimate:
                est_parts.append(f"{it.remaining_estimate} remaining")
            elif it.original_estimate:
                est_parts.append(f"{it.original_estimate} estimated")
            if it.time_spent:
                est_parts.append(f"{it.time_spent} spent")
            est_part = f" — {', '.join(est_parts)}" if est_parts else ""
            lines.append(f"- [{it.key}]({it.url}) — {summ} — *{st}*{pr_part}{est_part}")
        if len(jira_issues) > jcap:
            lines.append(f"- _…and {len(jira_issues) - jcap} more issues_")
        lines.append("")
    elif include_jira and jira_user:
        lines.append("_No active Jira issues matched the query._\n")

    if include_bitbucket and (bb_prs or bb_commits):
        bcap = _MAX_ANSWER_BULLETS_BITBUCKET
        used = 0
        remaining_pr = 0
        remaining_c = 0
        if bb_prs:
            pr_head = "Pull requests" if (repository_scope or workspace_scope) else "Bitbucket (pull requests they authored)"
            lines.append(f"**{pr_head}**")
            for pr in bb_prs:
                if used >= bcap:
                    remaining_pr += 1
                    continue
                link = f" [{pr.title}]({pr.html_url})" if pr.html_url else f" {pr.title}"
                lines.append(f"- {pr.repo}:{link}")
                used += 1
            lines.append("")

        if bb_commits and used < bcap:
            lines.append("**Bitbucket (recent commits)**")
            slots = bcap - used
            for c in bb_commits[:slots]:
                link = f" [`{c.hash}`]({c.html_url})" if c.html_url else f" `{c.hash}`"
                lines.append(f"- {c.repo}:{link} — {c.message}")
                used += 1
            if len(bb_commits) > slots:
                remaining_c = len(bb_commits) - slots
            lines.append("")
        elif bb_commits and used >= bcap:
            remaining_c = len(bb_commits)

        more_bits: list[str] = []
        if remaining_pr:
            more_bits.append(f"{remaining_pr} more PRs")
        if remaining_c:
            more_bits.append(f"{remaining_c} more commits")
        if more_bits:
            lines.append(f"_…and {'; '.join(more_bits)} not listed here._")
            lines.append("")

    if include_bitbucket and recent_repositories:
        rmax = 5
        head = recent_repositories[:rmax]
        tail = len(recent_repositories) - len(head)
        rs = ", ".join(head)
        if tail > 0:
            rs += f" (+{tail} more)"
        lines.append(f"_Repositories touched recently:_ {rs}")
        lines.append("")

    if not jira_issues and not bb_prs and not bb_commits:
        if include_jira and include_bitbucket:
            lines.append(
                "I did not find open Jira issues or recent Bitbucket commits/PRs for them in the scanned workspace."
            )
        elif include_jira:
            lines.append("I did not find Jira issues matching the query for them.")
        elif include_bitbucket:
            if workspace_scope and (repository_name or "").strip():
                lines.append(
                    f"No recent pull requests or commits found in the scanned repositories "
                    f"for workspace **{repository_name.strip()}**."
                )
            elif repository_scope and (repository_name or "").strip():
                lines.append(f"No recent pull requests or commits found in **{repository_name.strip()}**.")
            else:
                lines.append("No recent Bitbucket activity found in the scanned workspace.")

    return "\n".join(lines).strip()


def verify_openai_connection(settings: Settings) -> dict[str, Any]:
    """Check network + API key (`models.list`) and that `OPENAI_MODEL` exists (`models.retrieve`)."""
    mid = settings.openai_model.strip()
    try:
        client = OpenAI(api_key=settings.openai_api_key)
        client.models.list()
    except APIConnectionError as e:
        logger.warning("OpenAI verify (models.list): %s: %s", type(e).__name__, e, exc_info=True)
        return {"ok": False, "message": f"Cannot reach OpenAI: {e}"}
    except APIStatusError as e:
        logger.warning(
            "OpenAI verify (models.list): %s HTTP %s body=%s",
            type(e).__name__,
            getattr(e, "status_code", "?"),
            getattr(e, "message", str(e)),
            exc_info=True,
        )
        if e.status_code == 401:
            return {"ok": False, "message": "OpenAI rejected the API key (HTTP 401)."}
        return {"ok": False, "message": f"OpenAI HTTP {e.status_code}: {e.message}"}
    except Exception as e:
        logger.exception("OpenAI verify (models.list): unexpected %s: %s", type(e).__name__, e)
        return {"ok": False, "message": str(e)}

    try:
        client.models.retrieve(mid)
    except APIStatusError as e:
        logger.warning(
            "OpenAI verify (models.retrieve %s): %s HTTP %s: %s",
            mid,
            type(e).__name__,
            e.status_code,
            getattr(e, "message", str(e)),
            exc_info=True,
        )
        if e.status_code == 404:
            return {
                "ok": False,
                "message": (
                    f"OpenAI is reachable but model `{mid}` was not found (HTTP 404). "
                    "Set OPENAI_MODEL to a valid id (e.g. gpt-4o-mini, gpt-4o, gpt-3.5-turbo)."
                ),
            }
        return {"ok": False, "message": f"OpenAI HTTP {e.status_code}: {e.message}"}
    except Exception as e:
        logger.exception("OpenAI verify (models.retrieve %s): unexpected %s: %s", mid, type(e).__name__, e)
        return {"ok": False, "message": str(e)}

    return {"ok": True, "message": f"OpenAI reachable; model `{mid}` is available."}


def generate_answer(
    settings: Settings,
    *,
    person_label: str,
    jira_user: JiraUser | None,
    jira_issues: list[JiraIssue],
    bb_commits: list[BitbucketCommit],
    bb_prs: list[BitbucketPullRequest],
    recent_repositories: list[str],
    requested_sources: list[str],
    answer_for_self: bool = False,
    activity_mode: str | None = None,
    activity_repository: str | None = None,
    original_question: str | None = None,
    emphasize_single_latest_commit: bool = False,
    emphasize_repo_recency: bool = False,
) -> str:
    if emphasize_repo_recency and "bitbucket" in requested_sources:
        quick = _template_which_repo_recent_answer(
            bb_commits=bb_commits,
            bb_prs=bb_prs,
            workspace_name=activity_repository or "",
        )
        if quick:
            return quick
    system, user_msg = _build_answer_prompt(
        person_label=person_label,
        jira_user=jira_user,
        jira_issues=jira_issues,
        bb_commits=bb_commits,
        bb_prs=bb_prs,
        recent_repositories=recent_repositories,
        requested_sources=requested_sources,
        answer_for_self=answer_for_self,
        activity_mode=activity_mode,
        activity_repository=activity_repository,
        original_question=original_question,
        emphasize_single_latest_commit=emphasize_single_latest_commit,
        emphasize_repo_recency=emphasize_repo_recency,
    )
    try:
        client = OpenAI(api_key=settings.openai_api_key)
        resp = client.chat.completions.create(
            model=settings.openai_model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user_msg}],
            temperature=0.32,
            max_tokens=settings.openai_answer_max_tokens,
        )
        choice = resp.choices[0].message.content
        fr = getattr(resp.choices[0], "finish_reason", None)
        if fr == "length":
            logger.warning(
                "OpenAI answer hit max_tokens limit (max_tokens=%s); raise OPENAI_ANSWER_MAX_TOKENS or shorten prompts",
                settings.openai_answer_max_tokens,
            )
        if choice and choice.strip():
            out = choice.strip()
            if _answer_looks_like_json_dump(out):
                logger.warning("OpenAI returned JSON-shaped answer instead of Markdown; using template fallback")
            else:
                return out
    except Exception as e:
        logger.exception(
            "OpenAI generate_answer (chat.completions) failed for person=%r: %s: %s; using template fallback",
            person_label,
            type(e).__name__,
            e,
        )

    return _template_answer(
        person_label=person_label,
        jira_user=jira_user,
        jira_issues=jira_issues,
        bb_commits=bb_commits,
        bb_prs=bb_prs,
        recent_repositories=recent_repositories,
        requested_sources=requested_sources,
        repository_scope=activity_mode == "repository",
        repository_name=activity_repository or "",
        workspace_scope=activity_mode == "workspace",
    )


def generate_answer_stream(
    settings: Settings,
    *,
    person_label: str,
    jira_user: JiraUser | None,
    jira_issues: list[JiraIssue],
    bb_commits: list[BitbucketCommit],
    bb_prs: list[BitbucketPullRequest],
    recent_repositories: list[str],
    requested_sources: list[str],
    on_token: Callable[[str], None],
    answer_for_self: bool = False,
    activity_mode: str | None = None,
    activity_repository: str | None = None,
    original_question: str | None = None,
    emphasize_single_latest_commit: bool = False,
    emphasize_repo_recency: bool = False,
) -> str:
    """Stream answer tokens as they are generated; return full final answer."""
    if emphasize_repo_recency and "bitbucket" in requested_sources:
        quick = _template_which_repo_recent_answer(
            bb_commits=bb_commits,
            bb_prs=bb_prs,
            workspace_name=activity_repository or "",
        )
        if quick:
            on_token(quick)
            return quick
    system, user_msg = _build_answer_prompt(
        person_label=person_label,
        jira_user=jira_user,
        jira_issues=jira_issues,
        bb_commits=bb_commits,
        bb_prs=bb_prs,
        recent_repositories=recent_repositories,
        requested_sources=requested_sources,
        answer_for_self=answer_for_self,
        activity_mode=activity_mode,
        activity_repository=activity_repository,
        original_question=original_question,
        emphasize_single_latest_commit=emphasize_single_latest_commit,
        emphasize_repo_recency=emphasize_repo_recency,
    )
    chunks: list[str] = []
    json_hold = False
    try:
        client = OpenAI(api_key=settings.openai_api_key)
        stream = client.chat.completions.create(
            model=settings.openai_model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user_msg}],
            temperature=0.32,
            max_tokens=settings.openai_answer_max_tokens,
            stream=True,
        )
        finish_reason: str | None = None
        for event in stream:
            ch0 = event.choices[0]
            if ch0.finish_reason:
                finish_reason = ch0.finish_reason
            delta = ch0.delta.content or ""
            if not delta:
                continue
            chunks.append(delta)
            cur = "".join(chunks)
            if json_hold:
                continue
            lead = cur.lstrip()
            if lead.startswith("{"):
                json_hold = True
                continue
            on_token(delta)
        if finish_reason == "length":
            logger.warning(
                "OpenAI stream hit max_tokens limit (max_tokens=%s); raise OPENAI_ANSWER_MAX_TOKENS if answers truncate",
                settings.openai_answer_max_tokens,
            )
        answer = "".join(chunks).strip()
        if json_hold:
            if _answer_looks_like_json_dump(answer):
                fallback = _template_answer(
                    person_label=person_label,
                    jira_user=jira_user,
                    jira_issues=jira_issues,
                    bb_commits=bb_commits,
                    bb_prs=bb_prs,
                    recent_repositories=recent_repositories,
                    requested_sources=requested_sources,
                    repository_scope=activity_mode == "repository",
                    repository_name=activity_repository or "",
                    workspace_scope=activity_mode == "workspace",
                )
                logger.warning("OpenAI stream produced JSON-shaped answer; emitting Markdown template instead")
                if fallback:
                    on_token(fallback)
                return fallback
            on_token(answer)
            return answer
        if answer:
            return answer
    except Exception as e:
        logger.exception(
            "OpenAI generate_answer_stream failed for person=%r: %s: %s; using template fallback",
            person_label,
            type(e).__name__,
            e,
        )

    fallback = _template_answer(
        person_label=person_label,
        jira_user=jira_user,
        jira_issues=jira_issues,
        bb_commits=bb_commits,
        bb_prs=bb_prs,
        recent_repositories=recent_repositories,
        requested_sources=requested_sources,
        repository_scope=activity_mode == "repository",
        repository_name=activity_repository or "",
        workspace_scope=activity_mode == "workspace",
    )
    if fallback:
        on_token(fallback)
    return fallback


def _build_answer_prompt(
    *,
    person_label: str,
    jira_user: JiraUser | None,
    jira_issues: list[JiraIssue],
    bb_commits: list[BitbucketCommit],
    bb_prs: list[BitbucketPullRequest],
    recent_repositories: list[str],
    requested_sources: list[str],
    answer_for_self: bool = False,
    activity_mode: str | None = None,
    activity_repository: str | None = None,
    original_question: str | None = None,
    emphasize_single_latest_commit: bool = False,
    emphasize_repo_recency: bool = False,
) -> tuple[str, str]:
    include_jira = "jira" in requested_sources
    include_bitbucket = "bitbucket" in requested_sources
    payload: dict[str, Any] = {
        "person": person_label,
        "answer_for_self": bool(answer_for_self),
        "requested_sources": requested_sources,
    }
    if activity_mode == "repository" and (activity_repository or "").strip():
        payload["activity"] = {"mode": "repository", "repository": (activity_repository or "").strip()}
    elif activity_mode == "workspace" and (activity_repository or "").strip():
        payload["activity"] = {"mode": "workspace", "workspace": (activity_repository or "").strip()}
    if include_jira:
        issues_shown = jira_issues[:_MAX_ISSUES_FOR_PROMPT]
        payload["jira"] = {
            "user": asdict(jira_user) if jira_user else None,
            "assigned_issues": [asdict(x) for x in issues_shown],
            "assigned_issues_shown": len(issues_shown),
            "assigned_issues_total": len(jira_issues),
        }
    if include_bitbucket:
        prs_shown = bb_prs[:_MAX_PRS_FOR_PROMPT]
        commits_shown = bb_commits[:_MAX_COMMITS_FOR_PROMPT]
        repos_shown = recent_repositories[:_MAX_REPOS_FOR_PROMPT]
        payload["bitbucket"] = {
            "pull_requests_authored": [asdict(x) for x in prs_shown],
            "pull_requests_shown": len(prs_shown),
            "pull_requests_total": len(bb_prs),
            "recent_commits": [asdict(x) for x in commits_shown],
            "recent_commits_shown": len(commits_shown),
            "recent_commits_total": len(bb_commits),
            "recent_repositories_contributed_to": repos_shown,
            "recent_repositories_shown": len(repos_shown),
            "recent_repositories_total": len(recent_repositories),
        }
    omitted: dict[str, int] = {}
    if include_jira and jira_issues:
        is_sh = len(jira_issues[:_MAX_ISSUES_FOR_PROMPT])
        omitted["more_assigned_issues_not_in_json"] = max(0, len(jira_issues) - is_sh)
    if include_bitbucket:
        if bb_prs:
            ps = len(bb_prs[:_MAX_PRS_FOR_PROMPT])
            omitted["more_pull_requests_not_in_json"] = max(0, len(bb_prs) - ps)
        if bb_commits:
            cs = len(bb_commits[:_MAX_COMMITS_FOR_PROMPT])
            omitted["more_commits_not_in_json"] = max(0, len(bb_commits) - cs)
        if recent_repositories:
            rs = len(recent_repositories[:_MAX_REPOS_FOR_PROMPT])
            omitted["more_repositories_not_in_json"] = max(0, len(recent_repositories) - rs)
    if omitted:
        payload["omitted_list_counts"] = omitted
    payload = _strip_nulls(payload)
    if activity_mode == "repository" and (activity_repository or "").strip():
        ar = (activity_repository or "").strip()
        voice = (
            "**Voice (repository):** The JSON is **repository-wide** — pull requests and commits from **all contributors** "
            f"in `{ar}` in the time window, not a single user. Write in **third person** to the "
            "**reader**: summarize what the **team** has been doing in this repo. Do not ask the reader to name a person. "
            "Use `### Bitbucket Activities` (and Jira only if Jira data is present; usually Bitbucket only here)."
        )
    elif activity_mode == "workspace" and (activity_repository or "").strip():
        w = (activity_repository or "").strip()
        voice = (
            f"**Voice (workspace):** The JSON is **workspace-wide** (`{w}`) — pull requests and/or commits may span **several "
            "repositories**; contributors are not filtered to one person. Summarize what the data shows in **third person** to the "
            "**reader**. Do not ask the reader to name a teammate. Prefer `### Bitbucket Activities`."
        )
    elif answer_for_self:
        voice = (
            "**Voice (self):** `answer_for_self` is true — the **asker** is the same person as `person`. "
            "You may use **second person** (*you* / *your*). Keep it professional; a short first line to them is fine. "
            "Do not pivot into third person as if you were writing about a stranger when describing their own work."
        )
    else:
        voice = (
            "**Voice (teammate readout):** The **reader** asked for status on the **person** in `person` (they may not "
            "be that person). Write in **third person** only: their name, *he/she/they*, *his/her/their* work. "
            "Do **not** use *you* / *your* for that assignee, do not greet the subject (no *Hi* plus their name at the "
            "start), and do not say *your Jira* as if the assignee were the reader. Open with a neutral one-liner to "
            "the **manager/reader** (e.g. *Here is a summary of …'s recent Jira and Bitbucket activity*)."
        )
    system = (
        "You are a helpful engineering manager assistant. The user message includes **Activity JSON** "
        "from Jira and/or Bitbucket — the JSON is **input only** (do not paste it back).\n\n"
        f"{voice}\n\n"
        "**Format:** `###` for **Jira Activities** and **Bitbucket Activities** when both are in scope. One "
        "Markdown line or bullet per item, with the **link on the same line** (e.g. "
        "`- APP-1: *Summary* — Status — updated — [View issue](url)`). For PRs/commit lines, one `[View PR](url)` or "
        "`[View commit](url)` on the same line as the title/message. Do not leave a line that is only a link. "
        "If only one of Jira/Bitbucket was requested, omit the other system entirely. "
        "If **both** were requested but Activity JSON lists **zero** rows for one system, **omit that `###`** section "
        "or give one honest line (*No assigned Jira issues matched*, etc.) — do not pretend that side existed.\n\n"
        "**Bullet budget (strict):** In `### Jira Activities`, use **at most 5** `-` bullets for individual issues; "
        "if more exist, add **one** short line using `omitted_list_counts` (never invent counts). "
        "In `### Bitbucket Activities`, use **at most 5** `-` bullets **total** for PRs + commits combined — **PRs first**, "
        "then commits for any remaining slots; then at most **one** italic/prose line naming up to **5** repository "
        "slugs with *+N more* if needed. Optional short intro/outro sentences are fine and do not count toward the 5 bullets.\n\n"
        "**Length:** Aim for **about 200 words or less** of prose (links and issue keys are fine). Brevity over exhaustiveness; "
        "the API also sets `max_tokens` — that is a **hard ceiling** that can cut off text if you run long, so stay well under it.\n\n"
        "**`omitted_list_counts`:** When present, it gives how many list rows were **cut** because of length limits. "
        "For each key, if the value is **0**, you **must not** add an *N more* sentence for that list (e.g. never say "
        "*0 more*). If the value is **> 0**, one short *… N more … in total* line for that list using that number. "
        "If a key is absent, do not make up a *more* line for that category.\n\n"
        "**Completeness:** Finish each section; do not stop mid-sentence, mid-list, or mid-link.\n\n"
        "**Estimates:** If Jira issues include original/remaining/spent estimates, mention them briefly.\n\n"
        "**Closing:** One short closing line if useful; avoid generic *Let me know if you need anything* filler.\n\n"
        "**Do not** return raw JSON, fenced JSON, or wrap the whole answer in `{` … `}`. Do not invent work items. "
        "Never print the literal words `null` or `None` — omit missing fields."
    )
    if emphasize_single_latest_commit and len(bb_commits) == 1 and len(bb_prs) == 0:
        system += (
            "\n\n**Latest-commit question:** Activity JSON intentionally contains **one commit** "
            "(the newest match). **First sentence**: name the **repository**, the **datetime** from payload, "
            "and **what changed** — especially if the reader asked **which repo** — then concise Markdown detail "
            "**with `[View commit](url)` still on same line**."
        )
    if emphasize_repo_recency:
        system += (
            "\n\n**Which-repo question:** The reader wants to know **which repository** has the **most recent** "
            "work. Compare commit `date` fields and PR `updated_on` / `created_on` across repositories. "
            "**First sentence:** name the winning **repo slug** and the **timestamp** of the newest item. "
            "Optionally mention 2–3 other active repos with slightly older activity. Use only JSON data."
        )
    question_block = ""
    if (original_question or "").strip():
        q = (original_question or "").strip()
        if len(q) > 600:
            q = q[:600] + "…"
        question_block = f"User question (verbatim):\n{q}\n\n"
    user_msg = question_block + "Activity JSON:\n```json\n" + json.dumps(payload, indent=2) + "\n```"
    return system, user_msg

