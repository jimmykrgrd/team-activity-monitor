# Assessment alignment

Maps each requirement from the **AI Application Engineer Assessment** to this repository. **Last synced:** May 2026 (README runbook, PR/commit templates, persistent cache, doc sync).

## Stage 1 — Requirements (`specs/team-activity/spec.md`)

| Requirement | Status | Evidence |
|-----------------|--------|----------|
| Target users, user stories, acceptance criteria | Done | `specs/team-activity/spec.md` (stories 1–12) |
| Scope boundaries + NFRs | Done | Same file; P95 in `docs/performance.md` |

## Stage 2 — UI / interaction design (`docs/design/`)

| Requirement | Status | Evidence |
|-----------------|--------|----------|
| Information architecture | Done | `docs/design/interaction-flows.md` |
| Hi-fi prototypes | Done | `docs/design/prototype-auth.html`, `prototype-chat.html` + React `frontend/src/` |
| Core flows | Done | Auth, chat, verify, follow-ups, reload history + chips, scroll-to-bottom, type-while-waiting |

## Stage 3 — Technical plan (`specs/team-activity/plan.md`, `docs/architecture.md`)

| Requirement | Status | Evidence |
|-----------------|--------|----------|
| Stack choices | Done | FastAPI, React, Tailwind 3, SQLite |
| Architecture diagram | Done | `docs/architecture.md` (Mermaid) |
| Data model | Done | `backend/app/models.py` (`Message.metadata_json`) |
| API design | Done | `specs/team-activity/plan.md` |
| Task breakdown 1–4h | Done | `specs/team-activity/tasks.md` (T1–T14) |

## Stage 4 — AI rules (`AGENTS.md`, `CLAUDE.md`, `.cursor/rules/`)

| Requirement | Status | Evidence |
|-----------------|--------|----------|
| AGENTS.md primary rules | Done | `AGENTS.md` |
| Claude reference | Done | `CLAUDE.md` |
| Cursor rules | Done | `.cursor/rules/backend.mdc` |
| Custom skill | Done | `.cursor/skills/team-activity-reviewer/SKILL.md`, `.claude/skills/` |

## Stage 5 — SDD + TDD + harness

| Requirement | Status | Evidence |
|-----------------|--------|----------|
| Structured harness (not freeform chat) | Done | `docs/harness-traces/` (4 tasks) |
| Brainstorm → Plan → Implement → Verify | Done | Trace files per task |
| pytest backend, coverage ≥ 70% on API | Done | `pytest.ini` → `backend/app` **~84%** (~65 tests in `tests/`) |
| Frontend tests | Done | `frontend/src/*.test.jsx` (Vitest, 6+ ChatPanel cases) |
| Custom skill documented | Done | `AGENTS.md` |

## Stage 6 — Change management (OpenSpec)

| Requirement | Status | Evidence |
|-----------------|--------|----------|
| ≥ 2 change cases | Done | 4 changes under `openspec/changes/` |
| proposal + spec-diff + tasks + impact | Done | All changes; `remove-flask-pipeline/tasks.md` added |
| propose → apply → archive | Done | Proposals marked Applied; index at `openspec/changes/archive/README.md` |
| Traceable change IDs | Done | `CHANGELOG.md` |

## Stage 7 — Quality assurance

| Requirement | Status | Evidence |
|-----------------|--------|----------|
| `docs/performance.md` | Done | Baseline + improvements |
| `docs/security.md` | Done | OWASP-style checklist |
| `docs/code-review.md` | Done | Systematic review |
| Structured logging + health | Done | `logging_config.py`, `GET /api/health` |
| AI vs manual findings in retrospective | Done | `docs/retrospective.md` |

## Submission layout

| Repo path | Status |
|----------|--------|
| `README.md` | Done |
| `AGENTS.md` / `CLAUDE.md` | Done |
| `.claude/` skills | Done |
| `specs/` | Done |
| `openspec/changes/` + archive index | Done |
| `docs/` (design, architecture, harness, QA, retrospective) | Done |
| `backend/` | Done |
| `frontend/` | Done |
| `tests/` | Done |
| Public GitHub | Documented in `README.md` (operator must publish) |

