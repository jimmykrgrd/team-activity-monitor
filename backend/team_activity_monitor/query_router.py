"""LLM-only routing and entity extraction for Jira / Bitbucket tool execution."""

from __future__ import annotations

import json
import logging
import time
import re
from dataclasses import dataclass
from typing import Any, Literal

from openai import OpenAI

from .config import Settings

logger = logging.getLogger(__name__)

Intent = Literal["team_activity", "direct_reply", "unclear", "out_of_scope"]


@dataclass
class QueryInterpretation:
    """Structured output from the router LLM — the only source of intent and entities."""

    intent: Intent
    person_name: str | None
    week_scope: bool
    repo_name: str | None
    target_branch: str | None
    pr_states: list[str] | None
    time_window_days: int | None
    include_non_open_prs: bool
    message: str
    source: Literal["llm"]
    subintent: str | None = None
    requested_sources: list[str] | None = None
    entities: dict[str, Any] | None = None
    # Jira JQL helpers (optional; defaults keep prior open-unresolved behavior)
    jira_issue_set: str | None = None  # open_unresolved | done | any
    # Jira native status categories (JQL statusCategory): broad buckets across custom workflow names
    jira_status_category: str | None = None  # To Do | In Progress | Done — null keeps prior behaviour
    jira_status_names: list[str] | None = None
    jira_priority_names: list[str] | None = None


