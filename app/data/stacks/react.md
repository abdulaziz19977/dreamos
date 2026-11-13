# React web app (Vite + TypeScript)
tags: react, reactjs, react js, jsx, tsx, vite, single page app, typescript react
detect: package.json:react
tools: node, npm
scaffold: npm create vite@latest {name} -- --template react-ts
verify: npm run lint --if-present && CI=true npm test --if-present && npm run build

## Structure
- src/main.tsx (entry), src/App.tsx (routes), src/pages/*, src/components/* (small, reusable), src/features/<feature>/* (screen + hooks + api for one feature), src/lib/api.ts (one fetch wrapper: base URL from import.meta.env.VITE_API_URL, JSON, auth header, error → thrown Error with message), src/styles/.
- Routing: react-router v6+ (createBrowserRouter). Server data: TanStack Query (cache, loading/error states) — not useEffect+fetch everywhere. Forms: react-hook-form + zod schemas (same schema validates API payloads).
- State: local state first, context for auth/theme, Zustand only for real shared client state. No Redux unless the project already uses it.

## Conventions
- TypeScript strict; no `any` in new code; types for API responses in src/types.
- Components: function components + hooks, one component per file, props typed; lists keyed by stable id, never index.
- Env: only VITE_* vars reach the browser — never put secrets there.
- Accessibility: semantic elements (button not div), labels on inputs, focus visible, aria-live for toasts.
- Every data screen has loading (skeleton), empty (helpful text + action) and error (message + retry) states.

## Testing & verify
- Vitest + @testing-library/react (+ jsdom). Test user behaviour (click, type, see text), not implementation.
- `npm run build` must pass (type errors fail the build). Add an e2e smoke (Playwright) for login + main flow when there is a backend.

## Gotchas
- StrictMode runs effects twice in dev — effects must be idempotent (clean up subscriptions/timers).
- Stale closures in setInterval/listeners → use functional setState or refs.
- Big bundles: lazy-load routes (React.lazy + Suspense); images with width/height to avoid layout shift.
- SPA on shared hosting needs a rewrite to index.html (.htaccess / Netlify _redirects / nginx try_files).
