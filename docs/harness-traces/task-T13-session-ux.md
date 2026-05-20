# Harness trace — T13 Session UX & follow-up suggestions

## Brainstorm

- Users hit wrong answers for “assigned to me”, pagination, and empty reload.
- Constraint: only suggest questions the pipeline can actually run (known repos, Jira/Bitbucket scope).

## Plan

1. Extend `Conversation.context_json` for `last_jira_skip` / filters.
2. Deterministic Jira list formatter for pagination turns.
3. `follow_up_suggestions.py` + `suggested_questions` API field.
4. React chips under assistant messages.
5. `docs/assessment-alignment.md` for assessment traceability.
6. Persist chips: `Message.metadata_json` + `message_metadata.py`.
7. Reload UX: scroll to bottom; composer type-while-waiting.

## Implement

- `service.py`, `follow_up_suggestions.py`, `message_metadata.py`, `ChatPanel.jsx`, tests.

## Verify

```bash
./scripts/test.sh
cd frontend && npm test
```

All tests green (52 pytest, Vitest including suggestion reload + composer tests).

Manual smoke:

- Teammate Jira → “view the next 10 issues” → correct page.
- Reload page → history + **Try next** chips still visible; view at bottom.
- While answer streams → can type in box; Send disabled until done.
