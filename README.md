# Team Activity Monitor

Natural-language visibility into what your team is doing across **Jira Cloud** and **Bitbucket Cloud**, with answers powered by **OpenAI**. Built for the **AI Application Engineer Assessment** (internal transfer).

**Use case:** Ask questions like *“What is Ankush Patel working on?”*, *“Show PRs in sympai-healthqna”*, or *“What Jira tickets are assigned to me in To Do?”* — the app pulls live Jira + Bitbucket data and returns a Markdown answer in the chat UI (or via CLI).

---

## Quick start (run the app)

You need **Python 3.11+**, **Node.js 18+**, and a **`.env.local`** file with API tokens before the app can talk to Jira, Bitbucket, and OpenAI.

```bash
# 1. Python dependencies
./scripts/setup.sh
source .venv/bin/activate

# 2. Secrets — create .env.local in the repo root (gitignored; required)
#    Copy JIRA_BASE_URL, JIRA_EMAIL, BITBUCKET_WORKSPACE, BITBUCKET_EMAIL from .env
#    and add your tokens:
cat > .env.local <<'EOF'
JIRA_API_TOKEN=your_jira_api_token
BITBUCKET_API_TOKEN=your_bitbucket_api_token
OPENAI_API_KEY=your_openai_api_key
EOF

# 3. Frontend build (required — app serves frontend/dist/)
cd frontend && npm install && npm run build && cd ..

# 4. Start server
python app.py
```

Open **http://127.0.0.1:8000** → **Register** or **Sign in** (required) → ask a question in chat. Click **Verify integrations** (also requires login) to confirm Jira, Bitbucket, and OpenAI.

| Step | What happens |
|------|----------------|
| `.env` | Committed defaults: `APP_ENV=production`, `REQUIRE_AUTH=true`, org URLs — **no API tokens** |
| `.env.local` | **You must add this** — `JIRA_API_TOKEN`, `BITBUCKET_API_TOKEN`, `OPENAI_API_KEY`; overrides `.env` |
| `npm run build` | Without it, the UI is blank when you run `python app.py` |
| Register + chat | JWT required for `/api/ask`; history stored in SQLite per user |

**CLI** (no login — calls the pipeline directly, not HTTP):

```bash
python cli.py "What is Ankush Patel working on?"
```

Full detail, optional env vars, dev mode, and tests: sections below.

---

## What is this?

A **full-stack web app** where you sign in, ask questions in plain English, and get Markdown answers that combine:

- **Jira** — assigned issues, status filters, pagination (“next 10 issues”), first-person queries (“assigned to me in To Do”)
- **Bitbucket** — commits, pull requests (open/merged/closed), repo-scoped activity, workspace scans
- **OpenAI** — query routing, answer synthesis, and up to **5 follow-up question chips** per reply

The same pipeline runs from the **browser** (streaming chat, **login required**), **REST API** (JWT), or **`cli.py`** (no HTTP, no JWT).

---

## Authentication (required for the web app)

Committed [`.env`](.env) runs in **production mode** with **auth enforced**:

| Setting | Default | Effect |
|---------|---------|--------|
| `APP_ENV` | `production` | Stricter checks: JWT length, no `CORS_ORIGINS=*` |
| `REQUIRE_AUTH` | `true` | `/api/ask`, `/api/ask/stream`, and `/api/verify` return **401** without a valid Bearer token |
| `ALLOW_REGISTRATION` | `true` | New users can sign up via the UI; set `false` to disable |
| `JWT_SECRET` | 32+ chars in `.env` | Signs session tokens; override in `.env.local` for real deploys |

**Flow:** Register or sign in → UI stores JWT in `localStorage` → every chat and verify request sends `Authorization: Bearer …`.

**Exceptions:**

- **`cli.py`** — uses the Python pipeline only; no FastAPI login.
- **`GET /api/health`** — public liveness check.
- **pytest** — sets `REQUIRE_AUTH=false` in `tests/conftest.py` so tests need no token.

To disable auth locally (not recommended), add to **`.env.local`**: `REQUIRE_AUTH=false`.

---

## Why this project?

| Goal | How this repo addresses it |
|------|----------------------------|
| Assessment deliverable | Implements all **7 development stages** (spec → design → plan → AI rules → harness/TDD → OpenSpec → QA) |
| Real product value | Managers and ICs get one place to ask “What is X working on?” without clicking through Jira + Bitbucket |
| AI-assisted engineering demo | Harness traces, OpenSpec change IDs, custom reviewer skill, honest retrospective — see [docs/retrospective.md](docs/retrospective.md) |

