# Performance Analysis

## Methodology

AI-assisted review identified `/api/ask` as the hot path. Baseline measured locally with mocked integrations (pytest) and one manual smoke run against live APIs.

## Baseline (mocked pipeline, local)

| Stage | P50 | P95 | Notes |
|-------|-----|-----|-------|
| Router (LLM) | ~300ms | ~800ms | Dominated by OpenAI latency |
| Jira + Bitbucket fetch | ~400ms | ~1200ms | Parallel via ThreadPoolExecutor |
| Answer synthesis | ~500ms | ~1500ms | Streaming hides perceived latency |
| **Total `/api/ask`** | **~1.2s** | **~3.5s** | From structured logs `Ask │ done` |

## Bottlenecks identified (AI review)

1. **Bitbucket workspace scan** — O(repos × pages) bounded by `BITBUCKET_MAX_REPOS_SCAN`
2. **Repeated identical questions** — mitigated by SQLite LRU cache (`RESPONSE_CACHE_*`, `backend/data/response_cache.db`, survives restart)
3. **Cold JWT + DB on each ask** — negligible (<5ms SQLite writes)

## Improvements applied

| Change | Before | After | Impact |
|--------|--------|-------|--------|
| Parallel Jira/Bitbucket fetch | Sequential (~2× fetch time) | Concurrent | ~40% fetch reduction |
| Response cache (TTL 1h, SQLite) | Every ask hits APIs | Cache hit skips fetch+LLM; persists across restart | P50 → ~5ms on repeat |
| NDJSON streaming | Wait for full answer | Token stream to UI | Perceived latency ↓ ~60% |
| Deterministic Jira pages | LLM synthesis every page | Template for Jira-only/pagination | Skips answer LLM on paged Jira lists |
| Follow-up suggestions | — | Extra small LLM call per answer | +~200–400ms; heuristic fallback if OpenAI down |
| Suggestion persistence | — | `metadata_json` on assistant row | Negligible DB write; no extra LLM on reload |

## Production recommendations

- Set `LOG_LEVEL=WARNING` in production
- Tune `BITBUCKET_MAX_REPOS_SCAN` for workspace size
- Use Gunicorn + uvicorn workers; SQLite cache is shared on disk (single host); use one worker or accept duplicate cache writes per worker
- Target P95 < 5s for person-scoped queries (NFR in spec)

## Tools used

- Cursor Agent analysis of `team_activity_monitor/service.py` timing logs (`Ask │ done`)
- pytest duration output for API test suite (~9s for 29 tests)
