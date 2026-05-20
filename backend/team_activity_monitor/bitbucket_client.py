"""Bitbucket Cloud REST API 2.0 — https://api.bitbucket.org/2.0 (current platform API)."""

from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote, urlencode

import requests

from .config import Settings

logger = logging.getLogger(__name__)


def _path_segment(segment: str) -> str:
    """Percent-encode workspace or repo slug for URL path (Bitbucket allows - _ . in slugs)."""
    return quote(str(segment).strip(), safe="-_.~")


# Common misspellings → canonical Bitbucket slugs in workspace apollo247
_KNOWN_REPO_ALIASES = {
    "symapi-skinbot": "sympai-skinbot",
    "sympai-heathqna": "sympai-healthqna",
}


def _canonical_repo_hint(repo_hint: str) -> str:
    raw = (repo_hint or "").strip()
    if not raw:
        return raw
    return _KNOWN_REPO_ALIASES.get(raw.lower(), raw)


@dataclass
class BitbucketMember:
    uuid: str | None
    display_name: str
    nickname: str | None
    account_id: str | None


@dataclass
class BitbucketCommit:
    repo: str
    message: str
    date: str
    hash: str
    html_url: str


@dataclass
class BitbucketPullRequest:
    repo: str
    title: str
    state: str
    created_on: str
    updated_on: str
    html_url: str


