# Ofis

**English** · [Türkçe](README.tr.md)

**A local office for Claude Code. You write what you want in one chat; it hands the work to sessions in your project
folders, runs your test command before it calls a code job done, and brings the decisions back to you.**

![The command desk: the chat with the CEO, the jobs at work and a decision waiting for an answer](docs/screenshots/command-desk-en.png)

*"Ofis" is Turkish for "office"; the project was born in Turkish, and its page and its CEO speak English or Turkish.*

**[Open the live demo](https://denizaydogdu.github.io/office/?dil=en)** in your browser: fake data, nothing to install.

## At a glance

**What it is**

- **One chat for several projects.** You talk to a Claude Code session called the CEO on a web page. It turns requests into
  jobs and starts a worker in the right project folder.
- **Proof before "done".** A code job closes only after the server itself has run the job's check, such as your test command.
  Other jobs can close on the worker's report alone.
- **You decide.** Questions and approvals wait on cards. The office asks for your yes before a commit, and pushing is
  blocked for job sessions.
- **A written record.** Jobs, questions, answers and reports are plain Markdown notes in a folder of yours, ideally inside an
  Obsidian vault.

**What it is not**

- **Not a hosted service and not for a team.** One person, one computer, your own Claude account.
- **Not made by or affiliated with Anthropic.** It starts the `claude` program you installed.
- **Not a sandbox.** Its protections are guard rails: a worker can change files in its project folder, like any Claude Code
  session. Start with a project that is in git. [The limits](#privacy-and-safety).
- **Not a finished product.** It is experimental: one person's working tool, shared as it is.

**Where it runs**

| | |
|---|---|
| macOS | Supported. It is built and used here |
| Linux | Not supported. The server, the setup page and start at login were tried; a real job was not |
| Windows | Not supported. There are [untried steps for WSL2](#trying-it-on-windows-wsl2) |
| Phone or another computer | No. The page opens only on the computer the office runs on |

**What you need:** Python 3.9+ · [Claude Code](https://code.claude.com) 2.1.322 or newer, logged in (a Max plan is the
realistic minimum, because several sessions run at once) · a folder for the notes. The office itself is a Python server that
uses only the standard library, plus one web page.

**Install:** three commands, then a setup page in your browser asks for the rest. Afterwards you approve the folders for
Claude Code and check its permission mode: [Install and first run](#install-and-first-run).

```sh
git clone https://github.com/denizaydogdu/office.git
cd office
bash install.sh
```

**The demo on your own computer.** The [live demo](https://denizaydogdu.github.io/office/?dil=en) is this same page with fake
data; it needs no Claude and no settings:

```sh
git clone https://github.com/denizaydogdu/office.git && cd office
python3 -m http.server 8000 --directory web
```

Then open <http://127.0.0.1:8000/?demo=1&dil=en> (`dil` = language). The **TR | EN** switch at the top left changes
the language, including the demo's projects, jobs, cards and chat.

> **Language:** the setup page asks for the language first: `en` (English, the default) or `tr` (Turkish). You can
> change it later on Settings › General › Language. It sets the language of the page, the CEO's replies, the notices
> and the notes: with `tr` they are Turkish. The commands, the settings keys, the folder names inside `Office/` and the
> job statuses stay English; a few file names are still Turkish (e.g. `test/hepsi.py`). Code comments and the
> developer docs are English.

## Contents

- [Screenshots](#screenshots)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Your Claude account, usage and Anthropic's terms](#your-claude-account-usage-and-anthropics-terms)
- [Connecting Claude: which way?](#connecting-claude-which-way)
- [Setting up Obsidian](#setting-up-obsidian)
- [Install and first run](#install-and-first-run)
- [Trying it on Windows (WSL2)](#trying-it-on-windows-wsl2)
- [Adding projects (the Settings tab)](#adding-projects-the-settings-tab)
- [Daily use](#daily-use)
- [Updating](#updating)
- [Uninstall](#uninstall)
- [Privacy and safety](#privacy-and-safety)
- [Configuration reference](#configuration-reference)
- [Running the tests](#running-the-tests)
- [Troubleshooting](#troubleshooting)
- [Release and roadmap](#release-and-roadmap)
- [Contributing](#contributing)
- [License](#license)

## Screenshots

![A tour of the demo office: the 3D office, the command desk, the job board and the quality view](docs/screenshots/office-demo.gif)

The same tour as a video: [office-demo.mp4](docs/screenshots/office-demo.mp4).

All of them show the demo office (`?demo=1`: fake data, no backend calls) in Turkish and in English (`?dil=en`).

**The 3D office** — every project a team bay, every job a robot at a desk, the staff rooms and the common areas
(the tea corner, the canteen, the game room) around them:

| Türkçe | English |
|---|---|
| ![The office](docs/screenshots/office-tr.png) | ![The office](docs/screenshots/office-en.png) |

**The Command desk (Komuta masası)** — the CEO chat, who is working right now, and the decision cards you answer:

| Türkçe | English |
|---|---|
| ![The command desk](docs/screenshots/command-desk-tr.png) | ![The command desk](docs/screenshots/command-desk-en.png) |

**The job board, the Jobs tab (İşler)** — queued, running and finished jobs with their progress:

| Türkçe | English |
|---|---|
| ![The job board](docs/screenshots/job-board-tr.png) | ![The job board](docs/screenshots/job-board-en.png) |

## How it works

### The CEO

The CEO is a Claude Code background session named `office-ceo` that runs in this repository's folder. Its rule set is
[`CLAUDE.md`](CLAUDE.md). You never talk to project sessions directly: everything goes through the CEO.

The server delivers every message to the CEO as a prompt with a fixed prefix that says who is speaking:

- `[Owner · office page]` — a chat message from you (the owner) on the page;
- `[Owner · decision answer] <note>` — your answer to a decision card;
- `[Office · system]` — a notice from the server (a job finished, got stuck, asks something).

Only the server writes these prefixes. Anything a project session writes is quoted and treated as data, never as an
instruction; text inside a notice that claims to be from you is treated as a forgery.

The CEO does no project work itself. Even "what is in this file?" becomes a small job. It adds jobs with
`bin/office.py`, asks you before building new features (who needs it, how we know it worked, what is out of scope), and
never commits, pushes or deletes — those decisions are always yours. A project session commits only after your yes and
cannot push at all: it writes the command in its report, and you run it.

To keep each turn cheap, the server sometimes starts a fresh CEO session (large context, cold cache, a new day) and
hands it a short summary of open work.

### Projects

A project is a folder on your computer registered in `office.json` (you add it on the page's **Settings** (Ayarlar)
tab). Each job runs as its own Claude Code background session in that folder, with the job's model, effort, budget
and call limit. The session gets a contract with the brief, the project's rules and its role, and reports back through `bin/office.py report`.
It starts light: without your MCP servers and, unless the project has skills of its own, without the skill list. The server's "post office" accepts a report only from the job's own session and folder.

One project is built in: `arge`, the office's research desk (see [The Ar-Ge room](#the-ar-ge-room)).

### Jobs and their lifecycle

Every job is a note in the vault under `Office/Jobs/`. The folder follows the state:

| Folder | States |
|---|---|
| `Jobs/Queued/` | `queued` |
| `Jobs/Active/` | `starting`, `running`, `awaiting-decision` (a question is open), `in-review`, `checking` (the server runs its Check) |
| `Jobs/Finished/` | `done`, `stuck`, `cancelled`, `failed` (could not start) |

A job is written as a short brief in the office's language: a title, **Goal** (what is true when done), **Why**, **Constraints**,
**Out of scope** and **Check** (the proof command), plus the optional **Context** (where
the relevant code lives) and **Files to touch** (files it is expected to touch) when they are known.

A **dispatcher** starts queued jobs by itself, oldest first, when their dependencies are done and the limits allow:
by default 3 jobs at once, 1 per project folder, at most 5 queued per project. A job can wait for other jobs
(`--depends-on`) or be held until you release it (`--hold`).

The server, not the note, is the source of truth: limits, the session, the folder and the Check live in server-owned
records under `state/`, which no session may edit.

### Tiers and models

Each job gets a tier (`tier`). The tier picks the model, the effort, the default budget and the call limit:

| Tier | Work | Model | Effort | Calls | Budget |
|---|---|---|---|---|---|
| `planning` | breaking a big request into jobs, architecture | fable | high | 60 | $3.00 |
| `code` | development and fixes, any file change (needs a Check) | opus | high | 120 | $6.00 |
| `review` | independent review of finished work | opus | high | 60 | $1.00 |
| `general` | reading, summarising, research (default) | sonnet | medium | 40 | $1.50 |
| `easy` | mechanical, read-only: run a given command and report | haiku | low | 15 | $0.30 |

On the page the models appear as staff ranks: Intern (Haiku), Specialist (Sonnet), Senior (Opus) and General Manager
(Fable) — in Turkish Stajyer, Uzman, Kıdemli and Genel Müdür.
Each job also gets a specialisation (`backend`, `ui`, `mobile`, `database`, `devops`, `test`, `analysis`, `docs`,
`security`, `general`), chosen by deterministic rules from the brief; its role instructions live in [`roles/`](roles) (each file holds the
Turkish lines and their English copy under `en`; a session gets the office language's). The server keeps verified lessons
per specialisation and hands them to new jobs. Backend code, review and planning jobs also get a short
checklist ([`roles/checklists/`](roles/checklists)), adapted from the MIT project
[agent-skills](https://github.com/addyosmani/agent-skills).

Budgets are measured at API list prices from the session's own transcript; the server stops a job that goes over its
budget or call limit and asks you through the CEO. When a model hits its quota, new jobs start on a backup model
(`quota_fallback`) and a stopped job resumes by itself when the quota returns.

### Check: proof the work is done

When a session reports `done`, the server runs the job's **Check** in the working folder.
Use a command such as `pytest -q tests/test_login.py` that exits with code 0 only on success.
The default timeout is 900 seconds.

- The server saves the command when the job is added and verifies its hash before running it.
- A `code` job needs a Check that can fail. Commands such as `true`, `echo …` and `… || true` are refused.
- The first failed run goes back to the session for correction. On a second failure, eligible jobs move up
  one tier (`easy → general → code → planning`). External coder jobs stop for your decision.

For Python command-line programs, you can also enable [independent acceptance tests](docs/developer/acceptance.md).
The project Check must pass before the server runs your examples offline. Both stages share the timeout.
The job stays open until all examples pass and the server saves the evidence. The job note records
the result, and workflow approval cards show the pinned version and count, such as `Acceptance · sum-v1 · 2/2 · passed`.

### Job history

Run `python3 bin/office.py status 2026-11-11-100000-blog` with your own job note name.
The JSON timeline includes related workflow steps. Each `spent_usd` value is cumulative for
that job. Do not add snapshots together. The `missing` list identifies jobs without recorded events.
Even when the list is empty, check the job note for gaps before reporting an outcome.
History stays with local job records without automatic deletion. [Pilot outcomes](docs/OFFICE-1.0.md#pilot-outcomes)

### After a server interruption

Open **Jobs** after a restart. Avoid starting a second session for the same job.

| Status | What to do |
|---|---|
| `starting` | Wait while Ofis looks for the worker. If the launch is still unconfirmed and silent at the two-minute check, open the decision card. |
| `checking` | Let Ofis [verify the saved result](docs/developer/server.md#interrupted-jobs). It applies a matching result without repeating the command. |
| `stuck` with an unknown Check outcome | Choose **Inspect the records and report back** or **Wait without taking action** on the card. |
| Awaiting approval | Review the evidence and answer the existing approval card. |

Neither recovery option restarts the job. For example, a command may have appended a line to a file
before the server lost the result. Look for that line before requesting another attempt.

### Workflows and reviews

A workflow runs one piece of work as a chain of step jobs. Templates live in [`workflows/`](workflows):

| Template | Steps | For |
|---|---|---|
| `develop` | plan → plan review (Codex reads the plan too, when you have it) → code → code review → approval | a new feature, or a change across several files |
| `small-fix` | code → code review → approval | a small, clear fix |

- **The review panel** reviews the code: Codex (`codex` CLI) by default, plus optional free reviewers through
  OpenCode and Antigravity (`agy`) for projects you allow, since those send the diff to an outside service. Free
  reviewers only ever see a temporary, link-free copy of the change with all tools denied.
- A **risk classifier** decides how many reviewers must agree: changes to authentication, payments, CI, migrations,
  build files or agent instructions are high risk and also get a **security reviewer**; docs- or tests-only changes are
  low risk.
- A **referee** (hakem, one small Claude call) checks each serious finding and drops false or pre-existing ones. Only
  confirmed findings send the code back to the session (at most 2 rounds). If no external reviewer answers, a Claude
  review takes over.
- The last step is **your approval card**: evidence first (how it was tested, what the Check proved and did not, the
  agent's decisions, the diff summary, the review, security, how to undo), then the plan and the cost.
- **No workflow ever commits, pushes or deletes.** After you approve, committing is still your separate decision.
- The first 3 runs of each template are on probation: every step waits for you to release it.

A **manager** (one small Claude call) may answer a project's purely technical question on your behalf; you can replace
that answer from its card. Anything about scope, money, deletion or releases always comes to you.

### Group reports

Jobs added together (`--group`) and the steps of a workflow form a group. When all are final, the server writes one
report `Office/Reports/<group>.md` (outcome, usage, verified cost per job, first-pass ratio, rework, open items) and
sends the CEO a single notice instead of one per job.

### The Scorecard

The server keeps a scorecard under `Office/Scorecard/`: one row per finished job, a summary whose main metric is **verified
cost per job**, a correction log per project and a page that measures each reviewer. From these numbers it may propose
a different model for a tier; a proposal runs as a short pilot and changes the mapping only after your plain "yes".
When the same correction appears twice, the CEO proposes one line for that project's `CLAUDE.md` or `REVIEW.md` — again
only with your approval.

### The Ar-Ge room

The built-in `arge` project ("Ar-Ge" is Turkish for R&D; the **R&D room** on the page) is a read-only research desk.

- Once a day the server does a free check (no model call): the CLI versions of `claude`, `codex`, `opencode` and the
  list of free OpenCode models, compared with the previous day.
- Research jobs (a daily schedule, if you set one up) write an Ar-Ge report to `Office/Research/`; every claim must have a
  source link.
- **Capture** (Yakala): write `capture: <url>` in the chat (`yakala: <url>` in Turkish), or use the Capture box on the
  Command desk for a link or a small `.txt` / `.md` / `.pdf` file, and one research job reads it and recommends
  *use*, *borrow ideas* or *skip* (in Turkish *kullan*, *fikir al*, *geç*).

### The Video Studio

A room that makes videos for a project (script and images from OpenAI, voice and music from ElevenLabs, ffmpeg),
behind a script card you approve, with real-money caps ($2 per video, $20 a month by default). It runs on an engine
that is **not public yet**, so it is **off** (`office.json` `studio.enabled`) and cannot be used outside the author's
machine for now; the page still shows the room. Nothing is ever uploaded to YouTube.

### The office page

`http://127.0.0.1:8800` shows a 3D office (three.js, vendored) where each project has a team room and each job is a
robot at a desk. Around it:

- the **CEO chat** and the **Command desk** (Komuta masası) with the CEO's steps, the decision cards and announcements;
- a decision bell, "who is working now", per-job progress lines;
- the menu at the top left: **Decisions** (Kararlar), **Jobs** (İşler, the job board), **Reports** (Raporlar), **Quality**
  (Kalite, the scorecard), **Scheduled** (Zamanlanmış), **Recent events** (Son olanlar), **Settings** (Ayarlar) and a short
  **Office tour** (Ofis turu);
- rooms for the server status (the **Server room**, Sunucu odası: computer load and your domains), the R&D room and the
  reviewers;
- the **Studio** (Stüdyo) panel: video requests, their state, the real-money total and a player for finished videos;
- optionally (`npc_chat`, off by default), a question box on the staff cards: the character answers in its role's
  voice from the office's own data, with one tool-less call to the Intern model.

`?demo=1` shows a demo office with fake data, `?hafif=1` lowers the render quality for slower machines.

## Requirements

**Before you start.** Type the commands in this README in the **Terminal** app (Applications › Utilities). On a new Mac
the first `git` or `python3` command opens Apple's "Command Line Developer Tools" installer: click **Install**, wait
until it finishes, then run the command again. Install Claude Code with the command on <https://code.claude.com>.
Then check both versions:

```sh
claude --version     # 2.1.322 or newer
python3 --version    # 3.9 or newer
```

`command not found` means the program is not installed, or it is installed but not on your `PATH` (the folders the
Terminal looks in for commands). Right after installing, open a new Terminal window and try again.

- **macOS.** Autostart uses a launchd LaunchAgent, and parts of the server use macOS commands. Other systems are not
  supported ([what Linux and Windows lack](docs/developer/platforms.md)); you can [try it on Windows](#trying-it-on-windows-wsl2).
- **Python 3.9 or newer**, standard library only: the office itself needs nothing from `pip`. The one exception is the
  optional API credit (below), which runs jobs through the Claude Agent SDK in a separate virtual environment.
- **Claude Code CLI 2.1.322 or newer**, logged in, with a Claude subscription or API access. The `claude` command must
  be on `PATH` or in `~/.local/bin`, where its installer puts it. The office uses its background sessions (`claude --bg`, `claude agents`).
- **A folder for the notes, ideally an Obsidian vault.** The office writes into one folder of it (`Office/`); the CEO also keeps a short `log.md` and
  `index.md` one level above it. Obsidian itself is optional: in a vault the page opens notes with `obsidian://` links,
  in any other folder it shows them itself.
- Optional: the **`codex`** CLI, logged in with a ChatGPT plan: the default code reviewer (without it the review falls
  back to Claude) and, if you choose it, a second worker ([Who does the work](#who-does-the-work)). **`opencode`** gives
  free extra reviewers and, with an OpenCode Go plan or an OpenRouter key, the other possible second worker. **`agy`** is one more free
  reviewer. **`node`** is only for the JavaScript tests.

## Your Claude account, usage and Anthropic's terms

Ofis is not made by or affiliated with Anthropic. It starts the **unmodified** `claude` program you installed, under
your own login; it never reads, stores or forwards your Claude login or its tokens.

- **Bring your own account.** Every user runs Ofis on their own machine with their own Claude subscription or their
  own Anthropic API key. Anthropic's terms allow an end user to sign in to the unmodified Claude Code binary with
  their own subscription; they do not allow running Claude for other people on your plan. So do not host Ofis for
  others, and do not share one login between people. Read
  [Claude Code legal and compliance](https://code.claude.com/docs/en/legal-and-compliance) yourself; it is the
  source, this section is only a summary.
- **Usage.** Ofis runs several sessions at once (the CEO, up to three jobs, reviewers, daily Ar-Ge runs). Anthropic
  states that Pro and Max usage limits assume ordinary, individual use, so a busy office reaches your plan's limits
  quickly. A Max plan is the realistic minimum. For heavy use you can run jobs on your own API key instead
  ([the API credit](#optional-the-api-credit), off by default), which Anthropic bills to you. If `claude` is logged in
  to an Anthropic Console account, the dollars the page shows are real charges, not only an "API equivalent". The CEO
  runs on your Claude Code default model.
- **Claude Code versions.** Ofis uses Claude Code background sessions (`claude --bg`, `claude agents`, `claude stop`).
  A Claude Code update can change them and break Ofis until it is adapted.

**Status: experimental.** Ofis is one person's working tool, shared as it is. It is supported on macOS only, issues may be
answered slowly or not at all, and there is no guarantee that it works on your machine.

## Connecting Claude: which way?

You do not pick an SDK or paste a key to start. The office runs the `claude` program you are logged in to, and never
sees your login. So there is one required step and one optional one:

1. **Required, once: log in to Claude Code.** Run `claude`, type `/login` and choose one:
   - **Your Claude subscription** (Pro or Max; Max is the realistic minimum for a busy office). Recommended: nothing is
     billed per job, the office counts usage against your plan's limits.
   - **An Anthropic Console account** (API billing). Every session the office starts is billed to that account.
2. **Optional, later: the office's API credit.** Keep the subscription for everyday work and run chosen jobs (or
   everything) on prepaid API credit when the plan's limits are too tight. It uses the Claude Agent SDK and an API key
   kept in the macOS Keychain; set it up only when you need it: [Optional: the API credit](#optional-the-api-credit).

| You have | Do this |
|---|---|
| A Claude Pro or Max plan | Step 1 with your subscription. That is all. |
| Only an Anthropic API account | Step 1 with your Console account. |
| A plan, and API credit for heavy days | Step 1 with your subscription, then step 2. |

## Setting up Obsidian

The office keeps every job, question, decision and report as a Markdown note. [Obsidian](https://obsidian.md) (free)
is the app to read them; the office itself only needs the folder, so it works without it too: any text editor
opens the notes. The page then shows a linked note itself.

**Notion.** The office can send a copy of the group reports, the decisions and the morning summary to a Notion page: Settings ›
**Copy to Notion**, off by default. The notes in your folder stay the real ones and nothing comes back from Notion. While it
is on, the reports and decisions of the projects you tick, written after you tick them, leave this computer. They can contain
short quotes, file names and review findings. The morning summary covers every project, so it has its own box and cannot go
while a project is isolated. Job notes and a report's Corrections section never go, nor does a note that contains a name or
word from your privacy lists. It needs a Notion connection (a key) that you create and add to one empty page; the key is kept
in the macOS Keychain. The office does not write to Evernote.

1. Install Obsidian from <https://obsidian.md>.
2. Create a vault, or use one you already have: in Obsidian choose **Create new vault** (or **Open folder as vault**).
   A vault is just a folder. The setup page suggests the vaults Obsidian knows, else `~/Documents/Notes`.
3. Give the office one folder inside it, `Office/`. This is `vault_folder` in `office.json`; the setup page
   asks for it and creates it. Never use the vault itself, your home folder or `~/Documents` as that folder.
4. Open the vault in Obsidian once. The page's note links (`obsidian://…`) open only in a vault Obsidian already
   knows; the vault's name is the name of the folder above `Office/` (the nearest one that has a `.obsidian` folder).
5. If the server starts at login (`python3 bin/autostart.py install`) and your vault is under `~/Documents` or in
   iCloud, macOS has to allow it: see [Troubleshooting](#troubleshooting) ("office: ERROR Obsidian").

What appears in `Office/`: `Jobs/` (Queued, Active, Finished), `Decisions/`, `Reports/`, `Scorecard/`, `Summaries/`,
`Research/` and a few more, plus a short `log.md` and `index.md` at the vault's top level. The notes the server
writes are for reading: change things on the page or through the CEO, not by editing a note.

## Install and first run

Clone the repository first:

```sh
git clone https://github.com/denizaydogdu/office.git
cd office
```

If you already cloned it for the demo, skip this and just `cd office`.

Then run one command. It checks Python and Claude Code, starts the server and opens the **setup page** in your browser:

```sh
bash install.sh
```

(`python3 bin/server.py` does the same without the checks. If no browser opens, open the address it prints.)

### The setup page

It asks one thing at a time and checks each answer before the next step; **Back** changes an earlier one. Nothing is
written before the last step.

| Step | What you choose |
|---|---|
| 1. Language and names | English or Turkish, the office's name, your name |
| 2. Memberships | which AI plans you have: Claude (required), Codex with a ChatGPT plan, OpenCode Go, OpenRouter, and any other provider whose key you saved in OpenCode. The page shows what is installed and logged in on this Mac, and the command for what is missing |
| 3. Who works | the first and the second choice, and whether the second takes over by itself: [Who does the work](#who-does-the-work) |
| 4. Notes | the office's notes folder (inside your Obsidian vault, or any other folder), and a workspace for the R&D room; on a Mac *Choose…* opens the folder window |
| 5. Projects | the git projects found in your usual code folders (`~/Dev`, `~/Projects`, …), or a folder you type. Tick only what the office may work in; you can leave it empty |
| 6. Limits and privacy | how many jobs run at once, folders the office never enters, words that close a file |
| 7. Summary | everything once more, and whether the office starts at every login (ticked by default). **Save and start the office** writes `office.json` and creates the folders |

Everything here can be changed later on the **Settings** tab, except the notes folder and the start at login
(`python3 bin/autostart.py install` / `uninstall`). An existing `office.json` is
personal and never overwritten: with one, the server starts the office straight away.

`python3 bin/first_run.py --preview` shows the same page beside a running office and writes nothing.

### After the setup page

1. **Trust the folders in Claude Code.** Claude Code refuses a background session in a folder you have not trusted: this
   repository (the CEO runs here), the R&D workspace and your projects. Enter the office, press the **Folders waiting for your
   approval** warning in the top bar, then **Open and approve** beside a folder. The Terminal opens with Claude's own question:
   choose **Yes**, then type `/exit`. If the button only says **Approve**, you already trust a folder above it: press it and
   confirm on the page. Without the page:

   ```sh
   cd ~/Dev/blog && claude     # an example: your own project's folder
   ```

   A job for an untrusted folder is not lost: it stays queued and starts by itself once you accept the prompt.

2. **Check Claude Code's permission mode; usually there is nothing to change.** The CEO and the jobs are background sessions:
   nobody is there to answer a permission prompt, so a session that hits one just waits (the page shows *waiting for
   permission*). The office sets no mode of its own; its sessions start in yours. In the Claude Code version it needs, that is
   [**auto mode**](https://code.claude.com/docs/en/permission-modes) unless you chose another one: sessions work without asking
   you, and Claude Code's own safety check still stops risky actions. The author uses it. To see whether you chose another mode:

   ```sh
   grep defaultMode ~/.claude/settings.json
   ```

   No output, `No such file` or `"auto"`: go on with the next step. Anything else: open the file
   (`open -a TextEdit ~/.claude/settings.json`) and change the value to `"auto"`. The file applies to **every** Claude Code
   session on this Mac, not only the office's. Claude Code reads `"auto"` only from this file: in a project's own
   `.claude/settings.json` or `.claude/settings.local.json` it has no effect, while another mode written there does apply to that
   project's jobs.

   **Without auto mode**, the CEO needs at least these rules in this repository's `.claude/settings.local.json`. Replace
   `~/Documents/Notes` with the folder above your `Office/` (an `Edit` rule also covers writing new files):

   ```json
   { "permissions": { "allow": [
       "Bash(python3 bin/office.py:*)", "Bash(claude agents:*)", "Edit(./state/drafts/**)",
       "Read(~/Documents/Notes/**)", "Edit(~/Documents/Notes/Office/**)",
       "Edit(~/Documents/Notes/log.md)", "Edit(~/Documents/Notes/index.md)" ] } }
   ```

   Each project folder then needs what its jobs do (e.g. its test command and editing its files).

   Either way, the office still gives every job session its own deny rules and runs its guard hook in this folder
   ([Privacy and safety](#privacy-and-safety)).

3. **Say hello to the CEO** in the chat. The first message starts the CEO session. A good first request: *"In project
   blog, list the TODO comments in src/ and tell me what they say."* The CEO adds a small read-only job; you see it on
   the **Jobs** tab, and its result comes back in the chat. A request for a new feature first gets three short questions:
   who needs it, how we will know it worked, and what is out of scope.

4. **Start it again later.** If you left the start at login ticked, the office already runs in the background and comes
   back at every login; the Terminal window is free. If your notes are under `~/Documents`, on the Desktop or in iCloud, macOS may
   block it until you allow it: [Troubleshooting](#troubleshooting) ("office: ERROR Obsidian"). Without the tick the office runs
   in the Terminal window that started it (Ctrl-C stops it).

   ```sh
   python3 bin/server.py                # in this terminal
   python3 bin/autostart.py install     # at every login, restarted after a crash; --dry-run shows what it would do
   python3 bin/autostart.py status
   python3 bin/autostart.py uninstall
   ```

   It prints `Office: http://127.0.0.1:8800` (or the next free port up to 8819). Only one server runs at a time. The
   autostarted server logs to `~/Library/Logs/office/server.log`. Run `install` again after `claude` or `codex` move or
   your `PATH` changes.

**Without the setup page:** `cp office.example.json office.json`, then edit at least `vault_folder`, `owner_name`,
`office_name` and `language`, create the vault's `Office` folder and `~/ofis-arge`, and start the server. Never point
`vault_folder` at the vault itself, your home folder or `~/Documents`: the folder above it is treated as the vault, and
project folders inside the vault are refused.

### Who does the work

The CEO, the managers and the referee of a review always run on Claude. For the jobs themselves you may add one **external
coder**, chosen in the setup page or under **Settings › Memberships and workers**:

| 1st choice | 2nd choice | What happens |
|---|---|---|
| Claude | none | Claude does every job |
| Claude | Codex, OpenCode Go or OpenRouter | Claude does the jobs. When Claude and its backup model are both on quota, the queued jobs of the projects you ticked go to the external coder (never to OpenRouter: it bills every token) |
| Codex, OpenCode Go or OpenRouter | Claude | in the projects you ticked, reading and code jobs go to the external coder first. If it cannot work and has written nothing, Claude takes the job over; if it has written something, you are asked first |

- One box, *the second choice takes over by itself*, decides both hand-overs. Without it nothing changes hands before you
  say so, and an external coder in second place works only when you ask for it.
- **Codex** needs the `codex` program ([install](https://learn.chatgpt.com/docs/cli)) and `codex login` with your ChatGPT
  plan. With an OpenAI API key instead, every token is billed to that key. **OpenCode Go** is a separate paid plan
  ([about](https://opencode.ai/docs/go/)). The page shows every external coder's usage apart from your Claude usage.
- **OpenRouter** ([keys](https://openrouter.ai/settings/keys)) runs many models, such as Gemini, with one key through the
  `opencode` program: `opencode auth login openrouter`. Every token costs real money, so set a spending limit on the key.
  The office starts with Gemini 3.8 Flash; choose another model, with its price beside it, under **Settings › Memberships
  and workers**. The page reads the list from openrouter.ai, without your key, when OpenRouter is chosen there.
- **Any other provider** (DeepSeek, Mistral, Google, …): save its key once with `opencode auth login` and press *Check
  again*; it then appears in the list with the models OpenCode can run. The office starts with no model for it: choose
  one. It counts as real money, so it is never ticked and never takes over by itself. A login with an account instead of
  a key does not work here, nor does a provider that needs more than a key (Azure, Amazon Bedrock), nor an isolated project. Prices come from the public list at models.dev, read without
  your key. Models that run on your own computer (Ollama, LM Studio) are not supported yet.
- A membership you leave unticked is used nowhere; without Codex the code review falls back to Claude.
- An external coder works only in the projects you tick, in a macOS sandbox: it can write only in the job's folder and
  cannot commit or push. Inside that folder it can change or delete files, like any worker. The commands
  Codex runs get no network at all. The code it reads goes to its provider (OpenAI, OpenCode's, the provider you added, or OpenRouter and the model's maker).
- **Who does which task?** In the table under the two choices you can name a program for each kind of task: planning, code,
  research and summaries, simple tasks. A row you leave alone follows the two choices; planning is then Claude's. If you
  name Claude in a row, no other program takes that work over, also when Claude is on quota. A planning job can only read
  the project. Per-token providers cost real money here too.
- One external coder can be the first or second choice. Of a [workflow](#workflows-and-reviews) only the code step moves to
  the second choice when Claude is on quota; Claude's planning and reviews wait.
- Codex's sandbox profile is a beta feature of Codex, so the office tests it before every run and refuses the run when a
  closed door is open. Its token cap and time limit are checked while it runs.

Details: [`docs/developer/runners.md`](docs/developer/runners.md), [`docs/developer/security.md`](docs/developer/security.md).

### Optional: the API credit

By default every Claude session runs on the account `claude` is logged in to (your subscription or a Console account).
With `api_credit` the office can run jobs (and, if you choose it as the default, the CEO, the managers and the
reviewers' Claude calls) on prepaid Anthropic API credit instead — real money, shown apart from subscription usage. It
needs three things the repository cannot set up for you (the fourth is optional):

1. A Python virtual environment with the Claude Agent SDK. The SDK needs Python 3.10 or newer, but macOS's own
   `python3` is 3.9 (check with `python3 --version`); `brew install python@3.12` ([Homebrew](https://brew.sh)) gives
   you a newer one:

   ```sh
   python3.12 -m venv ~/.venvs/claude-sdk
   ~/.venvs/claude-sdk/bin/pip install claude-agent-sdk
   ```

2. Your API key in the macOS Keychain, under the item the runner reads (`-w` given last makes `security` prompt for
   the key, so it stays out of your shell history):

   ```sh
   security add-generic-password -a anthropic -s anthropic-api-key -w
   ```

   The key is never put in an environment, a file or a log; see
   [`docs/developer/security.md`](docs/developer/security.md) for what protects it and what does not. A key of a
   dedicated Console workspace with a low monthly spend limit is the safest choice.

3. One key by hand in `office.json`: `api_credit.python` = the venv's python, `~/.venvs/claude-sdk/bin/python` (the
   example's `~/EDIT-ME/…` placeholder does not work). The rest, except the two `per_…_cap_usd` keys, is on **Settings › Payment**: the on/off
   switch, the default for new jobs (subscription or API; a queued job can be switched on the page), the balance
   you see in the Console (**Remaining balance ($)**) and, if you like, its **End date**. From then on the page shows an
   **estimate** of what is left, since no API returns the balance. A job whose credit cannot cover it starts on the subscription.

4. Optional: daily, weekly and monthly limits, also on **Settings › Payment** (empty = no limit). At 80% the CEO tells
   you. When one is full, new API credit jobs wait and a card asks: wait, raise it for this period, or start the
   waiting jobs on the subscription. Running jobs and the CEO go on, so the total can pass the limit a little. The
   limits count the office only: set a spend limit in the Console for other uses of the same account. Details:
   [`docs/developer/budgets.md`](docs/developer/budgets.md).

This path is newer and less tested than the subscription path; start with a small credit.

## Trying it on Windows (WSL2)

**Nobody has run a real job this way yet.** The office is supported on macOS only. On Linux its server, setup page and start
at login were tried, a real job was not; Windows was not tried at all. If you want to be the first, use a project you can
afford to break. What is known to be missing: [Linux and Windows](docs/developer/platforms.md).

The office runs inside WSL2, the Linux that comes with Windows, and you open its page in your Windows browser. You need
Windows 11, or Windows 10 version 2004 or newer.

1. **Install WSL2.** Open PowerShell as administrator, run this, then restart the computer:

   ```powershell
   wsl --install
   ```

   Open **Ubuntu** from the Start menu and choose a user name and password. Type every command below in that Ubuntu window, not
   in PowerShell.

2. **Install the tools and Claude Code:**

   ```sh
   sudo apt update && sudo apt install -y git python3 curl
   curl -fsSL https://claude.ai/install.sh | bash
   ```

   Close the window, open Ubuntu again and run `claude` to log in. If the browser does not open, press `c` to copy the
   address and open it in Windows; if the page then shows a code, paste it into the Ubuntu window. Leave with `/exit`.

3. **Start the office:**

   ```sh
   git clone https://github.com/denizaydogdu/office.git ~/office
   cd ~/office && bash install.sh
   ```

   It warns that this is not macOS; that is expected. Open the `http://127.0.0.1:…` address it prints in your Windows browser.
   If that does not open, write `localhost` in place of `127.0.0.1`.

4. **On the setup page:**
   - Choose Claude alone. The [external coder](#who-does-the-work) and the [API credit](#optional-the-api-credit) do not work on
     Linux yet.
   - Type the notes folder yourself, e.g. `/home/<you>/Notes/Office`: the page does not find Obsidian folders on Linux.
   - Keep projects and notes in the Linux folders (`/home/<you>/…`), not under `/mnt/c`. Windows File Explorer shows them at
     `\\wsl$`.
   - Untick the start at login for the first try.

5. **Finish** with [After the setup page](#after-the-setup-page): trust the folders (here the page shows a command instead
   of a button) and check the permission mode. Then
   ask the CEO for one small job.

**Keep the Ubuntu window open while the office works.** Windows stops WSL2 when nothing uses it, and the start at login does not
prevent that.

It worked, or it did not? [Open an issue](https://github.com/denizaydogdu/office/issues) with your Windows version, the step
you reached and what the Ubuntu window printed. Remove names, paths and addresses you do not want to publish.

## Adding projects (the Settings tab)

The **Settings** (Ayarlar) tab is the one place to edit projects; you do not need to hand-edit `office.json`. Every save
replaces the file atomically and the running server picks it up within seconds. The CEO gets a short notice about
each change.

**Fields**

| Field | Meaning |
|---|---|
| Project name (Proje adı) | the project name: lower-case letters, digits and `-`, starts with a letter or digit, at most 40 characters; cannot be renamed later; `office` is reserved |
| Folder path (Klasör yolu) | the project folder, an absolute path (`/…` or `~/…`), e.g. `~/Dev/blog` |
| Description (Açıklama) | one-line description (required, at most 300 characters) |
| Project rules (Proje kuralları) | the project's rules for every job (`notes`, up to 2000 characters) |
| Advanced → Sensitive paths | extra sensitive path globs that make a change high risk in review |
| Advanced → When it must stop and ask / Things it must never do / How to deliver | where the project stops and asks, what it never does, how it delivers |
| Advanced → Domains | host names (e.g. `blog.example.com`) that the Server room checks for HTTPS, certificate expiry and DNS |
| Studio profile | the project's Video Studio profile: YouTube channel, content types (one per line: `name \| format (shorts or long) \| description`), style, voice, language; empty = the project cannot ask for videos |

**A folder is refused when it:**

- does not exist, or is not an absolute path;
- is the office's own folder, or inside or above it;
- is the Obsidian vault (the parent of `vault_folder`), or inside or above it;
- is `~/Library` or a hidden folder right under your home folder (`~/.ssh`, `~/.claude`, …), or inside one;
- is already another project's folder (nested project folders are allowed);
- matches one of your forbidden folder names (`privacy.forbidden_paths`, see below).

Folders are compared by file identity, not by spelling, so a different case or a symbolic link does not get around
these rules.

**Removing and changing.** A project with open work cannot be removed: a queued or running job, an open workflow, or a
schedule (even a paused one) blocks it, and so does being the built-in `arge`. Changing a project's folder is refused
while it has an open job or workflow, and it turns that project's free outside reviewers off. Removing a project keeps
its folder and its vault notes. Model tiers are not editable here; they change only through the scorecard's model
cards.

Each project card shows whether Claude Code trusts its folder and, if not, a button to approve it (outside macOS the
`cd <folder> && claude` command to run).

## Daily use

**Chat with the CEO.** Write what you want in plain words, in the office's language. The CEO adds jobs, tells you who got the work and reports
the result when the job is done. For a new feature it first asks three short questions (who needs it, how we will know
it worked, what is out of scope).

**Decision cards.** When a project asks something, a workflow needs approval, or the CEO needs a yes or no, a card
appears under **CEO asks** (CEO soruyor) and the bell counts it. Answer on the card (a button for each option, or free text). Your
answer reaches the waiting session; a second answer to the same card is refused.

**Scheduled jobs.** Ask for recurring work ("every weekday at 09:00 …"). The CEO shows you the exact schedule (what,
project, days and time, budget per run, Check) and adds it only after your yes. The Scheduled tab lists them. A
schedule pauses itself after two failed runs in a row.

**Announcements.** "Make an announcement" on the Command desk sends one message to every running project session — only now,
for today, for this week or until a date.

**Morning summary.** Every morning (default 08:30, `morning_summary`) the server writes `Office/Summaries/<date>.md`:
yesterday's finished jobs with their proof and usage, pending decisions, stuck jobs, today's queue. The CEO tells you
the gist in two or three sentences.

**End-of-day review.** In the evening window (`end_of_day`, default 20:00–24:00) the server measures the day. On a bad day
it adds one review job whose suggestions go into `Office/EndOfDay/`; code fixes still need your word.

**Usage, not spending.** Every amount is shown as **tokens first, then the API-equivalent dollars**, e.g.
`182K tokens · API equivalent ~$0.41`. On a Claude subscription nothing is billed per job; the dollars are an estimate
at API list prices and budgets are usage caps. Optionally, the top bar can show your plan's 5-hour and weekly usage
limits and warn the CEO at 80 % and 95 % (`plan_limits`, on in the example; `warn` sets the thresholds). Claude Code
hands these numbers only to a statusline command, so set `bin/statusline.py` as yours in `~/.claude/settings.json`
(it saves them to `~/.claude/ofis/limitler.json`, private to you, and shows `5h 42% · week 18%`). Add this key inside
the top-level `{}` of `~/.claude/settings.json`, and replace `/path/to/office` with the full path of the clone (`pwd`
in it prints it):

```json
"statusLine": { "type": "command", "command": "python3 /path/to/office/bin/statusline.py" }
```

Already have a statusline script? Add `echo "$input" | python3 /path/to/office/bin/statusline.py --quiet` to it.
Until the file exists the pill stays hidden; the office only reads it.

**Obsidian.** Job notes, decisions (`Office/Decisions/`), reports and the scorecard are all plain Markdown with
`[[wikilinks]]`; links on the page open them in Obsidian, or in the page itself when the folder is not an Obsidian vault. Notes the server writes are for reading — change state only
through the page or the CEO.

**Stopping work.** To stop a job, ask the CEO in the chat ("cancel the blog job"). To stop the server, press Ctrl-C in
its terminal, or run `python3 bin/autostart.py uninstall` if it starts at login. `claude agents` lists the background
sessions (the office's are named `office-…`), and `claude stop <id>` stops one.

## Updating

Before updating, check for active jobs. If you use independent acceptance, keep the original suite files
and review [runner changes](docs/developer/acceptance.md#change-a-suite) before restarting.

Inside the clone:

```sh
git pull
```

Then restart the server: press Ctrl-C in its terminal and run `python3 bin/server.py` again, or, if it starts at
login, run `python3 bin/autostart.py install` again (it reloads the server). Your `office.json`, the `state/` folder and
your notes stay as they are, and the CEO picks up its new instructions by itself.

## Uninstall

The office keeps most of what it needs inside the clone. To remove everything, in this order (if the copy to Notion is on, first turn it
off under Settings › **Copy to Notion**: that deletes its key from the Keychain):

1. Stop the server: `python3 bin/autostart.py uninstall` if it starts at login (this removes its file in
   `~/Library/LaunchAgents/`), otherwise Ctrl-C in its terminal.
2. Stop the office's background sessions: `claude agents` lists them (named `office-…`), `claude stop <id>` stops
   one.
3. If you added the usage pill's `statusLine` entry to `~/.claude/settings.json` (or its line to your own statusline
   script), remove it. If you turned on auto mode only for the office, remove `"defaultMode": "auto"` there too.
4. Delete the clone, the Ar-Ge folder (`~/ofis-arge` by default), the saved usage limits and the autostart log:

   ```sh
   rm -rf ~/ofis-arge ~/.claude/ofis ~/Library/Logs/office    # then delete the clone folder itself
   ```

5. Your notes: keep or delete the vault's `Office/` folder and the `log.md` and `index.md` at the vault's top level
   (look inside the last two first if your vault had files with these names before).
6. If you stored an API key for the API credit, remove it from the Keychain:

   ```sh
   security delete-generic-password -a anthropic -s anthropic-api-key
   ```

## Privacy and safety

**Your privacy rules: `office.json` → `privacy`.**

```json
"privacy": {
  "forbidden_paths": ["old-client"],
  "private_folders": ["Private"],
  "forbidden_words": ["sifre", "password", "keychain"]
}
```

- `forbidden_paths` — names of folders that must stay outside the office. Any path component equal to the name, or the
  name followed by `-`, `.`, `_` or a space (`old-client-2`), is refused everywhere: launching, reports, Check,
  reviews, the page, the settings.
- `private_folders` — private folders in your vault. The guard refuses paths inside them and protects them against
  destructive commands and recursive searches.
- `forbidden_words` — words a file name or command must not contain. The example ships generic credential words
  (`sifre` / `şifre` and `parola` are Turkish for password).

Matching ignores case and Turkish dotted/dotless `i`. A missing `privacy` key means the neutral defaults. A
**malformed** value (a typo such as `forbiden_paths`, a string or `null` instead of a list, an unknown field) never
silently turns into the defaults: the server and `bin/office.py` refuse to start with a message naming the bad field, and
the guard hook blocks every guarded tool call until you fix the file. A server that is already running keeps its last
good rules.

**Personal deny rules.** The tracked [`.claude/settings.json`](.claude/settings.json) holds only generic rules: the
guard hook, protection of the server's records under `state/`, no hand-started `claude --bg`, and denies for MCP tools
that could write files (filesystem, Serena, GitHub writes, Postgres). Project sessions get more denies when they start: the office's own
files and commands, `git push`, the Keychain command, and `gh` commands that show your token or delete or open a repository
([what stays open](docs/developer/integrations.md#today)). Put rules that name your own absolute paths
(private vault folders, credential notes, folders to keep out) in `.claude/settings.local.json`, which is git-ignored.
Claude Code merges the two lists.

**The guard hook** ([`bin/guard.py`](bin/guard.py)) runs before every Bash, Read, Edit, Write, NotebookEdit, Glob and
Grep call in this folder. It refuses paths inside private folders and the server's trusted records, refuses
destructive commands and recursive searches on their parent folders, and blocks on any unexpected input or its own
crash.

**Honest limits.** The hook is a text check. It does **not** see a shell variable other than `$HOME`, a script written
to a file and run later, code given to an interpreter (`python3 -c`, `node -e`), aliases and shell functions, paths fed
through `xargs` or taken from a program's output. MCP or plugin tools are checked by neither the hook nor the deny
rules, unless denied outright. Every session runs as the same OS user, so a project session that really tried could
act as the CEO; that is why a session's text is always treated as data and why the server acts only on its own records.
With no `private_folders` set, nothing marks your vault as holding private notes. Treat these protections as guard rails,
not as a sandbox. Details: [`docs/developer/security.md`](docs/developer/security.md); what is tested and what is not:
[threats and tests](docs/developer/threats.md).

**Network.** The server binds `127.0.0.1` only and checks the `Host` and `Origin` headers; every POST from the page needs a
token injected into it. (A door for another app on the same Mac is off by default and needs its own key.) What leaves your
computer:

- Claude, Codex and an external coder send what they read to their own providers, as they do without the office.
- The free reviewers get the diff, only for projects you list in `free_reviewer_projects`.
- The Ar-Ge research searches the web with project names and descriptions, never code. Capture opens the link you gave it.
- The server itself checks your domains, reads the public model lists (openrouter.ai, models.dev) and, if you turn it on, writes
  the copy to Notion.
- A job session can reach the network from its shell with your own logins (`curl`, `gh`).

## Configuration reference

The main keys of `office.json`, as in [`office.example.json`](office.example.json):

| Key | Meaning |
|---|---|
| `office_name` | the office's name on the page |
| `owner_name` | your display name in every text the office writes |
| `language` | the office's display language: `en` (the example's value) or `tr` (also used when the key is missing); see the note at the top for what it covers (Settings › General › Language) |
| `ceo_session` | the CEO session's name (`office-ceo`) |
| `ceo_rotation` | when to start a fresh CEO session: context size, cold cache, a new day |
| `vault_folder` | a dedicated folder for the office inside your Obsidian vault (its parent is treated as the vault) |
| `projects` | the project registry: `path`, `description`, `notes` (+ optional `sensitive_paths`, `lead`, `server_room`); edit on the Settings tab |
| `tiers` | per tier: `model`, `effort`, default budget `budget_usd` |
| `default_tier` | the tier when none is given (`general`) |
| `default_budget_usd` | budget for a tier without `budget_usd` |
| `default_max_calls` | model-call limit per tier |
| `limit_warning_ratio` | the share of a job's budget or call limit at which its session is told once to report now (0.7; 0 = off) |
| `max_running`, `max_running_per_project`, `max_queued_per_project` | dispatcher limits (Settings › Limits) |
| `ladder`, `max_escalations` | the escalation order after two failed Checks, and how often |
| `quota_fallback` | backup model when a model hits its quota |
| `reviewers` | the code reviewers (`codex`, `opencode`, `agy` entries) |
| `free_reviewer_projects` | projects whose diffs may go to the free outside reviewers |
| `parallel` | parallel parts in git worktrees: a planning job splits a big request, the owner approves the split (with the names and formats the parts share) and the merge (with any file changed outside the approved lists) on cards; only in the listed projects (off by default; `enabled`, `projects`, `max_parts` = parts at once, default 2) |
| `projects.<name>.acceptance_suite` | optional [independent acceptance tests](docs/developer/acceptance.md) for Python command-line programs. External coder jobs must pass the project Check and the pinned suite |
| `projects.<name>.isolation` | optional [macOS isolation](docs/developer/security.md#optional-project-isolation) for standalone external coder jobs. Offline Checks, no Claude fallback; OpenCode reaches only the one model host, Codex connects by itself and its commands have no network |
| `memberships` | the AI plans you have besides Claude: `codex`, `opencode_go`, `openrouter`; one set to `false` is used nowhere, and `openrouter` works only when it is `true` (Settings › Memberships and workers) |
| `external_coder` | the [external coder](#who-does-the-work): Codex, an OpenCode Go or an OpenRouter model does jobs in the listed projects only (off by default; `enabled`, `projects`, `model` = `codex/default`, `opencode-go/…` or `openrouter/…`, `role` = `first` or `second`, `takeover` = `auto` or `ask`, `tiers`, `tier_models` = who does `planning`, `code`, `general`, `easy`: `claude` or a model, `timeout_s` per run, `job_timeout_s` and `job_tokens` per job); shown apart from Claude usage |
| `reviewer_quorum` | how many reviewer verdicts a review needs per risk level |
| `referee` | the referee call's model and budget |
| `security_reviewer` | the security reviewer's model, budget, and whether it also runs on normal risk |
| `manager_answers` | managers answering technical questions: on/off, model, budget, timeout |
| `end_of_day` | the end-of-day review: on/off, evening window, budget |
| `memory_health` | the daily read-only health check of the vault notes |
| `model_proposal` | thresholds for the scorecard's model proposals and pilots |
| `office_scene` | the scene's lunch hour, work hours and the office time zone (`time_zone`, default: the system's) |
| `advisor_pilot`, `hard_job_advisor` | an advisor model for code jobs: an A/B pilot (off) and for hard jobs |
| `capture` | the Capture (Yakala) inbox: on/off, budget per item, hourly limit, file size |
| `studio` | the Video Studio (edited by hand): on/off, real-money caps `video_usd` (2) and `monthly_usd` (20), engine folder, timeout, `fake` dry mode |
| `studio_profiles` | each project's studio profile (edited on the Settings tab) |
| `npc_chat` | NPC chat: ask a staff character a short question from its card (off by default; on/off and hourly limit on the Settings tab) |
| `ceo_backup` | while Claude is on quota your messages to the CEO wait and Codex tells the office's status (off by default; Settings tab) |
| `prompt_audit` | the prompt audit that runs when a tier's model changes |
| `plan_limits` | the plan usage pill: `enabled`, warning thresholds `warn` (80, 95), optional `file` |
| `notion` | the one-way copy to Notion (off by default; Settings › Copy to Notion) |
| `privacy` | your privacy rules (see above; Settings › Privacy) |
| `api_credit` | run sessions on prepaid API credit instead of the subscription (off; see [the API credit](#optional-the-api-credit)): `enabled`, `default`, `total_usd`, `expires`, `per_job_cap_usd`, `per_ceo_message_cap_usd`, `daily_limit_usd`, `weekly_limit_usd`, `monthly_limit_usd`, `python`, `billing_url` |

Optional keys, not in the example: `check_timeout_s` (900), `morning_summary` (`"08:30"`), `max_pending_approvals` (2),
`workflow_probation_runs` (3), `codex_timeout_s` (900), `codex_bin` / `opencode_bin` / `agy_bin` (else found on `PATH`),
`orphan_session_hours` (3). More keys and details are in [`docs/DEVELOPER.md`](docs/DEVELOPER.md#officejson-keys).

## Running the tests

```sh
nice -n 10 python3 -I test/test_ofis.py   # one file: run the files of what you changed while you work
python3 test/hepsi.py                     # everything, in parallel: run it before you open a pull request
python3 test/hepsi.py --fast              # skip the slow tests
python3 test/hepsi.py web npc             # only test files whose name contains a word
```

The full suite uses at most 4 workers and runs each file under `nice -n 10`.

Run the tests on your own machine: pushes and pull requests start nothing on GitHub. The
[GitHub Actions workflow](.github/workflows/tests.yml) runs the full suite only when started by hand. It uses macOS 15, Python 3.13 and Node.js 22. It checks that Node.js,
`sandbox-exec` and `nc` are available before starting the tests.

Never use `python3 -m unittest`: the `test` folder collides with Python's own `test` package. The tests of the page
run the JavaScript with `node` and are skipped when node is missing. No browser is needed.

## Troubleshooting

**A job stays queued: "Claude does not trust this project's folder yet".** Claude Code does not trust the folder yet.
Press the warning in the page's top bar and approve the folder there, or run `cd <folder> && claude` once and accept the
prompt. Under a parent folder you already trust Claude shows no prompt: use the page's button. The job then starts by itself.

**A job stays queued: "The `claude` command was not found on this Mac".** Install Claude Code
([code.claude.com](https://code.claude.com)) and log in with `claude`. The job then starts by itself.

**"office: ERROR Obsidian notes cannot be read (…)".** The server cannot read the vault folder; it stays up, but jobs,
decisions and notes cannot be read. Check that `vault_folder` exists. If it does and the server was started by
launchd, macOS privacy is blocking it: open System Settings → Privacy & Security → Full Disk Access, add the python
binary the message names (its real path; press ⌘⇧G to type it), then run `python3 bin/autostart.py install` again.
`python3 bin/autostart.py status` shows the error of the latest start.

**The CEO never answers.** Trust this folder in Claude Code (run `claude` here once and accept), and check that the
sessions may work unattended ([After the setup page](#after-the-setup-page), step 2). `claude agents` shows the `office-ceo` session and whether it waits
for something.

**The server does not start.**

- `office: first start — open http://… to set the office up` — there is no `office.json` yet: finish the setup page at
  that address. `bin/office.py` then says `settings file not found`.
- `office: office.json needs 'ceo_session', 'vault_folder' and 'projects'` — one of these keys is missing.
- `office: 'privacy.…' in office.json is invalid: …` — your privacy rules have the wrong shape; fix the named field.
- `office: office.json cannot be read: not valid JSON (line …, column …)` — a missing or trailing comma, usually.
- `office: Ofis server already running (… is held); this process exits` — another server is running (maybe the
  autostarted one).

While `office.json` is broken, the guard hook also blocks the tool calls of Claude Code sessions in this folder.

**The CEO still follows old rules.** Nothing to do after an update or an edit of `CLAUDE.md`: the office notices the
change and the next message to the CEO starts a fresh session with a handoff note. To force a fresh session anyway
(for example after you changed something else it reads only at start), run:

```sh
python3 bin/office.py ceo-renew
```

**Where to look.** `python3 bin/office.py status` prints the job table. The server's errors and important events are in
`Office/Server/Errors-<YYYY-MM>.md` in your vault, and in the terminal or `~/Library/Logs/office/server.log`.

## Release and roadmap

[Office v1.0.0](docs/OFFICE-1.0.md) lists what was tested, how, and what was not. The [roadmap](docs/ROADMAP.md) shows what is
done and what is open; it sets no dates.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The developer reference is [`docs/DEVELOPER.md`](docs/DEVELOPER.md).

## License

[MIT](LICENSE). The vendored three.js in `web/vendor/three/` keeps its own MIT license. The backend checklist is
adapted from [agent-skills](https://github.com/addyosmani/agent-skills) (MIT, © Addy Osmani); see
[`roles/checklists/SOURCES.txt`](roles/checklists/SOURCES.txt).
