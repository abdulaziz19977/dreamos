# DreamOS (Phase 1-4)

Multi-model AI operations system: Claude / GPT / Gemini / local Ollama, client workspaces, learning memory,
browser agent with login hand-off, video info collection, permission engine with voice approval,
scheduled workflows, ShopNow BD (WooCommerce) report, Meta draft ads, phone PWA.

## Run (Windows server PC)
1. Python 3.10+ (tick "Add to PATH"). 2. Double-click `start.bat` (first time also runs: `playwright install chromium`).
3. Console shows ACCESS TOKEN. Open http://localhost:8000 and enter it.
Phone: install Tailscale on PC + phone, open http://<pc-tailscale-ip>:8000, "Add to Home screen".

## First setup
- Settings: add API key(s) (later is fine; demo mode works without).
- Control center (shield icon) -> Voice phrase: set a secret 3+ word phrase.
- Control center -> Integrations: ShopNow BD WooCommerce URL + READ-ONLY key/secret, Meta token (optional), ntfy topic (optional).

## Commands that work without any AI key
- "facebook e jao" -> opens browser; if login needed it stops and asks YOU to log in (password never reaches DreamOS/AI)
- "<video link> dekho" -> metadata + captions + page text (+ local Whisper transcript if transcribe=1); AI summary if a key exists
- "shopnow bd te aj koita sell" -> live WooCommerce report vs yesterday
- "downloads folder e ki ki ache dekho" -> asks permission first
With an AI key: free-form tasks use the planner (browser, files, shell) step by step.

## New in this build
- **"notun client ashche, meta ad banate hobe"** -> asks brief (name, product, area, budget, goal) -> creates the client workspace -> waits for you to get Partner access
  from the client (never their password) -> asks Ad Account ID -> writes ad plan (AI key = full plan, otherwise a template) -> creates a PAUSED Meta draft -> notifies you. You publish.
- **Code agent:** `code D:\\sites\\shopnow : add a banner section` (or planner). Uses the Claude Code CLI if installed (`npm i -g @anthropic-ai/claude-code`, run `claude` once to log in).
  Always takes a git snapshot first; deploy is never automatic.
- **Backup:** nightly 03:00 copy of the DB (14 kept; set a 2nd-disk folder in Control > Integrations). **setup-server.bat** (run once as Admin): auto-start + no sleep.
- **Learning data:** thumbs-up answers export as JSONL (Control > Integrations) — the clean dataset for fine-tuning a local model later.

## Also
- `image banao: red sneakers banner` -> cloud image generation (needs OpenAI or Gemini key; asks `ai.generate` permission because it costs credit).
- Login lockout: 10 wrong tokens from one IP -> 10 min block. Use Tailscale (each device has its own IP); behind a shared tunnel all visitors share one IP.
- Planner treats web/video/file text as untrusted data; all actions still go through the permission engine.

## Permissions
Every action asks first: Allow once / 12h / Always / Deny, by tap or voice ("allow", "deny").
High-risk (shell, file write, ad draft) or "Always" by voice needs your secret phrase. Shell is always once-only.
Scheduled workflows never prompt: they only use grants you already gave. Revoke anytime. Full audit log.

## Safety rules built in
- Nothing is published/deleted/sent without approval queue. Meta ads are created PAUSED only.
- File overwrite always makes a .dreamos.bak. Session cookies used for video download are deleted after the run.
- API keys stay in data/dreamos.db on your PC.

## Team access (Noman) & roles
- **Admin** = master token (printed in the server console / `data/.token`) — Masud. Full control.
- **Operator** (e.g. Noman): Control center → **Users** → create. Gets his own token (shown once, stored hashed). Can chat and run tasks only in the workspaces you allow; cannot see Settings, keys, grants, backups, logs or approve permissions. When his run needs a permission it pauses and appears in the admin's Approvals panel (+ ntfy push).
- Run history and server log: Control center → **Runs** / **Logs**.

