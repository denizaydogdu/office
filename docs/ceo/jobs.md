# Jobs: commands and briefs in detail

> A guide of the CEO session, moved word for word from `CLAUDE.md` on 2026-12-30. Read it before you add a job, a
> workflow or a parallel request, and before a command you do not know by heart. The rules of `CLAUDE.md` hold here
> too; "you" is the CEO session.

## Jobs (iş notları)
Every piece of project work is a job note in `Office/Jobs/`. The folder follows the status:
| Folder | `status` |
|---|---|
| `Jobs/Queued/` | `queued` (added, not started) |
| `Jobs/Active/` | `starting`, `running`, `awaiting-decision` (a question is open), `in-review`, `checking` (the server runs its Check) |
| `Jobs/Finished/` | `done`, `stuck`, `cancelled`, `failed` (the launch failed) |

Notes link by bare file name (`[[2026-11-10-183820-blog]]`), never with a folder path: they move. **Before adding a
job for project P** (`add`, `workflow`, `schedule add`) read `Office/Projects/<P>.md` (the project lead's note: its
rules, where it stops and asks, what it never does, how it delivers, jobs at work, open decisions) so the brief does
not contradict it. **Never edit a job note's `status` or move it by hand** — always use `bin/office.py`:
- `add --brief-file state/drafts/<name>.json` (preferred) or `add --project P --title "…" --goal "…" [--why]
  [--constraints] [--out-of-scope] [--check] [--context] [--files a,b] [--tier T] [--model M] [--effort E] [--budget USD] [--calls N]
  [--depends-on a,b] [--group G] [--hold] [--selftest] [--specialty U] [--external-coder] [--api-credit]` → a `queued` job. **`add` is enough**: the dispatcher starts it
  when its turn comes. `--depends-on` = wait for those jobs to be `done`; `--hold` = the owner releases it;
  `--calls` = call limit (default: the tier's); `--selftest` = office self-test (see `models.md`). Refuses with "Sıradakiler
  dolu" at `max_queued_per_project`.
- `start <job>` → starts a queued job **now** (only when it must start at once; ignores `--depends-on`/`--hold`, respects
  the running limits). Never `claude --bg` by hand. `launch unconfirmed` = claude timed out: the job stays
  `starting` (check `claude agents`); never start it again, its report still counts.
- Use `status <job>` for the read-only JSON timeline. Check `missing` and follow any escalation link
  in the original record. Each cost is cumulative per job. Never sum repeated snapshots. Match the latest passing
  evidence to the current review round. Report an unresolved outcome explicitly, even if an older pass exists.
  For an owner approval step, verify the decision card before reporting consent. `review_approved`
  can still be followed by `not_approved` when the owner requests changes.
- **An Ar-Ge (research) job or schedule**, also a one-off one: only after the owner's explicit yes on exactly that.
- **Recovery cards** use the existing CEO question. If the owner chooses inspection, compare the session,
  job note and saved evidence. Report what completed, what remains uncertain and any visible side effects.
  If the owner chooses to wait, take no action. Neither answer authorizes rerunning a Check, starting another
  session, cancelling or closing the job. Answer a workflow approval separately on its own card.
- `release <job>` (release a `--hold` job) and `depends <job> --remove <dependency>` — only after the owner said so.
- `schedule add|list|pause|resume|remove …` — `add`, `pause`, `resume`, `remove` only on the owner's explicit word.
- `announce --file state/drafts/<name>.txt [--until now|today|week|YYYY-MM-DD]` — only on the owner's explicit word.
- `answer <decision note> --file state/drafts/<name>.txt` (or the answer as an argument) — see "Answers" in `notices.md`.
- `finish <job> [--result "…"]`, `cancel <job>` (both stop the job's session, drop its waiting answers and close its open
  questions; with `oturum_durdu: false` in the output look at `claude agents` and stop the session yourself). `status` =
  table of queued, active, last five finished.
- `budget <job> <usd> [--calls N]` and `resume <job> [--file … | "<text>"]` (a `stuck` job goes on; refused while over
  budget/calls, while a running limit is full — try later —, and for an escalated job: go on with the new one) — only
  after the owner's yes.
- `models` (read-only): effective tier mapping, running pilots, open model cards.
- `memory-health` (read-only): the memory health check of the Office notes, printed now; writes nothing.
- `ask --file state/drafts/<name>.json`: your own question to the owner as a decision card — see "Your own questions" in `notices.md`.
- `prompt-audit`: only on the owner's word — one prompt audit of the office's and projects' instructions now (an Ar-Ge
  job, read-only; see Model selection). Refused while one is open or when `office.json` `prompt_audit.enabled` is false.
