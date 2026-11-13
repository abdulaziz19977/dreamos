# DreamLance IT house rules (conventions for every build)
tags: conventions, house rules, dreamlance, noman, branding, coding style, release, versioning, verification, wordpress, laravel, bangla, deployment, packaging, safety

## Identity & branding
- DreamLance IT work is credited to **Noman** (Abdul Aziz Noman, founder/lead developer). Use "Noman — DreamLance IT" as author/admin identity in plugins, themes, apps, commits and reports, never anyone else's name.
- Brand name: DreamLance IT. Product names keep the "Dream…" prefix (DreamPay, DreamCheck, DreamSocial, DreamTheme, DreamRank, DreamPixel…).
- Talk to the owner in simple Bangla (Banglish fine); keep code identifiers in English.

## Default stacks
- WordPress work: PHP (8.1+ declared, run on 8.3), vanilla JS, CSS, WordPress + Elementor (Free must stay sufficient for editing) + WooCommerce. Theme = visuals/templates; companion Core plugin = data, widgets, WooCommerce logic, languages, SEO, security. Keep that split.
- SaaS: Laravel 12 / PHP 8.3, MySQL/MariaDB or PostgreSQL, Redis + queues/Horizon on a VPS; Blade + Alpine. Node/TypeScript only when Laravel can't be built/tested in the environment.
- Mobile: Flutter (native) or a thin web-view when speed matters; Android first.
- Any other stack Noman's process allows (TRD step): React / Angular / Vue / Next.js / TypeScript, React Native / Swift / Kotlin, Node.js / .NET (C#) / Go / Java / Python, PostgreSQL / MSSQL / InfluxDB / TimescaleDB / Supabase — follow the matching stack pack (app/data/stacks) and the DreamLance build standard.
- Languages: Bangla, English, Arabic (RTL) with human-written saved copy; BDT from WooCommerce prices, USD manually editable (no live exchange-rate dependency).

## Preserve, don't rebuild
- Continue existing projects from the current baseline; never start over unless asked.
- Existing Elementor documents, WooCommerce products/orders/customers, settings and edited content must survive updates. No automatic demo restore, replacement import or destructive setup on live sites.
- Keep established UI contracts (e.g. 1200 px max desktop width, sticky main menu, two-column product grid on mobile, centered white text on orange buttons) unless the owner changes them.
- Keep security protections (nonce/capability checks, signed tokens, rate limits, honeypots, escaping, upload restrictions). Fix failures at their cause; never remove a protection to make something work.

## Way of working
- The owner's latest explicit request sets the scope; don't invent features. When a concrete change is requested, implement and package it — don't stop at a plan.
- Read the current code before claiming a bug exists; old review findings may already be fixed.
- Run the project's check script before and after changes; never present skipped checks or old results as a fresh pass. Say exactly what could not be tested (real WordPress, browser, payment gateway, live APIs).
- No placeholder functions, fake results or mockups in place of requested working functionality.
- Anything that spends money, needs legal approval or publishes publicly starts OFF / as draft and waits for the owner.
- Secrets live in `.env` or encrypted settings, never in code, chat, docs or zips. The owner types passwords and keys himself.
- Independent review (separate reviewer/agent) for security-sensitive or money-handling releases; add a regression test for every finding.

## Releases
- Semantic patch versions (e.g. 0.18.7 → 0.18.8); keep every version header and constant consistent across theme/plugin/child.
- Deliver: component ZIPs, combined bundle, release notes, installation guide (Bangla), checksums, and an updated handoff/status doc.
- Ship a self-updater (JSON manifest) in the first version of any distributed plugin.
- Release zips: no `.env` secrets, blank `APP_KEY`, no dev repositories in composer.json.
- Packaging ≠ deployment: preparing a ZIP never authorises installing it on a live site.

## Deployment habits
- Back up code (and DB when migrations run) before every deploy; verify after: key pages 200, admin pages, API auth response, no new log errors.
- Shared cPanel without SSH: upload zip, extract via cPanel API, run migrations through a temporary one-off cron line, then remove it and helper files.
- VPS: git pull as the site user + setup script; systemd services; logs via journalctl.
- Write a dated status doc per product after each session: what changed, live URL/version, what was verified, what the owner must do next.
