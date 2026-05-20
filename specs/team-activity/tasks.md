# Task Breakdown — Team Activity Monitor

Each task sized 1–4 hours with test scenarios.

| ID | Task | Hours | Test scenario |
|----|------|-------|---------------|
| T1 | Spec + plan artifacts | 2 | Reviewer can read scope in `specs/team-activity/spec.md` |
| T2 | FastAPI skeleton + health | 2 | `GET /api/health` → 200 |
| T3 | User auth (register/login/JWT) | 3 | Register, login, `/api/auth/me` with token |
| T4 | SQLite models + conversation persistence | 3 | Authenticated ask stores user + assistant messages |
| T5 | Wire `/api/ask` to existing pipeline | 2 | Person query returns `routing: team_activity` |
| T6 | Streaming `/api/ask/stream` | 2 | NDJSON contains `progress` + `result` events |
| T7 | React + Tailwind chat UI | 4 | Login, send question, see streamed answer |
| T8 | pytest suite + 70% API coverage | 3 | `pytest` passes with `--cov-fail-under=70` |
| T9 | Vitest frontend token test | 1 | `npm test` passes |
| T10 | QA docs (performance, security, review) | 3 | Files exist under `docs/` |
| T11 | OpenSpec change records (×2) | 3 | `openspec/changes/` with proposal + tasks |
| T12 | Retrospective + harness traces | 3 | Honest AI collaboration notes documented |
| T13 | Session UX + follow-up suggestions | 4 | Jira pagination, reload history, `suggested_questions` chips, assessment alignment doc |
| T14 | Chat UX polish + doc sync | 2 | Suggestions persist on reload; scroll-to-bottom; type-while-waiting; `tests/test_message_suggestions_persist.py`, Vitest composer test |
