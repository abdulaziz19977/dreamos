# OMP (Order Management Pro) WooCommerce plugin blueprint
tags: omp, order management pro, woocommerce, wordpress plugin, courier, steadfast, pathao, redx, fraud check, ivr, protiddhoni, whatsapp, sms, scan station, returns, inventory, accounting, commission, meta ads, attribution, advance payment, bkash, telegram bot, inbox addon, dropship addon, hpos, licence, bangladesh, cod

## What it is
A premium WooCommerce plugin for Bangladesh COD sellers that turns wp-admin into a full order-operations panel: confirm → courier booking → scan/ship → delivery/return → money reconciliation → accounting and reports. Sold per licence from the DreamLance licence server (DLS) on dreamlanceit.com; paid add-ons (Inbox, Dropship) and paid cloud services (fraud, IVR, SMS, AI) are switched on per licence.

## Stack & architecture
- WordPress 6.x + WooCommerce 10.x, PHP 7.4+ compatible, MariaDB/MySQL. Declared HPOS-compatible; every order query must work on both `posts` storage and HPOS (`wc_orders`).
- Admin UI = one React SPA (`assets/js/app.js`, hash routes like `#/dispatch/scan`, `#/reports/ads`, `#/inbox`) inside a wp-admin page, talking to ~160+ REST routes under `omp/v1`. Sidebar grouped like DreamOrder Cloud (Dashboard, Orders, Courier & delivery, Inventory, Conversations, Fraud & payments, Marketing, Accounting, Reports, Team & payroll, Settings); groups hide without permission.
- Code layout: `includes/modules/<area>/class-omp-*.php` (+ `*-rest.php` per module), e.g. `dispatch/class-omp-dispatch-scan.php`, `payments/class-omp-advance-gateway.php`, `reports/class-omp-meta-ads.php`, `orders/class-omp-screenshot-fill.php`, `telegram/*`. Autoload paths registered in `order-management-pro.php`; init + routes in `class-omp-plugin.php`; cleanup in `uninstall.php`.
- Custom tables prefixed `omp_` with a `DB_VERSION` + migration on version change. Background work through WP-Cron hooks (status sync, IVR retries, ads sync, low-stock, daily report, retention sweep).
- Cloud services (fraud, IVR, SMS, AI reply, shared Meta app) go through the DreamLance server, never directly to providers from the shop (server-only lock in an integrity-locked class; no filter/option can undo it).
- Add-ons are separate plugins (`omp-inbox`, `omp-dropship`) that register with `window.OMP.register()` / `OMP.ui` and check `OMP_License::has_addon()`; signed add-on list from the server.
- Build: a script refreshes an integrity manifest (file hashes + self-hash) — re-run it on every build or the integrity check fails.

