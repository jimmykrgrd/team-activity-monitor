# Retrospective

## Process

### What AI accelerated

- **Spec → plan → task breakdown** — Cursor Agent drafted `specs/team-activity/` artifacts in one session from the assessment requirements.
- **Test migration** — Converting 40 Flask unittest cases to pytest + FastAPI TestClient was mostly automated.
- **Frontend scaffold** — React + Tailwind chat UI with streaming NDJSON was generated quickly from the existing vanilla JS behavior.

### What slowed me down

- **Stack mismatch** — The original repo was Flask/vanilla JS; the assessment requires FastAPI/React. Restructuring took longer than greenfield because preserving pipeline behavior mattered.
- **Tooling friction** — Tailwind v4 and passlib/bcrypt version conflicts required manual downgrades not predicted by AI defaults.

### Specific example

Writing `docs/harness-traces/` forced explicit Brainstorm→Plan→Implement→Verify steps instead of freeform chat — the verify step caught the SQLite in-memory test bug that would have shipped broken auth tests.

## Harness & Skills

**Chosen harness:** Cursor Agent Mode with explicit todos mirroring `specs/team-activity/tasks.md`.

**Most valuable phase:** Implement + Verify — AI codegen is fast but wrong without pytest gates.

**Redundant phase:** Re-generating prose docs that duplicated README content — consolidated into linked `docs/` files instead.

**Custom skill:** `.cursor/skills/team-activity-reviewer/SKILL.md` for systematic review before submission.

## AI Collaboration

### AI saved the day

When migrating to FastAPI, AI correctly suggested wrapping `run_question` from the existing Flask factory instead of rewriting 800 lines — saved an estimated day of regression risk.

### AI led me astray (required)

1. **Tailwind CSS v4** — AI recommended `@tailwindcss/vite` which failed with "Cannot find native binding" on macOS. Fix: downgrade to Tailwind 3 + PostCSS.
2. **passlib + bcrypt 5** — AI-generated auth used passlib which raised `ValueError` during password hashing in tests. Fix: direct `bcrypt` library.
3. **README vs assessment conflation** — Earlier README claimed assignment coverage for Jira/Bitbucket features without listing FastAPI/user-system requirements — caused a false sense of completion until gap analysis against `docs/assessment-alignment.md`.

**Habit for catching wrong AI output:** Always run `pytest` and `npm run build` before accepting a migration PR; never trust "tests should pass" without execution.

## Reflection

### If doing it again

1. Start from the expected assessment repo layout (`backend/`, `frontend/`, `specs/`) on day one
2. Extract `QuestionService` before any HTTP framework choice
3. Pin Tailwind 3 and bcrypt explicitly in plan.md to avoid AI default drift

### Team scalability

The harness (spec → plan → tasks → traces → openspec) scales to teams if change IDs link to commits. The pipeline wrapper approach is fine for a prototype but a shared `QuestionService` class would be required before multiple engineers touch routing logic.

### Tool division of labor

- **Cursor Agent** — implementation, test migration, doc drafts
- **Human** — verify test output, integration smoke tests, honest retrospective, JWT secret policy

## Post-submission enhancements (session UX)

After the initial assessment build, iteration focused on **conversation quality** and **doc/code alignment**:

1. **First-person Jira** — “assigned to me” / “for me” no longer triggers generic “which teammate?” when the user means themselves.
2. **Jira pagination** — `last_jira_skip` + deterministic list template so “next 10 issues” does not repeat the first five.
3. **Chat reload** — `GET /api/conversations/{id}/messages` on mount; scroll to **bottom** on restore (not top).
4. **Follow-up suggestions** — `follow_up_suggestions.py` + clickable chips; LLM/heuristic each turn (including cache hits).
5. **Suggestions persist** — `Message.metadata_json` + `message_metadata.py` so chips survive page reload.
6. **Composer UX** — type next question while waiting; Send/Enter blocked until the current ask finishes.
7. **Repo cleanup** — Removed legacy `frontend/public/` and Flask shims; single `requirements.txt` at repo root.

Documented in `docs/assessment-alignment.md`, `specs/team-activity/spec.md`, and OpenSpec `enhance-session-and-ux` (+ archive index).
