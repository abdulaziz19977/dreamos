# WooCommerce theme blueprint (DreamTheme + DreamLance agency theme)
tags: dreamtheme, woocommerce theme, elementor, woodmart style, theme options, header builder, demo import, demo server, popup checkout, bkash, nagad, side cart, quick view, mega menu, landing page, theme licence, bangladesh store, dreamlance core, theme builder header footer

## What it is
DreamTheme: a WoodMart-style WooCommerce + Elementor theme for Bangladesh stores, sold with yearly/lifetime licences, plus a remote demo importer (36 demos: stores and product landing pages). The theme is presentation; a companion plugin ("Core") holds all features. Same split is used for the company site theme (DreamLance agency theme + DreamLance Core).

## Stack & architecture
- Theme `dreamtheme` (templates, CSS/JS, WooCommerce template overrides kept at current Woo template versions) + plugin `dreamtheme-core` (Theme Options, modules, Elementor widgets, Theme Builder, demo import, licence, setup).
- Licence + demo server live on the company WordPress site as one plugin (Theme Licences, with a Demos tab, Releases tab, REST `dlt/v1` and `dt-demos/v1`).
- Front end: vanilla JS (`main.js`, `wc-common.js`, module scripts) loaded only where needed; no extra font/image requests for icons (SVG sprite); assets versioned by file time.
- Declared HPOS-compatible; works with WP 6.0+ / PHP 7.4+ / WC 7+; block pages render full width without Elementor.

