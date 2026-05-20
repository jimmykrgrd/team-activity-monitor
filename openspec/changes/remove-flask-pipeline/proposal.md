# Change Proposal — REMOVE-FLASK-PIPELINE

**Status:** Applied  
**Change ID:** `remove-flask-pipeline`

## Summary

Extract question pipeline to `team_activity_monitor/service.py` and remove Flask as a dependency.

## Motivation

Assessment requires FastAPI as the backend framework. Flask was only used to host the `run_question` closure.

## Spec diff

See [spec-diff.md](spec-diff.md).

## Impact analysis

- **Removed:** `flask`, `flask-cors`, `werkzeug` from `backend/requirements.txt`
- **Added:** `backend/team_activity_monitor/service.py` with `create_question_service()`
- **Tests:** Patch targets moved to `team_activity_monitor.service`

## Commits

Traceable via `CHANGELOG.md` change ID `remove-flask-pipeline`. Archived in [openspec/changes/archive/README.md](../archive/README.md).
