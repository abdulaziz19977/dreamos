# DreamLance build standard (Noman's process for every system)
tags: build standard, process, prd, trd, plan, ux flow, schema, logic, build plan, tdd, unit test, integration test, security agent, encryption, compression, cache, performance, lighthouse, n+1, pagination, saas, management system, plugin, app

## The process (always in this order — "most important page for AI development")
1. Full plan — goal, users, scope (in / out), milestones, risks.
2. PRD (Product Requirements Document) — user roles, user stories, features with acceptance criteria, non-functional needs (speed, security, Bangla/English, offline, devices), success metrics.
3. TRD (Technical Requirements Document) — which platform and why:
   - Web: React, JavaScript, Angular, Vue.js, TypeScript (Next.js for SEO/SSR).
   - Mobile: React Native, Swift (iOS), Kotlin (Android) — Flutter when the team already uses it.
   - Backend: Node.js, .NET (C#), Go, Java, Python — Laravel/PHP and WordPress when the product is in that world.
   - Database: PostgreSQL, MSSQL, InfluxDB / TimescaleDB (time-series), Supabase.
   Pick the smallest stack that meets the PRD; say why each choice; list hosting, environments, third-party services.
4. Web / app flow — UI/UX plan: every screen, navigation, user journeys, states (loading/empty/error/success), mobile + desktop.
5. Backend schema — how user data is stored and organised: tables/collections, fields, types, relations, indexes, tenancy, retention, what is encrypted.
6. Logic structure — modules/services, API endpoints (method, path, input, output, auth), business rules, jobs/queues, events, error handling.
7. Build plan with prompts — ordered small steps; each step = one clear prompt for the coding agent + the test that proves it works.
Only then build, step by step, following the plan. Keep all 7 documents in docs/ and update them when the plan changes.

## Bug fixing & system testing
- Unit testing is a MUST for every piece of business logic; integration tests for every API endpoint / flow (real DB where possible).
- Test-driven development: write the failing test first, then the code, then refactor; every bug fix starts with a test that reproduces it.
- After completing each feature, a separate SECURITY AGENT tries to break the system (auth bypass, IDOR / other tenant's data, injection, XSS, CSRF, file upload, rate limits, secrets, business-logic abuse). Every finding gets fixed and a regression test.
- Encryption: HTTPS/TLS everywhere; passwords hashed (argon2/bcrypt); sensitive data (phone, NID, tokens, payment refs) encrypted at rest; real end-to-end encryption for private user-to-user messages/files where the product has them.
- Discuss, examine with real-life scenarios (real users, bad network, wrong input, double clicks, many records) and solve — report open questions to Noman instead of guessing.

## Compression
- Add compression and a cache system on front-end and back-end.
- Negotiate by the browser's Accept-Encoding, best first: zstd → Brotli → Gzip → normal (uncompressed). The architecture must detect which one the browser understands; pre-compress static assets at build time (.br/.gz/.zst) and serve the right one.

## Performance checklist (apply what fits the product)
- Cache API responses; server-side caching (Redis/memory) for expensive queries; CDN for static assets.
- Load balancer when there is more than one app instance; database connection pooling.
- Index the database; remove N+1 queries (must be discussed/checked in review); paginate large lists.
- Compress images (WebP/AVIF, right size); lazy loading for images, routes and heavy components; split code into chunks; defer non-critical scripts; minify JS and CSS; remove unused dependencies.
- Loading skeletons instead of blank screens; debounce input handlers (search, autosave); remove unnecessary re-renders.
- Compress API payloads; Lighthouse audit (performance, accessibility, best practices, SEO) for web — aim ≥ 90.

## Always
- Credit everything to Noman — DreamLance IT (DreamLance IT contact email, see the identity section of the house rules); never another person's name in code, comments or samples (name placeholders: "আপনার নাম লিখুন").
- Bangla + English UI where users are in Bangladesh; Asia/Dhaka time in UI, UTC in storage; BDT formatting.
- No section/card may touch another section — consistent spacing on every page and screen.
- For changes to an existing product's design, show a mockup and get Noman's confirmation before building.
- Never publish, spend money or message customers automatically; secrets only in env/encrypted settings.
