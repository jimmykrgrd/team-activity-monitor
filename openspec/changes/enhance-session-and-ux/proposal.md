# Change Proposal — enhance-session-and-ux

**Change ID:** `enhance-session-and-ux`  
**Status:** Applied  
**Type:** Modify / enhance

## Summary

Improve conversation continuity and answer UX after initial FastAPI/React delivery:

- Persist router session in `Conversation.context_json`
- Restore chat messages and **Try next** chips on page reload
- Scroll to latest message after history restore
- Jira and Bitbucket pagination follow-ups
- First-person and “which repo” query routing
- LLM follow-up question suggestions (`suggested_questions`)
- Composer: type while loading; block Send until answer completes
- Remove legacy vanilla `frontend/public/` and Flask-era `app.py` shim

## Impact analysis

- **Added:** `follow_up_suggestions.py`, `message_metadata.py`, pagination state fields, deterministic Jira list template
- **Modified:** `service.py`, `ChatPanel.jsx`, `main.py` (`_persist_messages` + context hooks), `models.Message.metadata_json`
- **Removed:** `frontend/public/`, `backend/team_activity_monitor/app.py`, duplicate `backend/requirements.txt`
- **DB:** SQLite migration adds `messages.metadata_json` column on startup (`database._ensure_message_metadata_column`)

## Tests

- `tests/test_jira_pagination_api.py`
- `tests/test_which_repo_recent*.py`
- `tests/test_follow_up_suggestions.py`
- `tests/test_conversation_context.py`
- `tests/test_message_suggestions_persist.py`
- `frontend/src/ChatPanel.test.jsx` (reload chips, composer while loading)

## Commits

Traceable via `CHANGELOG.md` change ID `enhance-session-and-ux`. Archived in [openspec/changes/archive/README.md](../archive/README.md).
