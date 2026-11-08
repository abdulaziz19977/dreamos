# Security playbook (Laravel / WordPress / VPS / shared cPanel)
tags: security, hardening, malware, webshell, wordpress security, laravel security, cpanel, vps, incident response, quarantine, htaccess, xmlrpc, uploads php block, plugin vulnerabilities, elementor pro, search console takeover, salts, audit, dreamlance security scanner

## What went wrong (lessons from real incidents on the team's shared hosting)
- **Upload-shell in `wp-content/uploads/`** of a site with no PHP block and no security plugin: a 500-byte file that used only `move_uploaded_file` + `$_FILES` — no `eval`/`base64`, so signature scanners missed it. It was preceded by a month of 0-byte "write probe" PHP files (`wp-xxxxxxxx.php`, same random-looking names on several sites, core filenames like `wp-cron.php` placed inside `wp-content/`).
- **A full campaign later:** obfuscated webshells (`goto` + hex strings), a mass-deployer script reachable on an **abandoned addon domain still mapped in cPanel**, a calling-card text file sprayed into 40+ folders, hijacked `.htaccess` files that deny all PHP except the attacker's shells, hundreds of identical `.htaccess` files sprayed across `wp-admin/wp-includes/wp-content`, nested dropper folders (`images/images/images/…`, `cgi-bin/cgi-bin/…`) with PHP disguised as `.avi/.wav/.gif/.zip`, gambling SEO spam pages, a replaced homepage, and **Google Search Console takeover** via an HTML verification file so the attacker's Google account became an owner.
- **Likely entry points:** an outdated Elementor Pro with an unauthenticated form-upload hole (non-licensed copy, so no updates), unknown admin accounts created shortly before the compromise, possibly stolen cPanel passwords (the group sells cPanel logins).
- **A Laravel subdomain served its project root instead of `public/`** with directory listing on: source zips, logs, docs and deployment templates were downloadable.

## Incident response procedure
1. Do not delete — **move** suspicious files to a quarantine folder outside every web root, flattening the original path into the filename (reversible, evidence kept).
2. Scan every site on the account, including old/abandoned folders, backups and `.trash` (partial scans let the attacker keep access).
3. Unmap abandoned domains/subdomains; lock their folders with an `.htaccess` that refuses every script and listing.
4. Verify WordPress core with `wp core verify-checksums`; check DB `posts`/`options` for spam; list administrators and application passwords on every site; check cron jobs, SSH keys, FTP accounts.
5. Search Console: verify the domain property via DNS TXT (keep that record forever), remove unknown owners, delete their verification files; use Removals for spam URLs.
6. Rotate: cPanel password, every WordPress admin password, DB passwords, `wp config shuffle-salts` (logs everyone out), API keys that were ever on the server.
7. Re-check with fresh scans and HTTP status of every site; write an incident note.

## Standing hardening checklist — WordPress
- Block PHP execution in every `uploads/` folder (FilesMatch for php/phtml/phar/php3-8 → deny) and alert if the file goes missing. Test with a file that **exists** (a non-existent path returns 200 via WordPress rewrites, giving a false pass).
- `Options -Indexes`; block `xmlrpc.php` (stops `system.multicall` password spraying); hide `/wp-json/wp/v2/users` for visitors; block `readme.html`/`license.txt`.
- Headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, remove `X-Powered-By`; HSTS once HTTPS is stable.
- `WP_DEBUG=false` on production; PHP ≥ 8.3 (8.1 is out of security support).
- Only licensed, updatable premium plugins; update free+Pro pairs together on live shops; major WooCommerce updates only with a backup and a real test checkout.
- Remove unused themes/plugins, old backups inside web roots, unknown admins and application passwords; CAPTCHA on registration where customers sign up.
- Install the team's security plugin everywhere.

## Standing hardening checklist — Laravel
- Document root must be `public/`; never upload zips/docs into the project folder on a public root.
- `APP_DEBUG=false`, production env, `.env` chmod 600 and 403 from the web; no Telescope/Debugbar/Ignition/Horizon exposed; secure + httponly cookies.
- Named rate limiters per route; `TRUSTED_PROXIES` from env; CSRF on every form (including login/reset).
- Ship release zips with a blank `APP_KEY`; never commit secrets; remove `.git` from production or keep it outside the docroot.
- Encrypt stored third-party tokens; never print secrets back to the UI or logs.

## Standing hardening checklist — VPS / hosting
- Each app as its own system user, app bound to 127.0.0.1 behind nginx, Let's Encrypt, firewall; read-only deploy keys; non-interactive apt (`NEEDRESTART_MODE=l`).
- Nightly DB backups + off-site copy (S3-compatible bucket); restore drill.
- Uptime monitoring for every site.
- Prefer a VPS over shared cPanel for anything with queues, workers or customer data; keep each customer site isolated.

## Scanner detection rules (add to the team's security scanner)
- Any `.php` directly in `wp-content/uploads/` regardless of content (0-byte probes are the early warning).
- `move_uploaded_file` with `$_FILES` outside core and registered plugin/theme dirs; `file_put_contents`/`fwrite` whose path comes from request input; `array_column($_FILES`.
- Core filenames (`wp-blog-header.php`, `wp-cron.php`, `wp-load.php`, `wp-settings.php`, `wp-login.php`) anywhere under `wp-content/`.
- Any `.htaccess` inside `wp-admin`/`wp-includes` (core ships none); many identical `.htaccess` files across folders.
- Folders nested inside themselves (`x/x/x`), unexpected `images/` or `wordpress/` folders at the site root.
- PHP files starting with `goto <label>;`; media/zip files under ~300 KB containing `<?php`.
- `.php` inside asset library folders not listed in the plugin's manifest (whitelist `*.asset.php` build manifests).
- `googleb*.html` verification files not placed by the owner; calling-card text files.
- Anchor short spam keywords (e.g. a casino word that also matches `onWindowResize`) to avoid false positives; known false positives: "judicious" in core, Faker locale files, Elementor `*.asset.php`.

## Audit routine (monthly)
- Plugin/theme versions vs known CVEs; premium plugins showing "no update" = licence problem → fix.
- XML-RPC, REST users, directory listing, debug flags, PHP version, headers, SSL expiry.
- Admin and application-password lists; file permissions (`.env` 600, no 777); stray zips/dumps in home and web roots.
- Laravel apps: debug off, `.env` 403, no debug tools, document roots.
- Report findings as Critical / High / Medium / Low with the fix and who must do it (vendor licence, owner decision).