## Modules & features checklist
- **Orders:** list/cache table (`omp_orders_cache`), incomplete/abandoned checkouts with recovery, follow-ups with badge, create order (staff), tags, tasks, notes, status history with `via` (panel/cron/api/webhook) and actor.
- **Create order extras:** fill from screenshot (Tesseract.js in browser, Bangla+English; only text lines go to server; phone normalised to 01XXXXXXXXX; SKU+qty parsing like "J-204 2 ta"; never overwrite typed values, offer "Use"; two numbers → staff picks).
- **Couriers:** Steadfast, Pathao (OAuth2), RedX (area id per order or method default), CarryBee, PaperFly, eCourier, Manual; auto-book on confirm; status webhooks + manual refresh + cron poll; bulk-upload export formats where COD = due, not total.
- **Dispatch rules:** one "never go backwards" transition function used by webhook, refresh and cron; `returned`/`lost` only via Receive; courier "unknown"/"pickup_cancelled" never cancels/loses the order.
- **Scan station:** ship scan (Pending/RTS with courier entry → Shipped) and return scan (good/damaged/missing per line); code can be order number, consignment, tracking, resend invoice `1234-R1`, or ID; 30-min own-scan undo; hand-over sheet print; per-order `GET_LOCK` + 1.5 s duplicate-scan ignore; option to stop courier webhooks auto-marking Shipped.
- **Returns:** receive by any code, double-receive refused, partial receive, write-offs, resend creates new stock movement.
- **Fraud & protection:** multi-courier success-rate lookup via server (24h shared cache), risk thresholds, flag/require advance/block, block lists (phone/IP/word), order-count and rapid/bot rules, IP rules (off by default on new installs — mobile users share IPs).
- **Advance payment:** Send Money + TrxID verification queue and/or WooCommerce online gateways via a child "payment order"; tags Full paid / Delivery charge paid / Advance paid; COD reduced; refund or forfeit on cancel; `{pay_link}` in messages.
- **IVR confirmation calls:** dynamic flow with DTMF keys (1 = confirm/RTS, 2 = follow-up), quiet hours (22:00–09:00), one call in flight per phone, retries skipped once order resolved, per-minute billing from wallet.
- **Messaging:** WhatsApp Cloud API template notifications per event (order received, advance needed, each dispatch status, incomplete checkout) with variable mapping, once per order, retries 10/20 min, delivery/read status; SMS only when server enables it; Telegram order agent (alerts + create order from photo/text with ✅ confirm).
- **Inventory:** WooCommerce stock as source of truth, variations counted correctly, shared parent stock labelled, low-stock alerts (de-dup until restocked), page cache purge after stock change.
- **Money:** courier cash reconciliation (owed / courier says / arrived), courier charges as cost, product profit from cost snapshot at sale time, accounting suite (transactions, accounts, vendors, liabilities, recurring, payroll, assets, budgets, VAT, forecast, annual, aging), sales commission earned on delivery with rate history.
- **Reports:** overview, products, staff actions vs outcomes, courier performance (thin samples marked), Meta Ads campaign quality (cancel rate, cost per delivered order, ROAS on delivered).
- **Tracking:** Meta CAPI with retry queue and shared event ids, GA4/GTM/Google Ads/TikTok, first-party attribution cookie for UTM/fbclid.
- **Admin:** staff roles + per-user overrides, branding/whitelabel, Bangla/English, per-feature help, licence page with "Check now".
- **Add-ons:** Inbox (Messenger/Instagram/WhatsApp, comments, leads board, tickets, broadcast, AI auto-reply with handover), Dropship & Reselling (suppliers, ledger, supplier-mode money formula).

## Data model (main)
- `omp_orders_cache` (indexed `order_number`), `omp_dispatch_orders` (indexed `tracking_code`), `omp_delivery_methods`, `omp_scan_log`, order status history, `omp_order_income` (link income rows to orders — exclude by link, not by category name), accounts (`account_name`), `omp_commission_rate_history` (valid_from/valid_to), `omp_ad_attribution`, `omp_ad_insights` (unique day+adset_id), fraud checks, notification logs, tracking events, IVR calls (carry cost), stock movements (ledger).
- Order meta: `_omp_advance_for` (payment-order marker, set BEFORE first save), `_omp_advance_paid`, `_omp_courier_cod_amount`, `_omp_redx_area_id`, line `_reduced_stock`, cost-price snapshot per line.
- Options: `omp_courier_auto_ship`, `omp_status_sync_seconds`, `omp_status_sync_max_orders`, `omp_ad_fx`; transients for locks (`omp_status_sync_running`).
- Inbox: conversations (ai_off, ai_paused_until, ai_pending, ai_handover, lead_stage, blocked_at…), messages (reply_to_mid, ai, ai_meta), tickets, tasks.

## Integrations
- Couriers: each driver against the courier's published API; settings-driven when no public docs (CarryBee). Mask passwords/secrets/tokens in courier API logs at write time.
- Fraud data: via server (DreamCheck primary, other provider backup) returned in one normalized format so shop code never changes.
- IVR (Protiddhoni via server): campaign type `ivr` + flow id; the webhook only carries src + key (no phone) → match to the latest call in 15 min; ask provider for mobile/campaign id.
- Meta: Marketing API (ads_read System User token, encrypted), versioned via filter; WhatsApp Cloud API templates billed to the shop's own WABA; shared DreamLance Meta app for one-click connect (server relays webhooks with HMAC).
- WooCommerce gateways for advance payment (bKash merchant, SSLCommerz, Nagad, aamarPay…), never COD/bank/cheque.
- Telegram Bot API: `/link CODE` one-time pairing, secret header check, encrypted token.
- Keys always from settings, stored encrypted; never shown back by the settings API.

