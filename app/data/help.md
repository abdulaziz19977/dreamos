# DreamOS — ami ki ki korte pari

Command na janle-o shadharon bhashay bolo ("amar site er seo koro") — ami bujhe nibo. Neeche command gulo shortcut.

## 1. Chat ar AI assistant
- Banglish / Bangla / English e uttor, ChatGPT er moto live lekha
- DreamLance IT, tomar product ar team somporke jani
- Chobi pathale dekhe boli ki ase
- Voice: mic e bolo, ami pore shonai
- `mone rakho: ...` — kichu mone rakhte

## 0. Don — tomar assistant (naam Settings-e bodlano jay)
- "ok Don" / "hey Don" bolo ba likho → "Shuprobhat Noman! Tumi kemon acho?" → tumi bolo "valo, tomar ki khobor?" → Don nijer khobor bole, ajker tarikh (Bangla tarikh shoho), ajker kaj, baki kaj, kal-er kaj bole dey
- 🎧 hands-free tik dile mic khola thake: "Don, aj ki kaj?" bolei kaj (Google Chrome-e)
- Kontho: Settings > KONTHO (Pradeep chhele / Nabanita meye, Bangladesh); Banglish uttor-o Bangla horofe pore shonay, tai manusher moto shonay

## 0a. Routine ar din-er review
- Protidin prothom bar DreamOS khulle Don nijei hello bole (Settings-e bondho kora jay: don_auto_hello)
- `aj ki holo` — aj ki shesh holo, ki baki, kal ki ache; `baki kal` — baki kaj shob kal-e
- `routines` — ready routine: morning (brief + calendar + Gmail), evening (rat-er review), inbox, ads, seo (`routine on seo shopnowbd.net`), money, youtube; `routine on morning`, `routine off morning`

## 0c. Video edit (ei PC-tei, kothao upload na)
- `reel <video file-er path>` — chup jayga kete bad, 9:16 reel (blur background), Bangla/English subtitle boshano, thumbnail, post caption
- `video subtitle <file>` — shudhu subtitle (.srt + subtitle boshano copy); `video cut <file>` — shudhu chup jayga bad
- Output project folder-er videos/ e (na thakle DreamOS exports-e), shob file-e ⬇ download
- Lage: ffmpeg; subtitle-er jonno faster-whisper (Control center > Voice setup > Install)

## 0d. Quality maapa (eval) ar mone rakha
- `eval` — tomar dhoroner 10 ta real kaj diye DreamOS-ke porikkha, protitar /10 nombor ar ager bar theke kom/beshi
- `eval compare` — protita connected AI-ke ek-i porikkha, ke tomar kaje best; `eval add: <kaj> | <bhalo uttore ki thakbe>`; `evals`, `eval history`
- Don protidin rat-e diner kotha guchiye mone rakhe (decision, tottho, follow-up); porer din hello-te "Kal bolechhile…" bole
- `kal ki kotha holo`, `shoptaher summary`

## 0e. Phone, WhatsApp, meeting
- Telegram-e voice message dao → Don kaj kore ar **voice-e uttor** dey (setting tg_voice_reply); 90 second-er beshi voice ba audio file = meeting notes
- `whatsapp <number ba client>: <ki bolte chao>` → ready message + "WhatsApp-e kholo" button (tomar WhatsApp-e lekha boshe thake, Send tumi chapo); client-er phone: `client add: Rahim | phone: 017…`
- `inbox send <id>` → Chatwoot-e (WhatsApp Business shoho) draft reply PATHAY, tobe tumi oi text dekhe approve korle tobei; [CONFIRM]/placeholder thakle pathay na
- 📝 button: meeting/call record (abar chaple shesh) → transcript, summary, decision, tomar kaj gulo task-e (tarikh shoho), onner kaj alada, follow-up message draft; notes project-er meetings/ folder-e
- `meeting <audio file>` — ager recording theke-o
- 🔔 notification tik dile kaj-er reminder computer-er notification-e ashe; DreamOS app hishebe install kora jay (browser address bar-e install icon)

## 0f. Agent team, nijeke thik kora, mobile app
- `team: <boro lokkho>` — Don kaj bhag kore dey Dev (Rafi), SEO (Sadia), Ads (Tanvir), Content (Mim), Support (Nadia), Research (Arif)-ke; tumi OK dile ekshathe kaj kore, ekjon-er result arekjon-er kaje lage, shesh-e ekta team report
- `ask seo: ...` (ba dev, ads, content, support, research) — ekjon specialist-ke shoja proshno; `team` — team ar shesh kaj; `team report` — shoptaher hishab
- `improve` — 👎, fail kora kaj, durbol eval dekhe notun rule PROPOSE kore; `improve ok 2` dile tobei rule hoy, `improve no 2`, `improve list`
- `routine on weekly` — robibar rat-e team report + improve nijei
- `app setup` — Flutter / Android ready kina, na thakle steps; `app new: <ki app>` — notun Flutter app (screen + test); `app build <folder>` — test pass hole Android APK (⬇); iPhone-er jonno Mac lage

## 0i. Nije theke problem dhora (self-audit)
- `self audit` (ba `problem khojo`, `shob thik ache ki`) — DreamOS nijei tomar shesh project + registered site + computer check kore ar ki ki thik korar dorkar bole dey: dependency-r CVE, code lint, page-e kacha code, site-er security header + PageSpeed, PC-r health — ek jaygay.
- `routine on audit` — proti shombar 10:00 nijei audit kore, **boro problem pele** phone/Telegram-e age theke alert dey (clean thakle chup thake). Kichu nijei bodlay na.

## 0j. Bananan vul (typo) thakleo bujhe + kaj perfect kore tobe sesh
- **Typo tolerance:** command-e bananan vul thakleo DreamOS bujhe ney (jemon `pc chek`, `self adit`, `instal: vlc`, `secrity ~/app: full check`, `bujao ~/x`) — thik command-ta dhore kaj kore. Bananan thik na hole-o AI nijei bujhe ney.
- **Perfect na howa porjonto chalay:** kono kaj kore DreamOS nijei dekhe → vul/baki ber kore → thik kore → abar dekhe → abar thik kore … **perfect hole tobe** sesh kore (ekta strong model thakle sei grade kore). Bondho/komate: Settings → `perfect_mode` off, ba `perfect_rounds` (koto bar, default 3)।

## 0k. Autonomous queue — kaj diye rakho, nijei korbe
- `q add: <kaj>` — ekta kaj queue-te rakho (jemon `q add: shopnowbd.net er seo koro`, `q add: dreamcart plugin-e bug fix koro`). Shara din dhore koyekta rakhte paro.
- `q` — queue dekho; `q run` (ba `kaj gula koro`) — shob pending kaj ekhon-i ekta ekta kore kore (perfect loop shoho); `q clear` / `q del <id>`.
- `routine on night` — proti rat 2:00 queue-r shob kaj nijei kore, shokale report. **Approval lage emon kaj** (publish/deploy/delete/taka) rate hold kore rakhe — nije kore na — ar report-e bole kon gula tomar approval-er opekkhay.

## 0l. WordPress agent — tomar WP site nijei manage kore
- Age site add koro: `wp add <naam> https://site.com <wp-username> <application-password>`. Application Password banabe WP admin → Users → Profile → Application Passwords (password tumi banabe, ami na; ami shudhu securely store kori).
- `wp list` — site gula; `wp <naam> info | posts | plugins` — pore dekhay (read-only).
- `wordpress: <kaj>` (ba agent) — site-er content audit, blog **draft**, post optimize (SEO on-page), plugin dekha — nijei kore. Jemon `wordpress: shopnow site-e Gulf Arabic niye ekta SEO blog draft koro`.
- **Draft/edit** korte tomar approval chay; **publish/delete** tumi nijei: `wp <naam> publish <post-id>`. Agent nije kokhono live publish ba delete kore na.

## 0m. Dashboard — shob ek nojore
- `dashboard` (ba `overview`) — tomar shob project (nijer + client), WordPress + Site Guard site, autonomous queue, ar PC health ek jaygay. Control center → **Dashboard** tab-eo ache (project-onujayi koto run, shesh kobe, queue baki)। Read-only.

## 0n. Khoroch ar approval policy (niyontron)
- `cost` (ba `khoroch`) — kon model-e koto token/taka gelo (aj + shesh 7 din), model onujayi. Dashboard-eo ache.
- `policy` — kon kaj DreamOS nijei korbe, kon kaj protibar jiggesh korbe tar list. Bodlate: `policy files.write auto` (nijei), `policy agent.code ask` (jiggesh korbe). **Taka / publish / send / production deploy kokhono auto hoy na** — oigula sob shomoy tomar approval chaibe.

## 0o. Auto-rollback + Git
- Agent kono project-e code/fix korar age **nijei snapshot** ney. Gondogol hole `rollback` (ba `undo code`, ba `rollback <folder>`) — aager obosthay ferot (ja bodleche shudhu ta; pore joga file muche na)। `snapshots` — list। Bondho: Settings `auto_snapshot` off।
- **Git:** agent `git status/diff/log` nijei dekhe; `git commit` korte tomar folder-approval lage; **push/deploy tumi nijei koro** — agent push kore na।

## 0p. Codebase search + Project brain
- `codebase: <proshno>` (ba `khoj <folder>: <ki khujcho>`) — project-e kothay kono function/feature/string ache ta khuje ber kore ar AI diye bujhiye dey (jemon `khoj ~/ecomsuite: checkout kothay handle hoy`)। Agent-o kaj-er age `code_search` diye khuje ney।
- **Project brain:** protita project-er plan/decision/progress session-er por-o mone thake. Agent kaj-er age seta pore, kaj-er por nijei update kore — tai boro SaaS-e thread hariye jay na. `brain <folder>` — dekho; `brain <folder>: <note>` — tumi jog koro.

## 0q. Business tracker — licence, lead, invoice
- **Licence / sales:** `licence add <product> <customer> [amount] [expires]`, `licences` — ke ki kinlo, total income, expire kobe (tomar plugin licence-er jonno)।
- **Lead / CRM:** `lead add <naam>: <note>`, `lead note <id>: <kotha>`, `lead stage <id> new/talking/won/lost`, `lead <id>`, `leads` — academy student ba client lead track (stage onujayi)।
- **Quotation draft:** `quote <customer> <amount> for <ja>` — DreamLance IT branding-e ekta DRAFT quotation banay; pathano tumi nijei koro. (Invoice tracking tomar aager `invoice ...` / `invoices` command-eo ache।)
- Shob-i Dashboard-e count hishebe-o dekhabe.

## 0r. Error monitor + parallel agent
- **Live error monitor:** `monitor add <url>` kora site gula DreamOS proti koyek min check kore — ekhon shudhu down na, **page-e app/DB error (500, PHP fatal, "database error")** dhorleo alert dey + fix plan. `monitors` list.
- **Parallel agent:** boro fan-out kaj ek shathe cholte pare — `q run parallel` (queue-r shob kaj ekshathe), ar `self audit`-o ekhon shob project/site **parallel** check kore (druto). Ja kichu bodlay / approval lage ta aager motoi ekta ekta kore niyom mene.

