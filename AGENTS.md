# AGENTS.md — AI Collaboration Rules

Primary rules file for Codex / Cursor / mixed-tool workflows. Claude Code users should reference this from `CLAUDE.md`.

## Project structure

- `backend/app/` — FastAPI routes, auth, SQLAlchemy (Pydantic v2 schemas)
- `backend/team_activity_monitor/` — Jira/Bitbucket/OpenAI pipeline (`service.py`)
- `frontend/src/` — React + Tailwind chat UI
- `tests/` — pytest; coverage gate on `backend/app` ≥ 70%
- `specs/team-activity/` — requirements source of truth
- `openspec/changes/` — change proposals with traceable IDs

## Coding style

- Python 3.11+, type hints on public functions
- FastAPI: Pydantic models for request/response bodies; HTTPException for errors
- Prefer extending existing pipeline helpers over duplicating Jira/Bitbucket logic
- Keep secrets out of committed files (`.env.local` only)

## Testing requirements

- Write pytest tests **before** or alongside API changes
- Run: `.venv/bin/pytest tests/` from repo root
- Frontend: `cd frontend && npm test`
- Do not merge if API coverage drops below 70%

## AI collaboration conventions

1. Read `specs/team-activity/spec.md` before feature work
2. Use Plan → Implement → Verify cycle; save traces to `docs/harness-traces/`
3. Link commits to OpenSpec change IDs when applicable
4. Never accept AI output without local test verification

## FastAPI-specific rules

- Register new routes in `backend/app/main.py`
- DB access via `Depends(get_db)`; auth via `Depends(get_current_user)`
- Static frontend served from `frontend/dist` after `npm run build` (no legacy `frontend/public/`)
- Follow-up suggestions: `follow_up_suggestions.py` → `suggested_questions` in `/api/ask` responses
- Persist suggestions: `message_metadata.py` → `Message.metadata_json`; returned on `GET .../messages`

## Custom skill

See `.cursor/skills/team-activity-reviewer/SKILL.md` — code-reviewer subagent for pipeline + auth changes.

## Harness

Use Cursor Agent Mode with explicit todos mirroring `specs/team-activity/tasks.md`. Preserve 3+ harness traces under `docs/harness-traces/`.
