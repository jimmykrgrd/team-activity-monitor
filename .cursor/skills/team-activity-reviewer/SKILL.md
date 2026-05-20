---
name: team-activity-reviewer
description: Review Team Activity Monitor changes for auth, pipeline, and test coverage. Use after implementing features or before PR submission.
---

# Team Activity Reviewer

When reviewing changes to this project:

1. **Spec alignment** — Does the change match `specs/team-activity/spec.md`?
2. **Auth safety** — Are routes correctly protected? Secrets not committed?
3. **Pipeline integrity** — Does `run_question` behavior remain unchanged for edge cases (user not found, out of scope, 503)?
4. **Tests** — Run `pytest tests/` and confirm `backend/app` coverage ≥ 70%
5. **Frontend** — Auth token, streaming fallback, reload history + `suggested_questions`, composer gating while `loading`
6. **Docs** — If behavior changed, update `specs/`, `docs/assessment-alignment.md`, and relevant OpenSpec change

Output findings as: Critical / Warning / Suggestion with file references.