## 0s. Video / screen recording bujhe
- `watch <video-path>` (ba `bujhao <video.mp4>`) — DreamOS video theke keyframe ber kore, audio transcribe kore (local whisper thakle), ar dekhe bole ki hochche — bug repro, tutorial, demo, Reel. Tomar PC-tei chole, kothao upload hoy na.

## 0t. AI subtitle + Voice conversation + Bangla voice
- **AI subtitle:** `subtitle <video.mp4>` — DreamOS video transcribe kore (local, PC-tei), SRT banay, ar video-te subtitle boshay (burn)। Translate-o: `subtitle <video.mp4> to Gulf Arabic` (ba Bangla / English) — tomar Reel-er jonno. SRT ar subtitle-boshano video dutai pabe.
- **Voice conversation:** `conversation on` — voice-e kotha bolle DreamOS uttor-er por abar nijei shone (protibar wake word lage na), "thamo" bolle thame। `conversation off` bondho.
- **Bangla voice:** `voice bangla` — list; `voice bangla shadhin` — **Shadhin Bangla** (Bangladeshi kontho) set kore। Onnoগুলা: nabanita (meye), pradeep, bashkar.

## 0u. Plugin release automation
- `release <plugin-folder> [patch|minor|major]: <changelog note>` — DreamOS version bump kore (plugin header, readme.txt Stable tag, PHP VERSION constant — shob jaygay), changelog add kore, ar ekta distributable **zip** banay (top folder-e wrap kore, dev file bad diye)। Jemon `release ~/dreamrank minor: added schema support`.
- `bump <folder> [part]` — shudhu version bump. Zip-ta WP admin-e upload kore ba git push kore deploy korba (publish tumi)।

## 0v. Ask my documents (RAG) — nijer PDF/boi theke proshno
- `docs add <file-path>` — tomar PDF, Word, ebook, txt ba md file-ta DreamOS index kore ney (chunk kore, offline-e, local-e)। Jemon `docs add ~/Documents/Facebook-Sales-Secret.pdf`.
- `ask docs: <proshno>` (ba `amar doc: <proshno>`) — tumi je document add korecho shudhu oitar bhitor theke uttor dey, ar kon file theke pelo ta bole dey (make up kore na)। Jemon `ask docs: USB installer banate ki partition lage?`.
- `docs` — ki ki document index kora ache dekhay · `docs clear` — shob muche fela.

## 0w. Recipes — baribar kora kaj ekbar save kore ek shobde chalao
- `recipe add <nam>: <command>` — je command baribar daw oita nam diye save koro. Jemon `recipe add rank: browse kore google-e 'dreamlance it' search koro ar position dekho`.
- `recipe <nam>` (ba `recipe run <nam>`) — save kora kaj-ta abar hubohu chaliye dey (web task hole browse kore)।
- `recipes` — list · `recipe del <nam>` — muche fela.

## 0x. Marketing intelligence — rank tracker + competitor-e nojor
- `rank track <site>: <keyword>` — kon keyword-e tomar site Google-e koto number-e ache ta track korbe. Jemon `rank track shikhoarabic.com: arabic course bangla`.
- `rank check` — shob tracked keyword-er ekhonkar position mepe rakhe (🔼 upore uthlo / 🔽 neme gelo / ⏺ same)। Google scrape Noman-er PC theke ba browser diye cholbe.
- `rank <site>` — oi site-er keyword-gular rank trend (last 5 check) · `rank untrack <site>` — off.
- `nojor <competitor-url> [: naam]` — competitor-er ekta page snapshot kore rakhe (text + price/number)। Jemon `nojor probashishop.com: Rival`.
- `nojor check` — protita page abar dekhe, change dhore bole: price komlo/barlo, notun content, follower count change — competitor change alert.
- `nojor` — list · `nojor del <#>` — baad dewa.

## 0y. Client proposal + meeting schedule
- `proposal <client>: <brief>` — pura send-ready proposal banay: summary, scope, deliverables, milestone timeline (table), pricing table (৳, advance terms), terms, next steps — DreamLance IT-er voice-e, Noman-er naame. Saved client thakle context nije tene ney. .md + (python-docx thakle) .docx file dey. Jemon `proposal Rahim Fashion: ecommerce site with bkash, budget 60k, 3 weeks`.
- `schedule <naam>: <bishoy>` — 3 ta business-hour meeting slot proposে kore + ekta chhoto scheduling message draft kore dey (Fri/Sat baad)। Message tumi পাঠাও — DreamOS পাঠায় na, invite-o pathay na.

## 0z. Weekly business digest
- `digest` — shoptaher hishab ek page-e: unpaid/overdue invoice, lead/licence, SEO rank-er uthla-namla (🔼/🔽), competitor change (nojor), pending queue, ar "ei shoptah-e korar" list. Data na thakle bole dey ki add korte hobe.
- `routine on digest` — proti robibar 21:00-e nijei pathay (Telegram/notification)। Telegram-e `digest` likhleo pao.

## 0A. Smart engine (1.0.80) — hybrid search, cache, loop-guard
- `ask docs` ekhon **hybrid search**: BM25 keyword + embedding (Ollama/Jina thakle) + rerank — Bangla/English mix proshno-o thik chapter khuje pay. Embedding model na thakleo keyword-search-er theke kharap hoy na.
- **LLM cache**: ekই proshno/kaj abar ele purono uttor dey, token bachay (default 12 ghonta). `cache` (stats) · `cache clear` · `cache off/on`. Semantic cache (kachakachi proshno) chalate setting `llm_cache_semantic = on`.
- **Loop guard**: agent ekই tool ekই argument-e 3 bar, ba porpor 3 bar ERROR, ba A-B-A-B korle DreamOS nije dhore approach bodlate bole; tobuo na hole shotti kore report korte bole.

## 0B. Model bandit + best-of-N (1.0.81)
- **Bandit routing**: DreamOS shikhe kon model kon dhoroner kaje (code/write/strategy…) quality gate pass kore koto shosta-e. Same quality-te shosta model dhire dhire beshi use hoy; kharap korle ar nay. Preference order hocche shurur prior, `action` (publish/deploy) kokhono bandit-e jay na. `bandit` (ki shikheche) · `bandit off/on` · `bandit reset` · cost weight: setting `bandit_cost_weight` (default 0.25).
- **Best-of-N**: `best 3: <kaj>` — 3 ta alada draft likhe (alada angle), judge (strong model thakle ta) shobcheye bhalo ta bechhe, onno draft-er ekta bhalo idea thakle jure dey. Cost: N draft + 1 judge. `proposal` e shob shomoy chalate setting `best_of_n = 2` ba `3`.

## 0C. Business insights (1.0.82) — algorithm diye bujha
- `metric add <naam> <number>` / `metric <naam>` — je kono number track koro (follower, daily order, ad spend). 7+ record hole "aj ta ojanabhabik kina" bole dey (EWMA + z-score).
- `anomalies` — sales, notun lead, SEO rank ar tomar metric — shob scan kore jeta normal-er cheye onek alada. `digest`-eo ashe.
- `lead score` / `lead score <id>` — open lead-der ranking (🔥/🙂/🧊): note-er buying kotha, kotha-bartar gobhirota, koto din chup. Prothome rule-based; 15+ won/lost lead hole tomar nijer data theke shikhe (logistic regression). Lead note/stage dile "last activity" update hoy.
- `renewals` — licence expire hobar age kon customer-ke age dhorte hobe (expiry date + customer loyal kina). Licence-e date dao: `licence add DreamCart Rahim 5000 2026-12-31`.
- `keyword cluster: kw1, kw2, kw3…` ba `keyword cluster <site>` (tracked keyword theke) — topic onujayi group.
- `ab test: A 12/200, B 25/210` — Bayesian A/B: B shotti bhalo kina, expected lift, 95% range, shiddhanto.
- `ad split 1000: A 12/200, B 25/210, C 3/90` — budget kon ad-e koto bhag (Thompson sampling, shobai-ke 5% shikhar jonno). Shudhu poramorsho; taka tumi khoroch korba.

## 0D. Site safety + fleet (1.0.83)
- `baseline create <site|folder>` — site clean thakte shob code file-er fingerprint (sha256) rakhe. Prothome `siteguard scan` diye clean-e dekho, tarpor baseline nao.
- `baseline check <site|folder|all>` — ager baseline-er sathe milay: notun/bodlano/muche-jawa file. `uploads/`-e notun .php = 🔴 critical, mu-plugins/core/wp-config = 🟠. Ek plugin-e onek file bodlale "shombhoboto update" bole ek line-e dey. Scanner-er na-chena malware-o dhore, karon "file-ta kal chilo na" eta-i proman.
- `baseline accept <site>` — change gulo tumi dekhe nilam bole current state-ke notun baseline koro.
- `plugin test <folder>` — plugin/theme folder-er static check: PHP syntax (php thakle), header/readme version milche kina, ABSPATH guard, eval/var_dump/unsafe SQL/echo $_GET, nonce nai, BOM/whitespace. Kichu bodlay na.
- `plugintest site add <siteguard-naam>` — tomar nijer TEST site-ke allow-list-e rakho. Live customer site-e kokhono install hobe na.
- `plugin test <folder> on <test-site> [--keep]` — approval niye test site-e install+activate kore home/login/admin/REST page, PHP fatal, debug.log dekhe; tarpor deactivate (`--keep` dile active thake).
- `fleet health` — tomar shob WordPress site: up/down, speed, SSL koto din, ar (SSH+WP-CLI thakle) koto plugin/theme update baki.
- `fleet updates [site]` — shudhu pending update-er list.
- `fleet update <site> [plugins|themes]` — approval niye: age database export, version mone rekhe update, tarpor site khule dekhe; 5xx/PHP fatal hole purono version-e auto-rollback. WordPress core update eta diye hoy na (wp-admin theke nijer icchay koro). Site age-i bhanga thakle update-i shuru kore na.

## 0E. Arabic content, changelog, invoice, payment (1.0.84)
- `arabic <topic> [N]` (jemon `arabic food 10`) — Gulf Arabic word: emoji + Arabic (harakat shoho) + pronunciation (shudhu **3** = ع, **7** = ح) + English + Reel caption idea. Ager word kokhono repeat hoy na (30–60 video porjonto track). `arabic seen` / `arabic reset` / `arabic starter` (AI chhara built-in set). AI-r Arabic post-er age native speaker-ke dekhao.
- `changelog <repo-folder> [since <tag|YYYY-MM-DD|N>]` — git commit theke ✨New / 🐛Fixes / ⚡Improvements. `release <plugin>` e note na dile ei changelog-theke note nei.
- `invoice pdf Rahim: Logo 5000; Hosting 2000 due 2026-12-05 [usd|aed]` — DreamLance IT branded PDF (DLIT-সাল-নম্বর). `invoice pdf Rahim 5000 for Logo`. `invoice pdf DLIT-2026-003` abar banao. `invoice pay info: bKash 01XXXXXXXXX` ekbar dile shob PDF-e thake. `invoice mark DLIT-… paid`. Ami pathai na.
- `reconcile <bkash.csv>` — bKash/Nagad/bank statement-e received taka ke unpaid invoice-er sathe milay: ✅ sure / 🟡 maybe / ❓ mile ni / ⏳ unpaid. Nijer theke kichu paid kore na — command dey, tumi chalao.