**Note:** The original brief mentions GitHub; this implementation uses **Bitbucket Cloud** as the SCM source (documented substitute). See [Assessment alignment](docs/assessment-alignment.md).

---

## How it works (high level)

```mermaid
flowchart LR
  User[Browser] -->|JWT| API[FastAPI]
  CLI[cli.py] --> Pipeline[Question pipeline]
  API --> DB[(SQLite)]
  API --> Pipeline
  Pipeline --> LLM[OpenAI router + answers]
  Pipeline --> Jira[Jira REST]
  Pipeline --> BB[Bitbucket REST]
```

1. Browser users **authenticate** when `REQUIRE_AUTH=true`; the API checks JWT on ask/verify routes.
2. Your question is **interpreted** (LLM + heuristics): person, repo, time window, Jira/Bitbucket scope.
3. **Jira and Bitbucket are fetched in parallel** (with session context for follow-ups and pagination).
4. Answers use **deterministic templates** where possible (Jira issue lists, commit lists, repo PR lists) so lists stay faithful to API data.
5. Optional **response cache** (SQLite, survives restart) speeds repeat questions; **Try next** chips are still refreshed on cache hits.
6. Authenticated chats are **persisted** per user; suggestions are stored on assistant messages and survive page reload.

Details: [docs/architecture.md](docs/architecture.md) · [docs/design/interaction-flows.md](docs/design/interaction-flows.md)

---

## Prerequisites

| Requirement | Version / notes |
|-------------|-----------------|
| **Python** | 3.11+ |
| **Node.js** | 18+ (for frontend build and Vitest) |
| **Accounts** | Jira Cloud + Bitbucket Cloud API tokens; OpenAI API key |
| **OS** | macOS / Linux / WSL (scripts are bash) |

---

## Setup and run (complete path)

### 1. Clone and create the Python environment

```bash
cd team-activity-monitor
./scripts/setup.sh          # creates .venv and pip install -r requirements-dev.txt
source .venv/bin/activate   # optional; or use .venv/bin/python / .venv/bin/pytest
```

### 2. Environment files

**`.env`** (committed) — org defaults + security flags:

```bash
APP_ENV=production
REQUIRE_AUTH=true
ALLOW_REGISTRATION=true
CORS_ORIGINS=http://127.0.0.1:8000
JWT_SECRET=local-development-secret-min-32-chars!!
# Plus JIRA_BASE_URL, emails, BITBUCKET_WORKSPACE, tuning vars — see .env in repo
```

**`.env.local`** (gitignored, **required on your machine**) — API tokens only:

```bash
JIRA_API_TOKEN=your_jira_api_token
BITBUCKET_API_TOKEN=your_bitbucket_api_token
OPENAI_API_KEY=your_openai_api_key
# Optional overrides:
# JWT_SECRET=your-deploy-secret-at-least-32-characters-long
# ALLOW_REGISTRATION=false
# REQUIRE_AUTH=false   # only if you intentionally want open /api/ask locally
```

Load order: `.env` → `.env.local` (local wins). Never commit `.env.local`.

| Variable | In `.env` | Purpose |
|----------|-----------|---------|
| `APP_ENV` | `production` | Production guards (JWT length, CORS) |
| `REQUIRE_AUTH` | `true` | Login required for chat + verify APIs |
| `ALLOW_REGISTRATION` | `true` | UI sign-up enabled |
| `JWT_SECRET` | 32+ char dev default | Session signing; set a unique value in `.env.local` for deploy |
| `CORS_ORIGINS` | `http://127.0.0.1:8000` | Allowed browser origin (no `*` in production) |
| `JIRA_*`, `BITBUCKET_*` | URLs/emails | Site config; **tokens in `.env.local`** |
| `OPENAI_MODEL` | `gpt-4o-mini` | Router/answer model |
| `API_HOST`, `API_PORT` | `127.0.0.1:8000` | Server bind |
| `API_RELOAD` | `false` | `true` for backend hot reload |
| `RESPONSE_CACHE_*` | TTL + max entries | Ask cache (`0` disables) |
| `API_RATE_LIMIT_PER_MINUTE` | `60` | Per-IP cap on `/api/ask` (`0` disables) |
| `BITBUCKET_MAX_REPOS_SCAN` | `40` | Workspace scan cap |

### Production deployment

Committed settings already match a secure default: **`APP_ENV=production`**, **`REQUIRE_AUTH=true`**, explicit CORS.

Before go-live:

