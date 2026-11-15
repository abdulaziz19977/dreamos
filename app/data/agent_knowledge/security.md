# Application security review (checklist — OWASP-based, DEFENSIVE, owner's own systems only)

## Map the attack surface first
- Inputs (forms, query/params, headers, uploads, APIs), auth & sessions, admin areas, DB access, file handling, third-party calls, secrets, dependencies.

## OWASP Top 10 — check each
1. Broken access control / IDOR: every protected action checks authn AND authz; no object access by guessing ids; no privilege escalation.
2. Cryptographic failures: HTTPS everywhere, no secrets in code/logs, strong hashing (bcrypt/argon2) for passwords, no weak/custom crypto.
3. Injection: SQL (parameterized queries/ORM, never concat), command, LDAP, NoSQL. Validate+allowlist input.
4. Insecure design: rate limits, lockout, business-logic abuse.
5. Security misconfiguration: default creds, debug on in prod, open directory listing, verbose errors, missing security headers (CSP, HSTS, X-Frame-Options, X-Content-Type-Options).
6. Vulnerable/outdated components: list dependencies + versions, check known CVEs (OSV/NVD), upgrade.
7. Auth failures: session fixation, weak/no MFA, predictable tokens, no logout/expiry.
8. Integrity failures: unsigned updates, insecure deserialization.
9. Logging/monitoring gaps for security events.
10. SSRF: validate/allowlist outbound URLs; block internal metadata endpoints.
- Also: XSS (encode output, CSP), CSRF (tokens on state-changing requests), path traversal / unrestricted upload, open redirects.

## Confirm safely, then fix
- Demonstrate a finding ONLY in the owner's dev/local copy, minimal + non-destructive (e.g. a failing security test showing an authz gap). Never destructive/data-stealing/DoS, never prod, never reusable exploit or malware.
- For each: location, why exploitable, severity (critical/high/med/low), fix. Then patch at the root and re-run the security test to confirm it's closed.

## HARD LIMITS
- Owner's own systems only. Never attack/scan anyone else's. Never produce working exploits, malware, or credential-stealers. Never disable security controls. Secrets stay hidden.