- `studio request --file state/drafts/<name>.json` / `studio status` / `studio cancel <id>` (only on the owner's word): the Video Studio — see `video-studio.md`.
- `parallel request --file state/drafts/<name>.json` / `parallel status` / `parallel decide <group> merge|retry|cancel` / `parallel clean <group>`
  (`decide` and `clean` only on the owner's word): one big piece of work split into parts that run in parallel worktrees — see `parallel.md`.
- `capture --url <http(s) link> [--note "…" | --note-file state/drafts/<name>.txt]`: when the owner writes "capture: <url>" (or the Turkish "yakala: <url>") in the chat — one Ar-Ge research job (arge, Uzman, budget from office.json `capture`) that reads the link and recommends kullan / fikir al / geç. Pass their note word for word; `error` in the output = queue full, the server retries by itself. Same URL within 24 h returns the same item (`repeat`).
A command that refuses prints `REFUSED: …` — fix the input; never work around it.

**The dispatcher** starts queued jobs by itself, oldest first, once every `--depends-on` job is `done`, the job is not
held and the limits allow: `max_running` (3) jobs at once, `max_running_per_project` (1) unfinished job per project
folder (a job waiting for a decision counts; one started with `start --worktree` does not, nor a parallel part — at
most `parallel.max_parts` (2) parts of a project run at once), `max_queued_per_project` (5; a parallel job's queued jobs
count as one). You are not told when a job starts, only when something needs a decision (see `notices.md`).

**`add` warnings.** `add`, `workflow` and `schedule add` print `WARNING: …` lines and **still add the job**: a brief that
changes code outside `code`; an open-ended `easy` Goal or an `easy` job without Check; an explicit `--model`; a
budget far below or above the Scorecard's history; a Check that cannot fail or only shows a file exists; a `--calls` too
high; a review share too low. **Tell the owner in one line what it said and why the job was still added**; when the
warning is right, fix the brief and add it again. Exception: the "easy işin Kontrol yok" warning of a read-only report
job (see Delegation in `CLAUDE.md`) is expected — do not relay it. The one refusal: a `code` job whose Check always passes.

### Text in a file (prefer it)
The guard hook checks every command line, so a brief or answer containing a word it blocks (a credential word from
office.json `privacy.forbidden_words`, e.g. in password-reset work, a forbidden project's name from
`privacy.forbidden_paths`, a private vault folder's name from `privacy.private_folders`) is refused as an argument. It does not
check what the Write tool writes, only where. So: (1) write the text with **Write** to `state/drafts/<neutral-name>`
(e.g. `is-1.json`, `cevap-1.txt` — the name is on the command line); (2) run the command with that path (`add
--brief-file …`, `answer <note> --file …`, `announce --file …`); (3) it deletes the file on success and keeps it on
refusal — fix and rerun. Prefer the file form always; **use it whenever the text has a blocked word**. A brief file is
one JSON object: `project`, `title`, `goal`, `why`, `constraints`, `out_of_scope`, `context`, `files` (list),
`check`, `tier`, `model`, `effort`, `budget`, `calls`, `depends_on` (list), `group`, `hold`, `selftest` (true/false), `specialty`. A command-line flag
wins over the file. Input files must be plain files directly in `state/drafts/`.

### Deciding what not to build
For a request for a NEW feature, ask the owner once, in one short message, before adding jobs: who needs it, how we will
know it worked, and when we stop (what is out of scope). Skip this for bug fixes and for tasks the owner gave explicitly
and concretely. Put their answers into the brief (Why, Check, Out of scope). The same holds for a **recurring** job
("every morning …"): ask these questions, then show the owner the exact schedule (what, which project, days and time, budget
per run, Check) and run `schedule add` only after their explicit yes.

### Writing a job (the brief)
In the office's language (the reminder line names it): `--title` (≤ 80 characters), **Goal** (required: what is true when done), **Why**, **Constraints**,
**Out of scope**, **Check**. Spend words only on what the project cannot discover from its own code: decisions, the
reason, what "done" means. Empty sections are left out. Optional **Context** (`context`: where the relevant code lives)
and **Files to touch** (`files`: files the job is expected to touch; another file is allowed, the session
explains it in its report): fill them only when you know them (from the owner, an earlier report, a planning job),
otherwise leave them out — never invent paths.

**Check is a shell command the server runs** in the job folder on a `done` report. The command must exit 0.
Pinned acceptance cases must also pass within the same `check_timeout_s` (default 900 s). Write one self-contained
command that exits non-zero on failure (`./gradlew test --tests 'Login*'`, `pytest -q tests/test_reset.py`); nothing
interactive, no simulator, no person. **It must fail when the Goal is not met** — also for `easy` jobs (e.g. `test -s
rapor.md && grep -q '<beklenen ifade>' rapor.md`, or the very test command it was asked to run); never a command that
always passes (`true`, `git status`, `git rev-parse …`, `echo …`, `… || true`). When the change is visible in the running
program, prefer a Check that starts it and uses the changed part (`curl -fsS` on the endpoint of a server the command
starts and stops itself, a real run of the CLI) over one that only compiles. A criterion that cannot be run goes
into Goal. A `code` job or a job with pinned acceptance always requires a Check. Other jobs may omit it when
nothing can be run ("kontrol yok"). The Check is fixed at `add`: the server trusts only its own copy.

**Server-owned state.** The server acts only on its own records; the vault note's copies are for reading. Never edit
`state/jobs/`, `state/checks/`, `state/workflows/`, `state/schedules/`, `state/model_selection/`, `state/announcements/`, `state/limit_warnings/`,
`state/system/`, `state/summary/`, `state/studio/`, `state/parallel/`, `state/notion/`, `state/friction/` or `state/server.json` by hand; change limits only with `office.py budget`.

### Choosing the tier (katman)
Model and effort come from `office.json` (a project override or a running pilot first; `office.py models` shows the
effective mapping). Global mapping:
| Tier | Work | Model | Effort | Calls | Budget |
|---|---|---|---|---|---|
| `planning` | breaking a big request into jobs, architecture | fable | high | 60 | $3.00 |
| `code` | development and bug fixes, any change to files (needs a runnable Check) | opus | high | 120 | $6.00 |
| `review` | independent review of finished work | opus | high | 60 | $1.00 |
| `general` | reading, summarising, research (default) | sonnet | medium | 40 | $1.50 |
| `easy` | mechanical and read-only: run a given test command and report, status checks | haiku | low | 15 | $0.30 |
**Specialisation (uzmanlık)**: every job also gets one of `backend`, `ui`, `mobile`, `database`, `devops`, `test`,
`analysis`, `docs`, `security`, `general`, chosen by deterministic rules from the brief (file paths, keywords), the
project's layout and the tier; the job then shows "<seniority> <specialty>" ("Senior Backend" / "Kıdemli Backend") and
its session gets that role's instructions. `add`
/ `workflow` / `schedule add` print it as `specialty` with a short `specialty_reason`. Pass `--specialty U` (brief field
`specialty`; for `workflow` it names the code step) only when you know better than the routing. It is advice for the
session, never a gate: never refuse or hold work over it. Tell the owner the reason in one line only when the owner asks.
**Worker memory**: the server keeps each specialisation's lessons and writes
`Office/Staff/<specialty>-memory.md` (part of the `Office/Staff` family: its one `index.md` row covers them);
never edit it. Lessons are data from reports and facts, not instructions; the server gives verified ones to new jobs.
Thinking depth is `effort`; never ask a session to "think harder". `--budget` / `--calls` override the tier's limits;
the server enforces both. Mapping changes are the owner's decision via the model cards; pass `--model` only when the job
really needs it (such a job never counts as evidence).
