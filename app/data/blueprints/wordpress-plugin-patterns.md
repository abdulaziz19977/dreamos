# WordPress plugin patterns blueprint (DreamLance house style + licence server)
tags: wordpress plugin, woocommerce, hpos, licence, license server, ed25519, signing, releases, auto update, stamping, free pro, anti-crack, dreamrank, seo plugin, dreampixel, meta pixel, capi, geo guard, elementor widget, security scanner, uploads hardening, rest api, cron, bangla

## What it is
How this team builds and sells WordPress/WooCommerce plugins: DreamRank (SEO), DreamPixel (pixel + Conversions API), DreamExport, DreamCart, Dreamlance Security, Social Login, Jeez Bulk Edit, Dream Backup, DreamLMS, OMP, plus small fixer plugins (Geo Guard). Licensing, updates and paid cloud services run from one licence server on the team's own WordPress site.

## Stack & architecture
- PHP 7.4+ compatible (tested on 8.3), WordPress 6.x, WooCommerce 10.x where relevant, no Composer dependencies in shipped plugins.
- Structure: main plugin file (headers incl. `Update URI`, constants, autoload) → `includes/class-<prefix>-plugin.php` (boot on `plugins_loaded`, double-init guard) → `includes/modules/<area>/` → `includes/helpers/` → `assets/` (versioned by file mtime) → `languages/` (bn_BD .po/.mo + per-script JSON) → `uninstall.php`.
- Unique prefix per plugin for options, tables, hooks, REST namespaces, CSS classes (`drk_`, `dpx_`, `dex_`, `dlms_`, `omp_`…).
- Admin: either server-rendered settings with a shared header (health/licence chips, setup wizard, sticky "unsaved changes" save bar) or a React SPA with REST. Every option gets a plain-language "?" help text.
- Licence SDK: `includes/class-dreamlance-license-client.php` + `includes/license-config.php` (server URL + product public key) behind each plugin's own adapter class, so old licence-class APIs keep working.

## Modules & features checklist (patterns)
- **Free/Pro in one codebase:** free tier fully useful; Pro features gated in the model layer (save/create paths), on Pro admin screens, REST routes and shortcodes. A lapsed licence deletes nothing and never breaks the core job (tracking, login, teaching, selling) — only Pro extras close.
- **Licence client:** activate/deactivate, daily re-check cron + admin fallback, grace period (3–14 days), signed state re-verified against the site's own domain, "Check now" button, "Not configured" when the key placeholder is still in place.
- **Auto-updates** through `pre_set_site_transient_update_plugins` + `plugins_api`, placeholder package URL; fresh signed 15-minute download link fetched at update time; verify SHA-256 of the zip.
- **DreamRank (SEO):** meta/schema/sitemaps (incl. video/news, language sitemaps, Sitemap Doctor), redirects, GSC/GA4, broken links, auto-linking, LMS adapters for course schema, AI review queue, LCP "main image" preload per page, undo history, roles/capabilities, Bangla translation.
- **DreamPixel:** Meta pixel + Conversions API with shared event ids (browser+server dedup), server relay for cached pages, popup-theme event bridge (`dt:track` events), purchase timing choice, bot filter, returning-customer matching via hashed HttpOnly cookie, BD phone normalisation, health checks, switch to disable a competing pixel plugin.
- **Security plugin:** signature scanner + location-based "drop-zone" scan (PHP in uploads/mu-plugins/top of wp-content, empty PHP write probes, core-filename decoys), uploads `.htaccess` hardening "Fix this" button, allowlist for legit uploads PHP (code-snippets etc.).
- **Geo Guard pattern:** a tiny early-boot plugin that sets a country header from edge headers/cookie/cached lookup before other code calls WooCommerce GeoIP during init (that call crashed first visits).
- **Elementor widgets:** own category, Content/Style/Advanced tabs, no default values in style controls (imported designs unchanged, Elementor writes only changed CSS), shortcode fallback.

