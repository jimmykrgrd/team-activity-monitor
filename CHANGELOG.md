# Changelog — OpenSpec traceability

Commits reference change IDs from `openspec/changes/`.

| Change ID | Type | Summary |
|-----------|------|---------|
| `add-auth-persistence` | Add feature | JWT auth + SQLite message history |
| `modify-flask-to-fastapi` | Modify/remove | Flask → FastAPI; React frontend; pytest |
| `remove-flask-pipeline` | Modify/remove | Extract `service.py`; drop Flask dependency |
| `enhance-session-and-ux` | Modify/enhance | Session DB context, Jira/PR pagination, follow-up chips, suggestion persistence, chat UX, repo cleanup |

## Traceability matrix

| Spec requirement | Change ID | Test(s) |
|------------------|-----------|---------|
| User system | add-auth-persistence | `tests/test_auth.py` |
| FastAPI + pytest | modify-flask-to-fastapi | `tests/test_api_ask.py`, `pytest.ini` |
| Pure FastAPI backend | remove-flask-pipeline | `tests/test_main_routes.py` |
| Frontend tests | modify-flask-to-fastapi | `frontend/src/*.test.jsx` |
| Hi-fi prototypes | modify-flask-to-fastapi | `docs/design/prototype-*.html` |
| Session + pagination + suggestions | enhance-session-and-ux | `tests/test_jira_pagination_api.py`, `tests/test_follow_up_suggestions.py`, `tests/test_conversation_context.py` |
| Suggestions on reload | enhance-session-and-ux | `tests/test_message_suggestions_persist.py`, `frontend/src/ChatPanel.test.jsx` |
| Repo PR / commit list templates | enhance-session-and-ux (doc sync) | `tests/test_bitbucket_prs_template.py`, `tests/test_all_commits_query.py` |
| Persistent response cache | enhance-session-and-ux | `tests/test_persistent_response_cache.py`, `tests/test_response_cache.py` |

## Links

- [add-auth-persistence proposal](openspec/changes/add-auth-persistence/proposal.md)
- [modify-flask-to-fastapi proposal](openspec/changes/modify-flask-to-fastapi/proposal.md)
- [remove-flask-pipeline proposal](openspec/changes/remove-flask-pipeline/proposal.md)
- [enhance-session-and-ux proposal](openspec/changes/enhance-session-and-ux/proposal.md)
- [OpenSpec archive index](openspec/changes/archive/README.md)
- [Assessment alignment checklist](docs/assessment-alignment.md)
- [Requirements spec](specs/team-activity/spec.md)
