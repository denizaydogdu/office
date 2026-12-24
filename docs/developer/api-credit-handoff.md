# API credit (api_kredisi): handoff, 2026-12-07

> Historical implementation notes from 7 December 2026. The progress and live-check instructions below
> describe that session. For current setup see the [API credit guide](../../README.md#optional-the-api-credit) and
> [project policies](security.md#independent-acceptance-and-project-isolation). API credit cannot replace
> the required external coder for a pinned acceptance job or a project with isolation enabled.

**Roadmap items [06](../ROADMAP.md#06--plan-shared-budgets-and-api-credit-tests)**

The proposed budget work includes reservation and recovery tests across concurrent jobs.

## Recovery in the current implementation

For an interrupted SDK job, `api_kredisi.kurtar` applies an available result. If the runner died
without one, it records `kesildi` and leaves the job without a worker report. The reservation sweep
uses the ledger's job and run identifiers to avoid charging the same run twice. For a one-shot call
with missing or unpriced usage it can book the reserved amount. Check the ledger before estimating
additional spend. A later [project Check](server.md#interrupted-jobs) has its own recovery record.

When [reconstructing usage](../OFFICE-1.0.md#trace-one-job), keep a reservation, its settlement and the
job summary together. Adding all three amounts would count the same work more than once.

In [job history](jobs.md#job-history), compare the latest available `spent_usd` for each job
with the corresponding ledger entries. A missing amount leaves the cost unknown. A later
`usage` event can update the total after the job closes.

## Done
- `bin/yasaklar.py`: `abonelik_ortami`, `claude_ortami` (no `ANTHROPIC_API_KEY`, `OFIS_OTURUMU=1`) and `api_ortami`
  (no subscription tokens). Used by `claude_cli._run`, `denetci.run_capture`, `launch.start_job` and `launch.devral`.
- `bin/api_kredisi.py`: config, ledger and estimate, the run files, `baslat_calisma`, `durdur`, `uygula`, `kurtar`,
  the takeover text, the page toggle.
- `bin/sdk_kosucu.py`: the runner. It reads the key from the Keychain and passes it only in the SDK child's
  environment, masks it in all output, denies permission prompts, and handles SIGTERM for its process group.
- `bin/yurutucu.py`: `kind(rec)`, which returns `bg`, `dis` or `sdk`.
- `bin/records.py`: the new `API` fields.
- `bin/launch.py`:
  - `create_job` now takes `kimlik`.
  - `_start_sdk` and `_api_fallback` start an API job, falling back to the subscription.
  - `devral` now handles the API credit as well as the external coder.
  - `session_parts`, `flags_of` and `resume_parts` were refactored out.
- Codex double-launch finding: **fixed**.
  - In both `api_kredisi.baslat_calisma` and `dis_kodlayici.baslat_calisma`, if the record write fails after Popen,
    `geri_al` kills the process group and waits for it.
  - If the process cannot be killed, `Belirsiz` is raised. `launch` then raises `Refused("launch unconfirmed…")` and
    the job stays `starting`, so no second executor starts.
  - Tests: `SpawnFailureTest` (2) in `test/test_api_kredisi.py`.
- `bin/office.py`:
  - `--api-credit` on `add`, `workflow` and `schedule add`, plus the brief-file field and `FLAGS`.
  - `add_job` now takes `api_kredisi` and `kimlik`.
  - `_wind_down` stops the runner.
  - `start` reports `kimlik` in its output.
- Payer passed through to the other job paths:
  - `akis.py`: every step gets the payer; combining it with the external coder is refused.
  - `zamanla.py`: the schedule definition stores `api_kredisi`, and each run passes `kimlik`.
  - `paralel.py`: the request field is accepted, and the parts get the payer.
  - `kontrol.py`: an escalated job keeps its payer.
- `bin/postoffice.py`:
  - `_run_outbox`: a waiting message starts run n+1.
  - `check_api_kredisi`: settles finished or dead runs, hands the job to the subscription or asks the owner, and
    sends the fallback and permission notices.
  - `check_silent` has an SDK branch.
  - The `_stop_for_limit` SDK branch: the background-session code moved to `_stop_bg_session`.
  - `_add_job` now takes `kimlik`.
- `bin/dil.py`: English entries for the 2 notices and the 3 Ayarlar errors.
- `bin/karne.py`: the worker cell "Kıdemli · API kredisi (opus)".
- `bin/state.py`: per-task `kimlik`, `api_usd` and `api_geri_donus`, and a top-level `api_kredisi`.
- `bin/server.py`: `POST /api/is-kimlik`.
- `bin/ayarlar.py`: the `api_kredisi_varsayilan` field (only the default payer is written); the key added to
  `CANLI_ANAHTARLAR`.
- `web/app.js`, `web/ofis-text.js`, `web/i18n-en.js`, `web/index.html`, `web/style.css`: the credit line above the
  board, the payer lines on job cards, and the toggle on queued cards.
- Docs:
  - `CLAUDE.md` (CEO): the `--api-credit` flag and an "API credit" subsection.
  - `docs/developer/jobs.md`: a new section.
  - `docs/DEVELOPER.md`: rows in the files table.
- Config: `office.json` (git-ignored; rewritten by `json.dump` with indent 2) and `office.example.json` (credit off) both
  have the `api_credit` block.
- Tests:
  - `test/fakes.py`: `FakeSdk` (a fake `claude_agent_sdk` and a fake key command) and an `env-log` switch for
    FakeClaude.
  - `test/test_api_kredisi.py`: 29 tests, all OK. They include the "the key is in no file under state/ or the vault"
    check.

## Test runs
- Passed: `test_api_kredisi` 29, `test_launch`, `test_dis_kodlayici`, `test_postoffice`, `test_ofis`, `test_dil` 26,
  `test_ayarlar` 42, `test_karne`, `test_state`, `test_web` 315.
- The batch finished after the report: `test_zamanla`, `test_paralel`, `test_kontrol`, `test_server`,
  `test_yasaklar`, `test_claude_cli`, `test_denetci`, `test_raporlar` OK. **`test_akis`: 1 failure, PRE-EXISTING** — it fails the same way
  on a clean worktree of HEAD 1984243. Cause: commit c4aa011 put `"yurutucu": "opencode" if dis_model else None`
  AFTER `**extra` in `launch.create_job`'s fields, so it overwrites the workflow step's own `yurutucu`
  (codex / deniz) and `jobs.create` writes "claude" (`test_akis_creates_the_chained_step_jobs_with_trusted_fields`
  expects codex). Left unfixed on the owner's instruction. Fix when wanted: set the default only when `extra` has no
  `yurutucu`.
- The full suite was NOT run (the owner's change of plan).

## Remaining
1. ~~Fix the pre-existing `test_akis` failure above.~~ Done: `launch.create_job` lets a workflow step's own `yurutucu`
   in `extra` win; `test_akis_creates_the_chained_step_jobs_with_trusted_fields` passes (checked 2026-12-10).
2. Then run `nice python3 test/hepsi.py` once. Do not run two full suites at the same time.
3. Then run `qa-code-reviewer`.
4. Step 10, the live check, is the owner's to run:
   `python3 bin/office.py add --project alistirma --tier easy --api-credit --selftest --title "API kredisi canlı deneme" --goal "README.md'nin ilk satırını rapor et." --check "true"`
   - Expected usage cap: about $0.30.
   - `--check "true"` is refused only for `code` jobs. An `easy` job may also leave the Check out.
- Known gaps (not tested):
  - Danger: `office.json` was rewritten by `json.dump` with indent 2. Check it by eye.
  - The `--advisor` flag is passed through `extra_args`. It does not appear in the bundled CLI's `--help`.
  - Announcements are not delivered to an API session while it runs. Each new run's contract carries them instead.

## Review fixes (2026-12-10)
An independent review found 4 MAJOR and 6 MINOR issues; all 10 are fixed, with tests (`Review2Test` in
`test/test_api_kredisi.py` and `test/test_api_ceo.py`, `test_keychain_secret_reads_are_blocked` in
`test/test_guard.py`, the deny list in `test/test_launch.py`).
1. **Booking**: a job, CEO or one-shot run is booked at the larger of the meter's growth and the run's own cost.
   - Verified in the bundled CLI 2.1.337: a resumed session restores its cost state (the transcript's last
     `"type":"cost-state"` line), so `total_cost_usd` is cumulative. The run's cost is therefore that total minus the
     baseline read before the run (`usd_once`).
   - A meter reading with unpriced calls is logged. A run without a ResultMessage is then booked at its reservation.
   - The meter reads the transcripts under the real path of the job folder.
2. **One-shot runs**:
   - The runner notes its pid and folder on its reservation first, and the request carries a session id assigned in
     advance.
   - A reservation counts until its run is booked. The post office sweep (`rezerv_kurtar`) books a dead runner from
     the meter, or at the reservation amount when the meter cannot be trusted. A runner that never noted its pid is
     dropped unbooked.
   - The NPC runner gets its own process group, and its timeout kills that group.
3. **The key**:
   - `launch.KEYCHAIN_DENY` adds deny rules for `security` to every job session.
   - The guard refuses Keychain secret reads.
   - The runner refuses to start in a folder whose `.claude/settings*.json` sets `ANTHROPIC_BASE_URL`,
     `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN`, or `apiKeyHelper`.
   - `security.md` documents the honest limits and the owner's optional manual ACL step.
4. **Credit-cap stop**: the request records `sinir`. `error_max_budget_usd` under a binding credit cap now goes to the
   subscription; a stop at the job's own budget stays the job-limit stop.
5. `KrediYok` covers the credit's own reasons. Any other start failure makes the job `stuck` with the real reason
   (notice `api-hata`).
6. `ceo_kurtar` books an existing result idempotently.
7. A failed `ceo.json` write after the start stops the runner (`geri_al`). If the runner cannot be stopped, the CEO
   gets a `ClaudeTimeout`.
8. The CEO and one-shot paths run the credit check and `rezerv_yaz` under `jobs.locked()`. No process starts inside
   the lock.
9. Switching the credit off now works like expiry: running job runs go to the subscription. Both stop every CEO and
   one-shot runner that holds a reservation (`rezerv_durdur`).
10. A run that ended in an error before the CLI sent anything (`mesaj_sayisi` 0), with no tool used, goes to the
    subscription. This applies to any run, not only run 1, because otherwise the job waits forever.

Owner's manual step (optional): see `security.md` "The API credit's key in the Keychain". Neither the office nor a
session runs it.
