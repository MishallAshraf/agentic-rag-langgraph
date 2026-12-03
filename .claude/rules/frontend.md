---
paths:
  - "frontend/**"
---

# Working in frontend/

- React + TypeScript + Vite. Check with `npx tsc -b`, `npm run lint` (oxlint) and `npm run check:math` from `frontend/`; CI runs all three.
- Model text is rendered by `src/markdown.tsx`, never as HTML (`dangerouslySetInnerHTML` is not used), so neither a model nor a quoted document can inject markup.
- No new npm package without asking: each one is a download and a supply-chain risk.
- The API client is `src/api.ts`; routes are under `/v1`.
