# DreamCheck (courier fraud-check) blueprint
tags: dreamcheck, fraud check, courier history, bdcourier, steadfast, pathao, redx, paperfly, carrybee, ecourier, success rate, risk score, phone lookup, cod fraud, bangladesh ecommerce, laravel, api, woocommerce plugin, rate limit, cooldown, account rotation

## What it is
A bdcourier.com-style platform: a seller types a customer's phone number and sees that number's parcel history across Bangladeshi couriers (total, delivered, cancelled, success %), a risk level and community reports, before shipping a COD order. Sold as a subscription with a free public check; also used as the fraud-data provider for EcomSuite/OMP shops through an API.

## Stack & architecture
- Laravel 12, PHP 8.3, MariaDB 10.11, cron `schedule:run` every minute (queue, daily backup 03:30, pruning, reminders). PWA.
- **Built-in data model (chosen):** sellers never add API keys. The admin adds courier merchant accounts (up to 10 per courier/provider, `slot` column on `courier_accounts`). Lookups rotate accounts round-robin (cache counter `fc:rr:{source}`), fail over on error/rate limit, and share a result cache so the same number is not re-queried.
- Optional: a seller may add their own courier account; it is used first for their own searches.
- Driver per source behind one interface; a `pick()` step merges sources into one answer.

## Modules & features checklist
- Phone lookup (normalise any format to 01XXXXXXXXX), per-courier breakdown + summary, risk level/label/advice, community reports (sellers report fake orders).
- Free public check (3 per IP per day), signed share links, print/PDF.
- Plans with 3/6/12-month discounts and a short trial; payments via manual bKash/Nagad/Rocket + SSLCommerz.
- Seller dashboard, history, API keys (live/test), usage log; admin: courier accounts with `last_error`, cooldown status, users, payments.
- REST API: `GET /api/v1/check?phone=` with `Authorization: Bearer <key>` → `data.summary`, `data.couriers`, `data.risk`, reports. Supports `skip=pathao,steadfast` so a caller that already has its own courier data does not double count (skipped sources are not queried, removed from the answer and excluded from community data).
- WooCommerce plugin (order-screen check).
- Not built: OTP verification (needs an SMS gateway).

## Data model
- users/sellers, plans/subscriptions/payments, api_keys, lookups (phone, result JSON, source, cached_at), reports (phone, reason, seller), courier_accounts (courier, slot, credentials encrypted, last_error, active), source cooldowns (cache keys `fc:cool:{account_id}`), usage log.

## Integrations (how each courier source behaves — these change without notice)
- Pathao, Paperfly: direct drivers, stable in testing.
- BD Courier: aggregator; also fills Steadfast counts.
- RedX: answers HTTP 400 *with a valid body* — the driver must trust the body, not the status code.
- Carrybee: endpoint moved to `GET {api}/api/v2/businesses/{biz}/customers/{phone}`; old `/fraud-check` path returns "Invalid path"; a 404 means a new customer → show zero counts.
- Steadfast: old `GET /fraud_check/{phone}` was deprecated and silently returns zeros; use `GET /fraud_check/score/{phone}` → `delivery_ratio`, `volume_band`, `total_reports` (rating + report count, no parcel counts — counts come from BD Courier). ~18 searches per account per day.
- FraudBD: optional provider (account verification can fail on their side).
- RedX/Paperfly/Carrybee drivers use merchant-panel internal APIs and break when couriers change them — monitor and patch.
- Consumers (EcomSuite, OMP licence server): DreamCheck is primary, another provider (BD Courier) is the fallback on network/5xx/401/403/429; stop on 400/422 (bad number). The answer is translated server-side into the BD Courier format so old shop plugins read it unchanged. Shared 24 h cache.

## Build order
1. Phone normaliser, driver interface, 2-3 drivers, merge + risk, result cache.
2. Seller accounts, plans, payments, free public check with IP limit.
3. API + keys + usage log, WooCommerce plugin.
4. Built-in account rotation, cooldowns, failover, admin courier page.
5. Community reports, share links, PDF, PWA; `skip` param for API consumers.

## Gotchas & fixes learned
- A deprecated courier endpoint returning zeros is worse than an error: it poisons the cache. When a source changes, clear the wrong cached "0" results.
- In `pick()`, an official source that returns 0 must not outrank another source that has counts.
- On a daily-limit error, put the account in a cooldown until midnight (`SourceCooldown`) and use the other accounts; an "account inactive" (e.g. negative balance) gets a multi-hour cooldown and an admin alert.
- If every account fails, the seller sees a generic message; the admin sees each account's real `last_error`.
- Per-account daily limits mean scale needs many accounts or relying on the aggregator for that courier.
- Legal/ToS: reselling aggregator or courier data can break their terms and they can detect it (token, volume, server IP). Get written permission; use separate non-business merchant accounts for lookups.
- Shared cPanel patching: upload a base64 tar.gz via the file manager API, verify md5, extract; strip CRLF (`tr -d '\r\n'`) before decoding; run config/route/view cache afterwards. Use the app's own backup command, not raw mysqldump. Diff against the server copy first if another session also edits the same files.
- Shop-side integration: make the fraud checker ON by default when the platform provider is configured — a default-off toggle made it look broken.

## Testing & deploy checklist
- Unit tests per driver with recorded responses (including odd status codes), merge/pick rules, cooldown + rotation, API auth, skip param (75+ tests).
- Live check on a sample number after any courier change: every source returns data, totals and success % plausible.
- HTTPS + HSTS + http→https 301; strong admin password; admin 2FA available.

## Security notes
- Courier credentials encrypted at rest; never shown back in the UI.
- Rate limits on public check and API; signed share links.
- Store only what is needed (phone + aggregated counts); privacy policy and terms reviewed by a lawyer before selling.
- Move off shared hosting to a clean account/VPS before scaling.