## Per-client keys
Control center → Integrations → "Ei workspace er nijer key": Woo / Meta / AI keys saved for the *active workspace only*; other clients never use them. Falls back to the global key.

## Meta ads (full draft)
New-client flow now creates campaign → ad set → image upload → creative → ad, **all PAUSED** (hard guard rejects any non-PAUSED status). Needs a real token + Partner access; not verified against a live account yet. Objective defaults to Traffic (Sales/Leads need a pixel / lead form).

## Vision, research, reports, local AI
- 📎 attach or paste images in chat → routed only to vision-capable models. Video analysis also grabs frames from the page's `<video>`.
- `competitor research <keyword or Ad Library link>` → scrolls Ad Library, screenshots, AI report.
- 📄 / 📝 under a long reply → export PDF / Word (PDF uses local Chromium).
- Control center → **Local AI**: see/pull/set default Ollama models (incl. a vision model).
- Optional settings: `router_ai=1` (AI picks the task type for ambiguous long prompts), `price_claude="3,15"` (USD per 1M tokens override).
- `DREAMOS_DATA=/path` moves the data folder.

## Tests
`pip install -r requirements-dev.txt && python -m pytest -q tests`

## Local models & self-learning
- **Control center → Local AI**: Ollama models (Llama, Qwen, Gemma, Phi, DeepSeek, Mistral, vision + embedding models) pull/default, or switch server type to OpenAI-compatible (LM Studio, llama.cpp, vLLM, Jan).
- **Self-learning** (all optional, all local-friendly):
  1. *Auto-memory* (`auto_learn`): facts/preferences YOU state are saved automatically (dedup'd; never learned from web pages or tool output).
  2. *Smart recall*: memories found by meaning with `nomic-embed-text` (falls back to keywords).
  3. *Learned examples*: your 👍 answers for the same kind of task are shown to the model as examples.
  4. *Own model*: download the training kit (👍 dataset + Unsloth LoRA script + Modelfile), train on your GPU, then **Register** it — the router then prefers it where your ratings show it is good.

## Any software, ads, SEO, development
- **Connectors** (Control center → Connectors): Google Ads, Search Console, GA4, WordPress, Shopify, GitHub or any REST API. Keys stay on this PC and are never shown to the AI. Reads ask once; any change (POST/PUT/DELETE) asks high-risk approval each target; "go live" payloads (Google Ads `ENABLED`, WordPress `publish`, Shopify `published:true`) are blocked — drafts/PAUSED only.
- Software with no API: the planner drives it through the logged-in browser (you log in yourself).
- `seo audit https://site.com` → on-page audit (title/meta/H1/alt/canonical/schema/robots/sitemap/speed) + prioritized fix plan.
- Websites / SaaS / plugins: `code <folder>: <instruction>` runs the Claude Code agent with a git snapshot first; `planner_steps` setting (max 40) lets the planner run longer jobs.

## Windows laptop
Download the repo ZIP (or `dreamos-windows.zip`), extract, double-click **install-windows.bat**. It sets up Python venv, packages, Chromium, auto-start at login and prints the access token. Laptop mode listens on 127.0.0.1 only; for phone access set `DREAMOS_HOST=0.0.0.0` in start-windows.bat (+ Tailscale). Not tested on a real Windows machine yet.

## Voice (natural speech + works when browser mic fails)
- Output: free Microsoft neural voices via `edge-tts` (Bangla Nabanita, Arabic, Hindi, English) – much more natural than browser voices. Falls back to the best browser voice.
- Input: browser recognizer first; if it errors (common on Linux Chromium) it records audio and sends it to `/api/stt` (local faster-whisper, else Gemini/OpenAI key).
- Control center > **Voice setup** > "Free voice install" (one click; first run downloads Whisper model ~0.5GB). Needs mic permission in the browser.

## Extensions (HyperFrames, TradingAgents, MiroFish)
Control center > **Extensions** > Install. They run as separate processes in `data/ext/`.
- **HyperFrames** (Apache-2.0, needs Node 22+ and FFmpeg): chat `video banao: <brief>, portrait|landscape|square, 15 sec` -> AI writes HTML, HyperFrames renders MP4 (download button in chat). Telemetry disabled.
- **TradingAgents** (Apache-2.0, Python 3.11+): chat `analyze NVDA` (optional date `2026-10-01`) -> multi-agent analysis using your existing Claude/GPT/Gemini/Ollama. **Research only; DreamOS never places trades.**
- **MiroFish** (AGPL-3.0, Node + uv): Start/Stop button, UI at http://localhost:3000. Needs a GPT or Gemini key plus a free Zep key (`key_zep` setting).

## Free services finder
Chat: `free: email sending` / `free: postgres database` / `free: uptime monitoring` -> searches an offline copy of free-for-dev (CC BY 4.0, 1300+ services) and the AI picks the best fits with limits.

## Laravel pack + code review (ECC, MIT)
- Chat `ecc: ~/Projects/ecomsuite` -> copies 5 Laravel/security skills, 4 reviewer agents and PHP rules into that project's `.claude/` (adds only, never overwrites, no hooks/settings). Needs `files.write` permission.
- Chat `review ~/Projects/ecomsuite: tenant isolation` -> read-only security/code review by the Claude Code CLI (Edit/Write/Bash disabled). Needs `code.agent` permission and the `claude` CLI logged in.
- Source: github.com/affaan-m/ECC (MIT), copy in `app/data/ecc-laravel-pack/`.

## Dev loop (code + test + fix on the connected AI)
`dev <folder>: <task> | test: <command>` — the connected AI (e.g. the open cloud model) reads the project, writes files, runs the test command, reads failures and fixes, up to 4 test runs.
- Needs `code.agent` for the folder; git snapshot first (rollback `git reset --hard HEAD~1`); each test run asks `shell.run`.
- The AI cannot read/write outside the folder or touch `.env`/keys/`.git`/`vendor`/`node_modules`, cannot run arbitrary shell, can only open **localhost** pages to check the UI, and never deploys.
- `code <folder>: <task>` uses Claude Code CLI if installed, otherwise falls back to this loop (setting `code_engine`: auto | dreamos | claude).

## Lessons (DreamOS learns from real work)
- Dev loop: test fails -> fix -> test passes => the real diff becomes a **fix lesson**; what was built becomes a **build lesson**; the test command that worked is remembered per project.
- Next task: matching lessons are put in the prompt (as DATA). Lessons whose task passed get +1 win, failed +1 fail; lessons that keep failing stop being used.
- **Teacher**: if the main AI fails 2 test runs and another stronger AI is connected (setting `teacher_provider`: auto | off | claude | openai | gemini | cloud), the teacher takes over and what it fixes is saved as a lesson (tagged `teacher`).
- `learn <folder>`: learn a project built by anyone (stack, structure, conventions; secrets never read). `lessons` lists, `forget lesson <id>` deletes. API: `GET /api/learn/lessons`.
- This is memory + retrieval. It does not change model weights; for that use the training kit (Control center > Learn).

## Deploy (staging first)
Control center > Deploy: add a staging target and a production target (production needs `pair` = its staging target). SSH key stays a file on this PC.
- `deploy <target>`: push local HEAD, on the server `git reset --hard <sha>` + your post command, health check, auto rollback if unhealthy (DB migrations are not undone).
- Production only accepts a commit that deployed OK to its staging pair in the last 7 days, and asks `deploy.production` every time.
- `rollback <target>`, `deploy targets`. The AI planner cannot deploy.

## Ship (one command)
`ship <folder>: <task> | test: <cmd> | staging: <target>` = dev loop (build/test/fix) -> commit if tests pass -> deploy to STAGING. Never production.

## Google Ads
`google ad banao: <product, link, location, budget, customer 123-456-7890>` -> plan + Responsive Search Ad + keywords, then ONE `googleAds:mutate` that creates budget/campaign/ad group/keywords/ad, all PAUSED (connector blocks ENABLED). Budget capped by `gads_max_daily` (default 20). Connector base URL: `https://googleads.googleapis.com/v26` (v17-v22 are sunset; check Google's release notes).

## SEO
- `seo plan <site>`: Search Console (28 days: top queries/pages) + homepage audit -> prioritized plan, quick wins, content ideas.
- `blog likho: <topic>`: SEO article -> WordPress DRAFT (connector blocks publish).

## Per-task cloud models
Settings: separate cloud model for code / ads / research / writing (e.g. glm-5.3 for code, kimi-k3 for ads), and the Teacher provider.

## Autopilot rule: DreamOS does the work, YOU press publish / pay
`app/tools/gate.py`: any click on Publish / Update / Post / Send / Schedule / Pay / Buy / Checkout / Boost / Delete (English, Bangla, Arabic) is not done by DreamOS. The run pauses, tells you what to click, and continues after "Ami click korechi". Applies to the browser tool and desktop control.

## SEO autopilot
`seo auto <site>`: crawl (sitemap) -> audit every page -> AI writes SEO title / meta / focus keyword / alt text -> **review queue** (nothing live) + new articles as WordPress **drafts** + sitemap submitted to Search Console.
`seo changes` to see, `seo apply all` / `seo apply 3,5` (= your publish), `seo skip 4`.
Yoast / Rank Math fields need the small **DreamOS SEO Bridge** plugin: `app/data/wp-bridge/dreamos-seo-bridge.zip` (install in WordPress, then add a WordPress connector with an application password).

## Desktop control
`computer: <goal>` — screenshot -> vision AI -> mouse/keyboard, step by step, for non-browser apps. Needs `pip install pyautogui mss pillow pyperclip` (Windows/macOS/Linux X11; not Wayland). Screenshots go to your connected vision AI. Stop: move the mouse to the top-left corner. Never types passwords/OTP; publish/pay clicks go to you.

## Blueprints
`app/data/blueprints/*.md`: how the DreamLance IT products were built (EcomSuite, AI inbox, OMP, WordPress plugin patterns, WooCommerce theme, DreamSchool, LMS, DreamPay, DreamCheck, DreamSocial, delivery app, security playbook, house rules). The dev loop / ship / code commands put the best matching blueprints in the AI prompt automatically. `blueprints`, `blueprint <name>`. Add your own .md in the same format.

## Expert skills (open-source, vetted)
`app/data/skills/`: 87 SKILL.md playbooks from obra/superpowers (TDD, systematic debugging, plans, code review), coreyhaines31/marketingskills (SEO, ads, CRO, copy, pricing, email, launch), AgriciDaniel/claude-seo (technical/local/e-commerce/schema SEO), alirezarezvani/claude-skills (SaaS scaffold, backend/frontend/security, DB, CI/CD, incidents, product/project management), wshobson/agents (API design, migrations, SQL, billing, testing, deploy pipelines) and anthropics/skills (frontend-design, webapp-testing). MIT / Apache-2.0, licences kept (see NOTICE.md). Only the text is used: the best 1-3 skills for a job go into the AI prompt (dev loop, ship, code, review, SEO, ads, planner, chat). Scripts are not shipped or run. `skills`, `skill <name>`. Add your own in `app/data/skills/custom/<name>/SKILL.md`.

## Brain: understand -> plan -> approve -> do -> re-plan
- **Understands plain language**: if a message is not an exact command but looks like a task, the AI maps it to the right action (`seo auto`, `dev`, `google ad`, `computer` ...) or asks ONE question (e.g. which folder/site). Never picks deploy/rollback/publish by itself. Setting `auto_understand` (default on).
- **Plans first**: big jobs (dev, ship, code, seo auto, google ads, desktop, video, multi-step tasks) get a plan — steps, what you must do, risks, done-when — shown as a permission card. Approve -> it runs with the plan; reject -> nothing runs. Free-form tasks run the plan's commands one by one and re-plan once if a step fails. Setting `plan_mode`: auto | always | off.
- **Decides when**: `goal: <long-term objective>` -> scheduled jobs (daily / weekly mon 10:00 / every N h) after your approval. Never schedules deploy/publish/payment.
- **Daily brief** at `brief_time` (default 09:00, push): pending SEO changes, failed runs, rollbacks, approvals, running jobs, AI spend. Ask anytime: `aj ki korbo?` (with suggested next commands).

## Install as software
Build (on Linux): `bash packaging/build.sh` -> `dist/`
- **Windows**: `DreamOS-Setup-<v>.exe` — per-user, no admin. Installs to `%LOCALAPPDATA%\DreamOS`, installs Python 3.12 with winget if missing, creates the environment, Start menu + Desktop shortcut, optional autostart at login, uninstall from Settings > Apps (asks before deleting your data). Double-click "DreamOS" = server starts in the background and the browser opens already logged in. `dreamos.env` = host/port.
- **Ubuntu/Debian**: `sudo apt install ./dreamos_<v>_all.deb`, then open "DreamOS" from the app menu (first run sets up `~/.local/share/dreamos`, systemd user service, autostart). Terminal: `dreamos open|status|stop|logs|token|uninstall-user`. Config: `~/.config/dreamos/env`.
- **Any Linux**: `dreamos-<v>-linux.tar.gz` -> `bash install-linux.sh`.
Your own skills/blueprints when installed read-only: `<data>/skills/<name>/SKILL.md`, `<data>/blueprints/*.md`.

## Ops features
`doctor` (real self-test of every key/model/connector/SSH target) · Telegram bot (Control center > Telegram: token + `/pair <code>`; approve plans/permissions with buttons, voice notes, results, alerts, brief) · `monitor add <url> | keyword: <text>`, `monitors`, `fix <id>` (alert after 2 failures + AI fix plan) · `ads report [act_id]` (ROAS/spend alerts, suggestions only) · secrets encrypted at rest (OS keyring or data/.vault.key) · `client add: ...`, `project add: ...`, `invoice add: ...`, `clients/projects/invoices`, `report <client>` (file; sending is yours) · `compare models` (your tasks, judge, apply winners after approval) · Settings `git_mode=pr` (branch + Pull Request, you merge) · `max_parallel` queue (your commands before scheduled jobs).

## Many free cloud AIs at once (failover)
Control center > Cloud AI: add slots (Ollama Cloud, OpenRouter, Groq, Mistral, Together, any OpenAI-compatible). They are tried in your order; a slot that hits its limit (429), fails or has a bad key is skipped for a while and the next one answers. Per-task model can name a slot: `groq@<model>`. Keys encrypted. `doctor` tests every slot.

## Public API finder
`api: <need>` (e.g. `api: currency rate`, `api: weather`) searches 1,400+ APIs from public-apis (MIT; auth, HTTPS, category) and the AI picks the best 3-5. The dev loop shows candidates automatically when a task needs an outside API; the planner has an `api_search` tool. Optional: `key_jina` = free cloud embeddings for memory search when there is no local model.

## Amar AI (your own model)
- Owner/admin name: **Noman** (setting `owner_name`). The knowledge profile (owner, DreamLance IT, products, stack, rules, FAQ) is in every AI prompt. Edit: Control center > **Amar AI** (saved to `<data>/profile.md`); `ami ke?` shows it.
- **Make my model**: button in Amar AI, or `make my model [base]` -> creates Ollama model `dreamlance-noman` from a base (default `qwen2.5:7b`) with the profile built in, and makes it DreamOS's local model. Runs offline, no API.
- Training kit (Learn) now includes the profile FAQ + your 👍 answers, for a LoRA fine-tune on the RTX 5060 PC later.

## Maintainer
DreamOS is built and maintained by Noman (DreamLance IT), dreamlanceit@gmail.com. Issues and pull requests are welcome.