## Modules & features checklist
- **Theme Options** (~282 options, 12+ sections, grouped menu, search box, "?" help on every option, import/export/reset): general/page title, styles & colours, header builder, footer (5 layouts, mobile accordion, sticky), blog designs, product archive (12 card designs picker, columns per device, load more/infinite, filters left/right/off-canvas), single product (layouts, gallery modes, sticky summary, buy-now, visitor/sold counters with Demo/Real/Demo+real), thank-you page designer, maintenance/coming soon with access key, custom CSS loaded last.
- **Header builder:** rows (top bar, main, navigation), sticky modes (main+nav or nav only, compact on scroll, hide on scroll down), drag-to-reorder nav items, main menu styles, categories button, menu item meta (label, icon, desktop/phone visibility, 2–6 column mega menu or Theme Builder mega template).
- **Modules (each switchable):** AJAX cart + side cart, product popup (full product page), popup checkout (64 districts, inside/outside Dhaka + express, COD/bKash/Nagad/each enabled online gateway, coupons, success screen, inline landing order form), account popup (phone login/register, rate-limited OTP), sticky add to cart, frequently bought together, live search, AJAX filters, swatches, brands, wishlist, compare, order tracking.
- **Elementor:** 24+ widgets in a "DreamTheme" category with Content/Style/Advanced tabs; landing kit (course hero, pricing, curriculum, video+text, comparison, order form, offer bar, gallery slider); `[dt_block]` shortcode fallback; Theme Builder incl. header/footer and mega menus.
- **Demo import:** remote demo list (licence needed), full demo or "design only" (pages, menus, images, settings; uses the store's own categories/products), active/imported badges, remove demo with cleanup, retries on busy hosts, per-demo menu, original logos, hashed media filenames.
- **Setup screen:** one-click install/activate WooCommerce + Elementor (wp.org) and OMP (from licence server, licence-gated signed link).
- **Pixel events from popups:** ViewContent/AddToCart/InitiateCheckout/Purchase to fbq/ttq/gtag/dataLayer + a `dt:track` DOM event so a pixel plugin can relay server copies.
- **Mobile:** bottom bar, Back button closes popups/drawers (history entry per layer), 44px touch targets.

## Data model
- Options: theme options array, module switches, `dtc_instance` (random install id), licence state (signed), `dlt_keys` on the server (never delete — every site loses its licence).
- Server tables: `dlt_licenses`, `dlt_sites`, `dlt_log`, `dlt_instances`; option `dlt_plans` (sites + months; 0 = unlimited/lifetime); demos option + `uploads/dt-demos/`; releases in `uploads/dlt-releases/` (random names, denied by .htaccess).
- Imported demo content tagged with demo slug (terms, attributes, media) so removal can delete exactly that demo's items.

## Integrations
- Licence: activate/check/deactivate/update-check/download over signed (Ed25519) REST; 3-day grace; without licence only demo import and one-click updates lock, nothing else breaks. Licence key sent by POST (not in URLs); update zips verified by SHA-256; demo package checksums.
- WooCommerce: product field "theme licence" → paid order issues key(s), refund suspends, renewal reminders.
- Payments: popup lists only gateways enabled in WooCommerce; after order creation call the chosen gateway's own payment start and redirect; gateways needing card fields fall back to order-pay page showing only that gateway. Payment badges in footer are decoration only.
- SMS API for OTP (rate-limited, OTP lock), Cloudflare real IP for per-IP limits.

## Build order
1. Theme skeleton + WooCommerce templates + Core plugin with Options framework.
2. Header/footer builder, product card styles, shop/single templates.
3. Modules one by one (cart, popup product, popup checkout, account popup…).
4. Elementor widgets + Theme Builder.
5. Demo generator + demo server + importer (full/design-only/remove).
6. Licence + releases + setup screen; then QA crawl of every demo.

## Gotchas & fixes learned
- Every product imported as simple → importer must create variable products/variations properly.
- Elementor's empty `--gap` variable broke grid gaps → use namespaced variables (`--dt-gap`). Elementor's `img{height:auto}` breaks cover images → stronger selectors.
- Theme `.tabs` class collided with WooCommerce `ul.tabs`; scroll rows widened the page on phones → namespace classes, check no sideways scroll at 375/390px.
- Demos imported on top of each other mixed products/menus → per-demo menu `dt-main-menu-<slug>`, "remove other demos first" option, tag and delete terms on removal, hide empty categories.
- Hosts cache images 7 days → demo-prefixed + content-hashed filenames, `?v=` on thumbnails.
- Shared hosts: random 500/critical errors were PHP memory exhaustion (128M, OPcache off, Elementor+Woo ~110 MB) → advise OPcache on + 256M; retry read-only requests once, never retry orders/add-to-cart; delete in small batches (25).
- Duplicate orders from popup → per-form token, one order at a time per phone, cancel earlier unpaid online order on re-confirm.
- Coupons for guests must check per-user limits and allowed emails by phone/email/account; free-shipping coupons must zero delivery and free-delivery threshold counts after discount (buy-now path too).
- bKash/Nagad shown even when not enabled → show methods only if the gateway exists AND is enabled; validate the method on order placement.
- Shop page printed the WooCommerce Shop page's own content (old widgets) above products → switch, off by default; category description position Hidden/Before/After.
- Real customer IP behind Cloudflare/proxies; don't trust X-Real-IP from local proxies; per-IP limits can be spoofed.
- Header showed stale cart totals after products deleted; Order Now without size opened an empty checkout → validate options, toast instead of `alert()`.
- "Translation loaded too early" from a module registry calling `__()` on `plugins_loaded`.
- Company theme: registering Elementor Pro header/footer locations is not enough — `header.php`/`footer.php` must call the Theme Builder render (fallback to own template, then PHP header).
- Demo copy rule: no demo may promise coupons, discounts or gifts the store doesn't have; check banner prices against linked categories by script; avoid trademarks in product names.
- Page cache + nonces: logged-out AJAX 403 "session expired" → exclude admin-ajax from cache.

## Testing & deploy checklist
- Local lab (WordPress + WooCommerce, SQLite or MariaDB, PHP built-in server, Playwright): settings audit (fill every option, save, re-read, render pages, collect PHP notices), UI audit (conditional fields, labels, JS errors), functional checks (~43), licence lab (two sites: server + client, ~62 checks), help-audit (every option has help).
- Crawl every demo at 1440/768/390: no overflow, broken images, empty sections; content edges aligned with the header container at 1920px.
- Customer flows: register/login, wishlist, compare, review, newsletter, test order (COD, online gateway, coupon), tracking, 404, search.
- PHP lint, JS syntax, JSON, CSS braces, security scan (nonce/escaping/SQL).
- Release: publish theme + core on Releases; update product downloads; one real order + Purchase event check on a live store; test on a real phone.

## Security notes
- Nonces on all AJAX (including public counters); admin-only custom JS; OTP rate limit + lock; phone takeover blocked on account popup.
- Maintenance mode must also block visitor AJAX/REST/feeds.
- Importer hardening (validate packages, checksums); options import can't crash the site.
- Licence keys never in URLs; signed answers; private keys only on the server.
