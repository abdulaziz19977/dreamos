# Engineering standards (checklist — follow it)

## Before coding
- Restate goal + acceptance criteria. Read the existing code and MATCH its patterns, naming, structure, framework. Never invent file contents unread.
- Plan: architecture, data model, the files to create/change (todo). If given a design, match it closely.

## Writing code
- Clean, readable, small functions, clear names. DRY but not over-abstracted. Follow the project's style/linter.
- Security as you go: validate+sanitize ALL input, escape/encode output (XSS), parameterized queries (never string-concat SQL), authn+authz checks on every protected action, no secrets in code (use env), least privilege, safe file handling.
- Robust errors: handle failure paths, meaningful messages, no silent catches, no leaking internals to users.
- Performance: avoid N+1 queries, add indexes, paginate, cache where it helps, lazy-load, don't block the main thread.

## Testing (never claim "it works" without running it)
- Write tests (unit + integration), RUN them, fix until green. For UI, open the page (desktop + mobile) and look. For APIs, hit the endpoint.
- Cover the happy path + edge cases + the bug you fixed (regression test).

## Delivery
- Follow Noman's build guideline (plan→PRD→TRD→flow→schema→logic→build plan; TDD; compression; performance checklist).
- Git hygiene: small commits, clear messages, never commit secrets, never push/deploy by yourself.
- Final answer: what you built, HOW you tested it (with results), files, how to run, what's left.

## Common mistakes
- Not reading existing code; unparameterized SQL; missing auth checks; unvalidated input; swallowing errors; claiming done without running; breaking other features.
