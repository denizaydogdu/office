# Server internals (state files, autostart, log rotation, error record, HTTP security)

> Moved verbatim from the CEO's `CLAUDE.md` on 2026-11-13 (split approved by the owner). In this text "you" is the
> CEO session. A section named in quotes ("see …") may live in another file: the index in
> [`../DEVELOPER.md`](../DEVELOPER.md) lists where each one is. The CEO's own rule set is `CLAUDE.md`; when a
> CEO-facing rule changes here, change `CLAUDE.md` too.

**Roadmap items [04](../ROADMAP.md#04--extend-recovery-evidence) · [10](../ROADMAP.md#10--design-a-remote-mac-mini-pilot) · [11](../ROADMAP.md#11--measure-the-need-for-sqlite) · [13](../ROADMAP.md#13--simplify-setup-and-assess-portability)**

The current server stores local files and supports macOS. Remote execution and SQLite are under consideration.

## Interrupted jobs

The active scan reconciles existing jobs. Keep server state and the vault together on restart.

| Interruption | What the next scan does |
|---|---|
| Launch acknowledgement missing | A unique live Claude background session matching the recorded name, folder and any known ID restores `running`. Metering reads the existing transcript. A silent, unresolved launch gets a CEO question at the two-minute check. |
| Check queued, no execution recorded | Run the command under the usual policy. |
| Check started, outcome unknown | Stop with `stuck` and ask the owner. The card offers inspection or waiting. Neither option launches work. |
| Check result saved before job update | Apply the matching result with its original evidence time. A pinned job still requires the original suite and runner. |
| Escalation job already created | Find the successor by its server record and finish linking the original job. |
| Review panel at work | Run the round again. Reviewers and the referee only read; the lost round's usage is spent twice. |
| Message handed to a session, delivery not recorded | Never send it again. It counts as unconfirmed, like a timed-out delivery. The CEO gets one notice: for its own message a quote it can compare with its history, for a project session the job's name. |
| Combined Check of a parallel job started, outcome unknown | Stop the merge and ask the owner. `parallel decide <group> retry` runs a new attempt. |
| Merge or split card being written | Write the same card under its recorded name. The merge and its Check do not run again. |
| Job record damaged | Stop the job as `stuck` with a recovery card and one notice. Never rebuild it from the note, never start or resume it. |
| Workflow or parallel state damaged | One notice. Its queued jobs stay queued and no group report is written. A file put back from a backup lets it go on. |
| Approval saved before the job status | The workflow watcher attaches the recorded card to the queued approval job and waits for the owner. |

Before spawning a Check, the worker writes an intent to `state/checks/pending/<job>.json`.
It atomically replaces that file with the result, completion time, optional acceptance proof and a checksum.
Recovery compares the job, attempt, review and resume rounds, project, working folder, command digest and
acceptance pin. A malformed or mismatched checkpoint cannot authorize completion. The worker removes the
file after applying the result. The latest pass in `state/checks/results/` alone cannot prove a new attempt.

A legacy PID file without a checkpoint also signals an uncertain attempt. The worker kills a leftover
process group only when the leader's recorded start time still matches. Inspect external effects before
requesting another run. These safeguards assume the office state is intact and use separate file writes.
They cannot roll back a command or reconstruct a deleted state directory.

### Marks and damaged files

A channel writes `<queue file>.sending` before it hands a message to `claude` and removes it once the delivery is
recorded, or once it is certain that nothing was sent. If the office stops between the mark and the hand-over, a message
that never left is also reported as unconfirmed: a missed message can be sent again, a repeated one can start work twice.
A message the page delivers at once, without the queue, needs no mark: nothing sends it again.

`bin/durable.py` puts a record on the disk before it replaces the old one, so a power cut leaves the old or the new
text. `bin/bozuk.py` looks for records that are damaged all the same, at the start of every tick. A file the system
refuses to read for now is neither damaged nor missing: nothing starts from it, nothing is written over it, and the next
tick tries again. `test/test_kesinti.py` stops the office at each of these points, `test/test_rastgele.py` kills it at random ones
  inside random orders of events (`OFIS_RASTGELE=200` for a longer hunt, `OFIS_TOHUM=<n>` for one order again); the
damaged files in it are emptied or cut by hand, a real power cut has not been tried.

### Diagnosing gaps in history

If stderr reports `office: history write failed (<class>)`, check the storage and permissions
of `state/history/`. A job can progress while its [timeline](jobs.md#job-history) misses a transition.
Compare the operational record and saved Check result before taking action. An empty `missing`
list only establishes that each included job has at least one event.

### Temporary and retained records

`state/checks/pending/` supports recovery. `state/checks/results/` holds the most recent pass.
For earlier failures, compare the evidence blocks in the job note with saved output tails in
`state/checks/attempts/` when available. Follow the [job record guide](../OFFICE-1.0.md#trace-one-job)
to connect them to a decision or replacement job.

### Why there is no database

Measured on 23 December 2026 in a temporary folder with the real record writer (read, add one, write, under the lock):

| Test | Result |
|---|---|
| 1 process, 250 updates | none lost, median 1.3 ms |
| 4 processes at once, 1,000 updates | none lost, median 7.8 ms, 478 a second |
| a writer killed 200 times while it was writing | no unreadable record, none went back; 121 hidden `.tmp` files left |
| reading all 134 real job notes | 9 ms |

The office runs at most a few jobs at once, so SQLite would solve nothing here and would add an import, a backup and a
second source beside the vault notes. Look again if an update is ever lost, if waiting for the lock passes 100 ms, or if
one step must change several records together or not at all. The left-over files are harmless: nothing reads them.
A kill is not a power cut; that test is still open.

### Inspecting an uncertain result

1. Match the job name to its server record and review the attempt and workflow round.
2. Read the job note and inspect any external effects of the command. A recovery question can remain
   after the worker has consumed the temporary checkpoint.
3. Use the [existing decision](page.md#recovery-cards) to request inspection or wait.
   A separate owner decision is needed before trying the operation again.

A missing checkpoint and PID look like a Check that has yet to start. Deleting either file during
diagnosis can destroy useful evidence. Preserve the state directory when moving or restoring the office.

To reproduce the HTTP restart test on a temporary vault with a fake worker, run
`python3 -I test/test_server.py ServerTest.test_interrupted_check_across_two_http_server_restarts`.
It starts a loopback server, interrupts a Check, recreates the server twice and reads the decision from
`/api/state` both times.

## The first start

Without an `office.json` (or the older `ofis.json`) `bin/server.py` runs `bin/first_run.py` in the office's place, on the
office's port and under the same one-server lock.

- It serves only the setup page and the files it needs, and answers `GET /api/setup`, `GET /api/programlar`,
  `POST /api/setup/check` (one step) and `POST /api/setup/finish` (every step again, then the write). The Host, Origin,
  token and size rules below apply. Every other path is 404.
- The answers are checked with the validators of the Settings tab (`ayarlar`, `workers`), so the page cannot write what the
  tab would refuse. The answers stay in the browser tab (`sessionStorage`) until the last step.
- `write` creates the notes and Ar-Ge folders and the file with `O_EXCL` and mode 0600: an existing file is never
  replaced, also when it appeared while the page was open.
- Suggestions: Obsidian's own list of vaults (the notes are not read) and the git folders directly inside the usual code
  folders; folders named in `privacy.forbidden_paths` are skipped. A README's title becomes the description's first draft.
- Afterwards the process becomes the office (`execv`), or installs the autostart entry and ends. A setup page that launchd
  started never installs it again.
- `python3 bin/first_run.py --preview` runs beside an office on the next free port and writes nothing.

## Server internals (part of "The office page")
- **Acceptance files.** The owner supplies `state/acceptance/<project>/<version>.json`.
  The server stores `acceptance_pin` in `state/jobs/<job>.json` at creation and saves the latest
  passing result in `state/checks/results/<job>.json` before closing a pinned job. Keep the original
  suite bytes when moving the installation. See [version changes](acceptance.md#change-a-suite).
- The server keeps the CEO session id in `state/ceo.json`, the CEO queue in `state/ceo-queue.jsonl`, delivered
  notice keys in `state/ceo-sent.txt`, the decision notes whose answer the owner already sent in `state/ceo-answers.txt`
  (with the CEO queue it refuses a second answer to the same card, 409 "Bu karara cevabın zaten iletildi", also after
  a restart; the card then shows "Cevap iletildi"; 30 minutes after a delivery a card whose note is still pending —
  you never ran `answer` — takes an answer again), the group report states in `state/reports/`, and the office
  sessions it has seen in `state/sessions.json`, the usage-limit notices already sent per window in `state/plan_limits/uyarilar.json` (bin/limitler.py), the end-of-day review's day states in `state/end_of_day/gunler/` (+
  `state/end_of_day/ilk.json`, the feature's first day; bin/gunsonu.py, never edited by hand). The post office
  uses `state/inbox/` (reports; rejected ones in `state/inbox/reddedilen/`, those of an earlier attempt in `state/inbox/late/`), `state/outbox/` (answers, named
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
  once a CEO session was started. Use it after the message protocol changed; a changed
  `CLAUDE.md` or `docs/ceo/*.md` is noticed by itself (`ceo.talimat_ozeti`, reason "talimat"). A fresh session also gets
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
  On Linux the same commands write `~/.config/systemd/user/office.service` (`bin/autostart_systemd.py`); the log is
  `~/.local/state/office/server.log`. A user service runs from the first login to the last logout, and a restart ends the server
  alone, not the job sessions.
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
  `/api/duyuru`, `/api/yakala`, `/api/ayarlar`, `/api/npc-sohbet`). No CORS. GET `/api/modeller?calisan=<program>` (the models the owner can choose from, kept ten minutes), GET `/api/programlar` (which AI programs are
  installed and logged in, `workers.found`) runs their status commands, so the page asks only on the Settings tab. `/api/yakala` alone has a larger body limit (`yakala.govde_siniri`: the
  file limit of office.json `capture.file_mb` in base64 + 64 KB; 16 KB while the box is off), checked before the body is
  read; it answers 409 while off and 429 over its hourly limit. GET `/api/studyo/video?id=<id>` (the Video Studio's
  preview, bin/studyo.py) serves only `state/studio/<id>/video.mp4` (strict id, no link, one byte range → 206 / 416);
  the page's CSP adds `media-src 'self'` for it.
- **Notices the CEO never gets** (the owner, 2026-12-30, `bin/dogrudan.py`). A notice that asks for nothing (usage limit, morning
  summary, end-of-day review, memory health, quota, escalation, a manager's answer, …) cost a CEO turn only to be repeated in
  one line: about 89 % of the CEO's usage since 2026-12-14 was notices. `CeoController.enqueue` compares the key with the allowlist
  `dogrudan.ANAHTARLAR`; a match is written to `state/page_notices.jsonl` (the newest 200) and merged into `/api/chat` with
  `dogrudan: true`, everything else goes to the CEO as before. A finished job, a question, a card and anything stuck stay the
  CEO's. When the file cannot be written the notice goes to the CEO. It also shows while the CEO is on quota or was never started.
- **The CEO's stand-in on quota** (the owner, 2026-12-27, `bin/ceo_yedegi.py`; `ceo_backup: {enabled}`, off by default,
  Settings › General, needs the Codex membership). While the CEO's own model is on a concrete quota and the CEO does not
  run on the API credit, `CeoController._ready_status` reports busy, so messages wait in the queue instead of being
  spent on a turn that ends with the limit error. An owner's chat message that waits gets one short answer from Codex
  (`state/ceo_backup/answers.jsonl`, merged into `/api/chat` with `yedek: "Codex"`; never part of the CEO's
  conversation). A turn that had already ended with the limit gives the CEO one keyed notice (`ceo-kota-<event>`) to
  go back to it. It starts no job and answers no card. Isolated projects
  are left out of its data. `POST /api/ceo-dene` ("Şimdi dene") sets the known quota aside until the CEO itself hits a
  new limit. `/api/state.ceo.kota` = `{donus}` or null.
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
