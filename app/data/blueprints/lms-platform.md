# LMS platform blueprint (DreamLance LMS)
tags: lms, academy, laravel 12, multi-tenant, courses, ebooks, live class, recordings, batches, admission, fee ledger, accounting, receipts, coupons, payment links, dreampay, uddoktapay, bkash, nagad, school management, attendance, exams, gpa, certificates, quizzes, assignments, teacher panel, staff panel, student panel, skins, layouts, leads, utm, seo, redirects, webhooks, automation, audit, backup, popup forms, business manager

## What it is
One Laravel platform that runs several academies on their own domains (e.g. an Arabic academy in AED/English, a skills academy in BDT/Bangla, a demo English school). Sells live courses, recorded courses, one-to-one, ebooks and books; handles admissions with monthly fees, school management, teaching work (live/recordings/assignments/quizzes), certificates, marketing tools and system tools. Admin text English; public site and student panel English + Bangla.

## Stack & architecture
- Laravel 12 overlay (same pattern as DreamSchool): `install.sh` creates the app, copies folders, patches `config/app.php` (base_domain, default_academy, super_password) and `bootstrap/app.php` (ResolveAcademy + SetLocale middleware run **before** route-model binding), migrates, seeds, `storage:link`, runs tests. `tools/patch-laravel.php .` for manual installs. CI: SQLite + MySQL 8 jobs.
- Single DB multi-tenant: `academies` table; `academy_id` + `BelongsToAcademy` global scope. Academy resolved by domain → subdomain of APP_BASE_DOMAIN → `?academy=` → DEFAULT_ACADEMY. `php artisan lms:setup <short> "<Name>" --currency= --locale= --domain= --admin-email= --super-email=` creates a real academy without demo data.
- Roles (`users.role`): super (all academies), admin, staff (office), teacher (one academy), student (global account). `User::home()` routes after login: admin `/admin`, staff `/admin/office`, teacher `/teacher`, student `/me`.
- Look = **skin × layout**, chosen in Admin → Settings. Skins: oasis, midnight, sahara, ocean, mono, masud (green/gold), dreamlance (red/navy, pill buttons), rdm (blue/yellow, Noto Sans + Noto Sans Bengali). Layouts: classic, marketplace, funnel (single course), tracks, trial, storefront, school. Headline `*word*` highlight (escape first). Admin/student workspace has one fixed design (navy-violet gradient sidebar, folding `<details name>` groups one-open, icon boxes with counts, KPI cards, pill tabs; phone: groups become a grid).
- **Apps**: modules installable per academy (School Management, Account Management). Uninstall hides menu and closes pages (admin → Apps page, others 404) but keeps data; reinstall brings it back. Core (certificates, orders, coupons, reports, leads) always on.
- Forms open in popups: `<x-popup id title>` Blade component on native `<dialog>`; `public/assets/lms.js` reopens the popup with errors after a failed submit; success closes. Filters, row buttons and settings pages stay inline.

