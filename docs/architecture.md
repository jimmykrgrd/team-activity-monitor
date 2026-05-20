# Architecture

## System context

```mermaid
flowchart LR
  User[User Browser] --> FE[React Frontend]
  FE -->|JWT + JSON| API[FastAPI backend/app]
  API --> DB[(SQLite)]
  API --> Pipeline[Question Pipeline]
  Pipeline --> OpenAI[OpenAI API]
  Pipeline --> Jira[Jira Cloud]
  Pipeline --> BB[Bitbucket Cloud]
```

## Request flow — authenticated ask

```mermaid
sequenceDiagram
  participant UI as React Chat
  participant API as FastAPI
  participant DB as SQLite
  participant Q as Pipeline
  participant LLM as OpenAI
  participant Tools as Jira/Bitbucket

  UI->>API: POST /api/ask/stream + JWT
  API->>DB: resolve/create Conversation
  API->>Q: run_question(text, conversation_id)
  Q->>LLM: interpret_query_with_llm
  Q->>Tools: parallel fetch
  Q->>LLM: generate_answer_stream
  Q-->>API: answer + metadata
  API->>DB: persist user + assistant Message (metadata_json for suggestions)
  API-->>UI: NDJSON tokens + result (incl. suggested_questions)
```

## Repository layout

```
team-activity-monitor/
├── backend/
│   ├── app/                 # FastAPI, auth, SQLAlchemy models
│   └── team_activity_monitor/  # Jira/Bitbucket/OpenAI pipeline
├── frontend/                # React + Tailwind (Vite)
├── tests/                   # pytest (API + unit)
├── specs/team-activity/     # Spec Kit outputs
├── openspec/changes/        # Change management records
└── docs/                    # Design, QA, retrospective
```

## Key design decisions

1. **FastAPI wraps existing pipeline** — minimizes regression risk while meeting stack requirements.
2. **SQLite for persistence** — satisfies data-store requirement without operational overhead.
3. **JWT auth** — stateless; frontend stores token in localStorage.
4. **Optional auth on /api/ask** — unauthenticated calls still work (CLI parity); logged-in users get DB history.

## Traceability

| Spec requirement | Implementation |
|------------------|----------------|
| User system | `backend/app/models.py`, `auth.py` |
| 3+ business features | NL routing, Jira/Bitbucket fetch, streaming, follow-ups, cache, verify, suggestions |
| External API/LLM | `jira_client.py`, `bitbucket_client.py`, `query_router.py`, `follow_up_suggestions.py` |
| ≥70% API coverage | `pytest.ini` → `backend/app` at ~85% |
| Session continuity | `Conversation.context_json` + in-memory TTL cache in `service.py` |
| UI history reload | `GET /api/conversations/{id}/messages` + `suggested_questions` from `metadata_json` |
| Suggestion persistence | `backend/app/message_metadata.py` |

## Recent changes (2025–2026)

- **Follow-up suggestions:** `follow_up_suggestions.py` → `suggested_questions` on every successful answer (including cache hits); chips in `ChatPanel.jsx`.
- **Suggestions on reload:** assistant `Message.metadata_json`; parsed in `message_to_out()` for list messages API.
- **Jira pagination:** `last_jira_skip` + deterministic `template_jira_issues_answer()` (honors “next N issues”).
- **First-person queries:** `_question_refers_to_authenticated_self()` + API identity hint to router.
- **Workspace “which repo”:** `_try_coerce_which_repo_recent()` + `collect_workspace_activity()`.
- **Chat UX:** scroll to bottom after history restore; composer input enabled during load, Send disabled until complete.
- **Legacy removed:** vanilla `frontend/public/`, `team_activity_monitor/app.py` shim; serve only `frontend/dist/`.
- **Repo PR lists:** `template_bitbucket_prs_answer()` + `_coerce_repo_pr_list_scope()` (open/merged/closed unless user asks “open” only).
- **Commit lists:** `template_bitbucket_commits_answer()` for author/repo commit questions; `fetch_all_commits` for “all commits by X”.
- **Persistent ask cache:** `response_cache_store.py` → `backend/data/response_cache.db`; override path via `RESPONSE_CACHE_DB_PATH` (tests).
- **First-person Bitbucket:** “made by me” / “by me” routed to authenticated member, not repo-wide team activity.
