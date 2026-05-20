# Security Review

Systematic AI-assisted review covering dependency vulnerabilities, secret management, and OWASP API Top 10 patterns.

## Dependency vulnerabilities

```bash
pip audit  # run during review — address moderate npm audit items in frontend devDependencies
```

Frontend `npm audit` reported 5 moderate issues in dev tooling (Vitest/jsdom chain). Production bundle (`frontend/dist`) has no runtime npm deps beyond React/marked.

## Secret management

| Secret | Storage | Status |
|--------|---------|--------|
| JIRA_API_TOKEN | `.env.local` / env | OK — gitignored |
| BITBUCKET_API_TOKEN | `.env.local` / env | OK |
| OPENAI_API_KEY | `.env.local` / env | OK |
| JWT_SECRET | `.env.local` / env | **Production:** min 32 chars; app refuses weak/default when `APP_ENV=production` |

Committed `.env` holds non-secret defaults; `.env.local` (gitignored) holds API tokens.

## OWASP API Top 10 checklist

| Risk | Assessment |
|------|------------|
| Broken authentication | JWT with expiry; bcrypt password hashes; protected `/api/auth/me` |
| Broken object level auth | Conversation messages scoped to `user_id` |
| Unrestricted resource consumption | `MAX_BODY_BYTES` on ask; Bitbucket scan caps; `API_RATE_LIMIT_PER_MINUTE` on `/api/ask` |
| Security misconfiguration | Production forbids `CORS_ORIGINS=*`; security headers on API responses |
| Injection | SQLAlchemy ORM; Jira JQL built from API token user IDs not raw SQL |
| Improper inventory | `/api/verify` requires auth when `REQUIRE_AUTH=true`; registration gated by `ALLOW_REGISTRATION` |

## Input validation

- Pydantic `AskRequest` enforces non-empty question
- Email validated via `EmailStr`
- Password min length 8
- `Message.metadata_json` stores only JSON `{"suggested_questions": [...]}` (no secrets)

## Findings

| Severity | Finding | Mitigation |
|----------|---------|------------|
| Medium | Default `JWT_SECRET` in dev only | `APP_ENV=production` enforces strong secret |
| Low | localStorage JWT | Acceptable for demo; use httpOnly cookies for hardened production |
| Low | In-memory rate limit | Per-process; use reverse-proxy limits at scale |

## Session data

- `Conversation.context_json` stores non-secret routing state (person name, Jira filters, pagination offsets). No API tokens in this field.

## AI vs manual

- **AI found:** missing rate limiting, localStorage token exposure, npm audit items
- **Manual found:** need to rotate tokens if ever committed (documented in README)
