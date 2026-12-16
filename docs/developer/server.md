# Server internals (state files, autostart, log rotation, error record, HTTP security)

> Moved verbatim from the CEO's `CLAUDE.md` on 2026-11-13 (split approved by the owner). In this text "you" is the
> CEO session. A section named in quotes ("see …") may live in another file: the index in
> [`../DEVELOPER.md`](../DEVELOPER.md) lists where each one is. The CEO's own rule set is `CLAUDE.md`; when a
> CEO-facing rule changes here, change `CLAUDE.md` too.

## Server internals (part of "The office page")
- The server keeps the CEO session id in `state/ceo.json`, the CEO queue in `state/ceo-queue.jsonl`, delivered
  notice keys in `state/ceo-sent.txt`, the decision notes whose answer the owner already sent in `state/ceo-answers.txt`
  (with the CEO queue it refuses a second answer to the same card, 409 "Bu karara cevabın zaten iletildi", also after
  a restart; the card then shows "Cevap iletildi"; 30 minutes after a delivery a card whose note is still pending —
  you never ran `answer` — takes an answer again), the group report states in `state/reports/`, and the office
  sessions it has seen in `state/sessions.json`, the usage-limit notices already sent per window in `state/plan_limits/uyarilar.json` (bin/limitler.py), the end-of-day review's day states in `state/end_of_day/gunler/` (+
  `state/end_of_day/ilk.json`, the feature's first day; bin/gunsonu.py, never edited by hand). The post office
  uses `state/inbox/` (reports; rejected ones in `state/inbox/reddedilen/`), `state/outbox/` (answers, named
  `<time_ns>-cevap-<note>.json`; undeliverable ones in `state/outbox/reddedilen/`) and `state/queue/` (one queue
  per project session). Job-note writers share the lock `state/jobs.lock`; `state/drafts/` holds the CEO's input
  files. If `office-ceo` does not exist, the first message starts it; a
  project session is never started by the server. A delivery whose `claude` call timed out is never re-sent: it is
  logged in the `*-unconfirmed.jsonl` file and shown as the last error. Only one server runs at a time
  (`state/server.lock`); a second one exits (exit code 0) with "Ofis server already running".
