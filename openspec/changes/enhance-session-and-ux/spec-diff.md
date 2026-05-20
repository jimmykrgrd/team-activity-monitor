# Spec diff — enhance-session-and-ux

## `specs/team-activity/spec.md`

+ User stories 7–12: follow-up suggestions, first-person Jira, Jira pagination, chat reload, persisted chips, type-while-waiting.
+ Acceptance: `suggested_questions`, `context_json`, `metadata_json`, scroll-to-bottom on reload.

## `backend/team_activity_monitor/`

+ `follow_up_suggestions.py`
+ `template_jira_issues_answer()` in `response_generator.py`
+ Session fields: `last_jira_skip`, `last_bb_pr_skip`, pagination heuristics in `service.py`
+ Cache hits still run `respond()` to refresh `suggested_questions`

## `backend/app/`

+ `Message.metadata_json` column (+ SQLite ALTER on init)
+ `message_metadata.py` — serialize/parse suggestions for persistence and `MessageOut`
+ `_persist_messages(..., suggested_questions=...)`

## `frontend/src/ChatPanel.jsx`

+ Reload messages on mount (`suggested_questions` from API)
+ `FollowUpSuggestions` chips
+ `scrollInstantRef` — scroll to bottom after restore
+ Composer: input enabled during `loading`; Send/Enter gated

## Removed

- `frontend/public/` (legacy vanilla UI)
- `backend/team_activity_monitor/app.py`
- `backend/requirements.txt` (duplicate of root)