## 0F. Reply draft, export, benchmark, phone (1.0.85)
- `draft reply: <customer-er message>` (ba `draft reply whatsapp|email|fb: …`) — 3 ta reply (short / friendly / formal) customer-er bhashay. Price/policy tomar `docs add` kora file theke; na pele `[fill: …]` rekhe dey, nijer theke baniye bole na. Refund/legal/complaint hole ⚠️. **Kokhono pathay na** — tumi copy kore pathao.
- `export leads|licences|invoices|clients|ranks|metrics|all [csv]` — Excel/Google Sheets-e kholar moto .xlsx (header, frozen row, number real number). Google Sheets-e likhte pari na (Google login nei) — Drive-e upload kore "Open with Google Sheets".
- `benchmark` — ~55 ta command thik jaygay route hocche kina dekhe, ager run-er sathe milay: notun update kono purono command bhenge dile sathe-sathe dhore. `benchmark history`.
- **Phone page:** browser-e `http://<PC-IP>:8000/m` (ba tomar tunnel/Telegram link) — boro button-e: queue, leads, licence, AI khoroch, PC health, unpaid taka, quick command (digest, fleet health, anomalies…), permission Allow/Deny, ar nicher box-e je kono command. Token prothombar lage (`dreamos token`), tarpor browser mone rakhe. "Add to Home screen" dile app-er moto.

## 0G. Replica skills — app clone workflow (1.0.86)
- 11 ta skill (Jake Schincariol, MIT) DreamOS-e bosano: recon → architect → design → build → backend → test → diff → entrepreneur → brand → launch → deploy. Kono app clone/reverse-engineer/rebrand/launch-er kotha bollei DreamOS nijei sothik skill-er method AI-r prompt-e dhukiye dey.
- `skills` — shob skill-er list; `skill replica-recon` — ekta skill-er pura method dekho.
- Skill-er Python tool (imgdiff, parity, sweep…) DreamOS chalay na (DreamOS kokhono skill code run kore na) — oi gulo chaile nijer PC-te repo theke chalaite paro. Clean-room niyom: feature/flow baniye, onner code/logo/copy na.

## 0Z. Nije theke khuje dekhe uttor — agent tool + system-er vitorer map (1.0.105)
- **Shadharon proshno, nije theke khoja**: "EcomSuite-e gato mash-e koto order?", "DreamSchool-er login keno kaj korche na?", "checkout-e discount kothay hishab hoy?" — message-e tomar system (Atlas) ba database connector-er naam thakle ar proshno-ta data / shomosya / "kothay-kivabe" niye hole, DreamOS ekhon **chat theke uttor na diye agent chalay**: code khuje (`system_find`), log poRe (`read_logs`), real data query kore (`db_query` — SQL tumi dekhe approve koro), bug scan kore (`bug_scan`), hishab gune (`calc`) — tarpor `file:line`, SQL ar shongkhya proman hishebe dekhay. Bondho: setting `auto_investigate` = 0. Incognito-te hoy na. Tool-calling AI lage.
- Agent jekono kaj-e ekhon nije ei tool gulo use korte pare: `my_systems`, `system_find`, `db_schema`, `db_query`, `read_logs`, `bug_scan`, `calc`, `mcp`. Ki ki system / database / MCP server ache seta agent shuru-tei jane.
- **`atlas deep <naam>`** — system-er VITORER map: proti route / endpoint (Laravel + group prefix, WordPress REST / AJAX / shortcode / admin page, WooCommerce `wc-api` webhook + `wc-ajax`, FastAPI / Flask / Django, Express), proti table (kothay toiri, column, kon kon file use kore, kon Model), module (folder + main class/function + AI-er 2-line note), `.env.example`-er setting. Tomar kono database connector-e ek-i table thakle bole dey (code ↔ live data). **`atlas find <naam>: <ki>`** — mil-khawa route / table / module + code line. Chat-e oi system niye proshno korle map-er mil-khawa ongsho AI-er context-e nijei jay.
- Bug thik: "EcomSuite-er", "DreamSchool-e" — naam-er shathe `-er` / `-e` thakle system chena jeto na (1.0.98 theke). Ekhon jay.

## 0Y. Real self-test, error log + bug report, shoptahik eval (1.0.104)
- **`selftest`** (ba `doctor`, ja eta-o chalay): notun feature gulo **ei PC-te, tomar account diye shotti kaj korche ki na** chhoto real check diye dekhe — Python + shob file compile, sandbox-e real script, git/node/php/ffmpeg/Tesseract/Docker, voice library (purano PyAV dhore), nijer server-er /hook /mcp /fb/webhook /auth/otp, proti database (connect + SELECT 1), proti MCP server, Notion, Figma, Slack bot, Discord webhook (kichu pathay na), Google Business, Windows-e tray script + Ctrl+Alt+D hotkey compile, ar AI model-ta chhoto na strong. ❌ / ⚠️ line-e ki korte hobe lekha thake. Kichu bodlay na, kauke kichu pathay na.
- **`errors`** — shesh error gulo (ek-i error ekbar, koto bar holo shoho) · `error <id>` = puro technical trace · **`bug report`** = ek file-e version + OS + self-test + error trace + log (chat / customer data / secret thake na; email-phone-token mask) — file-ta Claude-ke dile thik kora shohoj. `errors clear`.
- Kono kaj error-e shesh hole ekhon uttor-er niche `error <id>` lekha thake.
- **`eval auto on`** — proti shoptahe nijei eval chalay, score komle notification (AI call khoroch hoy, tai default off). `eval auto off`.

## 0X. Chat list ekhon popover-e (1.0.103)
- Bam pash-er **Chat** box ekhon chhoto ar shob shomoy ek-i size: shudhu cholti chat-er naam (`Main chat ▾`), style, share. Oi naam-e click korle **pash-e ekta list khole** — shob chat, khoja, pin, naam bodlano, muchha, `＋ Notun chat`. Joto chat-i thakuk, niche-r Memory ar Usage box ar nore na / chhoto hoy na. Bondho: baire click ba Esc.
- Kichu chena setup error-e ekhon ki korte hobe ta-o bole (jemon `metadata_errors` = purano PyAV → `pip install -U av faster-whisper`).

## 0W. Aro buddhiman uttor — exact hishab, auto deep-think, expert panel, rule test (1.0.102)
DreamOS-er nijer model nai; ei gulo ek-i AI model theke aro bhalo uttor ber kore. Model-er nijer buddhi baRe shudhu aro bhalo model connect korle (`saver`, `brain status`).
- **Exact hishab**: `calc: 1250 * 1.15` · `hishab: 3 lakh er 12%`. Chat-e nijei: tomar message-er hishab ("1250 er 15%", "45000/12") age-i gune AI-ke dey; ar AI-er uttore lekha "a × b = c" abar gune dekhe — bhul hole niche ⚠ **Hishab check** line ashe. Bangla shongkhya, lakh/crore/hajar, taka chinho bojhe. Lekha-na-thaka hishab (shudhu "profit 40,000") dhora pore na. Bondho: `calc_check` = 0.
- **Auto deep-think**: kothin + joruri proshne (dam/budget, contract, security, production/database/migration, client, siddhanto) nijei draft → kothor review → final (3 AI call). `auto think stakes` (default) · `always` · `off`. Deep mode ekhon ager kotha, tomar system (Atlas), purano bhul-er lesson ar exact hishab-o dekhe.
- **Expert panel**: `panel: <proshno>` — proshno onujayi 3 jon expert (developer / security / business / marketing / UX / finance / operations) alada uttor dey, tarpor chair bole kothay ekmot, kothay motobhed, ar ekta siddhanto. 5 AI call.
- **Rule test**: `improve test <n>` — proposal approve korar age eval case gulo rule chhaRa ar rule shoho chaliye score dekhay. Kichu bodlay na.
- **`brain status`**: kon layer chalu, kon ta nai, ar ekhon shobcheye kaje ashbe ki.

## 0V. Time tracking, load test, OCR, Messenger inbox, Google review, real push, competitor auto-check, quick ask (1.0.101)
- **Time tracking**: `timer start EcomSuite: checkout fix` · `timer stop` · `timer status` · `time add 2h30m EcomSuite: note [yesterday]` · `time report week|month|today [client]` · `time list` · `time invoice EcomSuite rate 1500 month` (bill-na-howa ghonta theke invoice DRAFT, entry gulo billed hoy). 12 ghontar beshi chola timer 12h-e kata hoy.
- **Load test** (shudhu NIJER site): `loadtest https://site.com users 20 seconds 15` — koto request/second, koto fail, p50/p95 response, ar ekta rai. Proti bar permission (`site.loadtest`, auto hoy na); max 50 visitor, 30 second, 3000 request; ordhek-er beshi fail hole nijei thame. Ek PC theke — real crowd na.
- **Offline OCR**: `ocr C:\\path\\scan.jpg` (ba PDF) · `ocr <file> lang ben+eng` · `ocr status`. Tesseract diye **ei PC-tei** — chobi AI-te jay na. Install: Windows `install tesseract` (Bengali tik dio). Hate-lekha / jhapsa chobi-te bhul hoy.
- **Messenger inbox** (draft only, WhatsApp-er moto): `fb setup` → Meta-te webhook `/fb/webhook` boshao → `fb secret <app secret>` → `fb inbox` · `fb draft latest` · `fb done <id>`. DreamOS nije pathay na. Customer-er naam Meta dey na, shudhu id-r shesh 4 onko dekhay.
- **Google Business review**: Apps > Google-e `business` tik diye Connect → `reviews` (shesh review, kon gulo-r uttor baki) · `review draft 2` · `review reply 2: text` (PUBLIC — proti bar approve). Google-er Business Profile API tomar Cloud project-e approved na thakle 403/429 ashbe.
- **Real push notification**: oi phone/PC-r browser-e DreamOS khule 🔔 Notification switch on koro → tab bondho thakleo notification ashbe (reminder, webhook, WhatsApp/Messenger, site alert). `push status` · `push test` · `push off`. Phone-e **https** link (public_url/tunnel) lage; iPhone-e age "Add to Home Screen". Message end-to-end encrypted.
- **Competitor auto-check**: `nojor <url>` diye je page-e nojor rekhecho, ekhon **din-e ekbar nijei** check hoy; shudhu bodol hole (dam/content) notification. Bondho: setting `nojor_auto` = 0.
- **Quick ask (Windows)**: jekono app theke **Ctrl+Alt+D** → chhoto box → DreamOS khule lekha-ta boshiye dey (Enter tumi chapbe). Tray icon-er menu-teo ache.