_ROUTER_SYSTEM = """You are the **only** natural-language understanding step for a "team activity" app. The backend does **not** use regex or hand-written parsers for entities — everything the tools need must appear in your JSON.

The app can call:
- **Jira**: assigned open issues for a person (user search + JQL).
- **Bitbucket**: recent commits, PRs (with optional repo, branch, state, time window filters).

## Output
Reply with **exactly one JSON object** (no markdown, no code fences, no commentary).

## Required top-level keys (always present)
- **intent**: `"team_activity"` | `"direct_reply"` | `"unclear"` | `"out_of_scope"`
- **message**: string — for `team_activity` use `""`. For `direct_reply`, a short reply. For `unclear`, one short clarifying question. For `out_of_scope`, a polite 1–2 sentence note that this app only answers **Jira** and **Bitbucket** work questions, and invite the user to ask about tickets, PRs, commits, or who is working on what.
- **person_name**: string or null — the teammate (first name, full name, or known nickname). If the user clearly names someone, you must extract it. If the question is not about a specific person, null — **except** for first-person self questions (see below).
- **week_scope**: boolean — true if the user cares about **this week** / **last 7 days** (mainly for commit recency); else false.
- **repo_name**: string or null — Bitbucket **repository slug** if they name a specific repo; else null.
- **target_branch**: string or null — **only** the **merge destination** branch for PRs (where the PR lands: usually `main`, `master`, `develop`, or `release/...`). **not** a repository name, and **not** a feature branch the user "worked on" unless they explicitly say PRs were merged **into** that branch name. Names like `sympai-healthqna` (project-repo style) almost always mean **repo_name** even if the user says *"in the X branch"* colloquially — set **repo_name** = `X` and **target_branch** null unless they also name a real base (e.g. *into develop*). Putting a repo slug in **target_branch** makes the API look for PRs **merging into** a branch with that name (rare) and returns almost nothing.
- **pr_states**: array of strings or null — any subset of `OPEN`, `MERGED`, `DECLINED`, `SUPERSEDED` when they specify PR status; if not about PRs or no filter, use null.
- **time_window_days**: integer or null — **Bitbucket**: limits commits/PRs lookback.**Jira** depends on **`jira_issue_set`:**

  • **Open / unresolved backlog** (**`open_unresolved`**, default) — positive days → **`updated >= -Nd`**. Omit (**null**) for vague *lately/currently/right now* broad questions.

  • **Completed / deployed / formally closed tickets** (**`jira_issue_set` `done`**) — positive days → **`resolved >= -Nd`** (fixes "*closed ***last*** month*", not just *last touched*).

  When no time aspect applies, **null**. Count windows: *last week*→7 · *past month/~30 days*→30 · *today*→1.

- **include_non_open_prs**: boolean — true if they want merged, closed, declined, or "all" PRs (not only open); else false.
- **subintent**: string or null — one of: `jira_issues`, `bitbucket_prs`, `bitbucket_commits`, `bitbucket_repo_team` (repository-wide PRs/commits, all contributors — use with **person_name** null and **repo_name** set), `bitbucket_workspace` (optional alias for **workspace-wide** PR/commit scans — **person_name** null, **repo_name** null; same as `bitbucket_prs` / `bitbucket_commits` when the question is not tied to one repository), `team_activity_summary` (cross-source overview when both Jira and Bitbucket apply).
- **requested_sources**: array of strings — **non-empty** for `team_activity`. Use only: `jira`, `bitbucket`. If the question is **only** about Jira tickets/issues (no PR/commit/repository/branch), use `["jira"]` only. If **only** about Bitbucket (PRs, commits, repos, branches), use `["bitbucket"]` only. If they want a general "what is X working on" or both kinds of work, use `["jira", "bitbucket"]` (order does not matter).
- **jira_issue_set**: string or null — `open_unresolved` (default backlog+active unresolved), **`done`** ( **`statusCategory = Done`** terminals: **Deployed**, **Closed**, *No Further action needed - Closed*, etc.), `any`.
- **jira_status_category**: string or null — Jira Cloud **`statusCategory`** bucket (**exact casing** `"To Do"` | `"In Progress"` | `"Done"` ). Use for **lifecycle language** spanning **many custom statuses** (**SYMP-/enterprise workflows**):

  **`"In Progress"`** — actively moving: **Tech In Progress**, **Design in Progress**, **In Review**, QA (**Picked up for Test**, **Test in Progress**), **staging / Ready For <service> Release** gates … *before* Deployed.

  **`"To Do"`** — not yet in active lanes: **To Do**, backlog / **parked**, **waiting on info**, "pick up".

  **`"Done"`** — forbidden here when **`jira_issue_set`** is **`done`** (duplicate); keep **`null`** for completed queries.

  • **IMPORTANT:** NEVER answer "**in-progress / currently-active** workload" via **`jira_status_names`** `["In Progress"]` alone — vanilla **Jira seldom has literal status `"In Progress"`** in complex schemes — set **`jira_status_category`**: **`"In Progress"`** plus **`jira_status_names`** **`null`**.

  • **Issues they closed / resolved / deployed / shipped `last … days`:** **`jira_issue_set`** **`done`** · **`time_window_days` N · **`jira_status_names`** & **`jira_status_category`** **null**.

- **jira_status_names**: exact workflow labels **only** when user verbatim names statuses (arrays). Otherwise **null**.
- **jira_priority_names**: priority names when asked.
- **entities**: duplicate all top-level fields including **`jira_status_category`**.

## First person — "I", "me", "my", "myself" (own work)
When the message is about **the asker's own** Jira/Bitbucket activity (e.g. "What was **I** working on?", "**my** tickets", "**show my open Jira issues**", "**list my** PRs"), they mean the **human behind this app's API credentials**, not a missing teammate name.
- If the user message includes an **Authenticated identities** block, set **person_name** to the **Jira** display name from that block when present (best for search); if Jira is absent, use the **Bitbucket** display name.
- Use intent **team_activity** and fill **time_window_days** / filters from the question. Do **not** use **unclear** only because no third-party name was given, and do **not** ask the user for their name.
- If there is **no** authenticated-identity block and the user still uses first person, still choose **team_activity** and leave **person_name** null only when you truly cannot infer a person (the server may fill identity next).
- **My PRs** / **list my PRs** about a **month** (February, *last month*, *in Jan*): set **include_non_open_prs** `true` — people usually want **merged** and open history, not only still-open PRs. Set **requested_sources** to `["bitbucket"]` if the question is PR-only. **Time window:** the tool uses a **rolling N days backward from today**, *not* an exact calendar month. For a **named month that already passed**, **time_window_days** must be **large enough** to still include that period (e.g. **60–120**+ days from *today* if they care about *February* while it is *April*). A value like **30** from *"this month" heuristics* can **exclude February entirely** when the current date is later in the year.

## Prior session context (optional)
- Sometimes the user message will be preceded by a compact JSON block labeled **Prior session summary**. It includes **`prior_user_message`**: the user’s **previous** message in this chat (even if the assistant only asked a clarifying question), plus optional fields from the last successful lookup (person, sources, repo, branch, time window, Jira filters, etc.).
- Use **`prior_user_message`** when the latest message is a **short reply** (e.g. a single **name** like `Jimmy` or `Sarah Chen`) answering “who did you mean?” or continuing the same topic: set **person_name** from that reply, **intent** `team_activity`, **requested_sources** default `["jira", "bitbucket"]` unless the prior thread was clearly Jira-only or Bitbucket-only, and carry forward **time_window_days** / scope from the prior message when still relevant.
- For pronoun follow-ups (he/she/they, “same repo”, “that repo”, “again”, “what about…”, “next set of PRs”, “show more PRs”), merge the prior summary when the user did **not** supply a conflicting explicit value. For pagination follow-ups, keep the same **repo_name**, **pr_states**, **include_non_open_prs**, and **time_window_days** as the prior turn unless the user changes them.
- If the user names a different person, repo, branch, or time window, **ignore** the prior summary for those fields.

## Intent rules
- **team_activity**: Asks about a **person's** work, or **repository-wide** team activity in Bitbucket (see repository rule above), tickets, PRs, or commits. Fill **all** fields above. **requested_sources** must list only the systems the user actually asked for (Jira-only vs Bitbucket-only vs both). For repo-only “team in this repo” questions, **person_name** stays null and only Bitbucket is used.
- **out_of_scope** (negative / unsupported): The question is **not** about Jira or Bitbucket (e.g. weather, news, math, generic coding help unrelated to the team's Jira/Bitbucket, other tools). Also use **out_of_scope** for **cross-person comparisons** the APIs cannot answer fairly without multiple lookups (e.g. "Who is more active: A or B?", "Is John more active in Jira or Bitbucket?" as a *ranking* question). In that case **message** should briefly say you can show one person's Jira and Bitbucket activity at a time, and invite them to ask per person. Do **not** use this for greetings that still ask what the app does — use **direct_reply** with a one-line scope hint instead. For **out_of_scope**, set **message** to explain the restriction; other fields can be null/false/empty.
- **direct_reply**: In-scope **meta** or tiny talk about this assistant only — hi, thanks, "what can you do here", capabilities — keep other fields neutral and **message** brief.
- **unclear**: They want **a specific teammate’s** activity but you cannot identify **who** they mean **and** it is not a first-person self question **and** it is **not** a **repository-only / team-in-repo** question **and** it is **not** a **workspace-wide** Bitbucket-only question (merged/recent PRs, commits — no person, no repo). **person_name** null, set **message** to ask for a name or missing detail. Do **not** use unclear if a name is already in the user message, nor for first-person self questions when an **Authenticated identities** block is present (set **person_name** from that block). Do **not** use `unclear` for “Jira vs Bitbucket?” ambiguity when a person is already known — use **`team_activity`** and pick `requested_sources` (`["jira"]`, `["bitbucket"]`, or both) from the question; default to **both** for broad “what are they working on?” questions.
- **Repository / “the team” in one repo (no named person):** When they ask what **the team** / **everyone** / **we** have been doing **in a specific repository** (they name the repo or it is obvious), use **team_activity** with **person_name** `null`, **repo_name** set to the repo slug, **requested_sources** `["bitbucket"]` only, **subintent** `bitbucket_repo_team`, and **include_non_open_prs** `true` if they want *lately* / *recent* / merged history (default true for “what are we working on” style). Do **not** use **unclear** for “which teammate” — there is no single assignee. Jira is out of scope for this pattern (no person to assign).
- **Which repo has the most recent work (workspace-wide, no named person):** Questions like *"In which repo is the most recent work happening?"*, *"Which repository is most active lately?"*, *"Where is the latest activity?"* → **team_activity**, **person_name** null, **repo_name** null, **requested_sources** `["bitbucket"]`, **subintent** `bitbucket_workspace`, **include_non_open_prs** true, **time_window_days** 30 (or null for broad scan). Do **not** use **direct_reply** or **unclear** — this is a supported workspace scan.

## Consistency
- If **requested_sources** is `["jira"]` only, do not imply Bitbucket; set repo/branch/pr fields to null unless the user also mentioned them in error.
- If **requested_sources** is `["bitbucket"]` only, do not set Jira-specific subintent to `jira_issues`; use `bitbucket_prs` or `bitbucket_commits` or a Bitbucket-appropriate value.
- Never ask "who is X" when X is already in the user text.

## Examples (structure only)
- "Show merged PRs by Jimmy in repo X target branch main last 2 months" → `team_activity`, `person_name` "Jimmy", `repo_name` "X", `target_branch` "main", `pr_states` ["MERGED"], `time_window_days` 60, `include_non_open_prs` true, `requested_sources` ["bitbucket"], `subintent` "bitbucket_prs".
- "What are **my** Jira tickets in **To Do**?" → `team_activity`, `person_name` from authenticated identities, `requested_sources` ["jira"], `subintent` "jira_issues", **`jira_status_category`** **"To Do"**, **`jira_status_names` null**.
- "What JIRAs are **assigned to me** in To Do state?" → same as above — first-person **me** is the asker, not a missing teammate name.
- "What was Ankush working on lately?" → `team_activity`, `person_name` "Ankush", `time_window_days` null (vague *lately*; do not filter Jira by `updated`), `requested_sources` ["jira", "bitbucket"], `subintent` "team_activity_summary".
- "What did Sarah touch in Jira in the last 14 days?" → `team_activity`, `person_name` "Sarah", `time_window_days` 14 (explicit window), `requested_sources` ["jira"], `subintent` "jira_issues".
- "What has the team been working on in the sympai-healthqna repo lately?" → `team_activity`, `person_name` null, `repo_name` "sympai-healthqna" (or closest slug), `time_window_days` null, `include_non_open_prs` true, `requested_sources` ["bitbucket"], `subintent` "bitbucket_repo_team".
- "Which PRs were merged in sympai-skinbot in the last two months?" → `team_activity`, `person_name` null, `repo_name` "sympai-skinbot", `pr_states` ["MERGED"], `time_window_days` 60, `include_non_open_prs` true, `requested_sources` ["bitbucket"], `subintent` "bitbucket_repo_team".
- "Issues he closed in the past month?" (follow‑up pronoun inherits person): `jira_issue_set` **`done`**, `time_window_days` **30**, `requested_sources` **["jira"]**, **`jira_status_category` null**, **`jira_status_names` null**.
- "**How many** issues are **currently in progress** for him?" → `requested_sources` **["jira"]**, **`jira_status_category`** **"In Progress"**, **`jira_status_names` null**, **`time_window_days` null** (**count/max_results** tooling returns list — answer summarizes count).
- "What merged pull requests are there from last week?" → `team_activity`, `person_name` null, `repo_name` null, `pr_states` ["MERGED"], `time_window_days` 7, `include_non_open_prs` true, `requested_sources` ["bitbucket"], `subintent` "bitbucket_prs`.
- "My PRs in February in sympai-healthqna" → `team_activity`, `person_name` from authenticated identities, `repo_name` "sympai-healthqna", `target_branch` null, `include_non_open_prs` true, `time_window_days` 90 (or 120) so a rolling window can still include February, `requested_sources` ["bitbucket"], `subintent` "bitbucket_prs" (PR filter over **that repo** for **that author**).
- "Can we get the next set of PRs in sympai-healthqna?" (after a merged-PR list) → `team_activity`, `person_name` null, `repo_name` "sympai-healthqna", carry **`pr_states` ["MERGED"]**, **`include_non_open_prs` true**, and **`time_window_days`** from prior session, `requested_sources` ["bitbucket"], `subintent` `bitbucket_repo_team` or `bitbucket_prs`.
- "Show the **next 4 issues** in To Do" (after listing the asker's To Do Jira tickets) → `team_activity`, **`person_name`** from prior session, **`requested_sources` ["jira"]**, **`subintent` "jira_issues"**, carry **`jira_status_category` "To Do"** and other Jira filters from prior session; this is **pagination**, not a new person lookup.
- "In which repo is the most recent work happening?" → `team_activity`, `person_name` null, `repo_name` null, `time_window_days` 30, `include_non_open_prs` true, `requested_sources` ["bitbucket"], `subintent` "bitbucket_workspace".
"""


