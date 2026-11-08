# DreamSocial blueprint
tags: dreamsocial, social media scheduler, publisher, publer, buffer, metricool, facebook page, instagram, threads, youtube, tiktok, linkedin, x twitter, pinterest, telegram, google business profile, bluesky, mastodon, wordpress, bulk video upload, telegram bot, ai agent, node, typescript, fastify, postgresql, redis, bullmq, ffmpeg, oauth, app review

## What it is
Hosted SaaS for publishing and scheduling to 13 networks (Publer/Buffer class) with Bangla UI and bKash/Nagad billing. Workspaces, approvals, composer with per-network versions, bulk video upload, analytics, link-in-bio, and a Telegram AI agent that schedules posts from a chat message.

## Stack & architecture
- Node.js 22 + TypeScript, Fastify, PostgreSQL 16, Redis + BullMQ, sharp + ffmpeg, server-rendered HTML + Alpine.js. (Planned as Laravel, built in Node because the build workspace could not reach Packagist — pick the stack you can actually build and test.)
- Two systemd services: web and worker; nightly DB backup timer; health endpoint `/healthz` with worker heartbeat and version.
- Hosted on a VPS behind CloudPanel/nginx, app bound to 127.0.0.1, Let's Encrypt; nginx `client_max_body_size` raised for this vhost only (large videos).
- Three layers: the app only writes to the DB; a scheduler tick (30 s) enqueues one job per post_target on per-platform queues; publisher adapters share one interface (prepare / publish / status / delete / metrics).
- Platform app keys are set in the app (super-admin → Platform apps), stored encrypted in `app_settings` — not in `.env`; no restart needed. Customers only see switched-on platforms and click Connect.
- `.env` holds ENCRYPTION_KEY (never change it after launch — it decrypts every stored token), SESSION_SECRET, webhook secrets.
- Mock mode (`DS_MOCK_PLATFORMS=1`) for demos and tests.

## Modules & features checklist
- Auth (email/password, reset, invites, CSRF), workspaces, roles owner/admin/editor/approver/viewer, super-admin panel (manual payment confirm, plan set, wallet credit, failures, quota).
- 13 adapters: Facebook Page, Instagram, Threads, YouTube, TikTok, LinkedIn, X, Pinterest, Telegram, WordPress, Google Business Profile, Bluesky, Mastodon.
- Composer: per-network versions, previews, rule validation, A/B, BN/EN/AR variants, thumbnails, UTM + short links, templates, hashtag sets, banned-word check, holiday warnings.
- Scheduling: now / time / queue slots (per channel, day chips) / recurring / evergreen, pause windows, holidays, bulk CSV, PWA share, Drive watch, RSS.
- **Bulk video upload:** 15 videos per batch enforced in browser, API, DB trigger and against concurrent requests; one post per video, per-destination overrides; 8 MB chunked resumable upload (2 files parallel, per-chunk retry, resume after reload), progress/speed/ETA; no forced re-encode (ffprobe + poster frame in background; convert only on request); auto-schedule (start date, IANA time zone, weekdays, slots or interval, DST-safe, preview); idempotent "Schedule all"; honest delivery status (real visibility checked, unknown outcome never reposted blindly, late-job policy, retry failed only); auto-delete server copy only after every destination is confirmed published.
- **Telegram AI agent:** send a video + "ajk 40 min por Arabic With Masud ar insta te" → bot replies with a plan (video, time, pages, caption) and ✅/❌ buttons; nothing is scheduled until ✅; edits by typing ("na, rat 10 tay"); links sent after publishing; `/list`, cancel by id, `/help`. Built-in Bangla/Banglish/English parser first, AI key only as fallback. Large files need a self-hosted Telegram Bot API server (official cloud API limit ~20 MB).
- Channel health: live checks per platform (e.g. TikTok creator_info), missing permission blocks scheduling to that destination.
- Facebook WhatsApp option: per-page number; photo/video posts get a "💬 … : link" line, text posts become a wa.me link post; long messages through a short link.
- Analytics, approvals + client magic link, Studio (vocab cards, carousel), link in bio, billing (plans, wallet for X/AI, UddoktaPay, Stripe, manual bKash/Nagad), public API v1 + webhooks, WordPress auto-share plugin, Chrome extension, full Bangla UI via a dictionary layer (user content never translated), legal pages.