## 0U. Database, log, webhook, DreamOS MCP server, 2FA (1.0.100)
- **Database connector** (shudhu poRa): Control center > Connectors > preset `mysql` / `postgres` / `sqlite`, naam jemon `db-ecomsuite`, **READ-ONLY database user** dao. Tarpor `db list` · `db schema db-ecomsuite` (table, column, relation) · `db ask db-ecomsuite: gato mash-e koto order?` (AI ekta SELECT likhe, **tumi SQL dekhe approve korle** chole) · `db query db-ecomsuite: SELECT …`.
  Nirapotta: shudhu ekta SELECT/WITH/SHOW; INSERT/UPDATE/DELETE/DROP/file/sleep age-i refuse; session nijei READ ONLY + 8s timeout; max 200 row (AI-te 40); password/token/otp column shob shomoy `***`; phone/email/address/NID column mask (setting `db_unmask`-e connector-er naam dile khole). Mask column-er NAAM dekhe — note-er vitore lekha phone dhora pore na; customer-er naam mask hoy na. Driver: `pip install pymysql` / `pip install "psycopg[binary]"`. Hosting-er MySQL hole "Remote MySQL"-e tomar IP allow korte hobe.
- **Log reader**: `logs C:\\path\\system` (ba Atlas-er naam / log file) — laravel.log, WordPress debug.log, PHP error_log, Python traceback poRe **ek-i error group kore** (koto bar, shesh kokhon, `file:line`). `… explain` dile AI oi line-er ashpash-er code poRe karon + fix bole; `… since 24h`. Email/phone/token mask. Shudhu ei PC-r log file.
- **Incoming webhook**: `hook add neworder notify: Notun order #{order_id} — {total} taka` (ba `task:` / `queue:`) → URL + secret dey (secret ekbar-i dekhay). Tomar system POST JSON kore `X-Hook-Secret` header diye (ba `X-Hook-Signature: sha256=<HMAC>`). Payload shudhu tomar lekha template-er `{…}` ghor bhore — kon kaj hobe seta bodlate pare na. `hook list` · `hook log <naam>` · `hook test <naam> {json}` · `hook remove <naam>`. 30 call/minute, 64 KB.
- **DreamOS nijei MCP server**: `mcp server on` → URL + key (ekbar dekhay). Claude Code-e: `claude mcp add --transport http dreamos <url>/mcp --header "Authorization: Bearer <key>"`. 5 ta **shudhu-poRa** tool: atlas_list, atlas_system, bughunt_quick, logs_summary, mistakes_recent. Folder-er tool shudhu sei folder-e chole jekhane tumi "always" permission diyecho. `mcp server off` · `mcp server key` (notun key).
- **2FA (2-step login)**: `2fa setup` → key ta Google Authenticator/Authy-te "Enter a setup key" diye boshao → `2fa on <6-digit>`. Tarpor phone/onno computer theke dhukte token + code lage (browser proti 30 din-e ekbar). Ei PC-te kichu bodlay na. Phone hariye gele: ei PC-te Settings-e `totp_on` = 0. `2fa status` · `2fa off <code>`. QR chobi nai, backup code nai.

