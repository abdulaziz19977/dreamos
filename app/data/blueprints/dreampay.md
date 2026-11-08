# DreamPay blueprint
tags: dreampay, payment automation, payment gateway, bkash, nagad, rocket, upay, sms verification, trxid, uddoktapay, zinipay, paymently, checkout, webhook, woocommerce plugin, whmcs, laravel, saas, self-hosted, android sms forwarder, unique amount, bangla qr, refund, multi-brand

## What it is
Payment automation script in the style of UddoktaPay / ZiniPay. Money goes straight to the merchant's own bKash/Nagad/Rocket/Upay/Cellfin/Pathao Pay numbers (SMS-verified) or through their merchant APIs and card gateways. DreamPay is software only and never holds funds. Same code runs in two modes: self-hosted (sold with a licence) and hosted SaaS (sign-up, trial, monthly plans billed through the platform's own DreamPay brand).

## Stack & architecture
- Laravel 12, PHP 8.2+ (8.3 in production), MySQL/MariaDB (tests also on SQLite). Blade UI, Bangla + English language files.
- Mode switch in env: `DREAMPAY_MODE=self_hosted|hosted`; licence enforcement flag for self-hosted; platform brand #1 is used for plan billing in hosted mode.
- Multi-tenant (hosted): accounts with full data isolation; brands per account; custom domains per brand (a custom domain shows only its own brand; `/` there is a brand landing page).
- Cron every minute: `artisan schedule:run` (queue work, alerts, pruning, webhook retries).
- Android companion app (no AndroidX, minSdk 24, targetSdk 35): pairs with the server through a device API and forwards payment SMS and bKash/Nagad app notifications. Release key must be kept forever — every update must be signed with it.
- Plugins share a common PHP core library (DreamPayCore) so 16+ platform plugins reuse one client.

## Modules & features checklist
- **SMS engine:** editable templates + heuristic parser; matching by TrxID, Reference code (DPXXXXX), sender number, or unique amount; official sender-ID check; balance continuity check (only trusts checked balances, `balance_ok`); duplicate/TrxID-reuse refusal; unknown formats held for review; fake app notifications flagged by package name; paused phones are read and balance-checked but never matched.
- **Smart verification (opt-in per brand):** late/out-of-order SMS linked by balance (max 5 held, 48 h); a lost SMS can be covered by the app notification of the same payment; releasing a held SMS re-checks the ones after it.
- **Per-method matching rules:** Bangla QR with unique amount per checkout (slots, decimal or integer mode), rotating account numbers, payment window, under/over tolerance, hold above an amount for manual approval, "allow pending", fixed/% discount and fees, pause hours (overnight QR restrictions), receipt upload, replicate a method.
- **Gateways:** bKash Tokenized + older Checkout (iframe) API, Nagad, Upay, Rocket Bill Pay, SSLCommerz, Stripe, PayPal, Paddle, Cryptomus, Perfect Money, PayStation, Binance Pay, EBL Skypay/MPGS, DGePay (beta), manual bank list and manual wallets (PayPal, Payoneer, Wise, Skrill…).
- **Currencies:** BDT and USD kept separately in every total; USD checkouts payable in BDT/EGP/INR/PKR/AED/SAR/MYR at a brand rate (rates < 1 refused — typed the wrong way round). Fees, limits and holds computed in BDT.
- **Payment states:** Initiated, Pending, Completed, Held, Voided, Rejected, Cancelled, Partly refunded, Refunded, Trashed. A voided/rejected/cancelled payment is never completed by a late gateway callback — late money is flagged for a person.
- **Checkout:** two steps (method tile grid → method step opens immediately); desktop left column to switch methods, mobile swipe chips; number, exact amount and Reference with copy buttons; TrxID box always visible; countdown; screenshot proof; dark theme; brand language; official method logos uploaded by the admin (merchant logo wins).
- **APIs:** UddoktaPay-compatible API, ZiniPay-style trx verify/confirm, signed webhooks with retry (resend marks older copies superseded), test keys (`test_` prefix, Simulate buttons, excluded from reports/limits/matching, pruned after 3 days, `X-DreamPay-Mode: test` header), API key abilities, IP allowlist and expiry.
- **Business tools:** invoices (part payments, per-item VAT/discount, shipping, merge tags), payment links (image, quantity), customers (block, portal link `/c/{token}`, source filter), multi-brand, staff roles + saved custom roles, alerts, reports (overview, revenue 12 months, methods, refunds, customers; net of refunds, per currency), SMS inbox (trash/restore, mark used, bulk ignore/re-parse, "use for a payment" with amount check), activity log, Telegram bot (`/link`, `/today`, `/status`, dedupe `update_id`).
- **Account security:** TOTP 2FA (own RFC 6238), recovery codes, passkeys (WebAuthn, RP = APP_URL host), login history, signed-in browsers list with per-browser sign-out, "sign out other devices", current password required for email/password/2FA changes.
- **Hosted SaaS:** sign-up, 14-day trial (trial days kept on first purchase), plans with feature gates (custom domain, roles, integrations not on Starter), opt-in overage per extra payment, suspended accounts can't pay their way back, platform admin, public website pages (demo sandbox, Bangla developer docs, download page, status, changelog, legal pages), Meta Pixel CAPI (token encrypted, test payments never sent).
- **Integrations/plugins:** WooCommerce (with self-updater from a JSON manifest), WHMCS, SMM panel, PHP SDK, Shopify signed "Pay now" link → orderMarkAsPaid, LogicBoxes/ResellerClub gateway (MD5 checksums), EDD, PMPro, Tutor LMS, Blesta, Clientexec, WiseCP, Perfex, Paymenter, FOSSBilling, Magento 2, PrestaShop, OpenCart 3/4, Drupal Commerce, VirtueMart, HikaShop.

