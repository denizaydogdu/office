# Roadmap after Office 1.0

[Türkçe ve ayrıntılı kontrol listeleri](ROADMAP.tr.md) · [Office 1.0 results](OFFICE-1.0.md) · [Developer
guide](DEVELOPER.md)

**24 December 2026 · 15 proposals · 02, 03, 06, 07 and 08 done; 09 and 11 decided without new code; 01, 04, 05 and 13 built
with open points; 12 designed; 10, 14 and 15 not started.** Priorities are provisional. Item numbers match the planning notes. The roadmap sets no delivery dates and authorizes no changes.

## P0 — Security boundaries

### 01 — Expand isolation by project

Map file, network, shell, credential and registry needs by execution path. Check coverage for symlinks,
parent paths, child processes and package managers. Pilot a second low-risk project and verify allowed
builds, denied access, safe refusal and rollback before any wider rollout.

Done: [Maven builds offline from an owner-prepared package folder](developer/security.md#maven-in-an-isolated-project),
tried on a copy of a second project, including one live model run.
[Tests that open a port, and Gradle](developer/security.md#tests-that-open-a-port-and-gradle), work in the Check. Open: any
wider rollout, which needs the owner's approval. An isolated project accepts external coder jobs only.

### 02 — Verify Check and acceptance integrity

Compare stored commands and digests with job records. Test changes to build scripts, CI settings,
environment, mocks and skipped tests against a deliberately incorrect program. Require evidence for
nonempty cases and assess the first non-Python use case.

**Progress.** A job whose recorded Check file is lost no longer closes without proof, and every
case runs the same protected copy of the program. [Seven fooled Checks](developer/acceptance.md#when-the-project-check-is-fooled) are tested.
The first non-Python example is Java: [a suite](developer/acceptance.md#java-suites) caught four wrong versions of a real class.

## P1 — Reliability

### 03 — Document threats and CI coverage

Describe protected data, trust boundaries, assumptions, exclusions and remaining risks. Map claims to
tests and gaps. Show JavaScript, isolation and acceptance results and skips separately. Distinguish
fakes, local sockets, real sandbox tests and live calls.

Done: [threats, evidence and gaps](developer/threats.md); the test summary shows groups and skips. The keychain and Apple event
rules have real sandbox tests too. A real model refused all 18 forged messages that came
through the office's own paths ([the measurement](developer/threats.md#forged-messages-and-a-real-model)).

### 04 — Extend recovery evidence

Map launch, Check, review, referee, approval and CEO session loss to state transitions. Test partial
writes and repeated restarts around result persistence. Explain each retry, wait or owner decision and
check for duplicate side effects.

Done: [what the next scan does](developer/server.md#interrupted-jobs) for each interruption, with tests. Open: a real
power cut.

### 05 — Unify model execution

Define common start, status, cancel, resume, cost and error behavior. Compare two providers under the
same permissions and budget. Evaluate offline inference and CEO continuity separately without enabling
automatic switching.

Done: [one contract for the three runners](developer/runners.md), one rule for failures and handover, stopping in every
case, and total limits for the external coder. One small task was
[compared on Claude and Codex](developer/runners.md#two-providers-one-task), and Codex can now be the external coder, as the
owner's first or second choice. A workflow's code step and parallel
parts go to Codex at quota too, and its token cap holds during a run. OpenRouter models can be the external coder as well, and so can any provider with a key in OpenCode (tried with a fake key only);
[Gemini](developer/runners.md#two-providers-one-task) did the same task. The model is chosen on the Settings page. Open: a local model, CEO continuity, and a hand-over at
a [real quota](developer/runners.md#two-providers-one-task). A subscription session that dies is now told to the CEO.

### 06 — Plan shared budgets and API credit tests

Define daily, weekly and monthly limits and decisions at each threshold. Show project and model totals
and the five most expensive jobs each week. Separate estimates, charges and unknowns. Test concurrent
reservations, missing prices, quota and recovery for double counting. Seek approval before paid trials.

Done: [limits, totals and reliability tests](developer/budgets.md), and [a paid trial](developer/budgets.md#paid-trial-2026-12-22)
for $0.76. The limits cover the office only, not other uses of the same API account.

### 07 — Preserve history across upgrades

Test versioned, legacy and unknown records with reversible migration. Check stored and exported fields
for sensitive content. Evaluate size alerts, lossless archives and restoration with no automatic
deletion. Document what a hash chain could establish and where independent verification would be needed.

Done: [format versions](developer/jobs.md#format-versions) that need no conversion in either direction, privacy tests on
the stored and exported fields, [measured size and a hand-made archive](developer/jobs.md#size-and-archives), and
[why there is no hash chain](developer/jobs.md#why-there-is-no-hash-chain). At under 2 MB a year no size alert or archive
command was built.

## P2 — New capabilities

### 08 — Improve operational visibility

Filter jobs by state, project, model and duration. Link costs to queue and run times, Check pass rates
and revisions. Flag incomplete data. Keep evidence-based model and instruction suggestions subject to
owner approval.

Done: [filters and a summary line on the jobs board](developer/page.md#the-office-page-for-the-owner). Pass rates, revisions
and usage per worker were already on the Kalite tab, and model and instruction suggestions already came as approval cards.

### 09 — Evaluate workflow templates

Compare bug fixes, refactoring, documentation, security improvements and research-to-code work with
develop and small-fix. Choose one unmet need and specify steps, Checks, reviews, approval and recovery.

Decided: [no new template for now](developer/review.md#why-there-is-no-third-template). One of 90 real jobs used a workflow.

### 10 — Design a remote Mac mini pilot

First verify isolation and the common execution interface. Specify device authentication, revocation,
data limits and model access. Plan one job with disconnects, duplicate delivery and late results. Leave
connectivity disabled.

### 11 — Measure the need for SQLite

Measure concurrent writes and crash consistency before choosing storage. If justified, test transactional
job and event writes, import, backup and rollback on sample data while preserving vault notes.

Decided: [not needed](developer/server.md#why-there-is-no-database). No update was lost with four writers or 200 kills.

### 12 — Define integration permissions

Inventory GitHub, Jira, Slack and MCP needs. Choose a read-only example. Specify per-plugin access,
credentials, audit records and revocation. Require explicit approval for external writes.

Designed: [today's access, nine rules and a read-only GitHub example](developer/integrations.md). Nothing is connected; building
the example is the owner's decision.

### 13 — Simplify setup and assess portability

Measure a clean Mac installation through the first example. Identify CLI, vault and project checks. Map
launchd, sandbox, credential, process and filesystem dependencies for Linux and Windows separately.
Choose one compatibility trial and keep unsupported paths disabled.

Done: [a setup page on the first start](developer/server.md#the-first-start) that finds the programs, their logins, the
vaults and the projects, and writes the settings. Tried from a fresh clone with an empty home folder, Apple's Python 3.9
and no `claude` (2026-12-24): the empty page and the failed first job it showed are fixed. The [Linux and Windows dependencies](developer/platforms.md) are listed: on Linux the core runs, the sandbox, key
store and start at login are missing. Open: a first job to the end on a really new Mac or user account, a real Claude job on Linux, and [Windows through WSL2](developer/platforms.md#if-windows-is-taken-up) (proposed, not started).

## P3 — Conditional proposals

### 14 — Assess Video Studio distribution

Keep Studio disabled pending engine access and distribution terms. Then define a clean-machine setup and
a trial without charges.

### 15 — Assess shared use

Confirm a real shared-use case before designing identities, project roles, decision ownership and separate vaults.