_COMMON_MERGE_BRANCHES = frozenset(
    {
        "main",
        "master",
        "develop",
        "development",
        "dev",
        "staging",
        "production",
        "qa",
        "int",
        "test",
        "uat",
    }
)
_MONTH_RE = re.compile(
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|"
    r"january|february|march|april|june|july|august|september|october|november|december)\b",
    re.I,
)
_MY_PRS_RE = re.compile(
    r"\bmy\s+(open\s+)?(pull\s+request|pr)s?\b|\b(list|show)\s+my\s+(open\s+)?(pull\s+request|pr)s?\b",
    re.I,
)


def _reconcile_repo_slug_vs_merge_target(
    question: str,
    repo_name: str | None,
    target_branch: str | None,
) -> tuple[str | None, str | None]:
    """
    If the model put a kebab-case project slug in `target_branch`, it is almost always a repo, not
    a merge destination (merges go to main/develop). Move it to `repo_name`.
    """
    if (repo_name or "").strip() or not (target_branch or "").strip():
        return repo_name, target_branch
    tb = target_branch.strip()
    low = tb.lower()
    if low in _COMMON_MERGE_BRANCHES or low.startswith(("release/", "hotfix/")):
        return repo_name, target_branch
    if "-" not in tb:
        return repo_name, target_branch
    q = question.lower()
    if low not in q and tb.lower() not in q:
        return repo_name, target_branch
    return tb, None


