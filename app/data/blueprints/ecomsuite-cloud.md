# EcomSuite Cloud (DreamOrder Cloud) blueprint
tags: ecomsuite, dreamorder, multi-tenant, saas, laravel, ecommerce, bangladesh, f-commerce, order management, courier, pathao, steadfast, redx, fraud, cod, storefront, themes, woocommerce connector, shopify, inventory, accounting, hrm, payroll, ivr, page cache, redis, queue, cloudpanel, vps, custom domain, subscription, billing, wallet

## What it is
Hosted multi-tenant SaaS for Bangladeshi online sellers: own storefront (themes, landing pages) + central order management for WooCommerce/Shopify/Facebook orders, couriers, fraud check, inbox/AI, call center, ads profit, accounting, HR. Competitors it is measured against: EcomDrive, OxioSoft, Zatiq, AiPraktor. Brand moved DreamOrder Cloud → EcomSuite (ecomsuite.app).

## Stack & architecture
- Laravel 12, PHP 8.3. Two UI generations existed: Inertia/React (first build) and Blade + Alpine (current Cloud build, no extra composer packages). Bangla-first UI with English toggle (strings in lang/i18n files, server text follows reader's language, Latin digits).
- Multi-tenancy: single DB, every business table has `tenant_id`; all composite indexes start with `tenant_id`. One user can belong to many businesses (business switcher, invitation per business). Roles (7) + per-permission overrides (~27 permissions).
- Hosts: marketing site, `app.` panel, `admin.` super admin, `{shop}.<domain>` wildcard storefronts, plus customer custom domains.
- Hosting path: cPanel (cron-driven) → Hostinger VPS with CloudPanel, MySQL 8.4, Redis (queue + cache + session, own DB numbers + key prefix because Redis is shared), systemd queue workers, Cloudflare in front (Full SSL, real-IP include in nginx).
- Queues: `critical`, `default`, `low`, plus separate `ai` queue. Fair share: max 2 running jobs per shop per job kind + per-minute caps (SMS 60, courier 60) + platform-wide per-provider limits.
- Storefront page cache: `bootstrap/pagecache.php` included from `public/index.php` serves anonymous visitors before Laravel boots (file or redis store). Never cache cart/checkout/account/logged-in/has-cart. Cached HTML has no CSRF token → forms fetch one on submit. Invalidate per shop on product/price/stock/theme/setting/coupon change.
- Media layer: `MEDIA_DISK` public|s3 (Cloudflare R2 + CDN subdomain); uploads converted to WebP 400/800/1200 + srcset, EXIF stripped, auto-rotate; `media:migrate --to=s3` resumable.
- Settings: `platform_settings` table (encrypted values, wins over .env, cached, cleared on save). Per-shop settings via a settings service.

## Modules & features checklist
- Signup/onboarding: `/register` creates user + shop + trial instantly (no code wait), email verify later (link + 6-digit code), live subdomain availability check, honeypot, per-IP signup limits, `?plan=`/`?theme=` remembered. Login by password or one-time code. Account-recovery path wipes password + bumps session version (`EnsureSessionVersion` middleware).
- Account lifecycle: trial → Free (extra products hidden as drafts, never deleted), unverified shops closed then paused/deleted after notices, dormant shops stop jobs and wake on login/payment, delete after 90 days with notices + encrypted final export; never delete a shop that ever paid. First run after deploy = report-only.
- Storefront: 11+ themes (theme folder = theme.json with "kits", layout/home/card blade + scoped CSS), shared core pages themed by CSS variables; product-type kits (food, fashion, electronics, kids, gift, restaurant) add fields/units/variant presets/size charts; brands, reviews (verified buyer), store pages with templates, wishlist, live search, filters, pre-order, badges, flash sale countdown with scheduled price restore, free-delivery threshold, side cart, quick-order popup, landing pages `/l/{slug}` with own order form, offer popup, WhatsApp/Messenger buttons, SEO meta/OG/canonical, tracking (Meta Pixel, GA4, Google Ads, GTM, TikTok) via one `track()` helper, white-label footer credit by plan.
- Custom domains: nameserver method (zone created via Cloudflare API) or record method (A + CNAME to a connect host), Let's Encrypt via cron, poller every 10 min.
- Orders: 11 fixed statuses (New, No answer, On hold, Confirmed, Ready to ship, In transit, Delivered, Partly delivered, Returning, Returned, Cancelled); new-order modal (screenshot OCR fill, smart paste of customer message, Pathao city/zone/area auto-match, coupon), order drawer with timeline, history of the phone, risk score; bulk actions ≤500; CSV/Excel export (own xlsx writer); command palette Ctrl-K.
- Fraud: risk score 0–100 (block list, invalid number, past return rate, new customer, same IP many numbers, short address, night orders, big first order, network data from other shops) → auto hold / auto confirm / IVR only above score; checkout guard (blocked IP/device, fake number, max orders per IP/day, min courier success rate); device id cookie.
- Couriers: Pathao, Steadfast, RedX, Paperfly, eCourier, Carrybee, manual; auto-book on confirm (queued), send again (`-R1` refs, history kept), webhooks `/api/couriers/{courier}/{token}` matched by consignment → invoice → earlier parcel, last 20 webhook payloads kept; scan station (ship/return scan, camera BarcodeDetector, hand-over sheet); in-transit follow-up by zone.
- Inventory: grouped variations (same name = one product), warehouses incl. 3PL + city routing, stock in/out/set/transfer, stock links across stores, low-stock email/SMS, product cost at sale time on order_items.
- Payments/advance: bKash tokenized, Nagad (RSA), UddoktaPay, ZiniPay per business; WooCommerce "Pay" gateway in connector (full/delivery charge/fixed/% online, rest COD); public `/pay/{token}`; TrxID verify queue; refund/keep on cancel.
- Messaging: WhatsApp Cloud API notifications with 8 templates (submit to Meta from panel, status pills), SMS (provider cost + margin), Meta CAPI/TikTok events on confirm/deliver.
- Call center: Twilio softphone, SIP/WebRTC, Protiddhoni IVR with per-key actions, scheduled call rules, AI call review (transcribe + score).
- Ads: Meta ad accounts sync, real ROAS/profit after product+courier cost, budget advisor with Apply (read current budget, confirm, change), hourly analysis, attribution backfill.
- Automation: When → If → Then rules, wait step, signed outgoing webhooks with retries, dry run on an order.
- Accounting: cash book, accounts, pending income per delivered order, courier COD payouts, delivery charge by zone (suburb keywords before "Dhaka"), bills & vendors with aging, monthly recurring costs, budgets, cash forecast, VAT summary, fiscal year report (July start), assets with depreciation, net worth.
- HR: attendance clock in/out with breaks, shifts, leave, holidays, payroll + payslips, commission (earned on delivery), staff targets, work rules gate.
- Billing: plans with soft order limit + overage on next invoice, hard store/staff limits, trial, grace days then lock to billing (orders keep arriving), prorated plan change, prepaid cloud wallet for SMS/AI/fraud usage.
- Super admin: tenants, subscriptions, cloud services pricing, queue/database/media/server health pages, email tool (test send, SMTP check), Meta app config.
- Mobile: Flutter app (lifecycle banners and domain fields must be kept in sync with web changes).

## Data model (main)
tenants/businesses, users, business_user (role), invitations, plans, subscriptions, subscription_invoices, usage_charges, stores (woo/shopify/own), products (+variants by name, price, cost, attrs json, specs json, seo fields, brand_id, preorder), product_images, product_links, warehouses, stock_movements, orders (tenant_id, number, status, risk_score, device_id, landing_page_id, coupon_code, advance_paid, meta json), order_items (cost_price, category), order_incomes, customers, blocked_contacts, coupons, landing_pages, store_pages, brands, product_reviews, testimonials, couriers (per-business keys), courier settings/webhook log, gateways, advance requests, accounts/ledger entries/ledger_categories, bills, vendors, assets, staff_profiles, attendance, shifts, payroll, commission_rules, staff_payments, shop_daily_stats, store_daily_stats, flow_alerts, platform_settings, domains/domain certificates, whatsapp_notifications, ai_* tables (see AI inbox blueprint).

## Integrations
WooCommerce connector plugin (connection key; Action Scheduler sync; 15-min reconcile of missed orders; two-way status/courier/tracking write-back; checkout check endpoint with customer IP; visit beacon for funnel), Shopify app (webhooks + 30-min catch-up), couriers above, SMS gateways (BulkSMSBD etc.), Meta Graph (Messenger/IG/WhatsApp, Ads, CAPI; keep Graph version as a setting), TikTok events, Twilio, Protiddhoni, Anthropic/OpenAI/Gemini, Cloudflare API, R2, UddoktaPay/bKash/Nagad/ZiniPay. All keys from .env or encrypted platform/shop settings, never in code.

## Build order
0 foundation (tenancy, roles, auth) → 1 connectors (Woo, Shopify) → 2 orders → 3 courier + inventory → 4 fraud + advance payments → 5 SMS/WhatsApp/CAPI → 6 inbox → 7 call center → 8 AI → 9 ads profit → 10 automation → 11 HR/payroll → 12 accounting/reports → 13 billing/launch → storefront + themes → scale work (page cache, queues, indexes, daily stats, R2) → VPS move → custom domains/lifecycle.

## Gotchas & fixes learned
- MySQL migration with `->after('col')` pointing to a column from a later migration fails (SQLite ignores `after()`); left half-migrated schema. Never use `after()` across migrations; make migrations resumable/guarded; add repair migrations; run the suite on MariaDB/MySQL before shipping.
- A stray `.env.production` template on the server was loaded by `config:cache` → wrong DB creds, site 500. Never ship/leave `.env.production`; setup script must verify the cached DB user after `optimize`.
- Deploy zip missing `.env.example` broke setup mid-way; zip builder must refuse to build without it.
- Blade: a directive glued to a Latin letter (`bKash@endif`) is not compiled — keep a space before `@`.
- Inertia 2: `form.transform()` returns nothing; `form.transform(...).post()` throws → call separately.
- Dates between 00:00–06:00 Dhaka broke (UTC defaults): use business time zone for "today", month arrows, "not in future" rules; DB_TIMEZONE=+06:00 on import.
- cPanel file save via FormData converted line endings to CRLF and broke shell scripts → send as URLSearchParams; ship scripts that pick the newest update zip and never overwrite themselves while running.
- `trustProxies('*')` lets X-Forwarded-For forge IPs → restrict to Cloudflare ranges; page cache must ignore X-Forwarded-* to avoid poisoning.
- QUEUE_CONNECTION=sync made IVR run inline and 500 on provider errors; production must be async.
- Scale fixes: orders list 2.7–8 s → 0.2 s, dashboard 19 s → 0.15 s via tenant-first indexes and `shop_daily_stats`; per-process memo of platform settings cut /inbox from 86 to 37 queries; spread per-shop scheduled work across minutes, avoid :00, `onOneServer` + overlap locks; nightly batched log pruning.
- Webhooks need their own rate-limit buckets (courier/IVR/Meta bursts were refused).
- Repo/workspace loss once wiped local code and tests → always push to a private GitHub repo + keep a git bundle.
- Meta: auto messages only inside the 24 h window; message tags deprecated (Apr 2026); WhatsApp outside 24 h = approved templates only; BD utility templates charged; error 131042 = no payment method on WABA.
- Courier keys: count wrong-key attempts and stop before the courier locks the account.

## Testing & deploy checklist
- Feature tests on SQLite AND MariaDB/MySQL; "all pages" smoke as owner for several shops (0 server errors); `php -l`, `view:cache`, `route:cache`, `config:cache` pass.
- Independent review pass before live; fix and add regression tests.
- Deploy: backup DB → git pull as site user → setup script (migrate --force, caches, queue:restart, curl /login /up /health) → live smoke → read laravel.log. Rollback script ready; `/health` gate in deploy.
- Never go live without the owner's explicit "live koro".

## Security notes
Tenant isolation in every query and test; secrets encrypted in DB; signed URLs for buy/pay pages with throttles; idempotency keys for payments/webhooks (record before calling provider); verify every payment with the gateway (amount, ref, reuse); media served from random names with nosniff + sandbox CSP; scoped API keys; HMAC-signed outgoing webhooks; DKIM/SPF/DMARC for platform mail; no secrets in repo or chat.