class BitbucketClient:
    """Uses only `https://api.bitbucket.org/2.0/...` (not legacy bitbucket.org/api)."""

    BITBUCKET_API = "https://api.bitbucket.org/2.0"

    def __init__(self, settings: Settings) -> None:
        self._workspace = settings.bitbucket_workspace.strip()
        self._workspace_path = _path_segment(self._workspace)
        self._max_repos_scan = settings.bitbucket_max_repos_scan
        self._commits_per_repo = settings.bitbucket_commits_per_repo
        self._max_pages = settings.bitbucket_pagination_max_pages
        self._session = requests.Session()
        self._session.headers.update(
            {
                "Accept": "application/json",
                "User-Agent": "TeamActivityMonitor/1.0 (+https://github.com) Python-requests",
            }
        )
        self._session.auth = (settings.bitbucket_email, settings.bitbucket_api_token)

    def _session_get(self, url: str) -> requests.Response:
        """GET with retries for transient network failures (Bitbucket can be slow)."""
        timeout: tuple[float, float] = (10.0, 60.0)
        backoff_s = (1.0, 3.0, 8.0)
        last: Exception | None = None
        for attempt in range(len(backoff_s) + 1):
            if attempt:
                time.sleep(backoff_s[attempt - 1] + random.uniform(0, 0.35))
            try:
                return self._session.get(url, timeout=timeout)
            except (requests.Timeout, requests.ConnectionError) as e:
                last = e
                if attempt < len(backoff_s):
                    logger.warning(
                        "Bitbucket GET %s (attempt %s/%s), retrying: %s",
                        type(e).__name__,
                        attempt + 1,
                        len(backoff_s) + 1,
                        e,
                    )
        assert last is not None
        raise last

    @staticmethod
    def _auth_error_detail() -> str:
        return (
            "Check BITBUCKET_EMAIL and BITBUCKET_API_TOKEN (HTTP Basic to api.bitbucket.org). "
            "The token needs Bitbucket scopes (e.g. read:repository:bitbucket, read:pullrequest:bitbucket, "
            "read:workspace:bitbucket for workspace members)."
        )

    def _url(self, path: str, params: dict[str, Any] | None = None) -> str:
        if path.startswith("http"):
            base = path
        else:
            base = f"{self.BITBUCKET_API}{path}"
        if params:
            q = urlencode(params, doseq=True)
            return f"{base}?{q}" if q else base
        return base

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = self._url(path, params)
        r = self._session_get(url)
        if r.status_code == 401:
            raise PermissionError("Bitbucket authentication failed. " + self._auth_error_detail())
        if r.status_code == 403:
            raise PermissionError(
                "Bitbucket returned HTTP 403 (forbidden). Token may lack required scopes or "
                "you may not have access to this resource."
            )
        if r.status_code == 429:
            raise RuntimeError(
                "Bitbucket API rate limit exceeded or temporarily unavailable (HTTP 429). Try again shortly."
            )
        r.raise_for_status()
        if not (r.content and r.content.strip()):
            logger.warning("Bitbucket empty response body for GET %s (status=%s)", path, r.status_code)
            return {}
        try:
            return r.json()
        except ValueError as e:
            logger.warning(
                "Bitbucket response was not JSON for GET %s: %s | preview=%r",
                path,
                e,
                (r.text or "")[:300],
            )
            raise

    def _paginate_values(self, first_path: str, first_params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        url: str | None = self._url(first_path, first_params)
        pages = 0
        while url and pages < self._max_pages:
            r = self._session_get(url)
            if r.status_code == 401:
                raise PermissionError("Bitbucket authentication failed. " + self._auth_error_detail())
            if r.status_code == 403:
                raise PermissionError(
                    "Bitbucket returned HTTP 403 (forbidden). Check API token scopes and workspace access."
                )
            if r.status_code == 429:
                raise RuntimeError(
                    "Bitbucket API rate limit exceeded or temporarily unavailable (HTTP 429). Try again shortly."
                )
            r.raise_for_status()
            try:
                data = r.json() if r.content else {}
            except ValueError as e:
                logger.warning(
                    "Bitbucket pagination page not JSON (url=%r): %s | preview=%r",
                    url,
                    e,
                    (r.text or "")[:300],
                )
                break
            items.extend(data.get("values") or [])
            url = data.get("next")
            pages += 1
        return items

    def list_workspace_members(self) -> list[BitbucketMember]:
        path = f"/workspaces/{self._workspace_path}/members"
        raw = self._paginate_values(path, first_params={"pagelen": 100})
        if not raw:
            logger.warning(
                "Bitbucket workspace members list is empty for workspace=%r "
                "(check BITBUCKET_WORKSPACE and token scope read:workspace:bitbucket).",
                self._workspace,
            )
        out: list[BitbucketMember] = []
        for row in raw:
            u = row.get("user") or {}
            uuid = u.get("uuid")
            account_id = u.get("account_id")
            if not uuid and not account_id:
                continue
            out.append(
                BitbucketMember(
                    uuid=uuid,
                    display_name=u.get("display_name") or u.get("nickname") or account_id or uuid or "?",
                    nickname=u.get("nickname"),
                    account_id=account_id,
                )
            )
        return out

    def pick_best_member(self, name_hint: str) -> tuple[BitbucketMember | None, str | None]:
        """Match workspace member by name; returns (member, ambiguity_note)."""
        raw = name_hint.strip()
        if not raw:
            return None, None
        hint = raw.lower()
        members = self.list_workspace_members()
        if not members:
            return None, None
        for m in members:
            if m.display_name.lower() == hint:
                return m, None
        candidates: list[BitbucketMember] = []
        for m in members:
            dn = m.display_name.lower()
            nn = (m.nickname or "").lower()
            if hint in dn or (nn and hint in nn):
                candidates.append(m)
        if len(candidates) == 1:
            return candidates[0], None
        if len(candidates) > 1:
            chosen = candidates[0]
            names = "; ".join(m.display_name for m in candidates[:6])
            if len(candidates) > 6:
                names += f"; …(+{len(candidates) - 6} more)"
            note = (
                f'Several workspace members matched "{raw}" ({names}). Showing **{chosen.display_name}**—'
                "use a fuller name if that is not who you meant."
            )
            return chosen, note
        first = hint.split()[0]
        loose: list[BitbucketMember] = []
        for m in members:
            if first in m.display_name.lower() or (m.nickname and first in m.nickname.lower()):
                loose.append(m)
        if len(loose) == 1:
            return loose[0], None
        if len(loose) > 1:
            chosen = loose[0]
            names = "; ".join(m.display_name for m in loose[:6])
            if len(loose) > 6:
                names += f"; …(+{len(loose) - 6} more)"
            note = (
                f'Several workspace members matched "{raw}" ({names}). Showing **{chosen.display_name}**—'
                "use a fuller name if that is not who you meant."
            )
            return chosen, note
        return None, None

    def list_repositories(self, limit: int = 40) -> list[dict[str, Any]]:
        path = f"/repositories/{self._workspace_path}"
        vals = self._paginate_values(path, first_params={"pagelen": 100, "sort": "-updated_on"})
        return vals[:limit]

    @staticmethod
    def _parse_dt(date_s: str) -> datetime | None:
        if not date_s:
            return None
        try:
            return datetime.fromisoformat(date_s.replace("Z", "+00:00"))
        except ValueError:
            return None

    def _collect_prs_for_repo(
        self,
        *,
        slug_path: str,
        display_name: str,
        since_days: int | None,
        target_branch: str | None,
        pr_states: list[str] | None,
        include_non_open_prs: bool,
    ) -> list[BitbucketPullRequest]:
        """List pull requests in one repository (all authors). Used for repo-scoped and workspace-wide scans."""
        base = f"/repositories/{self._workspace_path}/{slug_path}"
        prs_out: list[BitbucketPullRequest] = []
        pr_seen: set[str] = set()
        cutoff = datetime.now(timezone.utc) - timedelta(days=since_days) if since_days else None
        try:
            allowed_states = {"OPEN", "MERGED", "DECLINED", "SUPERSEDED"}
            if pr_states:
                states = [s for s in pr_states if s in allowed_states]
                if not states:
                    states = ["OPEN"]
            else:
                states = ["OPEN"] if not include_non_open_prs else ["OPEN", "MERGED", "DECLINED", "SUPERSEDED"]
            for state in states:
                q_parts: list[str] = []
                if target_branch:
                    q_parts.append(f'destination.branch.name = "{target_branch}"')
                params: dict[str, Any] = {"state": state, "pagelen": 50, "sort": "-updated_on"}
                if q_parts:
                    params["q"] = " AND ".join(q_parts)
                try:
                    pr_list = self._paginate_values(f"{base}/pullrequests", params)
                except requests.HTTPError as e:
                    code = e.response.status_code if e.response is not None else 0
                    if code == 400 and "q" in params:
                        fallback_params = {"state": state, "pagelen": 50, "sort": "-updated_on"}
                        pr_list = self._paginate_values(f"{base}/pullrequests", fallback_params)
                    else:
                        raise
                for pr in pr_list:
                    pid = str(pr.get("id") or "")
                    if pid and pid in pr_seen:
                        continue
                    if pid:
                        pr_seen.add(pid)
                    created_on = pr.get("created_on") or ""
                    updated_on = pr.get("updated_on") or ""
                    pstate = (pr.get("state") or "OPEN").upper()
                    if target_branch:
                        pr_branch = (((pr.get("destination") or {}).get("branch") or {}).get("name") or "").strip()
                        if pr_branch.lower() != target_branch.lower():
                            continue
                    time_basis = updated_on if pstate in {"MERGED", "DECLINED", "SUPERSEDED"} else created_on
                    if cutoff and time_basis:
                        pr_dt = self._parse_dt(time_basis)
                        if pr_dt and pr_dt < cutoff:
                            continue
                    links = pr.get("links") or {}
                    html = ((links.get("html") or {}).get("href")) or ""
                    prs_out.append(
                        BitbucketPullRequest(
                            repo=display_name,
                            title=pr.get("title") or "",
                            state=pstate,
                            created_on=created_on,
                            updated_on=updated_on,
                            html_url=html,
                        )
                    )
        except requests.RequestException as e:
            logger.debug("Bitbucket: repo PRs failed in %r: %s: %s", slug_path, type(e).__name__, e)
        return prs_out

    def collect_workspace_activity(
        self,
        *,
        since_days: int | None = None,
        target_branch: str | None = None,
        pr_states: list[str] | None = None,
        include_non_open_prs: bool = False,
        include_prs: bool = True,
        include_commits: bool = False,
        max_prs_total: int = 80,
    ) -> tuple[list[BitbucketCommit], list[BitbucketPullRequest], list[str]]:
        """
        PRs and/or commits across the workspace (recent repos list), all contributors.
        No person match and no single-repo filter.
        """
        commits_out: list[BitbucketCommit] = []
        prs_acc: list[BitbucketPullRequest] = []
        repos = self.list_repositories(limit=self._max_repos_scan)
        for repo in repos:
            slug = repo.get("slug") or repo.get("name")
            if not slug:
                continue
            slug_path = _path_segment(str(slug))
            name = str(repo.get("name") or slug)
            if include_prs:
                prs_acc.extend(
                    self._collect_prs_for_repo(
                        slug_path=slug_path,
                        display_name=name,
                        since_days=since_days,
                        target_branch=target_branch,
                        pr_states=pr_states,
                        include_non_open_prs=include_non_open_prs,
                    )
                )
            if include_commits:
                commits_limit = self._commits_per_repo
                base = f"/repositories/{self._workspace_path}/{slug_path}"
                params_c: dict[str, Any] = {"pagelen": commits_limit}
                main = (repo.get("mainbranch") or {}).get("name")
                if target_branch:
                    params_c["include"] = target_branch
                elif main:
                    params_c["include"] = main
                try:
                    cdata = self._get(f"{base}/commits", params_c)
                except requests.RequestException as e:
                    logger.debug("Bitbucket: workspace scan commits for %r: %s: %s", slug, type(e).__name__, e)
                    continue
                cutoff = datetime.now(timezone.utc) - timedelta(days=since_days) if since_days else None
                for c in cdata.get("values") or []:
                    date_s = c.get("date") or ""
                    if cutoff and date_s:
                        dt = self._parse_dt(date_s)
                        if not dt or dt < cutoff:
                            continue
                    links = c.get("links") or {}
                    html = ((links.get("html") or {}).get("href")) or ""
                    h = c.get("hash") or ""
                    commits_out.append(
                        BitbucketCommit(
                            repo=name,
                            message=(c.get("message") or "").split("\n")[0].strip(),
                            date=date_s,
                            hash=h[:12] if h else "",
                            html_url=html,
                        )
                    )
        prs_acc.sort(key=lambda x: x.updated_on or x.created_on, reverse=True)
        if len(prs_acc) > max_prs_total:
            prs_acc = prs_acc[:max_prs_total]
        commits_out.sort(key=lambda x: x.date, reverse=True)
        seen_repos: list[str] = []
        for pr in prs_acc:
            r = (pr.repo or "").strip()
            if r and r not in seen_repos:
                seen_repos.append(r)
        for c in commits_out:
            r = (c.repo or "").strip()
            if r and r not in seen_repos:
                seen_repos.append(r)
        return commits_out[:50], prs_acc, seen_repos

    def _match_repo(self, repo_hint: str, repos: list[dict[str, Any]]) -> dict[str, Any] | None:
        hint = repo_hint.strip().lower()
        if not hint:
            return None
        for r in repos:
            slug = str(r.get("slug") or "").lower()
            name = str(r.get("name") or "").lower()
            if hint == slug or hint == name:
                return r
        for r in repos:
            slug = str(r.get("slug") or "").lower()
            name = str(r.get("name") or "").lower()
            if hint in slug or hint in name:
                return r
        return None

    def _try_get_repository(self, repo_hint: str) -> dict[str, Any] | None:
        """
        Fetch a single repo by slug when it is missing from list_repositories's truncated scan
        (repos are listed by recency; inactive repos fall outside the first N).
        """
        raw = (repo_hint or "").strip()
        if not raw:
            return None
        slug_path = _path_segment(raw)
        if not slug_path:
            return None
        path = f"/repositories/{self._workspace_path}/{slug_path}"
        try:
            data = self._get(path)
            return data if isinstance(data, dict) else None
        except requests.HTTPError as e:
            code = e.response.status_code if e.response is not None else 0
            if code == 404:
                logger.debug("Bitbucket: repository not found or no access GET %s", path)
                return None
            raise

    def _resolve_repo_metadata(self, repo_hint: str, repos: list[dict[str, Any]]) -> dict[str, Any] | None:
        canonical = _canonical_repo_hint(repo_hint)
        matched = self._match_repo(canonical, repos)
        if matched:
            return matched
        return self._try_get_repository(canonical)

    def _author_matches(self, member: BitbucketMember, author_block: dict[str, Any] | None) -> bool:
        if not author_block:
            return False
        user = author_block.get("user") or {}
        uid = user.get("uuid")
        if uid and member.uuid and uid == member.uuid:
            return True
        aid = user.get("account_id")
        if aid and member.account_id and aid == member.account_id:
            return True
        raw = (author_block.get("raw") or "").lower()
        dn = member.display_name.lower()
        if dn and dn in raw:
            return True
        if member.nickname and member.nickname.lower() in raw:
            return True
        udn = (user.get("display_name") or "").lower()
        return bool(udn and udn == dn)

    def _pr_author_matches(self, member: BitbucketMember, pr: dict[str, Any]) -> bool:
        author = pr.get("author") or {}
        return self._author_matches(member, {"user": author})

    def _commits_for_repo(
        self,
        *,
        base: str,
        display_name: str,
        repo: dict[str, Any],
        member: BitbucketMember | None,
        since_days: int | None,
        target_branch: str | None,
        paginate: bool,
        max_results: int,
    ) -> list[BitbucketCommit]:
        """Fetch commits on the repo default (or target) branch; optionally filter by author."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=since_days) if since_days else None
        params: dict[str, Any] = {"pagelen": min(50, max(10, self._commits_per_repo))}
        main = (repo.get("mainbranch") or {}).get("name")
        if target_branch:
            params["include"] = target_branch
        elif main:
            params["include"] = main

        raw_values: list[dict[str, Any]]
        try:
            if paginate:
                raw_values = self._paginate_values(f"{base}/commits", params)
            else:
                cdata = self._get(f"{base}/commits", params)
                raw_values = list(cdata.get("values") or [])
        except requests.RequestException as e:
            logger.debug(
                "Bitbucket: commits for %r (paginate=%s): %s: %s",
                display_name,
                paginate,
                type(e).__name__,
                e,
            )
            return []

        out: list[BitbucketCommit] = []
        for c in raw_values:
            if member is not None:
                author = c.get("author")
                if not self._author_matches(member, author):
                    continue
            date_s = c.get("date") or ""
            if cutoff and date_s:
                dt = self._parse_dt(date_s)
                if not dt or dt < cutoff:
                    continue
            links = c.get("links") or {}
            html = ((links.get("html") or {}).get("href")) or ""
            h = c.get("hash") or ""
            out.append(
                BitbucketCommit(
                    repo=display_name,
                    message=(c.get("message") or "").split("\n")[0].strip(),
                    date=date_s,
                    hash=h[:12] if h else "",
                    html_url=html,
                )
            )
            if len(out) >= max_results:
                break
        out.sort(key=lambda x: x.date, reverse=True)
        return out

    def collect_repo_activity(
        self,
        *,
        repo_hint: str,
        commits_per_repo: int | None = None,
        since_days: int | None = None,
        target_branch: str | None = None,
        pr_states: list[str] | None = None,
        include_non_open_prs: bool = False,
        include_commits: bool = True,
    ) -> tuple[list[BitbucketCommit], list[BitbucketPullRequest], str]:
        """
        All recent PRs and commits in a single repository (all authors).
        No Bitbucket user resolution is required.
        """
        if not (repo_hint or "").strip():
            raise LookupError("A repository name is required for team-wide repo activity.")
        commits_limit = commits_per_repo or self._commits_per_repo
        repos = self.list_repositories(limit=self._max_repos_scan)
        matched_repo = self._resolve_repo_metadata(repo_hint, repos)
        if not matched_repo:
            raise LookupError(
                f"Repository '{repo_hint}' was not found or is not accessible in workspace '{self._workspace}'."
            )
        slug = matched_repo.get("slug") or matched_repo.get("name")
        if not slug:
            return [], [], repo_hint
        display_name = str(matched_repo.get("name") or slug)
        slug_path = _path_segment(str(slug))
        base = f"/repositories/{self._workspace_path}/{slug_path}"
        commits_out: list[BitbucketCommit] = []
        prs_out = self._collect_prs_for_repo(
            slug_path=slug_path,
            display_name=display_name,
            since_days=since_days,
            target_branch=target_branch,
            pr_states=pr_states,
            include_non_open_prs=include_non_open_prs,
        )
        if include_commits:
            commits_out = self._commits_for_repo(
                base=base,
                display_name=display_name,
                repo=matched_repo,
                member=None,
                since_days=since_days,
                target_branch=target_branch,
                paginate=False,
                max_results=50,
            )
        prs_out.sort(key=lambda x: x.updated_on or x.created_on, reverse=True)
        return commits_out[:50], prs_out[:40], display_name

    def collect_activity(
        self,
        member: BitbucketMember,
        *,
        max_repos: int | None = None,
        commits_per_repo: int | None = None,
        since_days: int | None = None,
        repo_hint: str | None = None,
        target_branch: str | None = None,
        pr_states: list[str] | None = None,
        include_non_open_prs: bool = False,
        fetch_all_commits: bool = False,
    ) -> tuple[list[BitbucketCommit], list[BitbucketPullRequest]]:
        scan_limit = max_repos or self._max_repos_scan
        commits_limit = commits_per_repo or self._commits_per_repo
        commit_max = 120 if fetch_all_commits else 40
        commit_paginate = fetch_all_commits
        repos = self.list_repositories(limit=scan_limit)
        if repo_hint:
            matched_repo = self._resolve_repo_metadata(repo_hint, repos)
            if not matched_repo:
                raise LookupError(
                    f"Repository '{repo_hint}' was not found or is not accessible in workspace '{self._workspace}'."
                )
            repos = [matched_repo]
        commits_out: list[BitbucketCommit] = []
        prs_out: list[BitbucketPullRequest] = []
        cutoff = datetime.now(timezone.utc) - timedelta(days=since_days) if since_days else None

        for repo in repos:
            slug = repo.get("slug") or repo.get("name")
            if not slug:
                continue
            slug_path = _path_segment(str(slug))
            name = repo.get("name") or slug
            base = f"/repositories/{self._workspace_path}/{slug_path}"

            try:
                allowed_states = {"OPEN", "MERGED", "DECLINED", "SUPERSEDED"}
                if pr_states:
                    states = [s for s in pr_states if s in allowed_states]
                    if not states:
                        states = ["OPEN"]
                else:
                    states = ["OPEN"] if not include_non_open_prs else ["OPEN", "MERGED", "DECLINED", "SUPERSEDED"]
                pr_values: list[dict[str, Any]] = []
                seen_pr_ids: set[str] = set()
                for state in states:
                    q_parts: list[str] = []
                    if member.uuid:
                        q_parts.append(f'author.uuid = "{member.uuid}"')
                    elif member.account_id:
                        q_parts.append(f'author.account_id = "{member.account_id}"')
                    if target_branch:
                        q_parts.append(f'destination.branch.name = "{target_branch}"')
                    params: dict[str, Any] = {"state": state, "pagelen": 50, "sort": "-updated_on"}
                    if q_parts:
                        params["q"] = " AND ".join(q_parts)
                    try:
                        pr_list = self._paginate_values(f"{base}/pullrequests", params)
                    except requests.HTTPError as e:
                        code = e.response.status_code if e.response is not None else 0
                        if code == 400 and "q" in params:
                            fallback_params = {"state": state, "pagelen": 50, "sort": "-updated_on"}
                            pr_list = self._paginate_values(f"{base}/pullrequests", fallback_params)
                        else:
                            raise
                    for pr in pr_list:
                        pid = str(pr.get("id") or "")
                        if pid and pid in seen_pr_ids:
                            continue
                        if pid:
                            seen_pr_ids.add(pid)
                        pr_values.append(pr)
            except requests.RequestException as e:
                logger.debug("Bitbucket: skip repo %r (PR list): %s: %s", slug, type(e).__name__, e)
                continue
            for pr in pr_values:
                if self._pr_author_matches(member, pr):
                    if target_branch:
                        pr_branch = (((pr.get("destination") or {}).get("branch") or {}).get("name") or "").strip()
                        if pr_branch.lower() != target_branch.lower():
                            continue
                    created_on = pr.get("created_on") or ""
                    updated_on = pr.get("updated_on") or ""
                    state = (pr.get("state") or "OPEN").upper()
                    time_basis = updated_on if state in {"MERGED", "DECLINED", "SUPERSEDED"} else created_on
                    if cutoff and time_basis:
                        pr_dt = self._parse_dt(time_basis)
                        if pr_dt and pr_dt < cutoff:
                            continue
                    links = pr.get("links") or {}
                    html = ((links.get("html") or {}).get("href")) or ""
                    prs_out.append(
                        BitbucketPullRequest(
                            repo=name,
                            title=pr.get("title") or "",
                            state=state,
                            created_on=created_on,
                            updated_on=updated_on,
                            html_url=html,
                        )
                    )

            repo_commits = self._commits_for_repo(
                base=base,
                display_name=name,
                repo=repo,
                member=member,
                since_days=since_days,
                target_branch=target_branch,
                paginate=commit_paginate,
                max_results=commit_max,
            )
            commits_out.extend(repo_commits)

        commits_out.sort(key=lambda x: x.date, reverse=True)
        prs_out.sort(key=lambda x: x.updated_on or x.created_on, reverse=True)
        cap = commit_max if fetch_all_commits else 40
        return commits_out[:cap], prs_out[:30]

    def verify_connection(self) -> dict[str, Any]:
        """Validate credentials (`GET /user`) and workspace (`GET /workspaces/{workspace}`)."""
        try:
            u = self._get("/user")
            label = u.get("display_name") or u.get("username") or "unknown"
            self._get(f"/workspaces/{self._workspace_path}")
            return {
                "ok": True,
                "message": (
                    f"Bitbucket accepted the credentials. Logged in as {label}; "
                    f"workspace '{self._workspace}' is reachable."
                ),
            }
        except PermissionError as e:
            logger.warning("Bitbucket verify: %s: %s", type(e).__name__, e)
            return {"ok": False, "message": str(e)}
        except requests.HTTPError as e:
            code = e.response.status_code if e.response is not None else 0
            body = (e.response.text or "")[:500] if e.response is not None else ""
            logger.warning(
                "Bitbucket verify: %s HTTP %s: %s | response_body_preview=%r",
                type(e).__name__,
                code,
                e,
                body,
                exc_info=True,
            )
            if code == 404:
                return {
                    "ok": False,
                    "message": (
                        f"Bitbucket auth worked but workspace '{self._workspace}' was not found "
                        f"or you have no access (HTTP 404). Check BITBUCKET_WORKSPACE."
                    ),
                }
            return {"ok": False, "message": f"Bitbucket HTTP {code}."}
        except requests.RequestException as e:
            logger.warning("Bitbucket verify: %s: %s", type(e).__name__, e, exc_info=True)
            return {"ok": False, "message": f"Could not reach Bitbucket: {e}"}

    def get_current_user(self) -> BitbucketMember | None:
        """Return the Bitbucket user for configured credentials (`GET /user`)."""
        try:
            u = self._get("/user")
            uuid = u.get("uuid")
            account_id = u.get("account_id")
            display = (u.get("display_name") or u.get("username") or account_id or uuid or "").strip()
            if not display:
                return None
            return BitbucketMember(
                uuid=str(uuid) if uuid else None,
                display_name=display,
                nickname=u.get("nickname"),
                account_id=str(account_id) if account_id else None,
            )
        except Exception as e:
            logger.warning("Bitbucket get_current_user failed: %s: %s", type(e).__name__, e)
            return None