## Data model
- accounts/tenants → brands (domain, language, theme, rates, logos) → payment_methods (kind personal/merchant/agent, numbers, rules JSON).
- payments (amount, currency, status, method, reference, trx_id, sms_message_id, refunded_amount, test flag), refunds.
- sms_messages (sender, body, parsed amount/trx/balance, `balance_ok`, payment_id, trashed), devices (paired phones, last balance, paused).
- invoices + items, payment_links, customers, api_keys (abilities, ip allowlist, expiry, test/live), webhooks + deliveries, staff/roles, plans/subscriptions/usage, activity_log, sessions.

## Integrations
- Gateway keys and MFS numbers are stored per brand in settings (encrypted), never in code. Pixel token encrypted.
- Webhooks are HMAC-signed; test webhooks signed with the test key.
- WooCommerce plugin reports its version through the API User-Agent; the merchant dashboard shows an update notice when it is older than the configured version.

## Build order
1. Core payments + SMS parser + device pairing + checkout + UddoktaPay-compatible API + webhooks.
2. Gateways (bKash Tokenized, Nagad, SSLCommerz, Stripe…), invoices, links, customers, reports.
3. Hosted mode: tenancy, sign-up, plans, billing via platform brand, admin.
4. Test mode, 2FA, public website, demo sandbox.
5. Matching rules (unique amount / QR / rotation / holds / tolerances), more providers, currencies.
6. Smart verification, plugins on a shared core, Android app release.

## Gotchas & fixes learned
- A payment held for approval must keep its SMS reserved (`sms_message_id` / `sms.payment_id`) so no other order can consume it.
- Amount-mismatch alerts must be sent once, not every cron tick.
- A fake-sender SMS must never become the reference balance for later checks (regression test added).
- Integer unique-amount mode must give exactly the slot count.
- Use a named rate limiter per route — the old `throttle:N,M` shared one per-IP counter across routes. Return 429s in the customer's language; API 429 as `{status:false}`.
- `TRUSTED_PROXIES` must be read from env or client IPs are wrong behind proxies.
- Duplicate invoice number → form error, not 500. Unreachable Shopify → friendly 502.
- Never ship a fixed `APP_KEY` in the release zip `.env` (it happened once); ship it blank so each install generates its own.
- Billing quirk to decide explicitly: does the monthly "payments" limit count every checkout opened or only paid ones? Write it on the billing page.
- Totals in dashboards/reports must be net of refunds and split per currency; test payments must not create customers.
- Plugin v1.0 had no updater, so every shop had to upload v1.1 by hand — ship a self-updater in version 1.
- Deploying on shared cPanel without SSH: upload update zip, extract with the cPanel API, run migrations via a temporary one-off cron line, then remove the line and helper files. Files saved via FormData get CRLF line endings — send `save_file_content` a URLSearchParams body.
- Courier/MFS SMS wording differs per provider; confirm on real phones (bKash and Nagad have real samples; others best-effort).

## Testing & deploy checklist
- Feature tests on SQLite and MariaDB (300+), plugin suites per platform, fresh install from zip (hosted + self-hosted), upgrade migration from previous version.
- Independent security review every release; regression test for every finding.
- Live check without real money: test account, simulated paired phone, SMS with Reference code auto-completes, TrxID submit, held-SMS release, refund API, signed webhook 200, plan checkout, every admin page as superadmin and tenant (tenant gets 403 on platform pages).
- Before deploy: code backup zip; after: public pages + admin pages 200, CSS/favicon served, API returns JSON 401 unauthenticated, no new log errors.

## Security notes
- Anti-fraud blocks: fake sender held, balance jump held, TrxID reuse refused, duplicate SMS de-duplicated; suspicious SMS needs "I checked" before manual use.
- API keys with scopes/expiry/IP allowlist; test and live keys strictly separated.
- `.env` must be chmod 600; `APP_DEBUG=false`.
- Revoked sessions refused on next request even if the session row was pruned.
- Domain-verification files served only on a tenant's own domain.
- Terms/privacy/refund need a lawyer; the product must state it never holds funds.