1. Put **API tokens** and a **unique 32+ character `JWT_SECRET`** in `.env.local` or your host secret store (not in git).
2. Set **`ALLOW_REGISTRATION=false`** if you do not want public sign-up.
3. Set **`CORS_ORIGINS`** to your real HTTPS origin (e.g. `https://team-activity.example.com`).
4. Install runtime deps: `pip install -r requirements.txt`.
5. Build frontend: `cd frontend && npm ci && npm run build`.
6. Run behind HTTPS (`python app.py` or gunicorn + uvicorn worker).
7. Persist **`backend/data/`** (SQLite) on a volume.

### 3. Build the frontend

The API serves the **production build** from `frontend/dist/`:

```bash
cd frontend
npm install
npm run build
cd ..
```

### 4. Start the application

```bash
python app.py
```

Open **http://127.0.0.1:8000** → **Register** or **Sign in** (required when `REQUIRE_AUTH=true`) → type a question in chat.

**Example questions that match the product use case:**

- `What is Ankush Patel working on?`
- `What are the Bitbucket PRs for the sympai-healthqna repo?`
- `What Jira tickets are assigned to me and in To Do?`
- `view the next 10 issues` (follow-up in the same conversation)

Use **Verify integrations** in the UI (or `GET /api/verify` with `Authorization: Bearer <token>`) to confirm all three services before a demo.

### 5. Development mode (optional)

| Mode | Command | Auth |
|------|---------|------|
| Backend hot reload | `API_RELOAD=true python app.py` | Login in UI |
| Frontend dev server | `cd frontend && npm run dev` | Proxies `/api`; sign in at :5173 or :8000 |
| CLI (no HTTP) | `python cli.py "What is Ankush Patel working on?"` | **None** |
| CLI JSON | `python cli.py --json "Show PRs in sympai-healthqna"` | **None** |
| Open API locally | Add `REQUIRE_AUTH=false` to `.env.local` | Optional; not for production |

---

## Tests

```bash
./scripts/test.sh                    # backend: pytest + ≥70% coverage on backend/app
cd frontend && npm test              # Vitest (ChatPanel, auth, api helpers)
cd frontend && npm run build         # ensure production bundle succeeds
```

**Important:** Run pytest via **`.venv/bin/pytest`** or `./scripts/test.sh`. A global Homebrew `pytest` may lack `pytest-cov` and fail on `pytest.ini` options.

Current baseline: **70 backend tests**, **~84% coverage** on `backend/app` (see last `./scripts/test.sh` run).

---

## Install troubleshooting

| Error | Cause | Fix |
|-------|--------|-----|
| `No matching distribution found for requirements.txt` | Missing `-r` flag | `pip install -r requirements.txt` |
| `pytest: unrecognized arguments: --cov=...` | Global pytest, not venv | `./scripts/test.sh` or `.venv/bin/pytest tests/` |
| Packages install but app fails | Python &lt; 3.11 | `./scripts/setup.sh` (requires **3.11+**) |
| `command not found: pip` | Venv not activated | `source .venv/bin/activate` or `.venv/bin/pip` |
| Blank UI after `python app.py` | Frontend not built | `cd frontend && npm run build` |
| Integration verify fails | Missing/invalid tokens | Fill `.env.local`; check workspace slug and email |
| `401 Authentication required` on chat | `REQUIRE_AUTH=true` | Register/sign in in the UI, or set `REQUIRE_AUTH=false` in `.env.local` for local experiments only |
| App won't start: JWT / CORS error | `APP_ENV=production` | Use 32+ char `JWT_SECRET`; set `CORS_ORIGINS` to your app URL (not `*`) |

---

## Repository layout

```
team-activity-monitor/
├── README.md                 # This file — what / why / how to run
├── AGENTS.md, CLAUDE.md      # AI tool rules
├── app.py                    # Entry: uvicorn → backend/app/main.py
├── cli.py                    # Terminal Q&A without HTTP
├── backend/
│   ├── app/                  # FastAPI, JWT auth, SQLAlchemy, SQLite
│   ├── team_activity_monitor/  # Jira, Bitbucket, OpenAI pipeline
│   └── data/                 # SQLite DBs (app + response cache; gitignored)
├── frontend/src/             # React 19 + Tailwind 3 (Vite)
├── frontend/dist/            # Built static assets (after npm run build)
├── tests/                    # pytest
├── specs/team-activity/      # Requirements, plan, tasks (Spec Kit)
├── openspec/changes/         # Change proposals + archive index
└── docs/                     # Design, architecture, harness, QA, retrospective
```

---

## Assessment requirements

Full stage-by-stage checklist with file evidence: **[docs/assessment-alignment.md](docs/assessment-alignment.md)**.

