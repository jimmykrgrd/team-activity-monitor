# Team Activity Monitor — Requirements Spec

## Target users

- Engineering managers and tech leads who need quick visibility into what teammates are working on
- Individual contributors who want a natural-language interface to Jira + Bitbucket activity
- Interview reviewers evaluating AI-assisted full-stack delivery

## User stories

1. As a **registered user**, I can sign up and sign in so my chat history is persisted.
2. As a **user**, I can ask “What is [person] working on?” and receive a Markdown summary from Jira + Bitbucket.
3. As a **user**, I can ask follow-up questions in the same conversation (e.g. “What about last week?”).
4. As a **user**, I can filter to Jira-only or Bitbucket-only questions (PRs, commits, repo scans).
5. As a **user**, I can verify Jira/Bitbucket/OpenAI connectivity before a demo.
6. As a **user**, I receive clear errors when a person is not found or integrations fail.
7. As a **user**, I see up to **5 clickable follow-up question suggestions** after each answer (Jira/Bitbucket scope only).
8. As a **user**, I can ask about **my own** Jira tickets (e.g. “assigned to me in To Do”) without naming myself.
9. As a **user**, I can paginate long Jira lists (“view the next 10 issues”) in the same conversation.
10. As a **returning user**, my chat history reloads when I refresh the page (same `conversation_id`).
11. As a **returning user**, I still see the last answer’s **Try next** suggestion chips after reload (stored with the assistant message).
12. As a **user**, I can **type** my next question while the current answer is loading, but **Send** stays disabled until that answer finishes.
13. As a **user**, I can list **pull requests for a named repository** with links and states (open/merged/closed).
14. As a **user**, I can ask for **all commits by a person in a repo** and receive a deterministic list when data exists.

## Acceptance criteria

- Registration requires email + password (≥8 chars); login returns JWT bearer token.
- `POST /api/ask` returns JSON with `answer`, `routing`, and source metadata.
- Streaming endpoint emits NDJSON progress + answer tokens.
- Conversation messages are stored in SQLite for authenticated users.
- Out-of-scope questions (e.g. weather) return a polite scope message without tool calls.
- Router LLM failure returns HTTP 503 with `routing: router_unavailable`.
- Successful `/api/ask` responses may include `suggested_questions` (max 5 strings) for the UI chips; regenerated on cache hits.
- Assistant messages persist suggestions in `Message.metadata_json`; `GET /api/conversations/{id}/messages` returns `suggested_questions` per row.
- Session follow-up state is stored in `Conversation.context_json` and restored on the next turn.
- On history reload, the chat view scrolls to the **latest message** (bottom), not the top of the thread.
- Repository PR questions use deterministic `template_bitbucket_prs_answer` (not LLM-only lists) when Bitbucket is the sole source.
- Repeat identical questions may return `cached: true` from SQLite response cache; suggestions are still regenerated.

## Scope boundaries

**In scope:** Jira Cloud assigned issues, Bitbucket commits/PRs, OpenAI routing + summarization, auth, chat UI.

**Out of scope:** GitHub (Bitbucket approved substitute), Slack, write operations to Jira/Bitbucket, multi-tenant admin, SSO.

## Non-functional requirements

- API response P95 target < 5s for typical person queries (see `docs/performance.md`).
- Secrets only in `.env.local` or environment — never committed.
- Backend API test coverage ≥ 70% (`backend/app`).
- Structured logging with per-stage timings for `/api/*` routes.