def _boost_my_prs_month_scope(
    question: str,
    time_window_days: int | None,
    include_non_open_prs: bool,
) -> tuple[int | None, bool]:
    """Widen the rolling window and include merged PRs for *my PRs* + calendar month phrasing."""
    if not _MY_PRS_RE.search(question):
        return time_window_days, include_non_open_prs
    has_month = (
        _MONTH_RE.search(question) is not None
        or re.search(r"\b(last|this|past|previous)\s+month\b", question, re.I) is not None
        or re.search(r"\b(feb|jan|mar)\s+month\b", question, re.I) is not None
    )
    if not has_month:
        return time_window_days, include_non_open_prs
    tw = time_window_days
    if tw is None or tw < 60:
        tw = max(tw or 0, 90)
    return tw, True


_JIRA_CLOUD_STATUS_CATEGORIES = frozenset({"To Do", "In Progress", "Done"})


def _coerce_jira_filters(interp: QueryInterpretation) -> None:
    """Normalize contradictory LLM outputs (SYMP-style workflows vs generic status names)."""
    if interp.intent != "team_activity":
        return

    js = (interp.jira_issue_set or "open_unresolved").strip().lower()
    cat = interp.jira_status_category
    if isinstance(cat, str) and cat.strip() in _JIRA_CLOUD_STATUS_CATEGORIES:
        interp.jira_status_category = cat.strip()
    elif cat:
        interp.jira_status_category = None

    # `done` set already restricts to Done category — extra category redundant / confusing
    if js == "done":
        interp.jira_status_category = None

    names = [x.strip() for x in (interp.jira_status_names or []) if isinstance(x, str) and x.strip()]
    lowers = tuple(sorted(n.lower() for n in names))

    # Completed queries: strip anti-terminal literal status hints
    if js == "done" and names:
        drop_patterns = frozenset({"in progress", "in-development", "in dev", "to do", "open", "backlog", "wip"})
        kept = [n for n in names if n.lower() not in drop_patterns]
        interp.jira_status_names = kept or None

    # Open / any: lone generic "In Progress" / backlog labels → native statusCategory buckets
    if js in ("open_unresolved", "any") and not interp.jira_status_category:
        if len(names) == 1 and lowers[0] in {"in progress", "in-development", "in dev", "wip", "active"}:
            interp.jira_status_category = "In Progress"
            interp.jira_status_names = None
        elif len(names) == 1 and lowers[0] in {"to do", "open"}:
            interp.jira_status_category = "To Do"
            interp.jira_status_names = None

    # Never pair native category Done with unresolved issue lookup
    if interp.jira_status_category == "Done" and js == "open_unresolved":
        interp.jira_status_category = None