## Modules & features checklist
- **Catalogue**: one `products` table, type live | recorded | one | ebook | book; whole-unit prices; empty price = "Ask for the price", 0 = Free; categories; course page sticky tabs (Overview, Syllabus, Batches & routine, Teacher & FAQ, Reviews — tab shows only with content); batches with seats; real reviews only (no seeded ratings; student count shown only from 10).
- **Checkout & payments**: manual bKash/Nagad/bank/Wise with transaction ID → staff approve → access opens; coupons; payment links per product `/checkout/{slug}?coupon=` with copy + WhatsApp share; online gateway (DreamPay/UddoktaPay) for BDT academies; receipts RCP-….
- **Admissions & fees (Phase 1)**: course `admission_fee` / `monthly_fee` → "Apply for admission" instead of checkout; public 4-step form `/admission/{course}` (academic year, class, months to pay 1..max, batch with full ones disabled, student + guardian, coupon, live summary; guests create account; one open application per course); admin review tabs, approve/reject with reason/cancel, walk-in entry; approve → ledger lines (admission fee due in 7 days + chosen months, period YYYY-MM, due day default 10; coupon on first lines); access opens when an admission fee is paid (or immediately if nothing owed); optional auto-approve.
- **Fee ledger**: KPIs due/paid/overdue/waived, filters, approve/reject student payments, desk payment, waive with reason, monthly fee run (skips existing months), manual entry. Student "Fees & receipts" with Pay now (method + trx → "being checked").
- **Accounting & reports**: date/course/batch filters; collected, refunds, net, expenses, net cash, still owed; monthly bars; expenses and refunds tabs (refund ≤ paid); CSV reports (UTF-8 BOM for Bangla Excel, formula-safe); business insight (applications, admission rate, verified money, owed, seat use, leads by source). Negative money shown as −৳900.
- **School management (Phase 2)**: overview + branches, classes/sections (capacity, class teacher)/subjects, student records (roll auto/unique per section; created on admission approve), weekly routine (refuses overlaps and double-booked teachers), attendance per section/day (P/A/L/Leave; no future dates; leave excluded from %), exams (mark grid ≤ full marks), Bangladesh grading (A+ 80, A 70, A- 60, B 50, C 40, D 33, F; GPA 5.0; any fail = 0), merit list, publish/hide, certificates CRT-yy-XXXXXX with public verify `/certificate/{code}` + revoke; student "My school".
- **Panels (Phase 3)**: staff office (admissions, fees, accounting, notices, support; rest 403; module toggles), teacher workspace (batches, students, routine, attendance for own sections, marks for own subjects, materials), notices by audience + pin, support tickets (open/answered/closed), private materials (files ≤10 MB or https link, enrolled students only), public pages about/faq/notices/contact/privacy/terms/refund (editable; legal drafts need review), contact form → lead (honeypot + 5/min throttle), profile for every role.
- **Learning work (Phase 4)**: live classes (https link shown only 15 min before to 30 min after), recordings, assignments (deadline, late allowed flag, file ≤10 MB private, marks ≤ full, locked after marking), MCQ quizzes (2–4 options, one attempt, auto-marked, answers shown after submit), certificate rules per course (% lessons, assignments, quizzes) → "Issue certificate" only when met, student progress bars.
- **Marketing & system (Phase 5)**: tracking IDs (GA4, GTM, Meta Pixel, Google Ads, verification — strict pattern validation, public pages only), UTM → lead source, ad spend entries with cost per enquiry / ROAS, per-path SEO (title/description/noindex), 301/302 redirects (cannot hijack app paths; target path or https only), 7 editable email templates + log, HMAC-SHA256 signed webhooks (secret encrypted, public https only), automation reminders (fee due, live class, assignment deadline; once per item; needs cron), office task board, staff permission toggles, audit trail (route + id, never form contents), per-academy CSV backup zip (no secrets), system health page (debug, https, APP_KEY, default password, DB, PHP, mail, cron).
- **Leads**: free trial + newsletter forms, source tracking, WhatsApp button in admin.

## Data model (main)
academies (short, domain, currency, locale, skin, layout, apps) · users (role, academy_id, phone unique, lower-cased email) · products (type, prices, admission_fee, monthly_fee, cert_rules) · categories · batches · enrolments · orders · coupons · admissions · fee_lines (period, due_on, status, receipt no) · expenses · refunds · online_payments (ref, gw_trx unique, status incl. held) · leads (kind, source) · school_classes, sections, subjects, student_records, timetable_slots, attendances, exams, exam_subjects, exam_marks, certificates, branches · notices · tickets · materials · live_classes · assignments, submissions · quizzes, quiz_questions, quiz_attempts · marketing/system tables (ad_spend, seo_pages, redirects, notification_templates/log, webhooks, tasks, audit_logs) · settings.

## Integrations
- **DreamPay / UddoktaPay-compatible gateway**: Admin → Online payment (https public URL, API key encrypted, mode online+manual or online only, Test now, attempts list with Verify now). `POST {url}/api/checkout-v2` (headers `RT-UDDOKTAPAY-API-KEY`, `X-DreamPay-Key`; full_name, email, amount, metadata.ref, redirect/cancel/webhook URLs) → payment_url must be https on the gateway host. `POST {url}/api/verify-payment {invoice_id}`. Count a payment only if COMPLETED + same ref + exact integer amount + non-empty transaction_id; otherwise status "held" for a human. Webhook `POST /pay/gw/{ref}` needs key header (hash_equals), CSRF-exempt. Settlement from another academy's domain refused.
- **Email** via SMTP (subscriber/notification mail needs a real mail driver). **Webhooks** to SMS/WhatsApp/Zapier/n8n. SMS, WhatsApp, Meta Ads/GA4 APIs need the owner's keys (not wired without them).
- Video hosting (e.g. Bunny) and ebook PDFs: storage only; verify on a live server.