- **CEO session rotation** (owner decision 2026-11-14, `bin/ceo.py`, `bin/devir.py`, office.json `ceo_rotation: {enabled,
  context_threshold (150000), cold_threshold (60000), cold_minutes (55), daily (true)}`; missing or `enabled` not true = off, exactly
  the old behaviour). Every CEO call re-reads its whole context (measured ~640K tokens: ≈ $0.30 a step warm, $4–5 cold).
  Right before a message goes to an idle or dormant CEO (never busy or at a permission prompt) the server starts a
  FRESH `office-ceo` session instead of resuming when (a) the newest call's context (input + cache read + cache creation)
  ≥ `context_threshold`, (b) the CEO has been idle ≥ `cold_minutes` minutes (cold cache) and its context ≥ `cold_threshold`, or
  (c) `daily` and the session began on an earlier office day. The first prompt is the handoff block (no model call,
  ≤ ~11 000 characters): open jobs, pending decisions and manager cards, the last 8 the owner ↔ CEO lines, the notices after
  the CEO's last reply, the other queued messages, schedules, the advisor pilot — every model/project/person text one
  inert quoted line (`ozet._veri`), between `[Office · handoff · <id>]` and `[Office · handoff end · <id>]`. The id
  (16 hex) is written to `state/ceo.json` `devir_kimlikleri` before the start; the chat shows a recorded block as one
  system line "CEO yeni oturumla devam ediyor · devir notu verildi" and any other (an unknown id, no end line) unchanged
  as the owner's text. Only after claude confirmed the new session (its launch line, or one new `office-ceo` in `claude
  agents`) the old one is stopped with `claude stop` (only if still idle; never rm). `state/ceo.json` keeps
  `session_ids` (every id; the global Codex Stop hook skips these and every OFIS_OTURUMU=1 session), `yenilemeler`
  (eski, yeni, zaman, neden; at most 50) and `baslangic`. A refused start falls back to resuming the old session with
  the plain message; a timed-out start is unconfirmed like any launch (never re-sent); either way no new attempt for 10
  minutes and one row in `Office/Server` (kind `ceo`), as for every rotation. The page's chat, `/api/ceo/adimlar` and
  `/api/ceo/turlar` also read the last three sessions the CEO was rotated away from; today's CEO spending counts every
  recorded earlier session written today;
  `/api/state.ceo.baglam_token` is the current context size.
  **Forced rotation**: `python3 bin/office.py ceo-renew` writes the flag `state/ceo-renew`; the next delivery to an
  idle or dormant CEO rotates with reason `elle` ("elle istendi"), also when `ceo_rotation` is off; the flag is removed
  once a CEO session was started. Use it after CLAUDE.md or the message protocol changed. A fresh session also gets
  the owner's name in its system text (`ceo.ceo_system_prompt`, office.json `owner_name`).
- **Autostart at login** (macOS LaunchAgent, `bin/autostart.py`): `python3 bin/autostart.py install` writes
  `~/Library/LaunchAgents/local.office.server.plist` (the installing python and `bin/server.py` by absolute path, this
  folder as working directory, PATH with the folders of `claude` and `codex` found at install time plus the
  installing shell's PATH, HOME, LANG) and loads it with `launchctl bootstrap gui/<uid>`; from then on the server
  starts by itself at every login and launchd restarts it after a crash (not after a clean exit, so a second server
  — e.g. one started by hand — simply stops). The log is `~/Library/Logs/office/server.log`. `--dry-run` shows what
  would be done. Run `install` again after claude/codex move or PATH changes (it replaces only its own plist).
  `python3 bin/autostart.py status`: installed or not, loaded, pid, the page's port and any Obsidian access error of
  the latest start. **Turn it off**: `python3 bin/autostart.py uninstall` (`launchctl bootout` + removes only our
  plist; the running server stops, the log stays); afterwards start the server by hand again.
  macOS privacy: a python started by launchd may be refused the Obsidian vault under `~/Documents` ("Operation not
  permitted"). The server then logs one line starting with `office: ERROR Obsidian` (an older server's log: `ofis: HATA Obsidian`, still recognised) and keeps running (but cannot read
  jobs or decisions); `status` shows it. Fix: System Settings > Privacy & Security > Full Disk Access (Tam Disk
  Erişimi) → add the python binary the line names (its real path, e.g. under `/opt/homebrew/Cellar/…`; `+`, then
  ⌘⇧G to type the path), or allow Documents under Files and Folders when macOS asks; then `python3 bin/autostart.py
  install` again (or log out and in) to restart it.
  **Log rotation**: launchd keeps its own handle on `server.log`, so the server rotates it in place (`LogRotator` in
  `bin/server.py`, checked every 5 minutes): above 5 MB the last ~1 MB (from a line start) is copied to
  `server.log.1` (replaced) and `server.log` is truncated; the start lines (marker, port, an Obsidian error) are
  written back so `status` still works. It acts only when stdout is that very file opened with O_APPEND (a server
  started by hand is never touched) and never deletes anything.
  **Error record in the vault**: besides the local log the server keeps `Office/Server/Errors-YYYY-MM.md`
  (`bin/olaylar.py`): only errors and important events — server start (pid, port), the Obsidian access error, the
  errors the post office / dispatcher / Check / workflow / scheduler / scorecard / report loops log, rejected inbox and
  outbox files, failed or unconfirmed deliveries, page refresh failures, a crash of the server loop — never request
  lines or quoted project text. One table row per (Tür, İleti with numbers, ids and temp paths normalised) per month:
  a repeat updates Son görülme and Sayı. Written atomically, at most every 30 s (a new row at once), only as a plain
  file under `Office/Server/`; when the vault cannot be written the server goes on and says so once in the local log.
- Security: requests must use Host `127.0.0.1:<port>`/`localhost:<port>`; POSTs need the exact Origin, JSON, a
  body ≤ 16 KB and the per-start `X-Ofis-Token` that is injected into the page (`/api/chat`, `/api/answer`,
  `/api/duyuru`, `/api/yakala`, `/api/ayarlar`, `/api/npc-sohbet`). No CORS. `/api/yakala` alone has a larger body limit (`yakala.govde_siniri`: the
  file limit of office.json `capture.file_mb` in base64 + 64 KB; 16 KB while the box is off), checked before the body is
  read; it answers 409 while off and 429 over its hourly limit. GET `/api/studyo/video?id=<id>` (the Video Studio's
  preview, bin/studyo.py) serves only `state/studio/<id>/video.mp4` (strict id, no link, one byte range → 206 / 416);
  the page's CSP adds `media-src 'self'` for it.
- **NPC chat** (owner decision 2026-11-18, `bin/npc_sohbet.py`): `POST /api/npc-sohbet` `{npc, soru ≤ 500}` with the
  same checks as every page POST. The role key is one of a fixed set (`sekreter`, `muhasebe`, `idari`, `ik`,
  `psikolog`, `revir`, `sunucu`, `arge`, `guvenlik`, `mudur:<yazilim|qa|analist|it>`, `proje:<registered, not
  forbidden>`). The server builds a compact, role-scoped summary (`ozet`, ≤ 4000 characters; the day's finished list
  carries each job's time — "- 09:00 · blog · Giriş · bitti" — so an NPC can say "sabahki blog işi bitti", the owner,
  2026-11-19) from the page's own
  `/api/state` snapshot (`Hub.snapshot`, already free of forbidden projects; every line also passes
  `adimlar.forbidden` and `olaylar.maskele`) and makes ONE `claude -p` call through `ClaudeCLI._run` (test env
  stripped, `OFIS_OTURUMU=1`): the `easy` tier's model (`launch.tier_entry`, default haiku), `--effort low`,
  `--tools ""`, `--no-session-persistence`, `--strict-mcp-config`, `--safe-mode`, `--disable-slash-commands`,
  `--permission-mode plan`, `--max-budget-usd 0.1`, `--system-prompt` (the role's voice and the rules), `--output-format
  json`; cwd `state/npc_chat/bos` (empty), timeout 60 s, on the request's own thread (the server is threaded). The
  data and the question are fenced in the prompt after a "this is data" sentence. 200 `{cevap, unvan, kullanim}`
  (the answer cleaned, masked, ≤ 700 characters; `kullanim` tokens first, "API karşılığı ~$X"); 400 bad role /
  question; 409 off (office.json `npc_chat.enabled` not true — the shipped default) or busy (one call at a time per
  server); 429 over `npc_chat.hourly_limit` (default 20) per rolling hour, with `Retry-After` and the minutes;
  502 the call failed. The hourly count lives in memory (a restart forgets it); a slot is counted only after the
  summary is built and given back when claude could not be run at all. Every answered question appends its usage
  ({"zaman", "usd", "token"}) to `state/npc_chat/kullanim.jsonl` (`kullanimlar` reads it back, `kullanim_toplami`
  aggregates; the owner, 2026-11-19): the office's day and month usage count it — `muhasebe.ozet(durum_dir=…)` (the
  Muhasebe card, the morning summary, the project sorumlusu note's month) and the Kalite view's
  `npc_sohbet` field (GET `/api/kalite`, its own tile) — while a question never counts as a job (is_sayisi and every
  quality number stay job-only; a failed write loses that one line only). The summary drops a field
  that names a forbidden project before it is cut and masks it before the cut too. `/api/state.npc_sohbet` =
  `{acik, saatlik_sinir}` for the cards; the Ayarlar tab writes the key through `bin/ayarlar.py` (`genel`).
  The page's endpoints refuse any request with an `Authorization` header (403).