## Build order
1. Core plugin skeleton, licence client, REST namespace, React shell + permissions.
2. Orders cache + status history + create order.
3. Couriers (one driver at a time) + dispatch transition rules + webhooks/cron.
4. Returns + scan station + stock correctness.
5. Fraud/protection + advance payment.
6. Messaging (WhatsApp, IVR, SMS via server), then accounting/money, then reports and ads attribution.
7. Add-ons through the register API; cloud services via server.

## Gotchas & fixes learned
- **HPOS:** IP lives in `wc_orders.ip_address`, not post meta — "same IP" rules silently never worked on HPOS shops. Test every query on posts AND HPOS.
- **Stock double restock:** full return receive must clear WooCommerce's "stock reduced" flag and line `_reduced_stock`; restock only up to `_reduced_stock`. Moving Pending→Shipped/Delivered must call `wc_maybe_reduce_stock_levels`.
- **Inventory counts:** count only live products + variations of live products; a variable product is in stock if any variation is buyable; "set exact number" must handle parent-managed stock; use WooCommerce's own stock update; clear page caches (LiteSpeed, WP Rocket, W3TC, Super Cache, Woo) after change.
- **Money double count:** advance/online-paid money counted twice — courier account gets only net − prepaid. `accept()` needs a lock (double click/webhook race). No return charge if parcel never left.
- **Payment order pollution:** the child order for advance payment must be marked before first save so every `woocommerce_new_order` listener (cache, fraud, dispatch, attribution, emails, My Account) skips it; claim by transaction id so redirect + IPN credit once; handle gateways that only change status.
- **COD wrongly "paid":** processing COD orders get `date_paid`; use a real `paid_online()` check.
- **Cron:** time-budget status sync (oldest first, chunks of 40, ~50 s / 400 orders, overlap transient); stamp `last_status_check` even on failure; schedule cron after `init` (WP 6.7 "translation loaded too early"); unschedule all hooks with args on deactivate.
- **Retention:** purge debug tables (fraud checks, notification logs, tracking events) at 90 days in capped batches; never purge audit logs, stock ledger, status history, IVR calls, customer messages.
- **IVR:** quiet hours for retries; one in-flight call per phone (5-min stagger); skip scheduled retries once confirmed/cancelled; re-queue on temporary errors.
- **Licence:** treat server rate-limit/locked/5xx/`rest_*` as network errors (keep signed state, 3-day grace); allow 6h clock skew; add a "Check now" button — daily cron alone leaves add-ons off for a day.
- **Navigation:** test with real clicks; links missing `#` in href went to the site root on live. Hash-only tests miss it.
- **Security:** don't trust `X-Forwarded-For` unless behind a trusted proxy filter; rate-limit public capture endpoints and don't leak "order exists"; CSV export formula-safe; HTML-escape user text in bot messages; constant-time secret compare.
- **Staff report:** count actions (`via=panel` with a real user), separately from outcomes — cron/courier/IVR make most status changes.
- **Telegram photo matching:** perceptual dHash with Hamming distance; always preview + ✅ before creating; repeated tap must not duplicate.
- **Zip size:** shipping OCR engines adds ~6 MB; load them only when the feature is used, cache language data in IndexedDB; ship a non-SIMD core for old browsers.

## Testing & release checklist
- Real stack: WP + WooCommerce + MariaDB, both posts and HPOS shops; suites per area (licence, scan, money/stock, P&L/commission, ads, inbox, addon-update) run against the **shipped zip**.
- Race tests for scans/receives (parallel requests → one effect).
- Admin route sweep (every SPA route: no JS errors, no PHP warnings), phone width without sideways scroll.
- Fake provider endpoints (Graph API, Meta inbox, AI provider) for offline tests; one small real test per gateway/courier before go-live.
- Release: bump version + DB version, regenerate integrity manifest, publish on licence server Releases (validates zip, versions, manifest), keep rollback (Make current).

## Security notes
- Capabilities per screen (`omp_manage_orders`, `omp_manage_dispatch`, `omp_receive_returns`…) on every REST route; nonces in the SPA.
- Secrets encrypted at rest; never echoed to UI or logs; webhook signatures verified (Meta X-Hub-Signature-256, Telegram secret header).
- Server-only cloud services prevent shops bypassing billing; keys sent by shops are ignored.
- Never let filters/options/constants override licence decisions (see wordpress-plugin-patterns).
