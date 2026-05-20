# Spec diff — add-auth-persistence

## specs/team-activity/spec.md

```diff
 ## User stories
++1. As a **registered user**, I can sign up and sign in so my chat history is persisted.
+
 ## Acceptance criteria
++- Registration requires email + password (≥8 chars); login returns JWT bearer token.
++- Conversation messages are stored in SQLite for authenticated users.
```

## API surface

```diff
+ POST /api/auth/register
+ POST /api/auth/login
+ GET  /api/auth/me
+ GET  /api/conversations
+ GET  /api/conversations/{id}/messages
```

## Data model

```diff
+ User (id, email, hashed_password, created_at)
+ Conversation (id, user_id, title, context_json, timestamps)
+ Message (id, conversation_id, role, content, created_at)
```
