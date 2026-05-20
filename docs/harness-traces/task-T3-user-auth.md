# Harness Trace — Task T3: User Auth (JWT + bcrypt)

**Change ID:** (initial implementation)  
**Cycle:** Brainstorm → Plan → Implement → Verify

## Brainstorm

- Need user system per assessment requirements
- Options: session cookies vs JWT; PostgreSQL vs SQLite
- Chose JWT + SQLite for zero-config demo

## Plan

- Models: User, Conversation, Message
- Routes: `/api/auth/register`, `/api/auth/login`, `/api/auth/me`
- Tests first: `tests/test_auth.py`, `tests/test_auth_unit.py`

## Implement

- Created `backend/app/auth.py`, `models.py`, `database.py`
- bcrypt password hashing (passlib replaced due to bcrypt 5 incompatibility)
- FastAPI dependency `get_current_user`

## Verify

```bash
.venv/bin/pytest tests/test_auth.py tests/test_auth_unit.py -v
# 7 passed
```

**AI judgment call:** AI suggested passlib; local verify failed with bcrypt 5 — switched to direct bcrypt library.
