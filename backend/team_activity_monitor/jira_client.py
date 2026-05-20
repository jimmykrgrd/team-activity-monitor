"""Jira Cloud REST API v3 — assigned issues and metadata."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import requests

from .config import Settings

logger = logging.getLogger(__name__)


@dataclass
class JiraUser:
    account_id: str
    display_name: str
    email: str | None


@dataclass
class JiraIssue:
    key: str
    summary: str
    status: str
    issue_type: str
    priority: str
    updated: str
    url: str
    original_estimate: str | None = None
    remaining_estimate: str | None = None
    time_spent: str | None = None


class JiraClient:
    def __init__(self, settings: Settings) -> None:
        self._base = settings.jira_base_url
        self._session = requests.Session()
        self._session.auth = (settings.jira_email, settings.jira_api_token)
        self._session.headers.update({"Accept": "application/json"})

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self._base}{path}"
        r = self._session.get(url, params=params, timeout=30)
        if r.status_code == 401:
            raise PermissionError("Jira authentication failed. Check JIRA_EMAIL and JIRA_API_TOKEN.")
        if r.status_code == 403:
            raise PermissionError(
                "Jira access denied (HTTP 403): insufficient permissions for this resource or project."
            )
        if r.status_code == 429:
            raise RuntimeError(
                "Unable to fetch Jira data currently (rate limit). Please try again in a moment."
            )
        r.raise_for_status()
        return r.json()

    def _post_json(self, path: str, body: dict[str, Any]) -> Any:
        url = f"{self._base}{path}"
        r = self._session.post(url, json=body, timeout=30)
        if r.status_code == 401:
            raise PermissionError("Jira authentication failed. Check JIRA_EMAIL and JIRA_API_TOKEN.")
        if r.status_code == 403:
            raise PermissionError(
                "Jira access denied (HTTP 403): insufficient permissions for this resource or project."
            )
        if r.status_code == 429:
            raise RuntimeError(
                "Unable to fetch Jira data currently (rate limit). Please try again in a moment."
            )
        if not r.ok:
            try:
                err = r.json()
                msgs = err.get("errorMessages") or []
                errs = err.get("errors") or {}
                if msgs:
                    raise requests.HTTPError("; ".join(msgs), response=r)
                if errs:
                    raise requests.HTTPError(str(errs), response=r)
            except requests.HTTPError:
                raise
            except ValueError as e:
                logger.debug(
                    "Jira error response was not JSON (status=%s): %s: %s | body preview=%r",
                    r.status_code,
                    type(e).__name__,
                    e,
                    (r.text or "")[:500],
                )
        r.raise_for_status()
        return r.json()

    def verify_connection(self) -> dict[str, Any]:
        """Lightweight check: `GET /rest/api/3/myself` (validates URL + email + API token)."""
        try:
            data = self._get("/rest/api/3/myself")
            name = data.get("displayName") or data.get("emailAddress") or "unknown"
            return {
                "ok": True,
                "message": f"Jira accepted the token. Authenticated as {name}.",
            }
        except PermissionError as e:
            logger.warning("Jira verify: %s: %s", type(e).__name__, e)
            return {"ok": False, "message": str(e)}
        except requests.HTTPError as e:
            code = e.response.status_code if e.response is not None else 0
            body = (e.response.text or "")[:500] if e.response is not None else ""
            logger.warning(
                "Jira verify: %s HTTP %s: %s | response_body_preview=%r",
                type(e).__name__,
                code,
                e,
                body,
                exc_info=True,
            )
            hint = ""
            if code == 404:
                hint = " Check JIRA_BASE_URL (should be https://your-site.atlassian.net with no /browse path)."
            return {"ok": False, "message": f"Jira HTTP {code}.{hint}"}
        except requests.RequestException as e:
            logger.warning("Jira verify: %s: %s", type(e).__name__, e, exc_info=True)
            return {"ok": False, "message": f"Could not reach Jira: {e}"}

    def get_myself(self) -> JiraUser | None:
        """Return the Jira user for the configured email + API token (`GET /myself`)."""
        try:
            data = self._get("/rest/api/3/myself")
            aid = data.get("accountId")
            if not aid:
                return None
            return JiraUser(
                account_id=aid,
                display_name=data.get("displayName") or aid,
                email=data.get("emailAddress"),
            )
        except Exception as e:
            logger.warning("Jira get_myself failed: %s: %s", type(e).__name__, e)
            return None

    def find_users(self, query: str, max_results: int = 10) -> list[JiraUser]:
        data = self._get(
            "/rest/api/3/user/search",
            params={"query": query.strip(), "maxResults": max_results},
        )
        out: list[JiraUser] = []
        for u in data:
            aid = u.get("accountId")
            if not aid:
                continue
            out.append(
                JiraUser(
                    account_id=aid,
                    display_name=u.get("displayName") or aid,
                    email=u.get("emailAddress"),
                )
            )
        return out

    def pick_best_user(self, name_hint: str) -> tuple[JiraUser | None, str | None]:
        """Resolve a display-name hint to a Jira user. Returns (user, ambiguity_note)."""
        hint = name_hint.strip()
        if not hint:
            return None, None
        users = self.find_users(hint)
        if not users:
            users = self.find_users(hint.split()[0])
        if not users:
            return None, None
        hl = hint.lower()
        for u in users:
            if u.display_name.lower() == hl:
                return u, None
        chosen: JiraUser | None = None
        for u in users:
            if hl in u.display_name.lower():
                chosen = u
                break
        if chosen is None:
            chosen = users[0]
        if len(users) > 1:
            names = "; ".join(u.display_name for u in users[:6])
            if len(users) > 6:
                names += f"; …(+{len(users) - 6} more)"
            note = (
                f'Several Jira users matched "{hint}" ({names}). Showing **{chosen.display_name}**—'
                "use a fuller name if that is not who you meant."
            )
            return chosen, note
        return chosen, None

    @staticmethod
    def _jql_escape(value: str) -> str:
        return value.replace("\\", "\\\\").replace('"', '\\"')

    @staticmethod
    def _jql_in(field: str, names: list[str]) -> str:
        parts = [f'"{JiraClient._jql_escape(n)}"' for n in names if n.strip()]
        if not parts:
            return ""
        return f'{field} IN ({", ".join(parts)})'

    @staticmethod
    def _format_seconds(seconds: int | None) -> str | None:
        if seconds is None or seconds <= 0:
            return None
        minutes = seconds // 60
        hours, minutes = divmod(minutes, 60)
        parts = []
        if hours:
            parts.append(f"{hours}h")
        if minutes:
            parts.append(f"{minutes}m")
        return " ".join(parts) if parts else None

    def get_assigned_issues(
        self,
        account_id: str,
        max_results: int = 100,
        *,
        issue_set: str = "open_unresolved",
        status_category: str | None = None,
        status_names: list[str] | None = None,
        priority_names: list[str] | None = None,
        updated_within_days: int | None = None,
        resolved_within_days: int | None = None,
    ) -> list[JiraIssue]:
        """Search issues by assignee. `issue_set`: open_unresolved | done | any.

        For **closed/completed in a time window**, use ``resolved_within_days`` (or pass
        ``updated_within_days`` as a legacy alias — it is applied as ``resolved`` when
        ``issue_set`` is ``done``).

        ``status_category`` sets JQL ``statusCategory`` (e.g. ``"In Progress"``, ``"To Do"``).
        Ignored when ``issue_set`` is ``done`` (that path already uses ``statusCategory = Done``).
        """
        aid = account_id.strip()
        clauses: list[str] = [f'assignee = "{self._jql_escape(aid)}"']
        mode = (issue_set or "open_unresolved").strip().lower()
        if mode == "done":
            clauses.append("statusCategory = Done")
        elif mode == "any":
            pass
        else:
            clauses.append("resolution = Unresolved")

        cat = (status_category or "").strip()
        if mode != "done" and cat:
            clauses.append(f'statusCategory = "{self._jql_escape(cat)}"')

        if status_names:
            inn = self._jql_in("status", status_names)
            if inn:
                clauses.append(inn)
        if priority_names:
            inn = self._jql_in("priority", priority_names)
            if inn:
                clauses.append(inn)

        if mode == "done":
            res_w = resolved_within_days if resolved_within_days is not None else updated_within_days
            if res_w is not None and int(res_w) > 0:
                clauses.append(f"resolved >= -{int(res_w)}d")
        else:
            if updated_within_days is not None and int(updated_within_days) > 0:
                clauses.append(f"updated >= -{int(updated_within_days)}d")

        jql = " AND ".join(clauses) + " ORDER BY updated DESC"
        data = self._post_json(
            "/rest/api/3/search/jql",
            {
                "jql": jql,
                "maxResults": max_results,
                "fields": [
                    "summary",
                    "status",
                    "issuetype",
                    "priority",
                    "updated",
                    "timeoriginalestimate",
                    "timeestimate",
                    "timespent",
                ],
            },
        )
        issues: list[JiraIssue] = []
        for it in data.get("issues", []):
            fields = it.get("fields") or {}
            st = (fields.get("status") or {}).get("name") or "Unknown"
            itype = (fields.get("issuetype") or {}).get("name") or "Unknown"
            pr = (fields.get("priority") or {}).get("name") or ""
            orig_est = self._format_seconds(fields.get("timeoriginalestimate"))
            rem_est = self._format_seconds(fields.get("timeestimate"))
            spent = self._format_seconds(fields.get("timespent"))
            key = it.get("key") or ""
            summ = fields.get("summary") or ""
            updated = fields.get("updated") or ""
            browse = f"{self._base}/browse/{key}" if key else self._base
            issues.append(
                JiraIssue(
                    key=key,
                    summary=summ,
                    status=st,
                    issue_type=itype,
                    priority=pr,
                    updated=updated,
                    url=browse,
                    original_estimate=orig_est,
                    remaining_estimate=rem_est,
                    time_spent=spent,
                )
            )
        return issues