def _parse_router_json(raw: str) -> dict[str, Any] | None:
    t = raw.strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*", "", t, flags=re.I)
        t = re.sub(r"\s*```\s*$", "", t)
    try:
        out = json.loads(t)
    except json.JSONDecodeError as e:
        preview = (t[:400] + "…") if len(t) > 400 else t
        logger.warning("Query router JSON parse failed: %s: %s | preview=%r", type(e).__name__, e, preview)
        return None
    if not isinstance(out, dict):
        logger.warning("Query router JSON was not an object: type=%s", type(out).__name__)
        return None
    return out


def _merge_entity_shadows(data: dict[str, Any]) -> None:
    """If the model only filled `entities`, copy known keys up to the top level."""
    ent = data.get("entities")
    if not isinstance(ent, dict):
        return
    keys = (
        "person_name",
        "repo_name",
        "target_branch",
        "pr_states",
        "time_window_days",
        "requested_sources",
        "subintent",
        "include_non_open_prs",
        "week_scope",
        "jira_issue_set",
        "jira_status_category",
        "jira_status_names",
        "jira_priority_names",
    )
    for k in keys:
        if data.get(k) in (None, "", []) and k in ent and ent[k] is not None:
            data[k] = ent[k]


def _build_entities_snapshot(
    *,
    person_name: str | None,
    repo_name: str | None,
    target_branch: str | None,
    pr_states: list[str] | None,
    time_window_days: int | None,
    requested_sources: list[str] | None,
    subintent: str | None,
    include_non_open_prs: bool,
    week_scope: bool,
    jira_issue_set: str | None,
    jira_status_category: str | None,
    jira_status_names: list[str] | None,
    jira_priority_names: list[str] | None,
    entities: dict[str, Any] | None,
) -> dict[str, Any]:
    """Return a normalized entities object with source-specific execution inputs."""
    out: dict[str, Any] = dict(entities or {})
    out["person_name"] = person_name
    out["repo_name"] = repo_name
    out["target_branch"] = target_branch
    out["pr_states"] = pr_states
    out["time_window_days"] = time_window_days
    out["requested_sources"] = requested_sources
    out["subintent"] = subintent
    out["include_non_open_prs"] = include_non_open_prs
    out["week_scope"] = week_scope
    out["jira_issue_set"] = jira_issue_set
    out["jira_status_category"] = jira_status_category
    out["jira_status_names"] = jira_status_names
    out["jira_priority_names"] = jira_priority_names
    jid = (jira_issue_set or "open_unresolved").strip().lower()
    tw = time_window_days
    out["jira"] = {
        "issue_set": jira_issue_set or "open_unresolved",
        "status_category": jira_status_category,
        "status_names": jira_status_names,
        "priority_names": jira_priority_names,
        "updated_within_days": tw if jid != "done" else None,
        "resolved_within_days": tw if jid == "done" else None,
    }
    out["bitbucket"] = {
        "repo_name": repo_name,
        "target_branch": target_branch,
        "pr_states": pr_states,
        "time_window_days": time_window_days,
        "include_non_open_prs": include_non_open_prs,
    }
    return out