## 0T. MCP, dependency audit, auto PR, Atlas auto + map, Notion likha, Slack/Discord, Docker sandbox, Figma (1.0.99)
- **MCP client** (je kono MCP tool server jog koro): `mcp add files cmd: npx -y @modelcontextprotocol/server-filesystem C:\\Projects` (local program) ba `mcp add naam https://server/mcp | header: Authorization=Bearer xxx` (remote). `mcp list` · `mcp tools <naam>` · `mcp call <naam> <tool> {"json":"args"}` · `mcp ask <naam>: proshno` (AI nijei tool bache, max 4 step) · `mcp remove <naam>`. Jog korte `mcp.server` permission (local hole exact command dekhay). Read-only tool = `mcp.call`; onno shob tool = `mcp.write` **proti bar** argument dekhiye jiggesh kore, background-e chole na. Header/env encrypted; local server-ke key/token-er moto env variable dei na; output-e secret mask. Seema: shudhu tools (resources/prompts/OAuth login nai).
- **Bhul → test**: ek-i bhul 3 bar holei oi proshno-ta `eval`-er regression test hoye jay (`eval run`-e check hoy). Hate: `mistake test <id>` · `mistake tests`.
- **Dependency audit**: `bughunt <folder> deps` — `npm audit` / `composer audit` / `pip-audit` lock file dhore jana-vulnerable package dekhay (severity + fix command). `agent.shell` permission + internet lage; kichu install/bodlay na. Tool install na thakle bole dey.
- **Fix + PR**: `bughunt pr <folder>` — critical/high rule-finding dev loop diye fix kore; **project-er test pass korle tobei** notun branch push + Pull Request khole (merge tumi korbe). Test fail / test nai = PR hoy na.
- **Atlas auto**: din-e 2 bar, je folder-e tumi "always" permission diyecho tar card nije refresh hoy (AI chhara); shikha note purano hole **ekbar** notification. `atlas_autolearn` = 1 dile nijei notun kore shikhe (AI khoroch); `atlas_auto` = 0 dile bondho. **`atlas map`** — kon system-er code-e kon system-er naam ache tar diagram (anumaan, proof na).
- **Notion-e likha**: `notion create <parent page id/link>: Title | body` · `notion append <page id/link>: text` (# heading, - bullet, [ ] todo). `api.write` permission-e exact text dekhay. (Drive upload age thekei ache: `drive upload <file>`.)
- **Slack / Discord**: `slack send: kotha` · `slack send sales: kotha` (connector `slack-sales`) · `discord send: kotha` — connector-er token = incoming webhook URL. **Proti message** `message.send` permission (auto kora jay na). `slack read <channel id>` (connector `slack-bot`, bot token). Discord-e @everyone kaj kore na (ichchakrito).
- **Docker sandbox** (Windows-eo real isolation): Docker Desktop install → `analysis sandbox build` (python+pandas+matplotlib image banay, nijei ON kore). Tarpor `analyze …`-er code container-e chole: network nai, read-only, memory/CPU/process limit, shudhu temp folder. `analysis sandbox` diye obostha dekho. Bondho: setting `sandbox_docker` = 0.
- **Figma**: connector `figma` (personal access token) → `figma file <link>` (page + frame list) · `figma frame <frame link>` (layer tree, size, color, font, text, auto-layout, radius + preview link) — ei spec diye page banate bolo. Shudhu poRa.
- Message branching (edit korle ager version ‹ 1/2 › diye fera) 1.0.95 thekei ache.

## 0S. Bhul-bujhe-fela, Bug hunt, System import, System Atlas (1.0.98)
- **Bhul hole bujhe fele**: tumi likho "eta bhul", "hoy ni", "ami eta bolini", "wrong" — DreamOS prothome **ek line-e bole ki bhul korechilo ar kon karone** (ghalat bujhechi / bhul tottho / file na dekhe…), tarpor thik uttor dey. 👎 dile, ba kono kaj error hole, ba `mistake: <ki bhul>` likhle-o khatay uthe. Ek-i dhoroner bhul abar hole **"eta N-th bar"** bole ar check-er naam bole; 3 bar hole `improve list`-e notun rule-er proposal ashe (tumi `improve ok` na dile kichu bodlay na). Pore moto proshno ashle **purano bhul-er lesson** AI-er context-e jay.
  Commands: `mistakes` (khata) · `mistake 12` · `mistakes analyze` (AI post-mortem) · `mistake ok 12` (eta bhul na) · `mistake forget 12` · `recheck` (ager uttor-e ek-ta dwitiyo drishti). Incognito chat-e kichu save/inject hoy na. Seemabodhdhota: karon-ta AI chhara rule-diye anumaan — bhul hote pare.
- **Bug hunt**: `bughunt C:\path\system` (ba Atlas-er naam: `bughunt ecomsuite`) — folder-er code **shudhu poRe** (kichu chalay na, bodlay na): syntax check (Python/PHP/JS/JSON), secret scan, WordPress/Laravel/PHP/JS/Python-er 35+ rule (SQL injection, nonce/capability nai, unescaped output, mass-assignment, eval/shell, unsafe upload, debug leftover…), structure (README/tests/.gitignore/.env), tarpor AI sobcheye jhunkir 6 file line dhore poRe. **AI-er finding tokhon-i rakhi jokhon se je code line quote kore seta file-e oi line-e (±2) sotti ache** — banano finding fele dei. Output: severity + `file:line` + keno + kibhabe thik korbe. Option: `bughunt <folder> quick` (AI chhara) · `… tests` (project-er nijer test-o chalay, `agent.shell` permission lage) · `bughunt last` · `bughunt fix <folder>` (confirmed shomosya fix-er `dev` command dey). Ager hunt-er shathe **notun / fixed** dekhay; puro report `data/reports/`-e. Clean report = bug nai-er proof na; rule false alarm dite pare.
- **System import**: `import system https://github.com/owner/repo` · `import system owner/repo as naam` · `import system C:\x\site.zip` · `import system C:\x\folder` — onno jayga theke nijer systems folder-e ane (`systems_dir` setting-e bodlano jay), tomar original chhuy na. git: shudhu https, github/gitlab/bitbucket/codeberg, hook bondho, submodule nai, private GitHub hole `github` connector-er token (command-e/log-e/clone config-e thake na). Zip: path-escape, symlink, 1 GB/60k file protection. `system.import` permission lage. **Import-er somoy kichu chalay na** — shesh-e card + `bughunt` / `atlas learn` chip.
- **System Atlas**: `atlas scan [folder]` — tomar dev folder-gulo (Projects, dev, code, repos, htdocs, xampp, laragon, www… ba `atlas_roots` setting) theke WordPress/Laravel/Node/Python/Flutter/Go/.NET/git system khuje card banay (stack, size, run/test command, git remote/branch/uncommitted). `atlas` (list) · `atlas <naam>` · `atlas learn <naam|all>` (AI structure + key file poRe architecture note likhe: module, route, data, convention, risky jaiga) · `atlas status` (code bodle gele summary purano dekhay) · `atlas refresh` · `atlas forget <naam>`. Pore **je kono chat-e system-er naam likhle** (jemon "EcomSuite-er checkout bug") card + shikha note AI-er context-e auto ashe.
  Safety: **PC-r puro disk chupchap access na** — tumi kon folder dibe seta permission-e bolo (`files.read`, root-e "always" dile tar niche-r shob folder cover); `.env`/key/vault file kokhono poRe na (shudhu `.env.example`); git URL-er password muchhe rakhe.

## 0R. GitHub-e likha, comment, merge (1.0.97)
Shob command-er age DreamOS tomar permission chay (`api.write`) — prompt-e **thik ki post/commit/merge hobe** ta dekhay. Scheduled/background kaje kokhono GitHub-e likhe na. Token-e write right lagbe (classic: `repo` · fine-grained: Contents/Issues/Pull requests = Read and write), `github` connector-e.
- `github issue new owner/repo: Title | body` · `github comment owner/repo#12: kotha` (issue ba PR-e) · `github close owner/repo#12` / `github reopen …` · `github label owner/repo#12: bug, urgent`
- `github branch owner/repo new-name [from main]`
- `github write owner/repo path/file.py: <content>` (ba `… from C:\file.py`) — **default-e notun branch-e** (`dreamos/<somoy>`) commit kore, main-e na. Main-e commit korte hole likho `on main` (prompt-e ⚠ dekhabe). `.github/workflows` file-e extra ⚠; `.env`/key file kokhono commit hoy na. Tarpor `github pr new owner/repo branch -> main [draft]: Title | body`.
- `github review owner/repo#9 approve|changes|comment: kotha`
- `github merge owner/repo#9 [merge|squash|rebase] [anyway]` — age PR dekhe: closed / draft / conflict / CI fail / CI cholche thakle **refuse** (CI fail-e shudhu `anyway` likhle). Merge tomar dekha commit-e pin kora (por-e push hole merge hoy na). Default = merge commit. Merge fire neya jay na.
- Je text-e API key/token/password mone hoy sheta **post-i hoy na** (refuse). Ja ekhane NEI (ichchakrito): repo/branch/file delete, force-push, settings, secrets, collaborator, release.

## 0Q. Artifacts, diagram/math, data chart, GitHub/Notion/Drive (1.0.96)
- **Artifacts panel**: chat-er jekono ```html code block-er 🎨 **Artifact** button chaple dan-dik-e panel khole — **Preview** (live) ar **Code** (edit korte paro) tab. Code bodlao → 💾 **Save version** (ager version thake, upore drop-down theke jekono version-e fire jao). "Ki bodlabo?" box-e likho ("button lal koro, pricing section add koro") → ✨ **Bodlao**: AI puro page abar likhe notun version hishebe rakhe. ⬇ diye .html download. PC-r file khulte: `artifact open C:\site\index.html` (oi file-er pashe-r css/js/chhoto image bhitore dhukiye dey; file-permission chay). `artifacts` diye list. Proti artifact-e max 30 version.
  Safety: preview ekta `sandbox` iframe-e — DreamOS-er token/cookie/storage/page porte pare na, ar CSP-te **internet puro bondho** (fetch/XHR, CDN script, Google Fonts, bairer image, form post kichui na). Tai page-ta ek file-e rakho; internet lage emon kichu preview-te kaj korbe na (download kore browser-e khulle korbe).
- **Diagram + math**: AI ```mermaid block likhle chitro (flowchart/sequence/gantt…) hoye dekha jay; `</>` button-e source. Math: `$$E=mc^2$$`, `\( a_1+b^2 \)`, `$x^2$` — KaTeX-e render. "$5 ar $10" ba code-er bhitor-er `$` math hoy na. Duto library-i DreamOS-er bhitore (internet theke namey na) ar shudhu je message-e dorkar sheikhane load hoy; mermaid `strict` mode (label-e HTML/script cholbe na), KaTeX-e `trust` off. Syntax bhul thakle source dekhay, crash kore na.
- **Data analysis chart**: `analyze sales.csv: mash onujayi bikri-r bar chart dao` — AI python likhe, tumi code dekhe approve korle chalay, chart PNG **chat-e-i** dekhay (code-ta-o dekhay). Chart-er jonno `pip install matplotlib pandas` (ekbar). Script shudhu `plt.savefig('naam.png')` dite pare — onno kono path/format na; PNG-ta check kore tarpor dekhay (max 2 MB, 3 ta).
  **Sandbox (`analysis sandbox` likhe dekho)**: ① AST allowlist ② runtime import guard (script nije shudhu allowed lib import korte pare) ③ python socket bondho + Linux-e `unshare -rn` (kernel-level empty network) ④ shudhu temp folder-e likha jay ⑤ Linux/macOS-e CPU/memory/file-size limit ⑥ 30s-e kill, output capped, env whitelist. **Honest**: eta container na. Windows-e kernel-level network/memory jail Docker chhara hoy na — tai ⑤ ar unshare Windows-e nai. Asol gate: tumi permission prompt-e code dekhe approve koro.
- **GitHub / Notion / Google Drive (shudhu PORA)**: `github repos` · `github issues owner/repo` · `github prs owner/repo` · `github ci owner/repo` (pass/fail) · `github file owner/repo path` · `notion search <kotha>` · `notion page <id ba link>` · `gdrive search <kotha>` · `gdrive read <id ba link>`. Setup: GitHub/Notion = Control center > Connectors (preset `github` / `notion`, naam `github` / `notion`, shudhu token; Notion-e page-e integration share korte hobe). Drive = Control center > Apps > Google-e `drive_read` tik diye Connect. `github repos/issues/…` shudhu PORA (likha/merge-er jonno 0R dekho). Notion/Drive-e kono write nai — shudhu GET, fixed host (api.github.com / api.notion.com / googleapis), redirect nai, token kokhono uttore ashe na, file/page-er bhitore key/password thakle `***` hoye jay, lomba text 4000 char-e kata, proti call-e `api.call` permission.

## 0P. Chat-er notun shubidha — style, pin, search, share, version (1.0.95)
- **Style**: `style short` (shob chat-e) · `style here teacher` (shudhu ei chat-e) · `style: choto line-e, Banglish-e, example shoho` (nijer moto) · `style list` · `style off`. Chat-er upore 🎨 drop-down-e ei chat-er style bodlano jay. Shudhu uttor-er HOW (lomba/tone) bodlay — DreamOS ki korte pare ba permission niyom bodlay na. Shob-chat style shudhu admin (Noman) set korte pare.
- **Pin + search**: chat-er 📌 button ba `pin chat` / `unpin chat` — pin kora chat sidebar-er upore. Sidebar-er 🔎 box-e (ba `search chats: hosting`) ei project-er shob chat-e text khujo; click korle oi chat khule message highlight hoy. Incognito chat-e kokhono khuje na.
- **Share link**: `share chat` (ba 🔗 button; `share chat 30 days`) — ei chat-er **read-only freeze kora copy**-r link. Password/API key [hidden] hoy, tomar PC-r folder path chhoto hoy, file/button marker bad. Link-e kono script nai, unguessable, noindex. `shares` diye list, `unshare <id>` / `unshare all` diye ekdom bondho. Incognito chat share hoy na. Bairer manush khulte hole `public url https://tomar-tunnel` set korte hobe (DreamOS nijer theke tunnel khole na).
- **Edit-er version (‹ 1/2 ›)**: kono message ✎ edit kore abar pathale ager version muche jay na — message-er pashe ‹ 1/2 › ashe, click kore ager/porer version-e jao. Proti message-e max 10 version; incognito chat-e version rakhe na; ager message edit korle tar por-er message-er version-gulo bad jay.

## 0O. Build-er age prosno + option (Ask first, 1.0.94)
- `build: …` ba "ekta website/app/plugin banao" bolle DreamOS **age proyojon hole 2-4 ta prosno** kore — Claude-er moto, proti prosne 2-4 ta option (prothom ta ⭐ recommended, ekadhik pick kora jay emon prosne multi-select). Tumi option click koro, ba "Onno kichu" box-e nijer kotha likho, ba **🤖 Tumi-i thik koro** dao (⭐ option dhora hobe). Tarpor build shuru hoy, tomar choice-gulo brief-e (ar project-er `docs/brief.md`-e) thake.
- Ja brief-e/project notes-e/brand voice-e agei ache ta jigesh kore na; brief sposhto hole kono prosnoi kore na. Ekta AI call, ar scheduled (unattended) kaj-e kokhono prosno kore na.
- Telegram-e option button nai: prosno letter shoho ashe, `1a 2b` (ekadhik hole `2a,c`) ba `ok` (= recommended) ba nijer kotha likhe uttor dao.
- Ekbar skip: request-e likho "prosno korba na" / "just build" / "no questions". Shob shomoy off: `ask first off` (abar `ask first on`, dekhte `ask first status` — alias `prosno on|off`). Off/on shudhu owner (Noman) korte pare.

## 0N. WhatsApp chobi/voice/PDF, aro chips, update-er pura test (1.0.93)
- **WhatsApp attachment** (shudhu PORA, kichu pathay na): customer chobi/voice/PDF pathale `wa inbox`-e 📎 dekhabe. Ekbar `wa token <access token>` dao (Meta app → WhatsApp → API Setup; owner only, encrypted rakha hoy, chat theke muche dite paro). Tarpor `wa media <id>` (ba `wa media latest`): DreamOS Meta theke file ta nambay (shudhu GET), Meta-r dewa SHA-256 mile dekhe, tarpor — chobi hole vision AI bole ki ache (bKash/Nagad screenshot-er amount/TrxID porbe, kintu "not verified" bole), voice hole local Whisper text kore, PDF/document hole text pore. Tarpor `wa draft <id>` dile oi tottho dhore reply draft likhe. Safety: shudhu Meta-r https host (fbsbx/whatsapp.net/fbcdn/facebook.com), max 16 MB, shudhu chobi/audio/PDF/office/text, file-er naam DreamOS nijei dey, SHA-256 na mile file muche dey, file-write + API permission chay, kono file nijer theke nambe na (wamedia.py-te shudhu duita GET ache, post/send nai).
- **Aro chips**: SEO, rank, leads, client add, projects, pc check, doctor, digest/brief, dashboard, sitecheck, renewals, anomalies, WhatsApp-er pore-o porer-step button ashe (shob button-er command DreamOS-e test kora).
- **Update-er pura test**: `update check → update download → SHA-256 + Ed25519 signature` ekta asol local HTTPS server-er shathe test kora: installer bodlale, manifest edit korle, onner key-r signature, unsigned manifest — shob refuse hoy.

## 0M. Multi-agent research, WhatsApp draft inbox, offline wake-word (1.0.92)
- **Team research**: `team research: BD-te best hosting kon ta` (ba `research team:` / `multi research:`) — 3-5 ta agent alada alada angle (daam, competitor, risk, latest…) ek-shathe net-e khuje, tarpor editor shob mila ke ek uttor dey: agreed ki, conflict ki, ja jana jay ni ki — shesh-e Sources. Shudhu proshno-ta search-e jay (memory/file na). Khoroch ~ (angle + 2) ta AI call; `research_angles` setting (3-5, default 4). Ekta angle fail korleo baki gulo cholte thake.
- **WhatsApp inbox (shudhu draft)**: customer-er WhatsApp message DreamOS-e ashe, DreamOS reply-er draft likhe (docs-er real fact diye, na jante `[fill: …]`, refund/legal/complaint-e ⚠️), tumi porbe ar nijer hate pathabe — DreamOS-e message PATHANOR kono code-i nai. Setup: `wa setup` (verify token + steps), Meta app → WhatsApp → Webhook-e Callback URL `https://<tomar public tunnel>/wa/webhook` + verify token, "messages" subscribe, tarpor `wa secret <App Secret>` (encrypted; secret na dile shob webhook POST refuse). Commands: `wa inbox`, `wa draft latest` (ba `wa draft 5`) — 💬 link-e chaple WhatsApp khole SHORT draft lekha thake; `wa done 5`, `wa clear`. Webhook shudhu Meta-r signature (X-Hub-Signature-256) mile grohon kore; text-i save hoy, 1 MB-r boro body refuse.
- **Offline wake-word**: `wake on` — "ok Don" / "okay Don" / "hey Don" (assistant-er naam onujayi) bolle DreamOS nijei uttor dey, ei PC-tei chine (Vosk, internet lage na; audio save/pathano hoy na). Ekbar setup: `wake setup` (pip install vosk sounddevice, permission chay) + `vosk-model-small-en-us-0.15` https://alphacephei.com/vosk/models theke nambiye `data\models\vosk\` folder-e unzip (DreamOS nijer theke model nambay na — checksum nai). `wake status`, `wake off`. DreamOS page khola thakte hobe (minimise cholbe). `wake on` korle DreamOS chalu hoy-e abar shuru hoy.

## 0L. Quick-reply chips (1.0.91)
- Kono kaj (backup, client pdf, ads watch, fleet watch, invoices…) shesh hole uttorer niche 2-3 ta **porer step button** ashe — jemon `client pdf` er pore 📊 Dashboard / 🧾 Invoices, `backup now` er pore ✔ Verify / 🔍 Restore preview. Click korle command ta tumi likhle jemon cholto temon-i chole; permission lagle abar-o jiggesh kore. Kaj fail korle 🔁 Abar koro / 📋 Aj-er kaj ashe. Chip shudhu shesh uttor-er niche dekhay, ar kono AI call lage na (khoroch 0).

## 0K. Wave 3 — Google Ads pull, client dashboard, backup ar update-er safety, voice (1.0.90)
- **Google Ads pull**: client-er ad account hishebe `gads_1234567890` (ba `123-456-7890`) dao (`client add: Rahim | ad: gads_123-456-7890`). `ads watch` ekhon Meta-r pashapashi Google Ads-o tane (Control center → Connectors → Google Ads lagbe; DreamOS shudhu report PORE, kichu bodlay na). Spend/click/result `ads add gads_1234567890 300 40 3` diyeo dewa jay.
- **Client dashboard**: `client dashboard Rahim last month` (ba `… 2026-10`) — ekta HTML page: KPI, ad-er din-ba-din chart, kaj, invoice (paid/unpaid/overdue), project. Internet lage na, browser-e khulo/print koro/client-ke pathao. Shob number DreamOS-er record theke; `client pdf` ar eta ek-i tothyo-r duto rup.
- **Backup — second folder / cloud**: `backup dir D:\Backup` ba Google Drive / OneDrive / Dropbox folder dao — protita full zip oikhaneo copy hobe (sync app chalu thakle cloud-eo). `backup dir show` / `backup dir off`. Protidin rat ~3:30-e automatic full zip (bondho: setting backup_zip=off), notun 10 ta rakhe; second folder-e copy fail korle notification.
- **Restore preview**: `restore preview latest` (ba zip-er naam) — restore korle ki bodlabe: kon table-e koto row, kon file ferot ashbe/bodlabe — kichu bodlay na. Tarpor `restore backup <naam>`.
- **Signed update (Ed25519)**: je PC-te release banao oikhane `update keygen` (private key data/update_private.key — backup-e jay na, kauke dio na; public key dekhay). `update sign 1.0.90 C:\path\DreamOS-Setup-1.0.90.exe https://…/DreamOS-Setup-1.0.90.exe` → data/updates/update.json (version+url+SHA-256 sign kora) — eta host-e upload koro. Onno PC-te `update pubkey <64-hex>` dile signature chara/bhul signature-er update NEVER nambe (update server hack hole-o fake installer ashbe na). `update pubkey` dekhay, `update pubkey off` bondho.
- **Voice**: Don kotha bolar shomoy **Esc** ba ⏹ Thamao chaple, ba kichu likhte shuru korle, ba mic chaple sathe sathe thame jay. Bangla bolar shomoy ৳/BDT → "টাকা", % → "শতাংশ", 1,500 → ১৫০০, .com → "ডট কম", & → "এবং" — uccharon shundor.
- **Incognito-te agent kaj**: incognito chat theke chalano kaj-er text/uttor runs-e save hoy na, work-log hoy na, run-er timeline file hoy na; incognito chhere gele uttor onno chat-e dhoke na. (Permission audit log-e shudhu kon folder/scope-e anumoti chaoa hoyechhilo thake — kaj-er kotha na.)

## 0J. Wave 2 — alada chat, incognito, backup, client PDF, ads alert, playbook (1.0.89)
- **Alada chat (thread)**: bam-er "Chat" panel-e ＋ Notun — ek project-er moddhe alada alada chat (protitar nijer history/summary). Commands: `new chat: SEO plan`, `threads`, `main chat`. Kaj-er history (worklog) ar memory shob chat-e shared.
- **Edit & resend**: nijer message-er pashe ✎ edit → text input-e ashe → thik kore pathao; oi message ar tar por-er shob muche notun uttor ashe.
- **Incognito 🕶️**: panel-e 🕶️ ba `incognito` — kono memory, work-log, summary, cache save hoy na; `incognito off` ba chhere gele sob muche jay (DreamOS restart dileo). Note: incognito-te kono kaj (agent run) chalale setar nijer run-record safety-r jonno thake.
- **Bhalo markdown**: table, link, quote, bold/italic, code block (Copy shoho) shundor dekhay.
- **Ctrl+K command palette**: Ctrl+K (ba ⌘K button) — command, project, chat khuje Enter dile hoye jay.
- **Data analysis**: `analyze C:\data\sales.csv: kon mashe sob cheye beshi bikri?` ba CSV/Excel/JSON attach kore "total koto / top 5 / average" — AI chhoto Python likhe, tumi code-ta dekhe OK dile chole, asol output ashe (number AI-er andaj na). Code-e file/network/os access bondho, 30 second limit.
- **Backup**: `backup now` — ekta zip (database + invoice/report file + SHA-256 manifest); `backup list`; `backup verify`; `restore backup latest` (age ekhon-kar obostha-r safety backup nei, tarpor permission chai). Token ar vault key zip-e thake na — onno PC-te restore korle API key abar dite hobe.
- **Client monthly PDF**: `client pdf Rahim last month` (ba `client pdf Rahim 2026-10`) — oi mash-er kaj (worklog), invoice (paid/unpaid/overdue), project, ads number — shob DreamOS-er record theke, AI kono number banay na. Tumi dekhe nijei pathao.
- **Ads alert**: `ads watch` (Meta theke gotokal-er number + check), `ads add act_123 500 80 6` (spend click result — Google Ads-o), `ads check`, `ads history`; `routine on adswatch` — proti shokal 10:00. Alert: khoroch ache kintu result nai, khoroch 2x, cost/result 2x, click/result ordhek. Kichu pause kore na.
- **Secret scan**: `secret scan <folder>` — API key, token, password, .env khuje (key-r shuru-r 4 akkhor-i dekhay). PR push ar deploy-r age auto cholbe; secret thakle push BONDHO (Settings-e secret_guard=0 dile off).
- **Playbook**: `playbook add weekly-seo: seo audit site.com ; fleet watch ; client pdf Rahim` → `playbook run weekly-seo` (step-ba-step, fail hole thame); `playbook list/show/remove`. Deploy/publish/send/delete step rakha jay na.
- **Update check**: `update url https://…/latest.json` (ekbar), `update check`, `update download` (SHA-256 mile tobei file rakhe, install tumi nije koro). Dainik background check shudhu notification dey.

## 0I. Kaj-er memory, live web, document, chat button (1.0.88)
- **Ager kaj mone rakhe**: proti shesh howa kaj (build, audit, report, export, fix…) ekta line-e jomay — tarikh, ki bolechile, ki holo, kon file. Shob chat-e ei history nijei prompt-e dhuke, tai "oi site-er ki korechilam?" bollei uttor pay.
  - `worklog` (ba `ki ki kaj hoyeche`) — ei project-er kaj; `worklog today` / `worklog week` / `worklog 30` / `worklog <keyword>` / `worklog all <keyword>` (shob project)
  - `chat search <keyword>` — ei project-er purano chat-e khuje dey
  - Auto-memory ekhon default chalu: tumi je kaj-er niyom/pochhondo/client tottho bolo seta nijei mone rakhe (secret mask kore). Bondho: Control center → Memory.
- **Chat-e live web**: `web: dollar rate aj koto` — net-e khuje source shoho uttor; "latest / price / dam / news / version" er proshno-e auto khuje (Settings → Chat-e live web: Auto/Off). Shudhu proshno-ta bahire jay, tomar memory/file na.
- **Document attach** (📎): PDF, Word, Excel, CSV, text, code — attach kore "eta theke total koto / bujhiye bolo / summary dao" bolo (max 8 MB, 3 ta).
- **Chat button**: ⧉ Copy · ↻ notun kore abar likho · ⏹ Stop (uttor lekha thamao) · uttorer niche ✂ Choto / 📖 Aro details / ✅ Checklist / 🌐 English / 🇧🇩 Bangla · code block-e Copy.

## 0H. Smart chat, kotha bola on/off, Fleet Watch (1.0.87)
- **Kotha bola control** (upore toggle: 🔊 Kotha bole · 🔇 Shudhu lekha · 🤫 Chup, PC-te save thake):
  - `kotha bolo na` / `voice off` / `mute` — shudhu lekha, kono awaz na
  - `chup thako` / `quiet mode` / `disturb korba na` — awaz-o na, nijer theke hello/reminder voice-o na (reminder lekha hishebe dekhay)
  - `kotha bolo` / `voice on` / `unmute` — abar kotha bolbe; `talk status` — ekhon kon mode
- **Smart chat**: choto proshno-e choto uttor, kothin proshno-e (keno/kivabe/compare/plan/error) gobhir structured uttor; "nishchit na" bole, bhul tottho banay na; ajker tarikh jane. Settings → "Chat-er uttor kemon hobe" (Smart / shob choto / shob khola).
  - `abar koro` / `again` / `ager ta abar` — ager command abar chalay
  - 24+ message-er por purano kotha nijei songkhep kore mone rakhe (chat lomba hole-o context hariye jay na)
  - `think: <proshno>` (ba `bhebe bolo: ...`) — draft → nijer bhul khuje → final uttor (3 bar AI call, boro proshno-er jonno)
- **Fleet Watch**: `fleet watch` (site health + SSL + update + domain expiry ek report), `domain add example.com 2027-03-01`, `domains`, `domain check`, `domain remove x.com`; `routine on fleetwatch` — proti shokal 8:00 nijei dekhe, shomossha/expiry-r 30/14/7/3 din age phone-e alert. DreamOS renew kore na.
- **Arabic Reel pack**: `arabic reel food` (ba `arabic reel travel 7`) — hook + scene + voice-over + caption + hashtag ekshathe, word repeat hoy na.
- **Lead follow-up**: `lead due 3 kal` (kal/aj/porshu/3d/2026-12-01), `leads due` (ba `follow-ups`) — kon lead-er follow-up deri/aj/agami 3 din; `routine on leadfollow` — proti shokal 9:30 dekhay. Kono message nijer theke pathay na.

## 0h. Je kono kisu bujhe nao (understand anything)
- `bujhao <file / folder / URL>` (ba `explain <x>`) — DreamOS oita pore clear Banglish-e bujhiye dey: eta ki, ki ache, mul part, ar kichu odd/problem thakle. File (PDF, Word, Excel, CSV, code, text), puro **project/codebase folder** (kon stack, kivabe organized, kivabe chalay), ba website — shob.
- Ekta **chobi/screenshot attach** kore "eta ki" / "eta bujhao" likhle DreamOS dekhe bole dey.
- Agent-ra kaj-er age `understand` tool diye project-ta bujhe ney — tai boro system-e kom bhul kore.

## 0g. Specialist agent — naam dhore dakle nijei puro kaj kore
- `specialist` (ba `agents`) — list. Protita agent ekjon senior expert: nijei plan kore, tool diye kaj kore, browse / research kore, nije check kore, sheshe Banglish-e bole. Publish / send / deploy / taka khoroch nije kore na — draft diye tomake dekhay, tumi click koro. (Control center → Specialist agent tab-e button-o ache.)
- `seo: <site ba lokkho>` — SEO Agent: site audit (title, meta, heading, schema, sitemap, speed, broken link), keyword map, on-page fix (DreamOS site chalale admin-e, noile ready kore paste korar jonno), technical SEO, **white-hat** backlink plan + outreach draft (PBN / spam link na), content calendar. Jemon `seo: shopnowbd.net`
- `marketing: <lokkho>` — Marketing Agent: market + customer research, positioning, offer, pricing, funnel, high-converting copy, email/launch sequence, 30-din plan + KPI
- `social ad: <product/brief>` — Social Media Ad Agent: market research → audience → campaign structure → 3-5 creative concept (hook, script/shot-list, caption) + Canva brief → content idea. Shudhu DRAFT, launch/boost tumi koro
- `code: <ki banabe>` ba `code <folder>: <kaj>` — Coding Agent: expert full-stack — website, app, SaaS, plugin, API; design/spec theke banay, clean + secure code, nije test chaliye dekhe. Deploy tumi koro
- `bugfix <folder>: <bug>` — Bug-Fixing Agent: age bug reproduce kore, asol root cause ber kore, thik jaygায় fix kore, test diye prove kore, regression test rakhe
- `security <folder ba nijer site>: <scope>` — Security Agent: shudhu **tomar NIJER** code/site-er defensive review — durbolota (access control, injection, XSS, CSRF, auth, upload, secret, purono dependency) khuje, dev-e safe vabe confirm kore, fix + harden kore, findings report. Onner site-e kaj kore na, exploit/malware banay na. Nijer site age `siteguard add` diye joga koro
- `uiux: <design lokkho>` ba `uiux <folder>: <kaj>` — UI/UX Design Agent: idea / rough design theke clean, modern, responsive, accessible UI code kore banay, phone + desktop width-e nije dekhe thik kore. Tar kache category onujayi template / component / icon / illustration-er collection (Tabler, shadcn, HTML5 UP, Cerberus email, Lucide, unDraw …) ache, oigula reference kore ORIGINAL banay (kono brand-er logo/design copy kore na)
- 🔗 **Team pipeline** (agent-ra ekshathe kaj kore, ek jon-er kaj arek jon-er kache jay): `build team: <ki banabo>` — notun kichu: Coding → UI/UX → Security. `pipeline <folder>: <kaj>` — age banano project-e: Security → Bug-fix. Nijer stage bachhte: `pipeline(code,security): <kaj>`. Shob stage draft/review — publish/deploy tumi koro
- 🧠 **Agent-ra shekhe ar mone rakhe:** protita agent-er kache tar field-er expert checklist ache (SEO, OWASP security, copywriting, debugging method …). Tumi nijer niyom shekhate paro: `<agent> rule: <ja mene cholbe>` (jemon `seo rule: meta-te Bangla rakho`, `code rule: Tailwind use koro`) — protibar oi agent seta mene korbe. Dekhte: `<agent> rules`, bad dite: `<agent> forget rule <number>`. Agent aager run-o mone rakhe (ek site-e aager ki korechilo)
- 🔧 **Agent-der gobhir tool:** Security agent dependency-te **CVE** (OSV database) ar security header check kore; SEO agent **PageSpeed / Core Web Vitals** maape; Coding agent **lint / type-check** (ruff/eslint/tsc/php) chalay — shob nijei, tomar PC-r internet diye
- ✅ **Nijeke jachai (quality gate):** kaj shesh-e agent nijer kaj tar checklist diye grade kore (🔎 Self-check: X/10 + ki baki) — report-er age. Bondho korte Settings → `agent_selfcheck` off
- 🧭 **Lead agent:** `lead: <boro lokkho>` — ekjon lead agent nijei thik kore kon kon specialist, kon order-e lagbe, tarpor team pipeline chalay (jemon code → UI/UX → security)
- 💡 **Saver brain (kom khoroche beshi quality):** ekta strong model (Claude Opus/Fable …) connect thakle agent-der jonno **blueprint (plan)** ar **grade** strong model kore, asol kaj cheaper model kore — Control center → Models-e strong model + budget set koro (`quality_mode`, `strong_budget`)
- ⚡ **Code mode (DeepSeek Harness style):** agent ek call-e onek read-only tool (file, URL, search) ek shathe chalay (`multi`); ar boro multi-step kaj-e ekta puro **program likhe chalay** (`code_exec`, Python/Node, `import dsh` helper) — step kom, khoroch kom, druto. Code chalanor age protibar **tomar permission** chay (folder onujayi), destructive / publish / delete / send code block kore, ar folder-er baire likhte pare na
- 🔍 **Run trace / replay:** `agent runs` — shesh kaj gula; `trace <id>` ba `trace last` — ekta run-er protita step (plan, tool, file, check, result) dekhe audit koro
- 🧩 **Tool plugin:** `data/plugins/` folder-e ekta .py file rakho jate `TOOLS = [{"name":..., "desc":..., "fn": lambda a, job: ...}]` ache — DreamOS oita agent-er notun tool hishebe load kore (tomar nijer code; bhanga plugin core bhange na). `plugins` diye list dekho

## 0b. Kaj (task) — tarikh ar din onujayi
- `task: kal bikal 4tay Rahim-er sathe meeting` ba "15 tarikh invoice pathate hobe, save kore rakho" — aj, kal, porshu, shombar…robibar, "agami shukrobar", "15 tarikh", "20 Nov", "3 din por", sokal/dupur/bikal/sondha/rat bujhe
- Mic-e Banglay bolleo hoy: "কাল বিকাল সাড়ে চারটায় রহিমের সাথে মিটিং সেভ করে রাখো", "আজকে কী কী কাজ আছে", "তিন নম্বর কাজ শেষ"
- Repeat: "protidin sokal 9tay…", "proti shukrobar…", "protimash 5 tarikh…"
- `aj ki kaj`, `kal ki kaj`, `shukrobar ki kaj`, `15 tarikh e ki kaj`, `ei shoptaher kaj`, `tasks`
- `task done 3`, `task delete 3`, `task move 3 shukrobar 4tay`; bam panel-e "Aj" list-e tik diye shesh
- Shomoy deya kaj-er 15 minute age mone koriye dey (page-e kotha bole, Telegram-e message); protidin-er brief-e ajker kaj thake

## 1a. Project (nijer ar client-er)
- Upore dropdown theke project bodlao; "＋ Notun project" diye client project khulo (naam, client, folder, notes, brand voice, rules, budget)
- Protita project-er alada chat, memory, key, budget; client project-e DreamOS shudhu oi client-er kaj kore, onno client-er data mishay na
- Purono project "Archive" korle list theke lukay, data thake
- 🗂 button: ei project-er settings

## 1c. Website / software banano (file hishebe, chat-e code na)
- `build: <ki banabo>` ba shadharon bhashay "ekta website banao ..." — prothom bar jigesh kore kon drive/folder-e rakhbo
- Website: AI lekha + structure plan kore, DreamOS-er nijer premium design system (Site Kit) diye banay, tarpor screenshot niye designer-er moto check kore thik kore — client-ke dekhanor moto professional
- Tarpor `<drive>/DreamLance-Projects/<project>/<kaj>/` e shajano folder: README, docs/brief, assets/css, assets/js, assets/images, tests
- Banano shesh hole test, chokhe-dekha check (desktop + mobile screenshot, broken link, console error), ar puro folder zip download
- `site check <folder ba https://...>` — je kono site check
- `site update <folder>: <ki bodlabo>` — DreamOS Site Kit-e banano site-er lekha / rong / section bodlao (design thik thake), jemon `site update ~/DreamLance-Projects/x/shop: phone 01XXXXXXXXX, green color`
- `build: <system / SaaS / app / plugin-er brief>` — Noman-er process mene: 1 plan → 2 PRD → 3 TRD (stack bachai) → 4 UX flow → 5 schema → 6 logic → 7 build plan with prompts (docs/ folder-e). Tumi `ha` bolle step-by-step TDD build, proti feature-er por security agent bhangar cheshta kore, sheshe compression/cache/performance review. Stack: React, Next.js, Angular, Vue, TypeScript, React Native, Swift, Kotlin, Node.js, .NET, Go, Java, Python, PostgreSQL, MSSQL, InfluxDB, TimescaleDB, Supabase — brief-e naam likhlei sheta use kore
- `build plan run <folder>` — agee rakha plan (docs/ + build-plan.json) dhore build shuru koro
- `kaj: <je kono kaj>` — Cowork-er moto agent: nijei plan (todo) kore, file pore/likhe, command chalay (tumi folder approve korle), web search kore, browser-e dekhe, Word / Excel / PDF banay, DreamOS-er command use kore, sheshe nije check kore. Jemon `kaj: Bangladesh-er top 5 courier API compare kore Excel banao`, `kaj: amar portfolio site-er hero ar mobile menu thik koro`. Workspace-e (upore panel icon) likhle nijei `kaj:` hoy
- PC + browser: `settings khule dao`, `wifi setting kholo`, `task manager kholo` (shathe shathe, AI lage na) · `browser-e giye … search kore dao` · `samsung a55-er best deal khuje dao` (Daraz, Star Tech, Ryans… compare kore table + link dibe). Login / password / card / OTP tumi nije dao; kena / pay / order-er final click shob shomoy tumi koro
- `verify <folder>` — je kono project chaliye proman diye check: browser-e proti page (1440px + 390px, console error, fail request, mobile overflow), project-er e2e test, vision AI vs UX flow, security tool (gitleaks, semgrep, npm audit, pip-audit, composer audit, govulncheck, dotnet, ZAP + DreamOS secret scan), Lighthouse score, zstd/br/gzip ashole kaj kore kina. Shomossa pele ekbar thik kore abar mape — report docs/09-verify.md
- `siteguard` — website-er malware / webshell / hacklink / SEO spam / bot pahara (Control center → Site Guard). `siteguard key` → key cPanel-e authorize, `siteguard add shopnow user@shopnowbd.net https://shopnowbd.net`, `siteguard scan shopnow` (shudhu pore), `siteguard clean shopnow` (backup + quarantine, tumi approve korle), `siteguard restore shopnow <time>`, `siteguard ticket shopnow` (host-er jonno), `siteguard local <folder>` (backup scan), proti rat: `routine on siteguard`
- Model connect: upore AI chip-e click → Gemini / Claude / GPT tab → key paste → Connect (save-er age key check kore)
- `guideline` — build guideline dekho | `guideline add: <rule>` — nijer rule jog koro (Control center → Build guideline-eo pare)
- `stacks` — kon language/framework-er tool ei PC-te ache, kon gulo install korte hobe
- DreamOS je file banay (launch pack, report, screenshot, project) shob-er pashe ⬇ download button

## 1e. Apps: Google, Canva ar onnanno (Control center > Apps)
- Google ekbar connect korlei: Gmail, Drive, Calendar, Sheets, Docs, Search Console, Analytics, YouTube, Ads, Business Profile (ja tik dibe)
- Client project-e client-er nijer Google/Canva account alada connect kora jay
- `gmail` — unread mail-er summary + reply draft (mail-er phone/email mask kore AI-ke dei); `gmail draft 1` — Gmail-e DRAFT rakhi, pathai na
- `drive` — Drive > DreamOS > <project> folder; `drive upload <file ba folder>` — folder zip kore upload
- `calendar` — samner 7 din; `calendar add: kal 4tay Rahim-er sathe meeting` (age jigesh kore)
- `youtube` — channel stats
- `canva: eid offer instagram story` — thik size-er notun Canva design + design plan, edit link; `canva list`; `canva export <id> png` (pdf, jpg, mp4, pptx)
- Connectors: Notion, Brevo (email/SMS), Cloudflare notun; ager gulo (WordPress, Woo, Shopify, Chatwoot, Cal.com, GitHub, GA4, Search Console, Google Ads) thakche

## 1d. Model bodlano
- Control center > Models (ba bam-er "Core circuits"-e click): protita API-r shob model live list, bechhe "Use"
- Chat/Telegram: `model` (ekhon kon model), `models gemini` (ki ki ache), `model gemini gemini-3.6-flash` (bodlao)

## 1b. Saver brain (kom khoroche Opus/Fable-er moto kaj)
- Claude key + ekta cheap cloud model (DeepSeek / Qwen / Kimi / Groq / Gemini Flash) thakle nijei chalu hoy
- Daami model (Opus / Fable) shudhu PLAN ar REVIEW kore; lomba lekha cheap model lekhe, review-er fix boshay
- Protidiner chat ar kaj kokhono daami model-e jay na; code 2 bar fail hole daami model teacher hoye fix kore
- Claude-e prompt cache: ek-i rule/skill bar bar pathale kom taka lage
- `saver` — status ar ei mash-er khoroch; `saver budget 10` (USD/mash), `saver model claude-fable-5-1`, `saver off` / `saver on`
- `deep: <proshno>` — joruri proshne best uttor (plan + review shoho)
- PC-te Claude Code install + login thakle `ship` code lekhe Claude Code diye (tomar Claude plan), test DreamOS nije chalay

## 2. Nijer theke bujhe plan kore kaj
- Boro kaj e age plan dekhai, tumi approve korle kaj kori
- `goal: ...` — boro lokkho chhoto step e bhag kore kori
- `brief` — aj ki kaj, ki pending, ki problem

## 3. Software development (SaaS, website, plugin)
- `code <folder>: <kaj>` — code likhi, test chalai, fail hole fix kori
- `ship <folder>: <kaj>` — build → test → fix → commit → staging deploy → report
- `review <folder>` — code review, bug ar security problem
- `learn project <folder>` — tomar purono project theke shikhe style follow kori
- `skills`, `blueprints` — Laravel / WordPress / SaaS er ready naksha ar GitHub skill
- `api: <ki lagbe>` — 1400+ free API theke khuje dei
- `agent: <ki lagbe>` — 130+ AI agent project-er idea theke khuje, DreamOS e kivabe korbo bole dei (jemon `agent: customer support`)

## 3b. Ready skill (free model-e-o bhalo kaj kore)
Shudhu bolo, DreamOS nijei shothik skill niye kaj kore:
- Customer support reply (delivery late, refund, payment problem — escalate rule shoho)
- Lead score ar follow-up message (Day 0 / 2 / 5 / 10)
- Ek content theke Facebook post, Reel script, caption, email, carousel
- Competitor watch (grid, gap, 3 ta move)
- Meeting / call notes → decision, action item, follow-up message
- Product description, SEO title/meta, FAQ (BD shop-er jonno)
- Customer data privacy (phone, address, key cloud AI-te pathabo na)
Draft ami likhi; pathano ba publish tumi koro.

## 3c. Launch marketing pack (software baniye marketing)
- `launch <folder ba naam>` ba `launch <folder>: <brief>` — product-er README/docs theke 7 ta draft file: positioning, landing page copy, Meta ad, Google ad (character limit check kora), Reel script + 7 din calendar, email sequence, promo video brief
- `launches` — ager pack gulo
- Jeta jani na (price, offer, link) seta `[CONFIRM]` likhe README-te list kore; kono fake review/number likhi na
- Shob DRAFT: ad chalano, post, email, taka khoroch tumi

## 4. Deploy (server)
- `deploy targets`, `deploy <target>`, `rollback <target>`
- Age staging, tarpor production; health check fail hole nijei rollback

## 5. SEO (kaj-o kori, shudhu plan na)
- `seo auto <site>` — puro site crawl, protiti page er title/meta/H1/link/schema fix ready
- `seo changes` — ki ready ase dekho; `seo apply 1,2,5` — tumi bolle WordPress e boshai
- `seo plan <site>` — Search Console data theke priority plan
- `seo post: <topic>` — SEO article draft

## 6. Ads
- `google ad: <brief>` — campaign + ad group + keyword + ad, shob PAUSED
- Facebook / Meta ad — campaign → ad set → creative → ad, shob PAUSED draft
- `ads report` — performance ar ki bodlano uchit
- Publish ar taka khoroch shob somoy TUMI koro — ami publish/pay/boost click kori na

## 7. Computer ar browser control
- Browser e site e kaj kori (login tumi nije koro, ami password type kori na)
- Desktop app e screen dekhe mouse/keyboard chalai (permission dile)
- File pora/lekha, command chalano — protibar permission chai

## 7a. PC Doctor — computer thik kora + software install (Control center → PC Doctor)
- `pc check` — puro computer check (speed, RAM, disk jayga, disk health, driver / device, Windows Defender + virus, firewall, internet / DNS, crash / blue screen, sound, printer). Kichu bodlay na. Area dhore: `pc check virus`, `pc check drivers`, `pc check network`, `pc check disk`, `pc check sound`, `pc check printer`, `pc check errors`, `pc check hardware` (battery khoy, RAM, disk temp/khoy, boot time), `pc check deepsec` (hosts hijack, lukano proxy, sondehojonok startup — virus/redirect khuje)
- `pc fix <naam>` — ekta fix chalay, protibar tomar permission niye: `clean_temp`, `flush_dns`, `network_reset`, `restart_audio`, `restart_spooler`, `restart_explorer`, `sfc`, `dism`, `check_disk`, `drivers`, `windows_update`, `defender_update`, `defender_quick`, `defender_full`, `defender_offline`, `defender_remove`, `defender_on`, `firewall_on`, `startup_apps` (startup list + toggle page), `proxy_off` (hijack proxy bondho), `hosts_clean` (hosts hijack line muche, backup niye), `show_top`
- `apps backup` — tomar install-kora shob app-er list ekta file-e save kore (notun PC-te niye jaoyar jonno). `apps restore <file>` — oi list theke shob app abar install. `new pc setup` — notun PC-te joruri free app gula (Chrome, 7-Zip, VLC, VS Code, PowerToys …) ek click-e install
- `pc speedtest` — internet-er download speed + latency maape (kichu bodlay na). `pc crash` — shesh blue screen gula + error code, ar Windows Debugging Tools thakle **kon driver** dayi ta ber kore
- Windows-er error-er **screenshot** diye "ei error ta thik koro" bolle — DreamOS screenshot pore error ta bojhe, official (Microsoft) fix khuje, ar nirapod hole nijei `pc fix` chalay (protibar permission niye)
- Admin kaj (sfc, network reset, driver, virus remove …) Windows-er nijer **Yes (UAC)** chaibe — oita tumi chapbe; DreamOS UAC bypass kore na, Defender / firewall kokhono bondho kore na, registry ar tomar file chhoy na
- Normal bhasha-o hoy: "computer slow hoye geche", "awaz ashe na", "virus ache kina dekho", "driver problem", "internet cholche na" → agent nije check → karon → fix → abar check kore bole
- `pc doctor test` — ei computer-e kon check kaj korchhe dekhe (kichu bodlay na); report `data/pcdoctor_selftest.json`
- `pc health` — Health score (0-100) ar trend. Proti 6 ghontay DreamOS nijei check kore (`pc watch on/off`); notun boro shomossa, score hothat kome gele ba kono program nijei startup-e boshle phone / Telegram-e alert
- Boro fix-er age (network reset, sfc, DISM, driver, virus remove) DreamOS Windows **restore point** banay, driver update-er age purono driver backup rakhe. Gondogol hole `pc undo` → System Restore khule, "DreamOS before …" point bachhai koro. System Restore bondho thakle `pc fix restore_on`
- `install: vlc`, `chrome install kore dao`, `zoom install koro` — winget / Microsoft Store (official) theke install; onek mil thakle kon ta jiggesh kore; na pele official website-er download page browser-e khule dey (download tumi chapo). `software update koro` — shob app update. Linux-e Flathub (flatpak)

## 8. Business management
- `client add: ...`, `project add: ...`, `invoice add: ...`
- `clients`, `projects`, `invoices`, `project done #2`, `invoice paid #3`
- `report client <naam>` — client report (PDF / Word)
- ShopNow BD WooCommerce sales report
- Alada client er jonno alada workspace (brand voice, rule, budget)

## 8b. Customer inbox ar booking (Chatwoot, Cal.com connect korle)
- `inbox` — open customer chat porhe protitar jonno reply draft (phone/email/naam mask kore AI-ke dei, customer-ke kichu pathai na)
- `inbox note 12` — oi draft chat-er PRIVATE note-e rakhi (customer dekhbe na, tumi nije copy kore pathao)
- `bookings` — Cal.com-er upcoming booking (Bangladesh time)
- `apps` — kon free app kaje lagbe (Chatwoot, Cal.com, OpenWhispr, Cap, OpenProject, AppFlowy); `apps chatwoot` e boshanor guide

## 9. Pahara ar alert
- `monitor add <site>` — down / slow / SSL shesh hole alert + fix plan (`fix #1`)
- `monitors`, `monitor remove #1`
- `doctor` — puro system check (AI, key, speed, Telegram, SSH)
- Protidin nijei backup

## 10. Telegram theke control
- Phone theke chat, plan approve, report, daily brief — PC te kono port khulte hoy na

## 11. Content ar onnanno
- Chobi banano (Gemini/OpenAI key lage), HTML theke video, video link theke transcript
- Competitor site analysis, trading analysis
- Je kono uttor PDF / Word e download (uttorer niche 📄 📝)

## 12. Shikhte thaki
- 👎 diye bhul dhoriye dile rule hishebe mone rakhi
- Kaj fix / build korle lesson jomai, porer bar kaje lagai — `lessons`
- `make my model` — tomar tottho diye nijer local model "dreamlance-noman"
- `profile` — ami tomar somporke ki jani
- `compare models` — kon AI tomar kaje bhalo
- Ek AI fail korle onno AI te chole jai (Gemini → Groq/Ollama Cloud → Claude → OpenAI → local)

## Mone rakho
- Google Ads, Meta, Search Console, WordPress, server SSH — access/key connect korle tobe chalu hoy (Control center)
- Druto ar bhalo uttorer jonno Control center → Cloud AI te Groq ba Ollama Cloud key add koro
