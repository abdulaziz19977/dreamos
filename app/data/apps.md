# Recommended free / open-source apps for DreamLance IT
(Facts checked from public pages on 9 Nov 2026. Always download from the OFFICIAL repo: many look-alike forks exist. Never give a fork your keys or WhatsApp login.)

## chatwoot
**Customer inbox**: website chat, WhatsApp, Facebook Messenger, Instagram, email, SMS in ONE place. Official repo: chatwoot/chatwoot.
- License: core MIT. The enterprise/ folder is paid (SLA, audit logs, etc.). AI "Captain" is NOT in the free self-hosted edition.
- Self-host: Ruby on Rails + PostgreSQL + Redis, usually Docker. Needs a real server (not cheap shared hosting). You do updates, backups, security.
- Setup: follow the official install guide at chatwoot.com/docs (self-hosted > Docker). Then Profile settings > Access token, and note the account number from the dashboard URL (/app/accounts/<number>/...).
- Connect to DreamOS: Control center > Connected software > "Chatwoot (customer inbox)": base URL = your Chatwoot URL, token, account_id.
- Use: `inbox` shows open chats with a draft reply for each (customer phone/email/name are masked before the AI sees them). `inbox note <id>` saves the draft as a PRIVATE note. DreamOS never replies to customers.
- Tip: test with your own test inbox first. For WhatsApp use the official WhatsApp Cloud API channel for customers, not an unofficial number.

## calcom
**Booking pages** (Calendly alternative) for demos, consultations and class trials. Official repo: calcom/cal.com.
- License: core AGPL-3.0, self-host free. Some features (SAML SSO, organizations, advanced admin) are in the paid ee/ folder.
- Self-host: Node + PostgreSQL + Docker, needs NEXTAUTH_SECRET and CALENDSO_ENCRYPTION_KEY, SMTP for emails, and your OWN Google/Microsoft OAuth app to connect a calendar (that step takes the most time).
- Easier start: use cal.com cloud free plan first, self-host later if needed.
- Connect to DreamOS: Control center > Connected software > "Cal.com (bookings)": API key from Settings > Developer. Self-hosted: put your own API base URL.
- Use: `bookings` lists upcoming bookings in Bangladesh time. Read-only.

## openwhispr
**Voice typing**: press a hotkey, speak, text appears where your cursor is. Local Whisper (private, offline) or cloud AI. Official repo: OpenWhispr/openwhispr (HeroTools).
- License MIT. Windows 10+, macOS, Linux. Local models need disk space; auto-paste needs accessibility permission.
- Bangla / Arabic quality: not stated on its page. Test a few sentences with the "small" or "medium" Whisper model before relying on it.
- It is a desktop app on its own: install it from the official releases page. DreamOS already has its own mic/voice input in the chat.

## cap
**Screen recorder** (Loom alternative): record, get a share link, auto transcript and chapters. Official repo: CapSoftware/Cap.
- License AGPL-3.0. Windows, macOS, Linux. Free for personal use (local recording, limited cloud links); Pro is paid.
- Good for plugin / software tutorial videos and client walkthroughs. Studio Mode records locally, so nothing is uploaded.
- Desktop app on its own: install from the official site or releases. Beware of many look-alike "Cap" repos.

## openproject
**Project management**: tasks, Gantt, Kanban, team planning. Community edition is free and open source (GPL, as far as I know; check the license on openproject.org before commercial use).
- Only worth it if your team really needs Gantt and task boards. Your planned DreamLance Agency OS has its own project management, so decide that first and avoid keeping two systems.

## appflowy
**Notes and docs workspace** (Notion alternative), open source (AGPL, as far as I know). Self-host needs AppFlowy Cloud.
- Low priority: your notes and project docs already live elsewhere. Skip unless you want to leave Notion-style tools you pay for.

## pibolt
**Terminal coding agent** (Claude Code-er moto). Pi-Bolt = "Pi" coding agent-er ekta native-compiled build (Bun), tai taratari start hoy, kom RAM khay. Repo: opensec-git/Pi-Bolt (unofficial build of Pi; upstream Pi alada).
- DreamOS-er bhitore connect hoy NA: eta alada CLI tool. DreamOS tomar business agent, Pi-Bolt shudhu code edit-er jonno.
- Kobe kaje lagbe: strong PC-te (RTX 5060) boro Ollama model diye DreamOS/plugin code edit korte chaile. Slow local model-er jonno `httpIdleTimeoutMs` setting ache (0 = infinite wait).
- License: ami verify korte parini. Install-er age repo-te license dekho.
- Risk: README-r `curl | sh` installer age pore nao. SkillsLLM scan: WARNING (dependency-te 2ta high-severity npm audit finding). Prothome ekta test folder-e chalao, real project-e na.
- Ekhon dorkar nai jodi tumi Claude Code diye kaj korcho: free cloud model coding-e Claude-er cheye durbol.

## not recommended now
- Open Higgsfield (images/videos): runs no model itself, needs a paid generation-service key, uploaded reference files get public URLs.
- OpenSEO: needs a paid DataForSEO account. DreamOS `seo auto` already does the site work for free.
- Voice Studio: needs an NVIDIA GPU (8GB VRAM) and 16GB RAM; default voice model is non-commercial (CC-BY-NC). Cloning a voice needs that person's permission.
