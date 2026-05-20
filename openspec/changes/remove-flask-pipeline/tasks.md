# Tasks — remove-flask-pipeline

| # | Task | Hours | Verification |
|---|------|-------|----------------|
| 1 | Extract `create_question_service()` in `service.py` | 2 | `cli.py` and FastAPI both call same entrypoint |
| 2 | Remove Flask app factory and HTTP shim | 1 | No `flask` imports in `backend/` |
| 3 | Update pytest patches to `team_activity_monitor.service` | 1 | `pytest tests/` passes |
| 4 | Drop `flask`, `flask-cors`, `werkzeug` from requirements | 0.5 | `pip install -r requirements.txt` succeeds |
| 5 | Document change in `CHANGELOG.md` | 0.5 | Change ID `remove-flask-pipeline` linked |