## Tech stack

| Item | Required | Implementation |
|------|-----|----------------|
| Backend | Python 3.11+ FastAPI Pydantic v2 pytest | `backend/app/`, `requirements.txt` |
| Frontend | React + Tailwind (recommended) | `frontend/src/` → `frontend/dist/` |
| Data store | Mongo/Postgres/Redis recommended | **SQLite** (acceptable alternative) |
| User system | Required | JWT auth + `users` table |
| 3+ business features | Required | See below |
| External API or LLM | Required | Jira + Bitbucket + OpenAI |

### Business features (≥ 3)

1. **NL team-activity Q&A** — LLM router + Jira/Bitbucket fetch + Markdown/streaming answers  
2. **User system** — register, login, JWT, persisted conversations/messages  
3. **Integration verify** — `/api/verify` + UI  
4. **Conversation follow-ups** — `conversation_id`, `context_json` session state (survives API restart)  
5. **Response cache** — repeat questions (1h TTL, SQLite `backend/data/response_cache.db`, survives restart); suggestions refreshed on cache hit  
6. **CLI** — `cli.py` without HTTP server  
7. **Clickable follow-up suggestions** — up to 5 per answer (`suggested_questions` + UI chips)

## Product enhancements (complete list)

| Feature | Implementation |
|---------|----------------|
| First-person Jira (“for me”, To Do) | `_question_refers_to_authenticated_self`, router examples |
| Jira pagination (“next 10 issues”) | `last_jira_skip`, `template_jira_issues_answer` |
| Bitbucket PR pagination | `last_bb_pr_skip` |
| Chat history on reload | `GET /api/conversations/{id}/messages` + `ChatPanel` mount |
| Suggestions persist on reload | `Message.metadata_json` + `message_metadata.py` + API `suggested_questions` |
| Scroll to latest on reload | `scrollInstantRef` in `ChatPanel.jsx` |
| Type while answer loads | Input enabled; Send/Enter blocked until `loading` false |
| Session survives server restart | `Conversation.context_json` |
| Which repo is hottest | `_try_coerce_which_repo_recent`, workspace scan |
| Neutral error copy | No hardcoded “Sarah” unclear messages |
| Legacy cleanup | Removed `frontend/public/`, Flask shim, duplicate `backend/requirements.txt` |
| Follow-up question chips | `follow_up_suggestions.py` + `FollowUpSuggestions` in `ChatPanel` |
| Repo PR list (deterministic) | `template_bitbucket_prs_answer`, `_coerce_repo_pr_list_scope` — all PR states unless “open” asked |
| All commits by author in repo | `fetch_all_commits`, `template_bitbucket_commits_answer`, `_question_wants_all_commits` |
| First-person Bitbucket (“made by me”) | `_question_refers_to_authenticated_self` includes `by me` / `made by me` |
| Dynamic suggestion names | `get_workspace_teammate_names()` from Bitbucket workspace members |
| Test-isolated response cache | `RESPONSE_CACHE_DB_PATH` env + `tests/conftest.py` autouse fixture |

## Key files (quick reference)

| Area | Path |
|------|------|
| Pipeline | `backend/team_activity_monitor/service.py` |
| PR/commit templates | `backend/team_activity_monitor/response_generator.py` |
| Response cache | `backend/team_activity_monitor/response_cache_store.py` |
| Suggestions | `backend/team_activity_monitor/follow_up_suggestions.py` |
| Message metadata | `backend/app/message_metadata.py` |
| HTTP API | `backend/app/main.py` |
| Chat UI | `frontend/src/ChatPanel.jsx` |
| Tests | `tests/` (pytest), `frontend/src/*.test.jsx` (Vitest) |

## Known intentional limits

- **Bitbucket** instead of GitHub (approved substitute in `README.md`)  
- **Rolling time windows** — not exact calendar months  
- **Cross-person comparisons** — out of scope  
- **`frontend/dist/`** — build output; run `npm run build` before `python app.py`  
- **Suggestions on old messages** — only assistant rows saved after metadata support have chips on reload
