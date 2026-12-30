# Ofis — developer reference

This is the reference for anyone who changes code in this repository. Start with
[`CONTRIBUTING.md`](../CONTRIBUTING.md) (tests, code style, what needs extra care), then use the index below to find the
detailed document for the part you touch.

`CLAUDE.md` is the **CEO session's** rule set only (who talks to it, jobs, notices, decisions, limits). It is loaded on
every CEO turn, so it stays short: rules that must hold before anything is read stay in it, the details of one subject are
a guide in [`ceo/`](ceo) that `CLAUDE.md` tells the CEO to read first. Everything about how the office is built — the server, the post office, the review
panel, the page, the 3D scene, the NPCs, the API fields, the files — lives here and in [`developer/`](developer). Some
sections were moved over from `CLAUDE.md`, so in them "you" is the CEO session. Dated remarks such as "owner decision
2026-11-27" record when and why a behaviour was chosen; they are history, not instructions.

**Keeping the two in step.** A change that alters what the CEO must do (a new notice, a new command, a new rule)
updates `CLAUDE.md` or its guide in `ceo/` (the short rule) **and** the matching section here (the full behaviour). A change that only alters
internals updates this reference only.

## Office 1.0

The [v1.0.0 verification](OFFICE-1.0.md#release-verification) lists the test runs before the release. [History tests](../test/test_history.py) reproduce the decisions and restart locally.

See [verified work and pilot results](OFFICE-1.0.md#what-has-been-verified) for the current scope.
The [job record guide](OFFICE-1.0.md#trace-one-job) connects server files to workflow decisions and Scorecard rows.

## Proposed work after 1.0

The [roadmap](ROADMAP.md) and [Turkish checklists](ROADMAP.tr.md) use the same item numbers.
Start with the relevant implementation notes when assessing a proposal.

| Items | Current references |
|---|---|
| 01–03 · Isolation, acceptance and CI | [Threats and tests](developer/threats.md), [security](developer/security.md), [acceptance](developer/acceptance.md), [testing](../CONTRIBUTING.md#running-the-tests) |
| 04–07 · Recovery, providers, budgets and history | [Server](developer/server.md), [jobs](developer/jobs.md), [runners](developer/runners.md), [budgets](developer/budgets.md), [API credit](developer/api-credit-handoff.md) |
| 08–09 · Operations and workflows | [Page](developer/page.md), [review](developer/review.md) |
| 10–13 · Workers, storage, integrations and setup | [Server](developer/server.md), [permissions](developer/security.md), [installation](../README.md), [Linux and Windows](developer/platforms.md), [integrations](developer/integrations.md) |
| 14–15 · Studio and shared use | [Rooms](developer/rooms.md), [scene](developer/scene.md), [security](developer/security.md) |

## Investigating an interrupted job

Start with the [server recovery table](developer/server.md#interrupted-jobs).
For missing or repeated work, follow the job identifier through the [worker and dispatcher](developer/jobs.md),
[Check evidence](developer/acceptance.md#diagnose-a-blocked-job) and [approval state](developer/review.md#approval-after-restart).
For an owner question, check [recovery cards](developer/page.md#recovery-cards).
The [restart tests](../CONTRIBUTING.md#testing-interruption-recovery) reproduce these cases without a live office.

## Index
| File | Sections |
|---|---|
| [`developer/acceptance.md`](developer/acceptance.md) | Independent Python CLI tests, version changes, failure diagnosis and saved evidence |
| [`developer/jobs.md`](developer/jobs.md) | Jobs (iş notları): commands, guard-rail warnings, text in a file, deciding what not to build, the brief, Check, the server record, choosing the tier · Specialisation (uzmanlık) and routing · Worker memory (çalışan hafızası) · Memory health check (hafıza sağlığı) · Managers answer technical questions (step 4) · How projects report (the post office), incl. the code contract's helpers and the unrecognised launch line · The dispatcher · Parallel parts (paralel iş: split card, worktrees, merge card) · Model quota fallback and automatic resume · Escalation · Budget and call limit · Group reports · Corrections and CLAUDE.md / REVIEW.md proposals · Scorecard (Karne) and self-test jobs · The external coder (Dış kodlayıcı) · Model selection · Advisor pilot (danışman pilotu) · Prompt audit (talimat denetimi) · Scheduled jobs · End-of-day review (Gün sonu değerlendirme ekibi) |
| [`developer/review.md`](developer/review.md) | Workflows (akışlar): templates, budget, how it runs, verdicts · The review panel: Codex, free reviewers (OpenCode, Antigravity), quorum and backups, hakem, proof and quiz, convergence, measurement, risk-based review, hidden changes, security reviewer, REVIEW.md · Probation · The approval card |
| [`developer/rooms.md`](developer/rooms.md) | Announcements (duyurular) · Sunucu odası (computer status, privacy, suggestions, domains, the IT ekibi and its shifts) · Ar-Ge odası (free daily check, research job, reports, reviewer suggestions, scene, the Yakala inbox) · Video Studio (Stüdyo: the engine, caps, profiles, states, ledger, card, preview) · Project sorumlusu notes (Office/Projects) · Sabah özeti (morning summary) |
| [`developer/security.md`](developer/security.md) | Limits in full, including the guard hook's implementation (`bin/guard.py`: what it checks and what it does not see) and the project sessions' restrictions · The external coder's sandbox and its honest scope · The API credit's key in the Keychain (what protects it, what does not, the owner's manual step) |
| [`developer/page.md`](developer/page.md) | The office page: run, the office's name, decision bell, live pill and "Şu an iş başında", Çalışanlar list, Komuta masası (CEO steps, turn footers), the right panel (only "CEO soruyor", collapses when empty), character cards (one component: `kartDuzeni` / `kartIcerigi`), tabs and their APIs (İşler, Raporlar, Kalite, Zamanlanmış, Stüdyo — see "Video Studio" in `developer/rooms.md` —, Son olanlar, Ayarlar), `/api/state` living-office fields, the Değerlendirme ekibi card · Notice cards and Obsidian links |
| [`developer/scene.md`](developer/scene.md) | The living office scene: performance, `?hafif=1` / `?demo=1`, floor layout, zoom / camera / wheel, actors, kadro, idle life, staff and their cards (the far-seated staff's tea cadence), the stuck-job meeting in the Toplantı odası, the Değerlendirme ekibi, lunch, the NPC audit (office hours, the work calendar, Nöbet düzeni, who is where, night sleep, the Otel, days off and evenings awake, meals and the kitchen with its shift teams, cues), Konferans salonu |
| [`developer/server.md`](developer/server.md) | Server internals: state files under `state/`, the CEO queue and double-answer guard, autostart (LaunchAgent, Obsidian access fix), log rotation, the vault error record, HTTP security |
| [Files](#files) (below) | What each file is for |

## Running the tests
- **While you work:** run the test files of what you changed, one at a time:
  `nice -n 10 python3 -I test/<file>.py`; one class or test:
  `python3 -I test/test_npc.py DayWalkTest[.test_four_busy_projects]`. Never `python3 -m unittest`: the `test` folder
  collides with the standard library's `test` package.
- **Before you open a pull request:** run the full suite, `python3 test/hepsi.py`. It runs every `test/test_*.py` in
  parallel (workers = min(4, cpu/2), each job under `nice -n 10`, 900 s limit per job); the slow files (`test_npc`,
  `test_denetci`, `test_web`, `test_ofis_plani`, …) run as one job per TestCase class, longest first. One line per job
  (name, OK/FAIL/TIMEOUT, seconds), failing output at the end, exit code 1 on any failure.
- Options: `python3 test/hepsi.py npc web` = only files whose name contains one of the words; `-j 2` = fewer workers;
  `--fast` skips the tests marked `@yavas` (`test/yavas.py`; `OFIS_YAVAS=1` keeps them; `--hizli` is the old name).
- The tests of `web/` (`test_web.py`, `test_komuta.py`, `test_npc.py`, `test_bildirim.py`, …) run the JavaScript with
  node and are skipped without it. No browser and no headless 3D renderer in tests.

### Continuous integration

Tests run on the developer's machine. Pushes and pull requests start nothing on GitHub; the workflow is manual only.

[Office tests](../.github/workflows/tests.yml) uses macOS 15, Python 3.13 and Node.js 22.
The runner checks for Node.js, `sandbox-exec`, `nc` and the web and external coder test files before testing.
The checkout has read access and does not persist Git credentials.

A manual run uses `python3 test/hepsi.py`. Each run has a 45-minute limit.
The final count covers test groups. A passing group may contain skipped tests. Inspect the individual
`skipped=` lines when checking coverage. To start it, choose **Actions → Office tests → Run workflow**.

## Files
| Path | What |
|---|---|
| `office.json` | personal and git-ignored; the first start's setup page writes it (`bin/first_run.py`), or copy `office.example.json`; the keys are listed under [office.json keys](#officejson-keys) below |
| `office.example.json` | the versioned template of `office.json`: neutral values, only the built-in `arge` project; the setup page starts from it |
| `install.sh` | the one-command setup (README "Install and first run"; `kurulum.sh`, the old name, runs it): checks python3 (3.9), macOS and the `claude` command, says what is missing in both languages, then becomes `python3 bin/server.py`. It asks nothing and writes nothing: the setup page does |
| `bin/first_run.py` | the first start: `server.py` without an `office.json` runs it. The setup page (`web/setup.html`, `web/setup.js`), its steps (`STEPS`) and their checks (`check`: the same validators as the Settings tab), the Obsidian vaults and git projects it suggests (`vaults`, `candidates`), the one write of a new `office.json` (`write`: 0600, never over an existing file), then the office in its place or its autostart entry (`start_office`). `--preview` shows the page and writes nothing — see "The first start" in `developer/server.md` |
| `bin/workers.py` | who works: the memberships, the first and the second choice and the choice per kind of task as the page shows them (`choice`, `check`, `apply`) and the programs found on this Mac with their login state (`found`; no address, key or token) — see "First and second choice" in `developer/jobs.md` |
| `bin/trust.py` | the folders Claude does not trust yet (`waiting`, GET `/api/guven`) and the page's "Aç ve onayla" (`ask`, POST `/api/guven` `{ad}`): opens the Terminal in that folder with Claude's own question (`state/trust/`, one script per folder); the page sends only a project's name, the office never answers the question. Under a trusted parent folder Claude does not ask: there `approve` (`onayla: true`, after the page's own question) writes that one folder's record to Claude's config |
| `web/sunucu-sozu.js` | `sunucuSozu`: the fixed words of a notice or event the server wrote in Turkish, in English on an English page (the record keeps its language; titles, reports and messages are never touched) |
| `web/is-karti.js` | the job window: the three facts, the request as a table (`gorevBolumleri` reads the brief's headings in both spellings), the result, the Check and the folded details |
| `web/tur.js` | the guided tours of the office and of the Settings tab: their steps, the card's place, the dialog; each opens by itself once per browser |
| `docs/screenshots/` | the READMEs' screenshots (the demo page, Turkish and English, taken with headless Chrome; `?dil=en|tr` opens the page in that language at once, app.js before the first paint) |
| `workflows/` | trusted workflow templates (`develop.json`, `small-fix.json`) |
| `roles/` | trusted role profiles of the specialisations (`backend`, `ui`, `mobile`, `database`, `devops`, `test`, `analysis`, `docs`, `security`, `general`): the Turkish title and instruction lines, their English copy under `en` (an English office's sessions get it) and the routing globs and words; `roles/checklists/` holds the short checklist a role's jobs also get (only `backend` has one) and its licence note; see "Specialisation" in `developer/jobs.md` |
| `bin/ayarlar.py` | the office's settings (plan "Ayarlar sayfası"): the one writer of `office.json` (`yaz`: under the job lock, atomic, key order kept; `danisman` and `model_secimi` write through it), the project validation (`proje_dogrula`: folders compared by file identity, never by spelling; sensitive home folders refused), the delete guard (`proje_sil_engeli`: open jobs, schedules, workflows not in `akis.FINAL_STATES`, the built-in `arge`; `acik_is_engeli` also blocks a folder change, which turns the project's free reviewers off), GET / POST `/api/ayarlar` (`ozet`, `islem`), the CEO's notice after a project change (`bildirim`; no page-typed text) and the live refresh of the running cfg (`Yenileyici` / `tazele`: projects, `office_name`, `free_reviewer_projects`, the advisor keys; re-read about every minute while a hand-removed project is held for its open work) |
| `bin/hafiza.py` | worker memory (step 3): the "Lessons learned" parser, the lessons from facts, the trusted index `state/memory/<specialty>.json` (+ `izler.json`), pruning, the contract's "Geçmiş dersler" (`sozlesme_bolumu`), the notes `Office/Staff/<specialty>-memory.md`, `/api/state.hafiza` (`ozet`) |
| `bin/hafiza_saglik.py` | the memory health check (`HafizaSaglik`): a daily read-only scan of Office/** (broken links, stale lessons / decisions / jobs, contradictions, format problems; `tara`), the note `Office/Health/Health-YYYY-MM-DD.md`, its one notice when problems are new, state `state/health/son.json`, the morning summary's line (`ozet_icin`), `office.py memory-health` (`rapor_metni`) |
| `bin/surtunme.py` | where workers got stuck: the "What held me up" section of done / stuck reports, kept in `state/friction/records.json` and grouped in one note, `Developer/Worker-Friction.md`; see `developer/jobs.md` |
| `bin/notion.py` | the one-way Notion copy (`NotionKopya`, every 60 s; office.json `notion`, off by default): group reports, decisions and the morning summary of the ticked projects to one Notion page; the key in the Keychain; state in `state/notion/` ([integrations](developer/integrations.md)) |
| `bin/mudur.py` | step 4: managers answer technical questions — the switch (`manager_answers`), the deterministic classification, the manager choice, the one `claude -p` call (`MudurWorker`), the records `state/managers/<message id>.json`, the notices, the page cards (`kararlar`) and the morning summary's list (`dunku`) |
| `bin/uzmanlik.py` | specialisation: the profiles, the deterministic routing (`sec`, `proje_duzeni`), the contract's "Rolün" section, the display notes `Office/Staff/` |
| `bin/paralel.py` | parallel parts in git worktrees (owner decisions 2026-11-27; `office.json` `parallel`): the request (`iste`), the split block (`parse_split`, the shared contract `parse_contract`) and lines (`lines_of`), the files changed outside the approved lists (`outside_files`), the split and merge cards, the answers (`answer`), the engine (`Engine`: plan → card → parts → merge), the worktrees (`ensure_worktree`, `commit_all`, `temizle`), the part start (`start`), the merge worker (`Birlestirici`); state `state/parallel/<group>/durum.json` — see "Parallel parts" in `developer/jobs.md` |
| `bin/akis.py` | workflows: templates, the step gate and prompts, verdicts and review rounds, the review panel's worker (`DenetciHeyeti`), the approval card; state and outputs in `state/workflows/<group>/` |
| `bin/job_history.py` | [Job timeline](developer/jobs.md#job-history), privacy filters and read-only workflow lookup for `status <job>` |
| `bin/acceptance.py` | [Owner-managed acceptance suites](developer/acceptance.md) for Python CLI jobs. Validates the pinned version and compares stdout outside the sandbox |
| `bin/yurutucu.py`, `bin/ariza.py` | who runs a job (`kind`), what each runner can do (`RUNNERS`), the handover rule, `stop` without a readable record; the shared failure names — see `developer/runners.md` |
| `bin/codex_runner.py` | Codex as the external coder (owner decision 2026-12-23): the permission profile of a run (`profile`), the test of that profile before each run (`probe`), the command line and environment (`argv`, `_program_env`), the guarded files before and after (`guarded`, `changed`), the events and errors of `codex exec --json`, the tokens of a running thread (`Meter`) — see `developer/security.md` "Codex as the external coder" |
| `bin/dis_kodlayici.py` | the external coder (owner decisions 2026-11-27, 2026-12-23, 2026-12-24): Codex, an OpenCode Go or an OpenRouter model does a job instead of a Claude session, only in the projects of `office.json` `external_coder`: the config and the refusal (`ayarlar`, `izin_reddi`), the owner's first and second choice (`ilk_secenek`, `yedek`), the contract and prompt, the macOS sandbox profile, opencode's permissions and environment (`saglayici_ortami`: only the key of the model's own provider), the detached wrapper (`calistir`: one `opencode run` or `codex exec` per request in `state/external_coder/<job>/`), the JSON event parser, the report as an inbox file (`uygula`), crash recovery (`kurtar`), stop (`durdur`), the Claude takeover's text (`devralma_metni`; the launch is `launch.devral`) — see "The external coder" in `developer/jobs.md` |
| `bin/api_kredisi.py` | the API credit (owner decisions 2026-12-07): a job's Claude session paid from the Anthropic API credit through the Agent SDK instead of the subscription. Config (`ayarlar`, `kimlik_sec`), the ledger (`state/api_credit/defter.jsonl`, idempotent per run) and the estimate (`kalan`, `yetmez_nedeni`, `sayfa`), one run per turn (`baslat_calisma` writes `state/sdk/<job>/<n>.istek.json` and starts the runner detached), `uygula`, `kurtar`, `durdur`, the takeover text (`devralma_metni`; the launch is `launch.devral`), the page toggle (`kimlik_degistir`). Never reads the key — see "The API credit" in `developer/jobs.md` |
| `bin/sdk_kosucu.py` | the API credit's runner, run with the SDK venv's python under `-I`: reads the key from the Keychain right before the SDK starts (only into the claude child's environment, never written anywhere), runs one turn with `ClaudeSDKClient` (same contract, deny rules, settings, model, effort as a subscription session), denies permission prompts with a "report it as question" message, refuses a folder whose `.claude/settings*.json` could redirect the key (`ayar_tuzagi`), writes `<n>.sonuc.json`, handles SIGTERM for its process group |
| `bin/yurutucu.py` | `kind(rec)`: who runs a job's work (`bg` subscription session, `dis` the external coder, `sdk` the API credit) — the one branch point of the post office, the limit stop and the takeover |
| `bin/denetci.py` | the review panel: reviewer definitions, the temporary snapshot, the OpenCode call, the hakem, the verdict, the measurement (`state/reviewers/`, `Office/Scorecard/Reviewers.md`), the security reviewer, REVIEW.md, the changed paths for the risk level |
| `bin/risk.py` | the risk classifier of the review (`risk_seviyesi`: low / normal / high with reasons) |
| `bin/gitsafe.py` | trusted git reads (no global attributes/excludes, own `.gitignore` only) and the detection of changes hidden by the repository's git state |
| `bin/office.py` | job commands: add, start, report (projects), answer, finish, cancel, budget, resume, release, depends, workflow, workflow-decision, schedule, models, status, mark-selftest, advisor-pilot, announce, parallel, capture, studio (request / status; the Video Studio), memory-health (read-only), prompt-audit, ask (the CEO's own question card), ceo-renew (a fresh CEO session at the next delivery; the owner's / developer's step); the code stays in `bin/ofis.py`, kept as a shim that runs the same commands under the old name (every command and flag takes both spellings) |
| `bin/uyarilar.py` | the guard-rails of `add` / `workflow` / `schedule add`: warnings (plain Turkish) and the one refusal (a code Check that cannot fail) |
| `bin/model_secimi.py` | model selection (phase 8): proposals from the Scorecard rows, the proposal / pilot result cards and their notices, pilots, the office.json override and the Mapping-Changes row; state in `state/model_selection/<project>__<tier>.json` |
| `bin/danisman.py` | the advisor pilot (Fable advisor for code jobs): the switch, the proposal card (`office.py advisor-pilot propose`), the A/B arms (`slot`), the `--advisor` value at start and resume (`advisor_for`; outside the pilot and the mapping only for hard jobs under `hard_job_advisor`, `hard_reason`), the per-arm measurement and the result card (`Pilot.check`), the owner's answer (`answer`), the mapping `tiers.<T>.advisor`; its state file `danisman.json` sits in the model-selection state folder |
| `bin/duyuru.py` | The owner's announcements: the trusted record `state/announcements/<id>.json`, the outbox messages, the delivery state, the CEO notice, the contract's "Geçerli duyurular" section (`gecerli`, `sozlesme_bolumu`), the vault note `Office/Announcements/`, `/api/state.duyuru` (`son`) |
| `bin/zamanla.py` | scheduled jobs: trusted definitions `state/schedules/<name>.json`, the scheduler pass (due slots, catch-up, one open run, auto-pause), the note `Office/Schedules/<name>.md` |
| `bin/autostart.py` | login autostart: the LaunchAgent `local.office.server` (install / uninstall / status) on macOS; on Linux it hands over to `bin/autostart_systemd.py` |
| `bin/autostart_systemd.py` | the same on Linux with systemd: a user service; without systemd `install` writes nothing |
| `bin/dispatcher.py` | the dispatcher: auto-start, dependencies and holds, WIP limits, blocked-dependency notices |
| `bin/kontrol.py` | the server-run Check: trusted copy in `state/checks/`, the worker thread, the evidence block, the message after a failure (with a hint when a port was taken, `PORT_BUSY`) |
| `bin/budget.py` | a job's cost and model calls from its own transcript; its limits; money formatting |
| `bin/sinir_kancasi.py` | the project sessions' PostToolUse hook (in their `--settings`, `launch.bg_settings`): hands the server's limit warning `state/limit_warnings/<session>.json` to the model once, mid-turn; always exit 0 |
| `bin/records.py` | the server-owned job records `state/jobs/<job>.json` (limits, session, folder, Check digest) |
| `bin/karne.py` | the scorecard files under `Office/Scorecard/` (Records, Scorecard-Summary with the counter metrics, Corrections-<project> correction log); `quality()` = the same numbers as data for the page's Kalite view |
| `bin/olaylar.py` | the server's error and event record `Office/Server/Errors-YYYY-MM.md` (filter, dedupe, masking, atomic flush) |
| `bin/sistem.py` | the Sunucu odası: the computer's status (GET `/api/sistem`: macOS commands with timeouts, 20 s cache, process groups as totals only, the forbidden / private filter `temizle`, rule-based suggestions; `ozet()` = `/api/state.sistem` from the cache) and the domain loop `DomainKontrol` (HTTPS / TLS days / DNS + Cloudflare ranges / MX, cache `state/system/domainler.json`, one CEO notice per problem) |
| `bin/muhasebe.py` | the Muhasebeci's numbers (GET `/api/muhasebe`: today / this month from the Scorecard rows + the open jobs' recorded spending, each job once, in the office zone; the NPC chat usage joins the day/month totals through `durum_dir` (bin/npc_sohbet.py's records; its `npc_sohbet` sub-total per period, a question never a job — the owner, 2026-11-19); unknown tokens None; per project / role; the month's quality per role; the three costliest; running budgets — every spending figure with its tokens: `kalite` / `bu_ay_rol_kalite` carry
`dogrulanmis_is_basina_token`, `butce` `harcanan_token` (known counts only) and each running job its `token`) and the İdari işler data (GET `/api/idari`, cached 30 s: limits, autostart plist, Obsidian problem, log size; base names only) |
| `bin/rapor.py` | group reports `Office/Reports/<group>.md` and their single CEO notice; which done notices are withheld; state in `state/reports/`; `list_reports()` / `read_report()` read them back for the page's Raporlar view |
| `bin/jobs.py` | job notes: folders, status moves, fields, the brief |
| `bin/launch.py` | starting a job's project session (registry, forbidden-path refusal, contract), what it loads (`light_options`) and what it is denied (`deny_rules`: office files and commands, Keychain, `gh` account operations, `git push`) |
| `bin/server.py` | office page server (HTTP, SSE, chat/answer endpoints, `App.answer_decision` = the one answer path) + post office thread |
| `bin/postoffice.py` | inbox (project reports) and outbox (answers to projects) |
| `bin/bozuk.py`, `bin/durable.py` | damaged server records: the job stops, the owner is told once; the write barrier before every record replace. See "Interrupted jobs" in `developer/server.md` |
| `bin/sahipsiz.py` | orphan office sessions (owner decision 2026-11-16): an `office-` session no job names, older than `orphan_session_hours` (default 3 h) -> one CEO notice (state `state/orphans/bildirilen.json`); never a stop; see "Orphan session" in `developer/jobs.md` |
| `bin/channel.py`, `bin/ceo.py` | delivery to one session: start (CEO only) / stop+resume / queue; the CEO session rotation (`ceo_rotation`, see `developer/server.md`) |
| `bin/devir.py` | the handoff note (devir notu) a rotated CEO session gets in front of its first message |
| `bin/state.py`, `bin/transcript.py`, `bin/task_detail.py` | office state from `claude agents`, vault notes and transcripts (`board_tasks()` = the İşler board's jobs) |
| `bin/model_durum.py` | living office: the models' status (`/api/state.modeller`: quota from office transcripts' usage-limit records and the Codex fallback records, cached tail reads) and the scene settings (`sahne`, office time zone) |
| `bin/alt_ajan.py` | living office: a session's open subagents from `<sessionId>/subagents/*.jsonl` (cached by mtime) |
| `bin/adimlar.py` | the Komuta masası's CEO steps (`GET /api/ceo/adimlar`): tool names and safe short targets from the CEO transcript's tail, forbidden places dropped; the per-turn footers (`GET /api/ceo/turlar`, `ceo_turlari`: steps, jobs opened, cost, tokens) and `tur_kapaniyor` |
| `bin/sorumlu.py` | the project sorumlusu notes `Office/Projects/<project>.md` (`ProjeNotlari`), the three sections and their defaults (`bolumler`), the contract's "Proje kuralları" section and the planning summary (`sozlesme_bolumu`), the card data (`sayfa_ozeti`) |
| `bin/arge.py` | the Ar-Ge odası: the free daily check (`GunlukKontrol`: `opencode models` diff and the CLI versions, `state/research/`), the pending report (`bekleyen_kaydet`, the inbox path's only step) and its one writer `yaz_ve_bildir` (note `Office/Research/Research-YYYY-MM-DD.md`, reviewer cards `kind: reviewer-proposal`, one notice; done set `state/research/yazilanlar.json`), the card data (`sayfa`, GET `/api/arge`), the scheduled scans' run-time brief (`brief_doldur`: `{{last_report}}`, `{{projects:…}}`, called by `bin/zamanla.py`) |
| `bin/yakala.py` | the Yakala inbox (the owner's captured link or file -> one Ar-Ge research job): validation, `state/capture/<id>/`, the job via `ofis.add_job`, the note `Office/Research/Capture-…` and its one notice (`Yakala` thread), `/api/state.yakala` (`sayfa`); see `developer/rooms.md` |
| `bin/studyo.py` | the Video Studio (owner decisions 2026-11-25): the switch and caps (`studyo`), the request (`iste`, `office.py studio request`), the record `state/studio/<id>/` (istek.json, plan-<n>/ of the engine, video.mp4), the worker `StudyoIsci` (videoGenerator's studio-plan / studio-produce under nice with a timeout, one at a time), the real-money ledger `state/studio/harcama.jsonl` (latest per key), the card `kind: studio-script` and its answer (`answer`), the note `Office/Studio/Studio-…`, its notices, GET `/api/studyo` (`sayfa`) and the preview path (`video_yolu`); see "Video Studio" in `developer/rooms.md` |
| `bin/gunsonu.py` | the end-of-day review (`GunSonu`): the evening window and skipped days (`state/end_of_day/`), the measurement (`olc`), the one review job on a bad day (the path of `add`, record `end_of_day`), the note `Office/EndOfDay/EndOfDay-YYYY-MM-DD.md`, the developer inbox `Office/Developer/Developer-YYYY-MM-DD.md` (the office's own bad cases, errors and `office` suggestions; read once a day by the developer session, owner decision 2026-11-15), its two CEO notices, the readers (`dunku` for the morning summary, `ozet_durumu` = `/api/state.gun_sonu`) |
| `bin/talimat_denetimi.py` | the prompt audit (`TalimatDenetimi`): the permanent mapping and its trigger (`eslem`, `state/prompt_audit/son.json`), the audit record and contract snapshots `state/prompt_audit/<id>/`, the one read-only Ar-Ge job (`olustur`, also `office.py prompt-audit`), the note `Office/Research/PromptAudit-…`, the card `kind: prompt-audit` and its one notice |
| `bin/credit_limits.py` | the office's day / week / month limits on the API credit (real money): the gate for new credit jobs, the 80 % and 100 % notices, the owner's card and the credit totals of the accounting card (see `developer/budgets.md`) |
| `bin/limitler.py` | The owner's Claude plan usage limits (owner decision 2026-11-14): reads (never writes) `~/.claude/ofis/limitler.json`, which a statusline command writes on every interactive turn (`bin/statusline.py`, or the owner's own script) (`oku`: validated, a passed reset = "sıfırlandı", older than 30 min = `eski`; never raises); the Turkish line (`metin`, `satir`) for the morning summary, the end-of-day note; `/api/state.limitler` (`sayfa`) for the top bar's pill (`web/limitler.js` `limitPill`: amber ≥ 80 %, red ≥ 95 %; a click opens the usage popup, `bin/kullanim.py` + `kullanimGorunumu`); `LimitUyarisi` = one CEO notice per window (its `resets_at`) and threshold, state `state/plan_limits/uyarilar.json`. office.json `plan_limits: {enabled, warn ([80, 95]), file (optional path)}`; missing or `enabled` not true = off |
| `bin/statusline.py` | a Claude Code statusline command (stdlib, its own process): writes the statusline JSON's `rate_limits` windows and `saved_at` to `~/.claude/ofis/limitler.json` (`--file`), atomically, mode 0600; prints `5h 42% · week 18%` (`--quiet`: nothing); never fails the statusline (test/test_statusline.py) |
| `bin/plan_usage.py` | the owner's other plans in the same pill and popup, display only: Codex's 5-hour and weekly percentages from its own session files (`CODEX_HOME/sessions`, nothing asked over the network; `/api/state.limitler_diger`), and for the providers behind OpenCode, which do not tell a limit, the last 7 days' tokens from `opencode stats` (`programlar` of GET `/api/kullanim`) |
| `bin/kullanim.py` | the limit pill's popup (owner decision 2026-11-16): GET `/api/kullanim` (`Kullanim.sayfa`, one instance in `server.App`): each window's percentage, reset time ("… yenilenir", "2 sa 14 dk sonra") and measuring time from `bin/limitler.py`; "En çok kullananlar" of the current 5-hour / weekly window (reset − 5 h / 7 days; without a usable reset the last 5 h / 7 days, `tahmini`) from the Claude Code transcripts (subagents counted to their parent, de-duplicated by message id, only records inside the window; files older than the window never opened, read incrementally per file by inode + offset, a large file entered by bisecting its timestamps; result cached 60 s); grouping CEO / job title / Müdür ve hakem çağrıları / Geliştirici oturumu / one "Ofis dışı diğer oturumlar" row; forbidden folders never read; names and numbers only (see `developer/page.md` "Usage popup") |
| `bin/ozet.py` | the morning summary `Office/Summaries/YYYY-MM-DD.md` and its one CEO notice (`SabahOzeti`; state `state/summary/son.json`) |
| `bin/claude_cli.py` | `claude` CLI wrapper (argument lists, timeouts); the launch-line parser `parse_launch` (also used by `bin/launch.py`) and the masked output tail of an unrecognised launch (`launch_tail`) |
| `bin/notyolu.py` | a bare note name -> its path under Office/ for the page's obsidian:// links (`GET /api/not-yolu`), and its text for a notes folder without Obsidian (`GET /api/not`) |
| `bin/npc_sohbet.py` | NPC chat (owner decision 2026-11-18): POST `/api/npc-sohbet` — the switch `npc_chat: {enabled, hourly_limit}` (`ayar`, `dogrula`; off by default), the role keys (`rol_coz`), the role-scoped summary from the page's state (`ozet`), the one tool-less `claude -p` with the `easy` tier's model (`Sohbet`), one at a time and an hourly limit; every answered question appends its usage to `state/npc_chat/kullanim.jsonl` (`kullanimlar` / `kullanim_toplami` — the office's day/month totals and the Kalite view count it, never as a job; the owner, 2026-11-19); see `developer/server.md` |
| `bin/dogrudan.py` | the notices that ask for nothing go to the page's chat, never to the CEO: the allowlist of notice keys (`ANAHTARLAR`; a new kind reaches the CEO until it is added), the store `state/page_notices.jsonl` |
| `bin/ceo_yedegi.py` | the CEO's stand-in while Claude is on quota (`ceo_backup: {enabled}`, off by default): holds the CEO's messages in the queue, lets Codex answer the owner's chat messages from the office's filtered summary, read-only; see `developer/server.md` |
| `bin/migrate_en.py` | one-time move of an older office from the Turkish folder, file and key names to the English ones |
| `bin/pricing.py` | the API list prices the usage estimates are made with |
| `bin/migrate_v2.py` | one-time move of the flat `Office/Jobs/` notes into the job folders |
| `bin/guard.py` | PreToolUse hook for this session |
| `bin/dil.py` | the display language (office.json `language`, `tr` / `en`): `kod`, `t(text, cfg, **vars)` with its English map `EN` keyed by the Turkish source, `Metin` (a display error with its template and form field), `cevir` and `isim_ekleri` (the owner's name with its suffixes, in the display language); since 2026-11-19 the CEO notices of the job lifecycle follow it too (bin/postoffice.py, kontrol.py, akis.py, mudur.py, dispatcher.py), since 2026-12-17 every other CEO notice (its docstring lists them); see "Language" in [`developer/page.md`](developer/page.md) |
| `bin/sahip.py` | The owner's display name (office.json `owner_name`), its Turkish case suffixes (`ek`; `e`/`in_` follow the display language since 2026-11-19 — English: the bare name / "Name's"; `dilde(hal, cfg)` the same with the name read from the office's file), the neutral protocol tokens with their old forms, the owner's answer heading, the forgery patterns ([`developer/security.md`](developer/security.md) "The owner's name") |
| `bin/yasaklar.py` | The owner's privacy rules from office.json `privacy` (forbidden projects, private vault folders, credential words), cached with a last-good fallback; read by the guard, launch, adimlar, hafiza_saglik ([`developer/security.md`](developer/security.md)) |
| `web/` | the page (HTML/CSS/JS, three.js 0.160.0 vendored in `web/vendor/three/`; the neutral icon `web/favicon.svg`); `web/i18n.js` + `web/i18n-en.js` = the page's language (`t` / `N_` / `yerel`, the English map keyed by the Turkish source; see "Language" in `developer/page.md`); `web/ofis-text.js` = notice cards, post office warnings and the pure board / report / quality helpers; `web/ofis-davranis.js` = the living office's behaviour engine (actors, floor plan, `yol`) (tested with node in `test/test_web.py`, skipped without node); `web/is-akisi.js` = the per-job progress line (yol çizgisi, see `developer/page.md`); `web/komuta.js` = the Komuta masası's pure helpers (`test/test_komuta.py`); `web/ayarlar.js` = the Ayarlar tab's pure helpers (form values, the POST bodies, the checks, error placement; `test/test_ayarlar_web.py`); `web/studyo.js` = the Stüdyo tab's, the studio card's money line and the studio profiles' pure helpers (`test/test_studyo.py`) |
| `test/npc/` | test support of `test/test_npc.py`: `/api/state` fixtures of whole office days, the scene's walking emulated (`SahneEmu`), a fake DOM to build `web/scene.js` in node and count its draw calls |
| `test/` | `python3 -I test/<file>.py` for each `test_*.py` (not `-m unittest`: `test` collides with the stdlib) |
| vault `Office/` | the CEO's memory: `README.md`, `04-Active-Status/`, `Decisions/`, `Jobs/{Queued,Active,Finished}/`, `07-Decisions-ADR/`, `Scorecard/` (server-generated; read `Scorecard-Summary.md`, `Corrections-<project>.md` for the correction check, and `Reviewers.md` for the review panel), `Reports/` (server-generated group reports), `Schedules/` (server-generated schedule notes, display only), `Server/` (server-generated error and event record, read only), `Announcements/` (server-generated announcement notes, display only), `Research/` (server-generated Ar-Ge reports, display only), `EndOfDay/` (server-generated end-of-day reviews, display only), `Health/` (server-generated memory health reports, display only), `Studio/` (server-generated Video Studio reports, display only) |

### office.json keys
Read through `bin/names.py` (`names.config_path`: `office.json` first, the older `ofis.json` second; every key also
in its old Turkish spelling). Optional keys fall back to the defaults named here.
- **Identity:** `language` (`en` / `tr`; bin/dil.py), `office_name` (default "Office" in English, "Ofis" in Turkish;
  the Settings tab), `owner_name` (default "Owner" / "Sahip"; the Settings tab; bin/sahip.py),
  `vault_folder` (a dedicated folder inside an Obsidian vault: its parent folder is treated as the vault).
- **Projects:** the registry `projects.<P>` with `path`, the per-project sensitive paths for the risk-based review
  (`sensitive_paths`, globs), tier overrides (`tiers`, written only by the server after the owner's yes), the
  managers' switch (`manager_answers.enabled`), the Sunucu odası's domain list (`server_room: {domains, email_domain,
  cloudflare}`) and the project lead's three sections (`lead: {stop_and_ask, never, delivery}`; defaults in
  `bin/sorumlu.py`). The owner edits them on the Settings tab.
- **The CEO:** the CEO session name and the session rotation (`ceo_rotation`).
- **Tiers and limits:** `tiers` (each tier's `model`, `effort`, default budget `budget_usd`; `tiers.<T>.advisor` is
  written only by the server), `default_tier`, `default_budget_usd` (fallback for a tier without `budget_usd`),
  `default_max_calls`, `limit_warning_ratio` (default 0.7: the share of a job's budget or call limit at which its
  session is told once to report now; 0 = off; "Budget and call limit" in `developer/jobs.md`), `check_timeout_s`
  (default 900), `orphan_session_hours` (default 3; bin/sahipsiz.py).
- **Dispatcher:** `max_running`, `max_running_per_project`, `max_queued_per_project`, `max_pending_approvals`
  (default 2); escalation (`ladder`, `max_escalations`); the quota fallback (`quota_fallback`).
- **Workflows and review:** `workflow_probation_runs` (default 3), `codex_timeout_s` (default 900), `codex_bin`
  (optional, else `codex` on PATH); the review panel (`reviewers`, `free_reviewer_projects`, `referee`,
  `security_reviewer`, `reviewer_quorum`, optional `opencode_bin` and `agy_bin`).
- **Model selection:** thresholds (`model_proposal`); `advisor_pilot: {enabled, model, job_count, tier}` (shipped
  `enabled: false`); the hard-job advisor `hard_job_advisor: {enabled, model, tier}` (off when missing); the prompt
  audit `prompt_audit: {enabled, tier, budget_usd}` (bin/talimat_denetimi.py); bin/danisman.py.
- **Independent acceptance.** Set [`projects.<name>.acceptance_suite`](developer/acceptance.md) to a version name.
  The server pins the suite and runner for standalone jobs and workflow code steps. See the
  [policy comparison](developer/security.md#independent-acceptance-and-project-isolation) before enabling it.
- **Project isolation.** Set [`projects.<name>.isolation.model_host`](developer/security.md#optional-project-isolation)
  for standalone external coder jobs only (`opencode.ai` for OpenCode Go, `openrouter.ai` for OpenRouter, `chatgpt.com` for Codex). The server pins the host in the job record. Checks run offline.
  The office refuses Claude takeover, SDK jobs, review workflows and parallel jobs for that project.
  A Maven project also needs [`isolation.maven`](developer/security.md#maven-in-an-isolated-project).
- **Workers:** `memberships: {codex, opencode_go, openrouter, <OpenCode provider id>…}` (`false` = used nowhere; missing = allowed, for `openrouter` and the others missing = not allowed) and `external_coder:
  {enabled, projects, model, role, takeover, tiers, tier_models, timeout_s, job_timeout_s, job_tokens, protected_paths}` (Settings ›
  Üyelikler ve çalışanlar; bin/workers.py, bin/dis_kodlayici.py).
- **Managers:** `manager_answers: {enabled, model, budget_usd, timeout_s}` (bin/mudur.py).
- **Daily routines:** `morning_summary` ("HH:MM", default "08:30"), `end_of_day: {enabled, start, end, budget_usd}`
  (missing or `enabled` false = off; bin/gunsonu.py), `memory_health: {enabled, time, stale_days}` (bin/hafiza_saglik.py),
  `notion: {enabled, page, projects: {<project>: <since>}, summaries_since}` (bin/notion.py; written by the Settings tab).
- **Rooms and extras:** `capture: {enabled, budget_usd, hourly_limit, file_mb}` (the Yakala box; bin/yakala.py); the
  Video Studio `studio: {enabled, video_usd, monthly_usd, engine_folder, timeout_s, fake, java_bin}` (hand-edited) and
  the per-project profiles `studio_profiles.<P>: {youtube_channel, content_types, style, voice, language}` (the
  Settings tab; bin/studyo.py, validated in bin/ayarlar.py); NPC chat `npc_chat: {enabled, hourly_limit}` (off when
  missing; bin/npc_sohbet.py); `office_scene: {lunch, time_zone, work_hours}` (the scene's office hours); `plan_limits: {enabled,
  warn, file}` (the Claude plan's usage warnings; bin/limitler.py); `privacy` (forbidden paths, private vault folders, credential
  words; bin/yasaklar.py); `parallel`, `api_credit` (see the `bin/paralel.py` and `bin/api_kredisi.py` rows above).