## Build order
1. Tenancy (academies, scope, resolver before route binding), roles + home routing, skins × layouts, catalogue, manual checkout + approval, leads.
2. Phase 1 money: admissions, fee ledger, accounting, receipts, reports, insight.
3. Phase 2 school management. 4. Phase 3 panels/notices/support/public pages. 5. Phase 4 live/recordings/assignments/quizzes/certificate rules. 6. Phase 5 marketing + system tools. 7. Apps install/uninstall, payment links, online gateway, popup forms. 8. Live deploy runbook.

## Gotchas & fixes learned
- SQLite stores date columns with a time part → `updateOrCreate` by date made duplicate attendance rows; look up with `whereDate`.
- Accounting/Reports 500'd when a period had dues but no collections — guard empty sums; add a test.
- Products bind by slug, so admin routes needing ids use `{product:id}`.
- Language key collisions (`progress` already meant ":p% complete") → use new keys (`my_progress`).
- Site top bar `.topbar` clashed with admin header → renamed `.sitebar`; add `body{margin:0}` site-wide.
- Emails saved with typed case broke logins → always lower-case.
- **Do not run `config:cache` / `route:cache` in production** when bootstrap and the health page read `.env` directly (TRUSTED_PROXIES, SUPER_PASSWORD stop working). `view:cache` is fine.
- `install.sh` and DemoSeeder run `migrate:fresh` and create `password` accounts — demo/local only, never on live; live uses `migrate --force` + `lms:setup`.
- Packagist blocked in the build container: resolve Laravel/PHPUnit/Mockery from GitHub tags and install as Composer path repositories.
- Copy only the owner's own designs; competitor sites (other LMS brands) are not copied.
- From the Business Manager audit: one-click money writes need confirm dialogs; data-entry forms close only via × / Cancel (no outside click/Escape) with a "leave site?" warning; product-type-driven fields (Live → batch required; recorded/ebook → no batch; one-to-one → sessions × price) enforced server-side too; 15 rows/page with page numbers; bulk actions with a sticky bar; wide tables need card layout on phones; never leave preview/dev text on a live system; separate test entries from real data (a test session once replaced real sales data).

## Testing & deploy checklist
- Feature tests per phase (~190 tests, ~1900 assertions): admission → ledger → pay → approve → receipt → access; tenant isolation; refund limits; CSV safety; gateway with Http::fake; popups reopen on error. Browser check desktop 1366 + phone 390: all pages 200, no overflow, no console errors, no raw translation keys. MySQL run in CI before going live.
- Live: PHP 8.2+ (8.3), MySQL 8, HTTPS; backup first; staging DB first; `.env` APP_DEBUG=false, SUPER_PASSWORD 12+ chars, TRUSTED_PROXIES if behind Cloudflare, MAIL_*; `key:generate --force`; `migrate --force`; `storage:link`; `lms:setup`; web root `public/`; writable `storage` + `bootstrap/cache`; cron every minute.
- Day one: System health all green → settings (contact, bKash/Nagad/bank numbers) → buy a small course with a second account → gateway Test now + one small real payment → download first backup.

## Security notes
- Tenant scope on every model; cross-academy ids 404; payments cannot settle across academies.
- Private disk for materials/submissions; download only for owner student, course teacher, admin.
- Tracking codes validated by strict pattern (no script injection) and never rendered in admin.
- Redirects cannot override app paths; webhook targets public https only (block private/localhost); secrets encrypted; audit trail never stores form contents; backups exclude secrets.
- Gateway: never trust return/webhook; verify server-to-server; unique gateway trx; held state for mismatches.
- Honeypot + throttle on public forms; formula-safe CSV; join links never printed outside the window.
- Legal pages are generic drafts — review before launch.
