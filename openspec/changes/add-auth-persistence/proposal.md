# Change Proposal — ADD-AUTH-PERSISTENCE

**Status:** Applied  
**Change ID:** `add-auth-persistence`

## Summary

Add user registration/login with JWT and persist chat messages to SQLite for authenticated users.

## Motivation

The assessment requires a **user system** and recommended data store. In-memory conversation state was lost on restart and not scoped per user.

## Spec diff

| Before | After |
|--------|-------|
| Anonymous chat only | Register/login with email + password |
| conversation_id in localStorage only | DB-backed Conversation + Message rows |
| No auth routes | `/api/auth/*`, `/api/conversations/*` |

## Tasks

- [x] SQLAlchemy models (User, Conversation, Message)
- [x] JWT auth endpoints
- [x] Persist messages on `/api/ask` for logged-in users
- [x] pytest auth + persistence tests

## Impact analysis

- **API:** New auth routes; `/api/ask` response may include `conversation_id` for authenticated users
- **DB:** New `backend/data/app.db` (gitignored)
- **Frontend:** Auth gate before chat; token in localStorage
- **Risk:** Low — unauthenticated ask still works for CLI parity

## Commits

Traceable to implementation commit: `add-auth-persistence`. Archived in [openspec/changes/archive/README.md](../archive/README.md).