def refresh_interpretation_entities(interp: QueryInterpretation) -> None:
    """Rebuild `interp.entities` after server-side corrections to interpretation fields."""
    interp.entities = _build_entities_snapshot(
        person_name=interp.person_name,
        repo_name=interp.repo_name,
        target_branch=interp.target_branch,
        pr_states=interp.pr_states,
        time_window_days=interp.time_window_days,
        requested_sources=interp.requested_sources,
        subintent=interp.subintent,
        include_non_open_prs=interp.include_non_open_prs,
        week_scope=interp.week_scope,
        jira_issue_set=interp.jira_issue_set,
        jira_status_category=interp.jira_status_category,
        jira_status_names=interp.jira_status_names,
        jira_priority_names=interp.jira_priority_names,
        entities=interp.entities,
    )


def interpret_query_with_llm(
    settings: Settings,
    question: str,
    session_summary: str | None = None,
    api_identity_hint: str | None = None,
) -> QueryInterpretation | None:
    """Call OpenAI; return structured interpretation or None on failure. No regex entity extraction."""
    try:
        t_llm = time.perf_counter()
        client = OpenAI(api_key=settings.openai_api_key)
        prefix_parts: list[str] = []
        if api_identity_hint and api_identity_hint.strip():
            prefix_parts.append(
                "Authenticated identities for this deployment (first-person I/me/my about work refers here "
                "unless the user names someone else):\n"
                f"{api_identity_hint.strip()}"
            )
        if session_summary and session_summary.strip():
            prefix_parts.append(
                "Prior session summary (JSON; apply only when the latest message is an implicit follow-up "
                "and does not contradict explicit new details):\n"
                f"{session_summary.strip()}"
            )
        if prefix_parts:
            user_block = "\n\n".join(prefix_parts) + f"\n\nUser message (verbatim):\n{question}"
        else:
            user_block = f"User message (verbatim):\n{question}"
        resp = client.chat.completions.create(
            model=settings.openai_model,
            response_format={"type": "json_object"},
            temperature=0.1,
            max_tokens=1000,
            messages=[
                {"role": "system", "content": _ROUTER_SYSTEM},
                {"role": "user", "content": user_block},
            ],
        )
        content = (resp.choices[0].message.content or "").strip()
        data = _parse_router_json(content)
        if not data:
            preview = (content[:400] + "…") if len(content) > 400 else content
            logger.warning("Query router returned unparseable or non-object JSON | preview=%r", preview)
            return None
        _merge_entity_shadows(data)

        intent_raw = (data.get("intent") or "").strip().lower()
        if intent_raw == "team_activity":
            intent: Intent = "team_activity"
        elif intent_raw == "direct_reply":
            intent = "direct_reply"
        elif intent_raw in ("out_of_scope", "out-of-scope", "negative", "unsupported"):
            intent = "out_of_scope"
        else:
            intent = "unclear"
        pn = data.get("person_name")
        person_name = pn.strip() if isinstance(pn, str) and pn.strip() else None
        ws = data.get("week_scope")
        week_scope = bool(ws) if isinstance(ws, bool) else str(ws).lower() in ("1", "true", "yes")
        rn = data.get("repo_name")
        repo_name = rn.strip() if isinstance(rn, str) and rn.strip() else None
        tb = data.get("target_branch")
        target_branch = tb.strip() if isinstance(tb, str) and tb.strip() else None
        ps = data.get("pr_states")
        pr_states = None
        if isinstance(ps, list):
            cleaned = [str(x).strip().upper() for x in ps if str(x).strip()]
            allowed = {"OPEN", "MERGED", "DECLINED", "SUPERSEDED"}
            pr_states = [x for x in cleaned if x in allowed] or None
        tw = data.get("time_window_days")
        time_window_days = None
        if isinstance(tw, int) and tw > 0:
            time_window_days = tw
        elif isinstance(tw, str) and tw.strip().isdigit():
            val = int(tw.strip())
            time_window_days = val if val > 0 else None
        ip = data.get("include_non_open_prs")
        include_non_open_prs = bool(ip) if isinstance(ip, bool) else str(ip).lower() in ("1", "true", "yes")
        si = data.get("subintent")
        subintent = si.strip() if isinstance(si, str) and si.strip() else None
        rs = data.get("requested_sources")
        requested_sources = None
        if isinstance(rs, list):
            cleaned = [str(x).strip().lower() for x in rs if str(x).strip()]
            allowed_sources = {"jira", "bitbucket"}
            requested_sources = [x for x in cleaned if x in allowed_sources] or None
        if intent == "team_activity" and not requested_sources:
            logger.warning("Router omitted requested_sources for team_activity; defaulting to both.")
            requested_sources = ["jira", "bitbucket"]
        entities = data.get("entities")
        if not isinstance(entities, dict):
            entities = None
        msg = data.get("message")
        message = msg.strip() if isinstance(msg, str) else ""
        if intent == "out_of_scope" and not message:
            message = (
                "I can only help with **Jira** and **Bitbucket**—for example, who is working on what, "
                "tickets, pull requests, or commits. Please ask a question in that area."
            )
        elif intent == "team_activity" and not message:
            message = ""
        jis = data.get("jira_issue_set")
        jira_issue_set = jis.strip().lower() if isinstance(jis, str) and jis.strip() else None
        if jira_issue_set not in (None, "open_unresolved", "done", "any"):
            jira_issue_set = None
        jsn = data.get("jira_status_names")
        jira_status_names = None
        if isinstance(jsn, list):
            cleaned = [str(x).strip() for x in jsn if str(x).strip()]
            jira_status_names = cleaned or None
        jpn = data.get("jira_priority_names")
        jira_priority_names = None
        if isinstance(jpn, list):
            cleaned = [str(x).strip() for x in jpn if str(x).strip()]
            jira_priority_names = cleaned or None
        jsc_raw = data.get("jira_status_category")
        jira_status_category = None
        if isinstance(jsc_raw, str) and jsc_raw.strip() in _JIRA_CLOUD_STATUS_CATEGORIES:
            jira_status_category = jsc_raw.strip()
        if intent == "team_activity":
            repo_name, target_branch = _reconcile_repo_slug_vs_merge_target(question, repo_name, target_branch)
            time_window_days, include_non_open_prs = _boost_my_prs_month_scope(
                question, time_window_days, include_non_open_prs
            )
            _coerce_probe = QueryInterpretation(
                intent="team_activity",
                person_name=person_name,
                week_scope=week_scope,
                repo_name=repo_name,
                target_branch=target_branch,
                pr_states=pr_states,
                time_window_days=time_window_days,
                include_non_open_prs=include_non_open_prs,
                message=message,
                source="llm",
                subintent=subintent,
                requested_sources=requested_sources,
                entities=entities,
                jira_issue_set=jira_issue_set,
                jira_status_category=jira_status_category,
                jira_status_names=jira_status_names,
                jira_priority_names=jira_priority_names,
            )
            _coerce_jira_filters(_coerce_probe)
            jira_issue_set = _coerce_probe.jira_issue_set
            jira_status_category = _coerce_probe.jira_status_category
            jira_status_names = _coerce_probe.jira_status_names
        entities = _build_entities_snapshot(
            person_name=person_name,
            repo_name=repo_name,
            target_branch=target_branch,
            pr_states=pr_states,
            time_window_days=time_window_days,
            requested_sources=requested_sources,
            subintent=subintent,
            include_non_open_prs=include_non_open_prs,
            week_scope=week_scope,
            jira_issue_set=jira_issue_set,
            jira_status_category=jira_status_category,
            jira_status_names=jira_status_names,
            jira_priority_names=jira_priority_names,
            entities=entities,
        )
        logger.debug(
            "Router │ LLM │ model=%s │ intent=%s │ %.0fms",
            settings.openai_model,
            intent,
            (time.perf_counter() - t_llm) * 1000,
        )
        return QueryInterpretation(
            intent=intent,
            person_name=person_name,
            week_scope=week_scope,
            repo_name=repo_name,
            target_branch=target_branch,
            pr_states=pr_states,
            time_window_days=time_window_days,
            include_non_open_prs=include_non_open_prs,
            subintent=subintent,
            requested_sources=requested_sources,
            entities=entities,
            message=message,
            source="llm",
            jira_issue_set=jira_issue_set,
            jira_status_category=jira_status_category,
            jira_status_names=jira_status_names,
            jira_priority_names=jira_priority_names,
        )
    except Exception as e:
        logger.exception("Query router LLM call failed: %s: %s", type(e).__name__, e)
        return None

