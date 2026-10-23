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