## Data model
workspaces, workspace_members, channels (encrypted token, scopes, status, quota, per-page WhatsApp settings), posts (draft → pending_approval → scheduled → publishing → published / partially_failed / failed; recurrence; labels; notes), post_versions, post_targets (per-channel override, attempts, external_post_id, last_error), media (processed versions, poster), bulk batches/rows/deliveries, queue_slots, hashtag_sets, templates, post_metrics, channel_metrics, short_links, bio_pages/links, approvals/client_links, holidays, agent_chats, agent_proposals, app_settings, plans/subscriptions/wallet_ledger, activity_log.

## Integrations
- Meta: one developer app with Facebook Login for Business; send `config_id` instead of `scope` when a login configuration exists. Permissions: pages_manage_posts, pages_read_engagement, instagram_content_publish, threads_* etc. Own pages work in Development mode (app roles); public customers need App Review + Business Verification.
- Instagram/Threads fetch media from a public URL — the media route must serve files (a 404 here silently breaks every IG/TikTok post).
- YouTube: Google Cloud OAuth client, quota ~100 uploads/day/app; TikTok: sandbox = SELF_ONLY + 5 users until audit; LinkedIn company pages need Community Management API review; X is pay-per-use (charge the customer wallet or use their own keys); Pinterest needs trial → standard review; Telegram free with bot token.
- Email via any SMTP (Brevo/Resend/Gmail) set in admin; off-site backups to any S3 bucket via env.

## Build order
P0 skeleton + queue + Telegram adapter → P1 FB/IG/Threads/Telegram, composer, media, calendar, engine → P2 video platforms (ffmpeg, Reels, YouTube, TikTok) → P3 queue slots, recurring, CSV, approvals, LinkedIn/X/Pinterest, bot posting → P4 AI + analytics + Studio → P5 billing, API, plugins, extension → P6 hardening, app reviews, launch. Submit platform reviews early; they run in parallel.

## Gotchas & fixes learned
- Media route joined cwd with an absolute storage dir → every upload 404 → previews blank and IG/TikTok/FB media posts would fail. Test media URLs from outside.
- Login/signup/forgot/reset forms lacked a CSRF field → "Invalid CSRF token" for visitors with an old session.
- Re-encoding "for quality" can make files bigger (590 MB → 1.4 GB at CRF 18) and cost 30+ min CPU. Test a 20 s sample first, cap size, keep the original if it does not shrink.
- nginx rejected single uploads > 1 GB → chunked uploads.
- apt on Ubuntu 24.04 blocks on needrestart prompts in background scripts → `NEEDRESTART_MODE=l` and `</dev/null`; never restart other sites' services.
- A tar exclude dropped a source file from the first push → always test a clean clone compiles.
- `npm prune` rewrote package-lock.json and broke the next `git pull` → restore it in the setup script.
- Pages API has no WhatsApp CTA for organic posts → link line / wa.me post workaround.
- Per-page settings must survive reconnecting a page.
- A domain flagged by one platform (X marked the brand domain as malware) blocks app setup → keep alternative URLs and request delisting.
- Unknown publish outcome: mark for the owner to check — never auto-repost (duplicates are worse than a missed post).

## Testing & deploy checklist
- E2E tests with mock platforms (40-50), queue/slot/cross-workspace checks, UI audit at 1440 px and 390 px in EN and BN (no horizontal overflow), crawl for JS/HTTP errors, clean-clone compile.
- Deploy: `git pull` as the site user + setup script; logs via journalctl; healthz shows the new version.
- First live test on the owner's own pages in app roles before any review.

## Security notes
- Tokens encrypted per workspace with ENCRYPTION_KEY; CSRF on every form; workspace scope enforced with cross-tenant tests; superadmin by env email.
- Deploy key read-only; `.env` chmod 600; app on localhost behind nginx.
- Webhook secrets random; Telegram webhook secret checked; dedupe updates.
