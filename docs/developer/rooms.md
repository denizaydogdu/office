# Announcements, Sunucu odası, Ar-Ge, Video Studio, project sorumlusu notes, morning summary

> Moved verbatim from the CEO's `CLAUDE.md` on 2026-11-13 (split approved by the owner). In this text "you" is the
> CEO session. A section named in quotes ("see …") may live in another file: the index in
> [`../DEVELOPER.md`](../DEVELOPER.md) lists where each one is. The CEO's own rule set is `CLAUDE.md`; when a
> CEO-facing rule changes here, change `CLAUDE.md` too.

**Roadmap items [12](../ROADMAP.md#12--define-integration-permissions) · [14](../ROADMAP.md#14--assess-video-studio-distribution)**

Video Studio remains disabled by default while distribution depends on engine availability.

## Announcements (duyurular)
The owner's announcement to every office session (`bin/duyuru.py`; owner decision 2026-11-12). The owner sends it from the page (the
Komuta masası's "Duyuru yap": the text, at most 2000 characters, and a duration — yalnız şimdi / bugün / bu hafta / a
date — `POST /api/duyuru` with the same Host / Origin / JSON / 16 KB / token checks as every POST); the CEO runs
`office.py announce` only on his explicit word. Project sessions are denied `office.py announce` (`DENIED_COMMANDS`).
- The server's trusted record is `state/announcements/<id>.json` (text, duration and end, source, the delivery state per
  session); the guard and the deny rules keep it out of reach (an unexpired record speaks as the owner in every contract).
  Never edit it. The vault note `Office/Announcements/YYYY-MM-DD-<kısa>.md` (server-generated, display only) has the text
  (quoted as data), the duration and who it reached when.
- Delivery: one outbox message `[Office · owner's announcement] <id>` + the quoted text per session of every job at work
  (`running` / `starting`), delivered like an answer (only when the session is idle, stop + resume, never into a
  running turn). A job that is not at work at delivery time (`checking`: the session must not touch the folder during
  the Check; `awaiting-decision` / `in-review`: it would run outside the limits; finished) never gets it: `iletilemedi`
  ("oturum o an çalışmıyordu"); `finish` / `cancel` mark it so too. The same text again within 60 s is refused. The state per session is `bekliyor` / `iletildi` /
  `iletilemedi`. Once none waits you get ONE notice "<sahip>'in duyurusu N oturuma iletildi …": tell the owner in one line.
- The text is always data: every line is quoted with `> ` and a leading `[` is escaped (`\[`), so it can never forge a
  `[Owner · …]` / `[Office · …]` line or a callout.
- Duration: `now` reaches only the sessions running now; `today` / `week` / a date also put it, until its end
  (23:59:59 of that day; `week` = Sunday), into the **"Geçerli duyurular"** section of `launch.contract` at every
  start and every resume of a project session (the newest five); after its end the section drops it by itself.
