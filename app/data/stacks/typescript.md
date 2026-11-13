# TypeScript (any project)
tags: typescript, typsript, tsconfig, javascript, vanilla js, es modules
detect: tsconfig.json
tools: node, npm
scaffold: npm init -y && npm i -D typescript && npx tsc --init --strict
verify: npx --no-install tsc --noEmit

## Conventions
- "strict": true, "noUncheckedIndexedAccess": true for new projects; no `any` (use unknown + narrowing); types at module boundaries (API, DB, props).
- Validate outside data at runtime (zod) and infer types from the schema — types alone do not check JSON from the network.
- ES modules, path aliases (@/), small modules with one job; prefer pure functions for business rules (easy to test).
- Plain JavaScript projects: add JSDoc types + `// @ts-check` instead of rewriting.

## Gotchas
- `as` casts hide bugs — use only after a runtime check.
- Date/Number from JSON are strings — parse explicitly.
