# Technical Plan — Team Activity Monitor

## Stack choices

| Layer | Choice | Rationale |
|-------|--------|-----------|
| Backend | Python 3.11, FastAPI, Pydantic v2 | Assessment requirement; async-friendly API layer |
| Pipeline | `team_activity_monitor/service.py` (`create_question_service`) | Pure Python — no Flask |
| Database | SQLite (SQLAlchemy 2) | Zero-config persistence for users + messages |
| Auth | JWT (python-jose) + bcrypt | Stateless API auth, simple demo setup |
| Frontend | React 19 + Vite + Tailwind CSS 3 | Recommended stack; streaming chat UX |
| Tests | pytest + pytest-cov + Vitest | TDD / coverage gates |

## Architecture

```
Browser (React) ──JWT──▶ FastAPI (backend/app)
                              │
                              ├─▶ SQLite (users, conversations, messages)
                              └─▶ Question pipeline (team_activity_monitor)
                                      ├─▶ OpenAI (router + answer)
                                      ├─▶ Jira REST API
                                      └─▶ Bitbucket REST API
```

## Data model

- **User** — id, email, hashed_password, created_at
- **Conversation** — id, user_id, title, context_json, timestamps
- **Message** — id, conversation_id, role (user|assistant), content, `metadata_json` (optional; stores `suggested_questions` for assistant rows), created_at

## API design

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| POST | `/api/auth/register` | No | Create account |
| POST | `/api/auth/login` | No | JWT login |
| GET | `/api/auth/me` | Yes | Current user |
| GET | `/api/conversations` | Yes | List conversations |
| GET | `/api/conversations/{id}/messages` | Yes | Message history |
| POST | `/api/ask` | Optional | Q&A JSON |
| POST | `/api/ask/stream` | Optional | NDJSON stream |
| GET | `/api/verify` | No | Integration health |
| GET | `/api/health` | No | Liveness |

### Response fields (`POST /api/ask`, stream `result`)

Besides `answer`, `routing`, and source metadata, successful responses may include:

- `suggested_questions` — up to 5 follow-up strings (LLM + heuristic, Jira/Bitbucket scope only)
- `conversation_id` — when authenticated

`GET /api/conversations/{id}/messages` returns the same `suggested_questions` array for assistant messages (parsed from `metadata_json` via `backend/app/message_metadata.py`).

## Frontend chat UX

- **Streaming:** `/api/ask/stream` NDJSON (`progress`, `answer_token`, `result`)
- **Reload:** `ChatPanel` fetches message history when `conversation_id` is in localStorage; scrolls to bottom on restore
- **Composer:** input stays enabled during loading; Send and Enter submit disabled until the in-flight ask completes
- **Try next chips:** rendered under each completed assistant bubble; hidden while `streaming`

## Migration note

The question pipeline lives in `backend/team_activity_monitor/service.py` (`create_question_service`). FastAPI in `backend/app/main.py` is the only HTTP layer.
