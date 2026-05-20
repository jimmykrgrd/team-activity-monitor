# Design — Information Architecture

## Primary navigation

1. **Auth gate** — unauthenticated users see Register / Sign in
2. **Chat workspace** — authenticated users land on the main Q&A interface
3. **Header actions** — Verify integrations, Sign out, Back to home (clears thread)

## Core interaction flows

### Flow A — First-time user

```
Landing → Register → Auto-login → Welcome suggestions → Ask question → Streamed answer → Try next chips
```

### Flow B — Returning user (reload)

```
Landing → Sign in → conversation_id in localStorage
  → GET /api/conversations/{id}/messages
  → Restore thread + suggestion chips on assistant rows
  → Scroll to bottom (latest message)
  → Follow-up, suggestion chip, or new typed question
```

### Flow C — Integration check (pre-demo)

```
Chat header → "Verify integrations" → GET /api/verify → status banner
```

### Flow D — Paginated Jira list

```
Ask about teammate's Jira → first page + "N more" → "view the next 10 issues" → next slice with accurate remainder
```

### Flow E — Follow-up suggestions

```
Answer completes → Up to 5 "Try next" chips under assistant bubble
  → Click chip → new question (same conversation_id)
  → Chips hidden while streaming; persisted in DB for reload
```

### Flow F — Composer while loading

```
User sends question → Send disabled, progress indicator
  → User may still type in input (draft next question)
  → Enter / Send ignored until stream completes
  → Send re-enabled; draft can be sent
```

## Key screens

| Screen | Purpose | Wireframe notes |
|--------|---------|-----------------|
| Auth | Email/password form, toggle register/login | Centered card, dark slate theme |
| Chat empty state | 5 suggestion chips | Reduces cold-start friction |
| Chat thread | User bubbles (indigo) + assistant Markdown | Streaming progress line; **Try next** after each answer |
| Composer | Text input + Send | **Input always enabled**; Send disabled while `loading` |

## Prototype assets

Hi-fi implementation in `frontend/src/`:

- `AuthPanel.jsx` — registration and login
- `ChatPanel.jsx` — streaming chat, suggestion chips, history reload, composer behavior
- `App.jsx` — auth gate + session bootstrap

Design tokens: Inter font, slate-950 background, brand indigo primary, rounded-2xl message bubbles.

## Hi-fi HTML prototypes

Static prototypes (open in browser):

- [Auth screen](prototype-auth.html)
- [Chat screen](prototype-chat.html)

These match the React components in `frontend/src/AuthPanel.jsx` and `ChatPanel.jsx`.

## API-driven UI states

| State | UI behavior |
|-------|-------------|
| Loading stream | Progress text; Send disabled; **input enabled** |
| Router 503 | Error message in assistant bubble |
| user_found: false | Assistant explains no Jira/Bitbucket match |
| Verify failure | Banner with failure hint |
| History reload | Instant scroll to bottom; chips from `suggested_questions` on API rows |