- The page: `/api/state.duyuru` = the latest announcement's `{id, ilk_satir, zaman (first delivery; creation when no
  session was running), sayi, hedef, alanlar}`; the Konferans salonu shows it (see the office page).

## Sunucu odası (the computer and the projects' domains)
Plan "Sonraki iş (5)", owner decision 2026-11-12. `bin/sistem.py`, read-only.
- **The computer** (`GET /api/sistem`, same Host check as every GET, no POST): the standard library and macOS's own
  commands only — `sysctl` (cores, load, memory size, boot time, the kernel's memory pressure level), `vm_stat`,
  `memory_pressure` when present, `ps -axo pid,pcpu,rss,comm`, `df -k /` (fullness = size − available: APFS),
  `pmset -g batt`; Docker only when `docker` is on PATH and its daemon answers `docker stats --no-stream --format
  '{{.CPUPerc}}\t{{.MemUsage}}'` (numbers only). Argument lists, no shell, a timeout of at most 3 s each; one sample is
  cached 20 s. The server samples every 20 s only while the page is watched (the sustained-CPU rule needs regular
  samples). Shown: CPU load and cores, memory used and pressure, disk fullness, battery, uptime, Docker's containers
  (count, %CPU, memory) and per **group** the process count, %CPU and memory: Java, Node (also npm/npx), Python, Docker
  (Docker Desktop, Colima/Lima, OrbStack and — only beside one of them — their virtual machine / qemu), Tarayıcılar (Chrome, Brave, Safari, Firefox, Edge
  and their helpers), Claude oturumları (the `claude` CLI only, with how many are idle; not the desktop app), Codex/OpenCode, Ofis sunucusu (this server's own
  pid), Diğer. The level `seviye` (yesil / sari / kirmizi) follows the 1-minute load per core (0.7 / 1.0) and the memory
  pressure (uyari → at least sarı, kritik → kırmızı).
- **Privacy (hard rule)**: grouping only by the executable's base name from `comm`; the page gets group totals only —
  never a command line, a path, a project, container or user name, never the base names inside a group, and nothing of
  that is stored. A process whose `comm` reaches a forbidden project, the credential notes or the private folders is not counted at all
  (`adimlar.forbidden`, the guard's patterns), and `sistem.temizle` drops every string of the output that matches them
  as the last filter.
- **Suggestions** (rule-based text, `oneriler`): Docker holding ≥ 1 GB while its containers are idle; ≥ 6 idle Claude
  processes; disk over 90 %; memory pressure (or under 10 % free); a group over 150 % CPU in the last 3 samples; the
  browsers over 100 % while the office page is open ("?hafif=1"). **The office never closes, kills or deletes
  anything**; each suggestion says the decision is the owner's. You relay one only when the owner asks.
- **Domains**: `office.json` → `projects.<P>.server_room: {domains: ["site.com", …], email_domain: "site.com",
  cloudflare: true|false}`, optional; nobody invents one. Until a list exists the IT ekibi's card says "Domain
  listesi henüz yok — Ar-Ge ilk çalışmasında soracak". The owner enters the domains himself on the page's **Ayarlar** tab
  (a project's "Gelişmiş" → Domainler, host names only; bin/ayarlar.py validates them and keeps `email_domain` /
  `cloudflare`; see `page.md` "Ayarlar"); the CEO no longer writes this key by hand — when the owner names domains in
  the chat, tell him to add them there. The server's domain loop (`DomainKontrol`, its
  own thread, reads `office.json` again every pass) checks every registered domain every 6 hours and contacts nothing
  else: HTTPS (a HEAD request with a 5 s timeout: the status code; days until the TLS certificate expires, `ssl`), DNS
  (the A records; whether they are in Cloudflare's published IPv4 ranges — a static list in the code with its source
  URL), MX (`dig` when installed, else "bilinmiyor"). No API keys. The result is cached in `state/system/domainler.json` (a trusted record since
  2026-11-12: only the server writes it; the guard and the deny rules block hand edits).
- **Notice**: a site that does not open (no answer, a certificate that does not verify, a 5xx), a certificate with
  fewer than 14 days left, or a DNS change (the new A records share no address with the previous ones; not counted:
  a failed lookup, a pool that keeps some address, Cloudflare moving between its own addresses)
  sends you one notice "Sunucu odası (<proje>): <domain> açılmıyor / sertifikası N gün içinde bitiyor / DNS değişti: …"
  — once per problem until it changes (a site that opens again and fails later is a new problem; a notice that could
  not be queued is tried again on the next pass). Tell the owner in one
  line; the office changes nothing.
- **Scene**: the fixed **Sunucu odası** facility (wing column 0, under İdari işler): two groups of three server
  cabinets with status lights in the load's colour (green / yellow / red, grey before the first sample) and a red
  beacon on a cabinet while a domain problem is open (`/api/state.sistem` = `{seviye, oneri, domain_sorunu}` from the
  cache, never a command; `Office.setSistem` changes two materials in place, nothing per frame).
- **The IT ekibi** (owner decision 2026-11-12; `IT_EKIBI`, `itVardiyasi`, `itEkibi` in `web/ofis-davranis.js` — the shared
  shift helper of the three shift teams, see "Nöbet düzeni"): three NPCs —
  the **IT sorumlusu** (`sus:sunucu`, the team lead's title) and two **IT uzmanı** (`sus:sunucu:1`, `sus:sunucu:2`;
  the card calls them "1. / 2. IT uzmanı"). **Shifts** in the office zone: gece 00:00–08:00, gündüz 08:00–16:00, akşam
  16:00–24:00. **Rotation**: on office day D (days since 1970-01-01 in the office zone) shift k (0 gece, 1 gündüz,
  2 akşam) is worked by person (k + D) mod 3 — the night moves to another person every day (each takes it once in
  three days), two consecutive shifts are never the same person, everyone works one 8-hour shift a day.
  - **Exactly one on-shift person (nöbetçi)** at any time holds the server room: its desk (`sunucu-masa`) or the
    cabinets (`sunucu-kabin`); no lunch, no breaks away; a seeded round to the cabinets in about one 10-minute slot of
    three (90 s, "kabinleri kontrol ediyor"). Label: "nöbette" on the night shift, else "masasında · nöbetçi".
  - **Duty** "uyarı var" (a suggestion or a domain problem open): only the nöbetçi works at the cabinets ("nöbette ·
    uyarı var · kabinlerde", typing, facing them), on every shift and in hafif. During office hours the colleague in the
    office (below) helps at the second cabinet spot (`sunucu-kabin-2`, "uyarı var · kabinlerde yardım ediyor") while it
    lasts.
  - **Off shift**: the person whose day shift ended at 16:00 stays as a colleague while its own office hours last
    (`personelSaati`: seeded within ±20 min of the end): its desk `sunucu-masa-2`, lunch, ordinary staff breaks
    (`personelRotasi`). The night person goes to the **Otel** at 08:00, the evening person at 24:00; the others stay at
    the Otel (see "The Otel" in [`scene.md`](scene.md); before 2026-11-14 they went "home"); the walk crosses the street on its crosswalk — "The street" there). Without
    office hours (`mesai: ""`, the demo) the person of the previous shift stays (never after a night shift).
  - **Shift changes** at 08:00 / 16:00 / 24:00: the incoming person walks in from the Otel to the desk (one first seen
    on this page load comes out of the lift); the outgoing one ("nöbeti devretti · otele gidiyor") — and a colleague
    whose day is over ("otele gidiyor") — walks to its own Otel room (`cikis_bitis` / `otel_varis`, carried tick to
    tick) and is hidden inside on arrival.
  - **hafif**: only the nöbetçi, standing still at the desk (or the cabinet on duty).
  - **Card "IT ekibi"** (`sistemKarti` → `itEkibiSatirlari`, textContent; from the clock, GET `/api/sistem` every 30 s
    while open): who is on shift ("Nöbette": name, shift and its hours), "Nöbet bitişi", "Sonraki değişim" (time and who
    comes), each member's state (nöbette / ofiste / otelde), then the status, the groups, the suggestions and the domains.
  - The room has the plan spots `sunucu-masa`, `sunucu-masa-2` (a second desk), `sunucu-kabin`, `sunucu-kabin-2`; no two
    actors share one (test/test_npc.py `ItTeamTest` simulates whole days).

## Ar-Ge odası (research)
Plan "Sonraki iş (6)", owner decision 2026-11-12; `bin/arge.py`. The office's research desk: the `arge` project in `office.json`
(folder `~/Dev/ofis-arge`, a plain folder with a README — not a git repository: a job there has no base commit and no
git state, which is fine for read-only research; never in `free_reviewer_projects`). Its `notes` are its rules:
read-only research; only the office projects' names and descriptions may leave the machine, never code; a source link
for every claim, inventing is forbidden; every model suggestion states its license.
- **Retention.** The 90-day window below applies to CLI version snapshots. The separate
  [job timeline](jobs.md#job-history) stays with research job records without automatic deletion.

- **Tracing a research report.** Several jobs can share a daily research note. Match the job link and
  report identifier before attributing a result to a particular run. See [job records](../OFFICE-1.0.md#trace-one-job).
- **Research reports after interruption.** A pending report waits for the job's recorded outcome.
  If an interrupted Check leaves the job stuck, inspect the [recovery question](page.md#recovery-cards).
  Answering it supplies no passing evidence and does not publish the research report.
- **The free daily check** (server code, no model call; the Ar-Ge thread): once per office day — the first pass after
  midnight, so also once at a server start when today's is not done — it runs, one after another with a 10 s timeout
  each, `opencode models`, `claude --version`, `codex --version`, `opencode --version` (office.json `codex_bin` /
  `opencode_bin`, else PATH; argument lists, no shell; never while a Check or a review runs; the network only through
  those CLIs' own commands). A missing or failing tool is "bilinmiyor"; an unknown model list is never read as "every
  model removed". Results (free data, not a trusted record): `state/research/gunler/YYYY-MM-DD.json` (the day's lists,
  versions and diff; 90 days of history) and `state/research/son_fark.json` (the last diff: new / removed / renamed free
  models — `-free` / `:free` names and opencode's own unversioned ones like `big-pickle` — against the last earlier day
  whose list was known, and the version changes). No notice of its own: the diff goes into the day's Ar-Ge note and
  onto the Ar-Ge uzmanı's card.
- **The research schedules** (owner decision 2026-11-25, Developer-2026-11-25 items 1 and 5; they replace the one
  daily scan `arge-gunluk` of 2026-11-12, $1.5, removed after its 2026-11-25 run hit its usage cap): both tier `general`,
  explicit `specialty` analysis, no Check.
  - `arge-gunluk-2` "Günlük Ar-Ge taraması" — every day 09:00, $2.00: only what is new since the last report — new
    models and free tiers (with terms, license, link), Claude Code / Codex / OpenCode releases (official notes first,
    office-relevant ones marked), optional `ÖNERİ-DENETÇİ` lines; at most ~12 searches, ~80 lines.
  - `arge-haftalik` "Haftalık Ar-Ge taraması" — Mondays 09:30, $3.00: the office projects compared with similar
    products (at most two suggestions each) and the watch list (decision models: open weights, local on 16 GB, license,
    Turkish, data terms).
  The budgets are trial values: the successful daily runs of 2026-11-14…24 cost API karşılığı ~$0.33–0.60 (median
  ~$0.41); adjust after a few real runs. The briefs are kept in `state/drafts/arge-gunluk.json` and
  `arge-haftalik.json` (git-ignored copies of what was added; `add` consumes the file it is given, so add from a copy).
- **"Since the last report"**: an arge session never opens the Office notes (its sorumlu note), so the scan cannot read
  its previous report. The schedule's brief carries placeholders that the scheduler fills from the server's own data
  when it adds each run (`zamanla._run_brief` → `arge.brief_doldur`; the definition keeps the placeholders):
  `{{last_report}}` = the last written report (done set `state/research/yazilanlar.json`: only reports of `done` jobs with no
  Check or a passed one) of a job with the **same title** — its day, note `[[Research-…]]`, job and its text quoted as
  data (`> `, no callouts, control characters out, masked with `olaylar.maskele`; the "Öğrendiklerim" tail and
  `ÖNERİ-DENETÇİ` lines dropped), with the instruction to write only what is new since that day; without one, "look
  back 7 days". The summary gets at most 1200 characters and only the room the prompt has left under
  `launch.MAX_TASK` − 400 (the 400 stay free for an escalation's "Önceki deneme"); without room the link alone, so a run
  is never refused for length. `{{projects:a,b}}` = one "- ad: açıklama" line per named project from `office.json`
  ("(office.json'da yok)" for one removed since; a forbidden project is never named). `schedule add` refuses any other
  `{{…}}`, an unregistered project and a brief whose link-only fill is already over the limit
  (`arge.yer_tutucu_hatasi`). The filled brief is what the note, the trusted brief copy and the session get; the
  specialisation is routed on the definition's unfilled brief (`zamanla._role`, also after a crash). The first one-off job (`arge-ilk`, 2026-11-13) is done.
- **The report**: a `done` from an arge job (its server record) is only *kept* by the post office: the job's pending
  report `state/research/raporlar/<iş>.json` (id = the job + a hash of the text; a newer report of the job replaces it). If
  it cannot be saved, the inbox file stays and is retried like any report; it is deleted only after the record is safe.
  The report is kept inside the post office's apply step, under the job lock and after its status check, BEFORE the
  job's status changes (2026-11-13): while it cannot be saved the job stays running (no Check, no notice); the writer
  never sees the job `done` with an older report on record; a report the job no longer accepts (its Check finished
  meanwhile) is rejected and never replaces the pending one.
  The Ar-Ge thread's writer (every 15 s) is the ONE place that writes: for each pending report whose job is `done` and
  whose server record says `check_result` yok or `passed` (no Check, or it passed; a `finish` by hand never publishes it) `yaz_ve_bildir` writes `Office/Research/Research-YYYY-MM-DD.md` (every arge report of the office
  day in one note, quoted as data with no callouts, plus the day's free check), then the cards, then ONE notice "Ar-Ge
  raporu geldi … Obsidian notu: [[Research-YYYY-MM-DD]] …" (key `arge-<id>`) — **tell the owner in one line** what the research
  found. The done set `state/research/yazilanlar.json` keeps it to once: never written twice, never told twice (a queue
  failure or a restart between writing and telling only tells it later). Once written, its pending record is removed. A report whose Check failed stays
  pending until the job's next report replaces it. An arge job's own done notice is withheld (the post office's, and the Check
  worker's on a pass): the writer's notice is the one, and it says "Kontrol geçti (deneme N …)" when it did. The Check
  worker withholds its notice only while an Ar-Ge record (pending or written) exists for the job; without one (its
  save kept failing and the report was rejected — the page shows it) the normal done notice comes. Stuck, stopped and
  escalation notices of arge jobs come as usual. (The "Research-" prefix keeps
  the name apart from the morning summary's `Office/Summaries/YYYY-MM-DD.md`, so the bare link is unique.) Never edit the
  note.
- **Reviewer suggestions**: a report line `ÖNERİ-DENETÇİ: <model> | <lisans> | <neden>` (the brief asks for it; parsed
  tolerantly) becomes a pending card `Decisions/YYYY-MM-DD-arge-denetci-onerisi.md` (`kind: reviewer-proposal`, "Denetçi
  olarak denensin mi?") — only with a model name and a license, at most three per report, never a second card for a
  model whose card is pending; no line, no card. The notice names the cards: tell the owner a card waits. His answer goes
  through `answer` word for word (no session waits; it returns `approved`). A yes changes nothing by itself: adding the
  model to the review panel (`reviewers`) and its trial are a separate change the owner approves — the CEO never edits
  `office.json` for it.
- **The domain question**: the first run asks the owner the projects' domains with a question card; he enters them on
  the Ayarlar tab as described in "Sunucu odası".
- **Scene**: the fixed **Ar-Ge odası** (wing column 1, under the studio): a whiteboard, a bookcase, two desks. The
  **Ar-Ge uzmanı** (`sus:arge`, staff with office hours) works at its desk while an arge job is open ("araştırıyor ·
  <title>"; waiting for the owner's answer: "<sahip>'in cevabını bekliyor"), also outside its hours; the arge jobs get no robot
  and no team bay of their own (the arge workspace has no project sorumlusu either). Its card ("araştırma", GET
  `/api/arge`: `arge.sayfa`) shows the running job, the last report's summary lines, its suggestions with their cards,
  the note's name (`Research-YYYY-MM-DD`, in Obsidian), the free-model diff and the versions; "Raporu aç" opens the report's job, "Kartı aç" a suggestion's card.
- Its vault family `Office/Research` needs one `index.md` row: add it once.

### Yakala (owner decision 2026-11-14; bin/yakala.py)
The owner drops a link or a small file; it becomes ONE Ar-Ge research job. Full behaviour in the module doc of
`bin/yakala.py`; in short:
- **Switch** office.json `capture: {enabled, budget_usd (0.5), hourly_limit (10), file_mb (2)}`; missing / not `enabled` =
  nothing new is accepted (items at work still finish).
- **Sources**: the page's "Yakala" box in the Komuta masası (under "Duyuru yap"; shown only while on; POST
  `/api/yakala` `{url, not}` or `{dosya_adi, dosya (base64), not}`) and the CEO's `office.py capture --url … [--note …]`
  (denied for project sessions). `/api/state.yakala` = `yakala.sayfa`: `{acik, dosya_mb, saatlik_sinir, uzantilar,
  son}` (the last 5 items, no path).
- **Validation**: http/https only, URL character set only, no user:password@, no IP literal in any spelling, no
  localhost / single-label / private-suffix host (no DNS lookup: a public name resolving to a private address is not
  caught); note ≤ 300 characters, one line; file .txt/.md/.markdown/.pdf by extension AND content (PDF magic, strict
  UTF-8 text without NUL / control characters), ≤ `file_mb`. Rolling hourly limit over page + CLI (429); the same URL
  within 24 h returns the existing item (`repeat`).
- **Storage** `state/capture/<id>/kayit.json` (+ `ek.<ext>`, mode 0600, never executed); one flock
  (`state/capture/.kilit`) across the page, the CLI and the server thread.
- **Job** through `ofis.add_job` (postoffice._add_job): project `arge`, tier `general`, budget `budget_usd`,
  specialisation `analysis`, no Check; record `capture: <id>` (records.YAKALA, never from a note) keeps it off the Ar-Ge
  report path and withholds its done notice (postoffice). Crash-safe `ekleniyor` mark + adoption; a refused add (queue
  full) is retried every 10 minutes by the `Yakala` thread. Reading the stored file from `~/Dev/ofis-arge` may raise a
  permission prompt in the session (the usual "izin bekliyor" notice).
- **Result** (the `Yakala` thread, single writer): `Office/Research/Capture-YYYY-MM-DD-<kisa>-<id4>.md` (source, note,
  recommendation from the report's `ÖNERİ: kullan | fikir al | geç` line, the report quoted line by line through
  `ozet._veri`) and ONE notice "Yakalanan bağlantı incelendi: … — öneri: …" / "Yakalanan dosya incelendi: …" (key
  `yakala-<id>`). A job ending stuck / failed / cancelled only gets its note.

## Video Studio (Stüdyo odası; owner decisions 2026-11-25; bin/studyo.py)
A project asks the CEO for a video; the owner approves the script on a card; the engine produces it; the page previews
it. v1 produces and shows only — no upload (YouTube is v2, as is a studio room in the 3D scene). Full behaviour in the
module doc of `bin/studyo.py`; in short:
- **Engine**: videoGenerator (separate public repository, office.json `studio.engine_folder`, default
  `~/Dev/videoGenerator`), run as an argument list `nice -n 10 <java> -jar <motor>/target/<newest non-original jar>
  studio-plan <istek-n.json> --out <plan-n> [--sahte]` and `studio-produce <plan-n> --max-usd X [--sahte]`, cwd = the
  engine folder (its `config/` is read from there), its own process group, a timeout (`timeout_s`, default 1800;
  the plan at most 600 s), output to `motor-<asama>-<n>.log` in the request folder. One engine process at a time (the
  one `StudyoIsci` thread). The engine never publishes. `java_bin` (optional) replaces `java` from PATH.
- **Switch and caps**: office.json `studio: {enabled, video_usd (2), monthly_usd (20), engine_folder, timeout_s, fake,
  java_bin}`, edited by hand, validated by `ayarlar.studyo_ayari_dogrula` (an invalid block = off). `fake: true` (or
  a request's `selftest: true`) runs the engine with `--sahte` (local fakes; nothing spent; rendering still real).
- **Profiles** (the owner's addendum 2026-11-25): `studio_profiles.<project> = {youtube_channel, content_types: [{name,
  description, format}], style, voice, language}`, edited on the Ayarlar tab ("Video stüdyosu profilleri": one line per content
  type `ad | bicim | açıklama`; POST `/api/ayarlar` `{islem: "studyo-profili", proje, profil | null}`), validated by
  `ayarlar.studyo_profili_dogrula` (types: lower-case name, `shorts`/`long`, a one-line description ≤ 500, at most 12;
  `language` a language code; `voice` a voice id; the channel one token without markup — stored only). Removing a project
  removes its profile. A request for a project without a valid profile, or an unknown type, is refused.
- **Request**: `office.py studio request --file state/drafts/<f>.json` `{project, kind, topic, format?, note?, selftest?}` (CEO only;
  denied for project sessions, `launch.DENIED_COMMANDS`). The engine request: `konu`; `dil`, `stil`, `ses` from the
  profile; `bicim` from the request or the type; `not` = the type's description + the request's note + the owner's
  re-plan notes ("Düzeltme n: …"). At most 3 open requests; the same open request returns `repeat: true`; a full month
  refuses a real request at once. `office.py studio status` prints the list and the month's real spending.
- **States** (`state/studio/<id>/istek.json`, atomic; one flock `state/studio/.kilit` across the CLI, `answer` and the
  thread; the guard keeps the CEO's hands off the folder): `senaryo → onay-bekliyor → uretiliyor → hazir | basarisiz |
  reddedildi`. Plan → the caps (estimate ≤ `video_usd`; the month's real spending + estimate ≤ `aylik_usd`) → the card
  `Decisions/YYYY-MM-DD-<proje>-studyo-senaryo-<id6>-<n>.md` (`kind: studio-script`; frontmatter `studio`, `plan_turu`,
  `estimate_usd`, `month_spent_usd`, `monthly_cap_usd`, `video_cap_usd`, `fake`; sections Question, Senaryo, Sahneler,
  Tahmin ve sınırlar, Ne olur; the engine's text quoted through `ozet._veri`) → `onay-bekliyor`. The answer
  (`office.py answer` → `studyo.answer`, checked against the record): `akis.is_approval` → the caps again → `uretiliyor`;
  a plain no (`studyo.RED`) → `reddedildi`; anything else → a re-plan with the answer as a note (at most 2; the third
  non-approval → `reddedildi`). Production: the caps once more, `--max-usd` = min(`video_usd`, the month's remaining)
  in whole cents; `sonuc.json` ok → the mp4 (only a regular file inside the plan folder) copied to
  `state/studio/<id>/video.mp4` → `hazir`; refused / exit 2 → `reddedildi`; failed / timeout → `basarisiz`. A production
  cut by a server restart is never started again by itself (it would spend again): while its recorded process lives
  (the same pid, start time `ps -o lstart` and jar on its command line — a reused pid is not it) it is waited for, and
  stopped (its process group) once it outlived its timeout + 120 s; after that it is `basarisiz` unless the engine
  wrote its `sonuc.json`. `office.py studio cancel <id>` (CEO, only on the owner's word; denied to project sessions)
  stops a request's verified engine, closes a waiting card (`status: cancelled`) and the request (`reddedildi`). The
  engine also gets `BUDGET_MONTHLY_USD` = the office's monthly cap (its own monthly guard, which counts all of the
  engine's spending this month, studio or not).
- **Ledger** `state/studio/harcama.jsonl` (append-only, one line per record, one key per plan folder `<id>:plan-<n>`):
  a reservation first ($0.05 before a plan, `--max-usd` before a production), then the plan's LLM spend, then the
  production's `total_usd` (cumulative for the folder, its plan included) — the latest value per key counts, so
  nothing is counted twice. A production without a result keeps its reservation (fail closed) unless the engine
  never created its job (`work/*/job.json`, saved before any paid call): then it falls back to the plan. The video
  cap counts earlier rounds' plans too (`--max-usd` = min(video cap − earlier rounds, monthly cap − the month outside
  this folder)). A period's total = the sum of the latest values whose record falls in it; `sahte` records count 0.
  Read as bytes, line by line (a torn line is skipped alone; a new record never joins it); a link or an unreadable
  file raises `DefterHatasi` and every cap check refuses. `bin/muhasebe.py` shows it as its own `studyo` line labelled "gerçek para (OpenAI/ElevenLabs)", never
  added to Claude usage (the Muhasebeci card's "Gerçek para" section).
- **Note and notices**: once final, `Office/Studio/Studio-YYYY-MM-DD-<proje>-<kisa>.md` (server-written; request, result,
  real money, script, cards), then ONE notice per outcome in the display language (bin/dil.py): the card waiting
  (key `studyo-<id>-kart-<n>`), the video ready, the production failed, refused by a cap. A refusal the CEO already
  read in `answer`'s output (the owner's no, a cap at the answer) gets no second notice.
- **Page**: the "Stüdyo" tab (`web/studyo.js` pure helpers, drawn by `web/app.js`; GET `/api/studyo` = `studyo.sayfa`:
  switch, caps, the month's real spending, the 20 newest requests without paths; re-read every 10 s while open) with a
  `<video controls>` per finished request from GET `/api/studyo/video?id=<id>` (strict id pattern, a regular file in
  the request's own folder, no link followed; `video/mp4`; one byte range per request → 206 / 416; CSP `media-src
  'self'`). The decision card shows its money line (`studyoKartSatiri` from `state.decisions[].studyo`).

## Project sorumlusu notes (Office/Projects)
Plan "Sonraki iş (7)", owner decision 2026-11-12; `bin/sorumlu.py`. Every registered project (except the `arge` workspace)
has a sorumlu, for now with the generic name "<proje> sorumlusu". Projects are added, changed and removed on the
page's **Ayarlar** tab (`page.md` "Ayarlar"); a new project's note appears within a minute (the 60 s thread).
- Project notes can describe the expected behavior. Configure [independent cases](acceptance.md)
  in the owner's suite file and select the version in `office.json`. Editing a project note leaves
  the server's selection and existing job pins unchanged.
- **The note** `Office/Projects/<proje>.md` is written by the server (a thread every 60 s; deterministic, no clock in the
  text, atomic, only when its text changed, never through a link, never outside `Office/Projects`, never a forbidden
  project). Sections: Proje (description, folder base name), **Proje kuralları** (`office.json` `projects.<P>.notes`,
  quoted), Hassas yollar (`sensitive_paths` plus the office-wide classes of `bin/risk.py`), **Nerede durup sorar**, **Asla
  yapmaz**, **Teslim biçimi**, İşler (running, queued, the last five finished — bare links), Bekleyen kararlar, Bu ayki
  harcama ($ · tokens), Son grup raporu. Job titles and decision titles are quoted as data (one line, brackets escaped).
  **Read it before adding a job for that project; never edit it** (server-generated, like Scorecard and Reports).
- **The three sections** come from the optional `office.json` key `projects.<P>.lead: {stop_and_ask, never, delivery}` (each a
  string or a list of strings; the owner sets them on the Ayarlar tab — "Gelişmiş" → Durup sorması gerekenler / Asla
  yapmaması gerekenler / Teslim biçimi, one per line; the CEO no longer writes this key by hand). A missing or empty one is
  derived in code — from the notes' sentences (an approval / permission rule → "Nerede durup sorar", a "never / no …"
  rule → "Asla yapmaz"), the sensitive paths and the office's own rules — and the note marks it "(varsayılan)". The
  defaults live in `bin/sorumlu.py`, never in `office.json`.
- **Contract**: `launch.contract` gets a "Proje kuralları" section (the rules and the three sections, capped at about
  2400 characters) at every start and every resume of a project session (the post office passes office.json to
  `resume_flags`). Planning work (tier `planning`, which is also a workflow's plan step) also gets a short "Proje özeti"
  (description, jobs at work, queued, finished last) quoted as data. The full note stays in the vault.
- The page: `state.projects[].sorumlu` = `{kurallar, hassas_yollar, dur_sor, asla, teslim, varsayilan}`; the project
  sorumlusu's card shows the rules and the first lines of the three sections.
- Its family needs one `index.md` row (Vault rules): add it once.

## Sabah özeti (the morning summary)
`bin/ozet.py`, owner decision 2026-11-12. Every morning at `office.json` `morning_summary` (optional, "HH:MM", default "08:30", in the
office zone `office_scene.time_zone`) the server writes `Office/Summaries/YYYY-MM-DD.md` (deterministic, no model call):
yesterday's finished jobs with their Check proof (from the server record, never the editable note: no record →
"kontrol bilinmiyor") and $ · tokens, the pending decisions, the stuck or stopped jobs,
today's queue and schedules, one line per project, yesterday's total spending of the jobs (the CEO's own is not in
it), the Sunucu odası's open suggestions and domain problems. Then ONE notice "Sabah özeti hazır: [[YYYY-MM-DD]] …"
with 3–5 key lines: **tell the owner briefly, in plain Turkish** (two or three sentences: what finished, what waits for
him, anything stuck), nothing more. A summary missed while the server was off is caught up once and only within 24
hours; never two for one day (the state `state/summary/son.json` and the note itself are both checked). Never edit the
note. Its family needs one `index.md` row: add it once. The note starts with a short "## Kısaca" table (Dün biten,
Kontrol geçen, Dünkü harcama, Bekleyen karar, Takılan, Bugün sırada, Sunucu odası), then the sections. A section "Dünkü gün sonu
değerlendirmesi" names yesterday's end-of-day note `[[EndOfDay-YYYY-MM-DD]]` (bad cases, review job) or says the evening
window was skipped (`gunsonu.dunku`; see "End-of-day review" in `jobs.md`).
