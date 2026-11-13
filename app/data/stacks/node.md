# Node.js backend (TypeScript: Express / Fastify / NestJS)
tags: node, nodejs, node js, express, fastify, nestjs, javascript backend, typescript backend, socket.io
detect: package.json:express,fastify,@nestjs/core,koa,hono
tools: node, npm
scaffold: npm init -y && npm i fastify zod && npm i -D typescript tsx vitest @types/node
verify: npm run lint --if-present && CI=true npm test --if-present && npm run build --if-present

## Structure
- src/server.ts (app + listen), src/routes/<resource>.ts, src/services/* (business logic), src/db/* (Prisma/Drizzle/Knex + migrations), src/middleware/* (auth, errors, rate limit), src/config.ts (env parsed with zod once; crash on missing env).
- NestJS for big teams/modules (modules, controllers, providers, DTOs with class-validator).

## Conventions
- Validate every request body/query with zod (or Nest DTOs) → 400 with field errors.
- Central error handler: never leak stack traces; log with pino (request id).
- Auth: short-lived JWT access + httpOnly refresh cookie, or sessions; passwords with argon2/bcrypt; role checks in middleware.
- DB access only through the data layer; transactions for multi-step writes; pagination on every list endpoint.
- Long jobs → queue (BullMQ + Redis); webhooks verified by signature and processed idempotently.

## Testing & verify
- Vitest/Jest + supertest (or fastify.inject) against a test DB; one test per endpoint happy path + auth + validation.
- `tsc` build must pass; `npm audit --omit=dev` before release.

## Gotchas
- Unhandled promise rejections crash the process → async error middleware / fastify handles promises.
- CORS: allow only known origins; credentials need explicit origin, not "*".
- Don't block the event loop (big JSON, crypto sync, image work) → worker/queue.
