# Harness Trace — Task T5: FastAPI /api/ask Integration

**Cycle:** Brainstorm → Plan → Implement → Verify

## Brainstorm

- Existing pipeline lives inside Flask `create_app()` closure
- Options: full extract to `QuestionService` vs wrap Flask `run_question`
- Chose wrap to preserve 800+ lines of battle-tested logic

## Plan

- `get_run_question()` singleton in `backend/app/main.py`
- Map Flask routes to FastAPI POST handlers
- Port unittest tests to pytest with `TestClient`

## Implement

- `backend/app/main.py` ask + stream endpoints
- `tests/test_api_ask.py` with mocked router/fetchers

## Verify

```bash
.venv/bin/pytest tests/test_api_ask.py -v
# team_activity, out_of_scope, router_unavailable, user_not_found — all pass
```

**AI saved the day:** Automated migration of 20+ Flask test cases to pytest fixtures in one pass.