| Requirement | Status | Where to look |
|-----------------|--------|---------------|
| Python 3.11+ · FastAPI · Pydantic v2 · pytest | Done | `backend/app/`, `requirements.txt` |
| React + Tailwind frontend | Done | `frontend/src/` |
| Data store | Done | SQLite — `backend/app/database.py` |
| User system | Done | Register / login / JWT |
| ≥ 3 business features | Done | NL Q&A, verify, session follow-ups, cache, CLI, suggestion chips (see alignment doc) |
| External API or LLM | Done | Jira + Bitbucket + OpenAI |
| Stage 1 — `specs/.../spec.md` | Done | `specs/team-activity/spec.md` |
| Stage 2 — `docs/design/` | Done | Prototypes + `interaction-flows.md` |
| Stage 3 — plan + tasks + architecture | Done | `specs/team-activity/plan.md`, `tasks.md`, `docs/architecture.md` |
| Stage 4 — AI rules + custom skill | Done | `AGENTS.md`, `.cursor/rules/`, `.cursor/skills/team-activity-reviewer/` |
| Stage 5 — harness traces (≥3) + TDD + coverage ≥70% | Done | `docs/harness-traces/` (4 tasks), `pytest.ini` |
| Stage 6 — OpenSpec (≥2 changes) | Done | `openspec/changes/` + [archive index](openspec/changes/archive/README.md) |
| Stage 7 — performance, security, code review, logging | Done | `docs/performance.md`, `security.md`, `code-review.md`, `GET /api/health` |
| Retrospective (4 dimensions, honest) | Done | `docs/retrospective.md` |
| Submission layout | Done | Matches expected repo tree (see alignment doc) |
| **Public GitHub repo** | Operator action | `./scripts/push-to-github.sh` below |

---

## Documentation index

| Document | Contents |
|----------|----------|
| [docs/assessment-alignment.md](docs/assessment-alignment.md) | Assessment ↔ repo mapping (updated with code changes) |
| [docs/architecture.md](docs/architecture.md) | Diagrams, data flow, traceability |
| [docs/design/interaction-flows.md](docs/design/interaction-flows.md) | Auth, chat, verify, follow-ups |
| [docs/performance.md](docs/performance.md) | P95 targets, cache, timings |
| [docs/security.md](docs/security.md) | Secrets, OWASP-style checklist |
| [docs/code-review.md](docs/code-review.md) | Systematic review notes |
| [docs/retrospective.md](docs/retrospective.md) | AI collaboration reflection (required for interview) |
| [specs/team-activity/spec.md](specs/team-activity/spec.md) | User stories and acceptance criteria |
| [CHANGELOG.md](CHANGELOG.md) | OpenSpec change-ID traceability |

Harness workflow examples: `docs/harness-traces/task-T3-user-auth.md`, `task-T5-fastapi-ask.md`, `task-T7-react-frontend.md`, `task-T13-session-ux.md`.

---

## Features (product)

1. **User system** — register, login (JWT); **required** for web chat when `REQUIRE_AUTH=true`  
2. **Natural-language Q&A** — LLM router + parallel Jira/Bitbucket fetch + Markdown (streaming optional)  
3. **Integration verify** — `/api/verify` + UI button (authenticated)  
4. **Conversation follow-ups** — `conversation_id`, `context_json` in DB (pagination, session memory)  
5. **Response cache** — SQLite `backend/data/response_cache.db`, TTL + LRU, survives restart  
6. **CLI** — `cli.py` without HTTP server  
7. **Try next chips** — up to 5 suggested questions; persisted on assistant messages for reload  
8. **Deterministic list answers** — Jira issues, Bitbucket commits, repo PR lists (reduces LLM drift)  

**Chat UX:** history reload scrolls to the **bottom**; you can **type** while an answer streams but **Send** is disabled until the turn completes.

---

## Known limitations

- **Bitbucket default branch only** for commit history; feature-branch work may be missing.  
- **Workspace scans** are capped (`BITBUCKET_MAX_REPOS_SCAN`, default 40).  
- **Rolling time windows** — not exact calendar months.  
- **Cross-person comparisons** — out of scope.  
- **Old chat rows** — no `suggested_questions` on reload until new asks after metadata support shipped.  
- Welcome-screen example chips are **static**; **Try next** uses live workspace members from Bitbucket.

---

## Submit to GitHub (assessment)

The interviewer expects a **public GitHub** repository before review:

```bash
chmod +x scripts/push-to-github.sh
./scripts/push-to-github.sh team-activity-monitor
```

See [CHANGELOG.md](CHANGELOG.md) for OpenSpec change-ID ↔ test traceability.
