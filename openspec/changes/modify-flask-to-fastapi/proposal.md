# Change Proposal — MODIFY-FLASK-TO-FASTAPI

**Status:** Applied  
**Change ID:** `modify-flask-to-fastapi`

## Summary

Replace Flask as the primary HTTP server with FastAPI while retaining the internal question pipeline.

## Motivation

The assessment **requires** FastAPI + Pydantic v2 + pytest. Original repo used Flask + unittest.

## Spec diff

| Before | After |
|--------|-------|
| Flask `app.py` on port 5000 | FastAPI + uvicorn on port 8000 |
| unittest | pytest with 70% coverage gate |
| Flat repo layout | `backend/` + `frontend/` + `tests/` |
| Vanilla HTML | React + Tailwind |

## Tasks

- [x] Create `backend/app/main.py` FastAPI app
- [x] Migrate tests to pytest + TestClient
- [x] Restructure repo layout
- [x] Update README and entrypoints

## Impact analysis

- **Breaking:** Default port 5000 → 8000; run via `python app.py` (uvicorn)
- **CLI:** `cli.py` still uses pipeline directly (no HTTP)
- **Removed:** Flask no longer primary; kept internally for pipeline wrapper only

## Commits

Traceable to implementation commit: `modify-flask-to-fastapi`. Archived in [openspec/changes/archive/README.md](../archive/README.md).
