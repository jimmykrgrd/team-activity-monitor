# Spec diff — modify-flask-to-fastapi

## Stack (specs/team-activity/plan.md)

```diff
-| Backend | Flask |
+| Backend | FastAPI + Pydantic v2 |
-| Tests | unittest |
+| Tests | pytest (≥70% backend/app coverage) |
-| Frontend | vanilla HTML/JS |
+| Frontend | React + Tailwind CSS 3 |
```

## Pipeline architecture

```diff
-backend/team_activity_monitor/app.py  (Flask factory + routes)
+backend/team_activity_monitor/service.py  (create_question_service — no Flask)
+backend/app/main.py  (FastAPI HTTP layer)
```

## Dependencies

```diff
-flask, flask-cors, werkzeug
+fastapi, uvicorn, pytest, pytest-cov
```
