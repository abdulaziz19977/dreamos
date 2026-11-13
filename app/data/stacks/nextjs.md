# Next.js (React, App Router, TypeScript)
tags: nextjs, next js, next.js, seo react, app router, server components, vercel
detect: package.json:next
tools: node, npm
scaffold: npx create-next-app@latest {name} --ts --eslint --app --src-dir --import-alias "@/*" --use-npm
verify: npm run lint --if-present && CI=true npm test --if-present && npm run build

## Structure
- src/app/(routes)/page.tsx, layout.tsx, loading.tsx, error.tsx, not-found.tsx; route handlers in src/app/api/*/route.ts; src/components, src/lib (db, auth, utils), src/server (server-only code).
- Server Components by default; add "use client" only for interactivity. Data fetching in server components or route handlers; mutations via Server Actions with zod validation.
- SEO: metadata export per page (title, description, openGraph), sitemap.ts, robots.ts.

## Conventions
- Secrets only in server code (process.env without NEXT_PUBLIC_). Import "server-only" in modules that must never ship to the browser.
- DB: Prisma or Drizzle with PostgreSQL; one client instance (globalThis cache in dev).
- Images via next/image; fonts via next/font (no layout shift).

## Testing & verify
- Vitest/Jest for logic + components, Playwright for flows. `npm run build` must pass (type + lint errors fail).

## Gotchas
- Mixing server and client: passing functions/Dates/class instances from server to client components fails — pass plain JSON.
- fetch caching rules changed between versions: set `cache`/`revalidate` explicitly.
- Static export (`output: "export"`) has no API routes/Server Actions — choose before building.
