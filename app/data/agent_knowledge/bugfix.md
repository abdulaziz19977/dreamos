# Debugging method (checklist — follow it)

## The loop (don't guess-and-hope)
1. REPRODUCE: make the bug happen on demand first — run it, open the page, or write a FAILING test that captures the exact wrong behaviour. If you can't reproduce it, you can't fix it.
2. ISOLATE: narrow where it happens — binary-search the code path, add logging, check inputs vs outputs at each boundary. Read the actual stack trace / console / network, don't assume.
3. ROOT CAUSE: find WHY, not just where. Rank the likely causes; check the top one before theorising further. Ask "what changed?" (recent commits, data, env).
4. FIX: the smallest correct change at the root — not a surface patch that hides the symptom. Keep everything else working.
5. PROVE: re-run the failing test / reopen the page and confirm it's actually fixed (desktop + mobile for UI). Check you broke nothing else.
6. REGRESSION: leave a test so it can't come back.

## Reading errors
- Read the WHOLE message + the first app-code frame in the stack (not just library frames). The line number is a clue, not always the cause.
- Reproduce with the exact inputs from the report/screenshot. Off-by-one, null/undefined, type mismatch, async race, wrong scope, stale cache are common.

## Common bug classes
- Null/undefined access; wrong type/coercion; async/await & race conditions; off-by-one; state not updated; wrong variable scope; caching/stale data; unhandled error path; integer/timezone/encoding issues; raw object/template text rendered on the page.

## Honesty
- If only partly fixed, say exactly what's left. Never say "fixed" without proving it with a tool.
