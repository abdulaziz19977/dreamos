# Food & grocery delivery (Jhatpot) blueprint
tags: jhatpot, food delivery, grocery delivery, foodpanda clone, restaurant, rider app, partner app, flutter, laravel, cod, live tracking, openstreetmap, leaflet, firebase push, vouchers, bonus balance, pharmacy, bangladesh, small town, meta pixel, conversions api

## What it is
A foodpanda-style delivery platform for a small Bangladeshi town: customer website + native customer app, rider app, restaurant partner app, admin panel. Food, grocery (bazar), parcel, pharmacy (only with a licensed partner), table booking, catering, group orders. Launch is cash-on-delivery with phone-number ordering (no OTP until an SMS gateway exists).

## Stack & architecture
- Laravel 12 / PHP 8.3, MySQL, Blade + plain JS panels (polling, because shared hosting can't run websockets), cron `schedule:run` every minute (queue, 03:30 backup, health watch).
- Apps: Flutter — customer (native, replaced an early web-view app), rider (native), partner/restaurant (native), admin (web-view of /admin). All signed with ONE fixed key; build number = CI run number so updates install over old ones.
- GitHub Actions builds APKs to an `apk` branch on every change under `apps/`; the deploy script copies them into `public/downloads/`. Preview builds go to a separate branch, never to the live one. Screenshot workflow renders screens from fixtures.
- Deploy: `scripts/deploy.sh` = git pull (read-only deploy key), composer, migrate, caches, copy APKs. `public/.htaccess` marked skip-worktree (host-specific PHP handler).
- Server-side pricing only (client never decides price); double-entry ledger; zones/areas.

## Modules & features checklist
- **Customer:** restaurants (search, cuisine filter, menu with option sheet), grocery (categories, cut choice, delivery slots, CSV prices, bazar-list photo), cart drawer with photos, favourites (works without login), checkout (server prices, area, saved addresses, GPS, delivery/pick-up, voucher picker, coupon, rider tip, referral, gift order, bonus balance), order tracking (status steps, live map, delivery code, chat with rider, cancel, rating, complaint with photos, make it weekly), offers & vouchers (claim into "my vouchers" by phone), Plus membership, regular orders, table booking, catering, group order (join by code), expat page (send food/bazar to family), pharmacy page.
- **Rider app:** jobs from the office or pool (pool rules: self-accept switch, zone, cash limit), GPS every 10 s with a job (30 s idle) via a foreground location service, alarm-style new-job ring even when locked, offline actions synced in batches, cash collected, tips, per-delivery pay, chat.
- **Partner app:** today's KPIs, new/cooking/ready orders with accept (cooking minutes)/reject (reason), loud repeating ring + background check every 15 s, auto-print 58 mm slips (Bangla), menu on/off/daily limit, price-change request, new items wait for admin approval (`needs_review`), payments, reviews, hours, offers, POS bill, staff, licence renewal.
- **Admin:** orders + call-to-confirm list for new numbers, live map (pins refresh every 8 s, grey after 2 min without fix), restaurants (map location by pasted Google Maps link or lat,lng), riders (vehicle, guarantor), vouchers (public/gift, give to number lists, push free / SMS paid within hours), referral & offers (new-customer free delivery, app bonus balance with cap/validity, tips), complaints with refunds (bonus balance or online refund), monthly P&L report for partners/investors, site photo slots, demo listings switch, pharmacy switch, Facebook tracking, app versions/min version, backups.
- **Marketing:** Meta Pixel + Conversions API with the same event_id from browser and server (dedup), Purchase sent server-side on delivery (cancelled/fake never count), only hashed customer data, first-party `_fbp/_fbc` cookies, queued sending with a log.

## Data model
users/customers (by phone), addresses, restaurants (location, fees, pick-up allowed, commission-free until date), menu items (options, needs_review), grocery items/categories/slots, orders (channel web/app/phone, codes, status machine, track ids), order_items, riders (location pings), jobs, chat messages, vouchers/claims, bonus ledger, complaints (+photos), ratings, zones/areas (rain surcharge), ledger entries, meta_events, devices (push tokens), settings.

## Integrations
- Maps: Leaflet + OpenStreetMap tiles (switch to a paid tile service when traffic grows); ETA = straight line ×1.3 at ~18 km/h (not road routing).
- Push: Firebase Cloud Messaging — server service-account file referenced by env, app values injected as CI variables (no google-services.json in repo). Pushes sent after the HTTP response so they never slow or fail an order.
- Payments: bKash/Nagad/SSLCommerz with refunds built but OFF at launch (COD only; 30% advance returns when a gateway is configured). SMS/OTP and WhatsApp OFF until keys exist. IVR/missed-call hooks.

## Build order
0 schema, ledger, roles, zones, CMS, server pricing → 1 customer website → 2 admin, partner apply + panel, offline rider page → 3 payments, IVR, jobs, legal drafts → 4 grocery → 5 Android apps + CI → 6 wallet/gift (off), Plus, referral, subscriptions, bookings, group order, pharmacy, POS → 7 QA + full P&L.

## Gotchas & fixes learned
- Anything that costs money or needs legal approval starts OFF; the UI must automatically hide promotions for features that are off (the site once promised bKash, SMS updates and card payments that did not exist).
- Remove placeholder text (`[YOUR-HOTLINE]`) and demo banners before launch; use made-up names for demo restaurants (never real shops with invented prices), mark demo items, and route demo orders to call-confirm.
- Order safety: idempotency key on checkout (one order even if sent twice); an order can't be delivered twice; two riders can't take the same job; restaurant can't cancel after pickup; refused pool accept must not leave the job stuck; late/double online payments auto-refunded.
- Delivery charge at checkout must equal the restaurant card (own fee + area surcharge).
- Scheduled orders refused when the restaurant is closed at that time, computed in Bangladesh time even for users abroad.
- Phone photos exceeded a 2 MB limit → raise limits and shrink images in the browser before upload.
- Rider GPS stopped when the phone locked → foreground location service; swiped-away apps lose alerts → Firebase push; ask riders for "battery: unrestricted".
- Pushes must not contain delivery/pick-up codes; restaurant phones must not receive the customer's pickup code.
- Changing the signing key forces a one-time uninstall — fix the key from the first build.
- Validation messages in the local language; bad input → 422 with a clear message, never a crash.
- Bonus balance (not a wallet): no top-up/withdraw/transfer, so it avoids wallet licensing; still mention in terms.
- Pharmacy: never accept prescriptions without a licensed pharmacy partner — server-side refusal, not just a disabled button.

## Testing & deploy checklist
- PHPUnit (100+) + Playwright E2E; full role run on a local copy (guest order → office confirm → restaurant accept/ready → rider pool → picked → chat → wrong code refused → delivered → rating).
- App analyzers clean, widget tests from fixtures, all APKs build; live read-only check (pages, `/api/health`, APK downloads, quote rules).
- Weekly backup download; uptime monitor on `/api/health`.

## Security notes
- `.env` chmod 600, admin password from env cleared after install; change default admin credentials.
- Chat hides phone numbers; guest push needs the order's track token.
- Only hashed personal data to Meta; tracking OFF until the owner enters keys in the admin (never in chat).
- Legal: terms/privacy/refund reviewed by a lawyer (tips, vouchers, refunds as bonus, tracking), trade licence, approval before any wallet.
