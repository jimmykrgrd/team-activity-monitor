# Harness Trace — Task T7: React + Tailwind Frontend

**Cycle:** Brainstorm → Plan → Implement → Verify

## Brainstorm

- Migrate vanilla `public/` to React + Tailwind per assessment recommendation
- Keep streaming NDJSON UX; add auth gate

## Plan

- Vite + React 19 + Tailwind 3 (v4 native binding failed on macOS — documented workaround)
- Components: AuthPanel, ChatPanel, api.js token helpers
- Vitest for localStorage token utilities

## Implement

- `frontend/src/App.jsx` auth bootstrap
- Verify integrations button wired (was dead code in old HTML)
- `npm run build` → `frontend/dist` served by FastAPI

## Verify

```bash
cd frontend && npm run build && npm test
# build OK, 1 vitest passed
```

**AI led me astray:** Tailwind CSS v4 `@tailwindcss/oxide` failed with "Cannot find native binding" — had to downgrade to Tailwind 3 + PostCSS.
