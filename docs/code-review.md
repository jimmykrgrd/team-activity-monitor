# Code Review — AI-Assisted Systematic Review

Review performed using the custom `.cursor/skills/team-activity-reviewer` skill and Cursor Agent analysis.

## Scope

- `backend/app/` — FastAPI, auth, persistence
- `backend/team_activity_monitor/` — pipeline integration
- `frontend/src/` — React chat + auth
- `tests/` — pytest + vitest

## Critical

None blocking submission.

## Warnings

1. **FastAPI `on_event("startup")` deprecated** — migrate to lifespan handler.
2. **Streaming worker uses sync DB session** — acceptable at prototype scale; use async session or queue for high concurrency.

## Suggestions

1. Add rate limiting middleware for `/api/auth/login`
2. Expand frontend tests for full AuthPanel submit flow

## Recent changes verified

- Session state persisted in `Conversation.context_json` (survives API restart)
- Chat reload via `GET /api/conversations/{id}/messages` with `suggested_questions` from `metadata_json`
- Scroll-to-bottom on history restore (`ChatPanel.jsx`)
- Composer: input enabled during load; Send/Enter gated on `loading`
- Jira pagination uses `last_jira_skip` + deterministic template (not LLM-truncated to 5)
- `suggested_questions` chips (LLM + heuristic; refreshed on cache hit)
- `tests/test_message_suggestions_persist.py` + Vitest composer test
- Legacy `frontend/public/` and `team_activity_monitor/app.py` removed

## Positive findings

- Auth correctly scopes conversation messages to user
- Pipeline edge cases preserved: 503 router failure, user not found, out of scope
- Test coverage on `backend/app`: **~84%** (52 pytest tests; gate: 70%)
- Secrets split between `.env` and `.env.local`

## Traceability

| Spec | Tests |
|------|-------|
| User registration | `test_auth.py`, `test_auth_unit.py` |
| Ask routing | `test_api_ask.py` |
| Streaming | `test_streaming.py` |
| Conversation persistence | `test_ask_persists_conversation_for_authenticated_user` |
| Suggestions on reload | `test_message_suggestions_persist.py` |
| Composer while loading | `frontend/src/ChatPanel.test.jsx` |

## Issues found automatically by AI vs manually

| Issue | Found by |
|-------|----------|
| passlib/bcrypt 5 incompatibility | AI implement + local verify |
| SQLite `:memory:` per-connection bug in tests | AI after test failures |
| Tailwind v4 native binding failure | AI after build failure |
| Dead verify button in old HTML | Manual (prior review) — fixed in React ChatPanel |