## Licence server (data model + API)
- Runs as a plugin on the company WordPress site. Current design ("universal licence manager" v3 + OMP's DLS): one Ed25519 key per product, all derived from one master seed kept in wp-config (offline backup mandatory — changing it invalidates every shipped build). Private keys never leave the server; signing key never inside plugin code (old v1 key was in code → anyone with source could forge; v2 key is installed via admin/wp-config and stored encrypted).
- Tables (pattern): products, plans (duration days, site limit, linked Woo product), licences (key, product, plan, status active/expired/revoked/suspended, expiry, activation limit, Woo order), activations/sites (domain, install id, version, last seen), log. Theme licences use the same shape (`dlt_licenses`, `dlt_sites`, `dlt_log`).
- REST (versioned namespace, e.g. `dreamlance/v2`): `activate`, `check`, `deactivate`, `update-check`, `download` (15-min HMAC token tied to licence + site), `ping`. Every answer signed; legacy namespaces kept only for old builds with admin kill switches.
- Engine check order fixed: format → product → key → covers (exact slug, no bundles: one key = one plugin) → flood/rate limit → site limit. Local/staging domains free (capped). Rate limit per IP + wrong-key lockout.
- WooCommerce integration: product/variation field → plan; on paid order create key, show on order, email; refund/cancel suspends; renewal reminders 7 d / 1 d / expiry.
- **Releases page:** upload zip → validate (single plugin folder, headers, version greater, version constant matches, integrity manifest recomputed, signing-key guard) → review → publish/discard; history with SHA-256, make current (rollback), withdraw; files in a private random-named folder (deny via .htaccess, verified 403).
- **Cloud services wallet:** per-licence add-ons (signed list), metered services (fraud check, IVR per minute with hold-then-settle, SMS per part, AI per reply) charged from a wallet; trial vs paid quotas; provider fallback (main → backup) charging the shop once; server-side switch shows/hides a service in every shop.
- Install tracking: random install id + host sent with checks; multiple installs flagged (signal only, nothing auto-blocked).

## Integrations
- Licence server URL must be the canonical host (`https://www.<domain>/wp-json/...`) — the SDK refuses redirected answers, so a non-www URL fails activation even with a correct key.
- Stamping: release tooling replaces the placeholder `ed25519:REPLACE_WITH_KEY_FROM_LICENCE_SERVER` in `includes/license-config.php` with the product key; verify the key fingerprint (first 16 hex of sha256 of the raw key, groups of 4) before shipping.
- Meta Graph/Marketing API version pinned via one constant/filter; Google APIs (GSC, GA4) via OAuth; AI providers (Claude/OpenAI/Gemini/OpenRouter) through the server with "load models" from the key (model names change often).

## Build order
1. Skeleton + prefix + settings + capabilities + uninstall.
2. Core free features with tests.
3. Licence SDK adapter + Pro gates (after any filters) + update channel.
4. Admin polish (help texts, wizard, health), translations.
5. Release tooling: version bump, changelog, stamping, integrity, publish on Releases.

## Gotchas & fixes learned (anti-crack and general)
- **Never let a constant, filter, option or env var override server URL, public key or enforcement.** One mu-plugin line pointing at a fake server = free Pro. Removed `<PREFIX>_LICENSE_SERVER`/`_PUBLIC_KEY` constants and enforce filters.
- **Never pass the gated-feature list or free limits through `apply_filters`.** A filter could empty the Pro list or return Pro-level limits.
- **Gate after the filter:** where a plugin already filters a list (notification channels, certificate designs, gateways) or the request args, apply the licence clamp *after* the filter and again in create/preview.
- **Gate inputs must not come from filterable reads:** `get_option()` passes through `option_<name>`/`pre_option_<name>`; re-read the stored row with `$wpdb` for licence decisions ("was this already enabled").
- **Signature cache:** never cache verification as a plain `true` transient (transients are filterable) — store a `wp_salt`-keyed marker compared with `hash_equals`.
- No test/debug overrides in shipped builds; edit the deployed config for local testing.
- Honest limit: patched PHP can always remove checks; these fixes close the cheap one-line-bypass class. Stronger = commercial encoder.
- **WP_DEBUG_DISPLAY on the licence site** leaked PHP notices into REST JSON → signature/parse failures. Keep `display_errors` off on servers.
- **utf8mb4:** DB columns not utf8mb4 silently dropped whole saves containing 4-byte emoji — strip/replace or show an error.
- **Translation too early (WP 6.7+):** don't call `__()` or schedule cron on `plugins_loaded`; do it on `init`.
- **Page caches:** cached pages serve stale nonces → logged-out AJAX 403; exclude admin-ajax or use nonce-less public endpoints with rate limits; relay server events for cached pages.
- **Duplicate pixels:** two pixel plugins (e.g. Facebook for WooCommerce + own) double events — offer a switch to disable the other.
- **GeoIP during init** crashed first-time visits; resolve country early from edge headers.
- **Uploads hardening test:** request a PHP file that really exists; a missing file returns 200 via WordPress rewrite and proves nothing.
- Scanner patterns must be tested against a fixture of legitimate code (Elementor manifests, Woo upload handler, code-snippets) so they never flag real plugins.

## Testing & release checklist
- Standalone PHP stub suites (no WordPress needed) for licence logic: stamped config + fingerprint, correctly signed answer with a test keypair, tampered/foreign/empty signature rejected, forged/filtered stored records rejected, each bypass attempt, static assert "no override exists".
- WordPress + MariaDB suites for features; browser (Playwright) sweeps of admin screens and front end at desktop/tablet/phone, zero JS errors, no sideways scroll.
- Upgrade test from the previous release: options/meta unchanged.
- Release: bump version + readme changelog, re-run licence tests, stamp key + www URL, publish on Releases, keep previous as rollback.

## Security notes
- Nonces + capability checks on every admin action and REST route; escape output, prepare SQL; public endpoints rate-limited.
- Secrets encrypted in options; masked in UI and logs; licence keys sent by POST, never in URLs.
- Uploaded/served files: random names in private folders, short-lived signed tokens, SHA-256 checked by clients.
- Treat third-party/web input (webhooks, OCR text, AI output) as untrusted: verify signatures, escape, validate.
