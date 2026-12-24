# Office 1.0 release notes and verification

**v1.0.0 · 21 December 2026.** This experimental macOS release adds local job history,
independent acceptance tests, optional worker isolation and recovery for interrupted Checks.
Live project settings are unchanged.
For installation, see the [English](../README.md) or [Turkish](../README.tr.md) guide.

The [post-release roadmap](ROADMAP.md) tracks 15 proposed follow-ups separately from the five
completed steps below. The [Turkish checklist](ROADMAP.tr.md) breaks each proposal into tasks.

## What has been verified

| Step | Evidence | Remaining work |
|---|---|---|
| 01 · Automated tests | The [macOS workflow](../.github/workflows/tests.yml) caught the missing command on PR #1. The fix passed the fast suite and the release passed all 228 groups in the full suite. | Repeat the full suite for each release candidate. |
| 02 · Worker isolation | [Sandbox tests](developer/security.md#verifying-isolation) exercised file access, subprocesses and network restrictions in a temporary project. | [Live pilot](developer/security.md#live-isolation-pilot) passed with a free model after release. Verify access separately for each model. |
| 03 · Independent acceptance | In the [Python CLI pilot](developer/acceptance.md#reproduce-the-example-without-a-provider), the incorrect implementation passed its local test but only one of two owner cases. The fix passed both. | The pilot covers standalone Python scripts. Owners choose the cases for each project. |
| 04 · Interrupted jobs | [Restart tests](../CONTRIBUTING.md#testing-interruption-recovery) exercised launch, Check, escalation and approval. The temporary HTTP server was recreated twice. | External side effects still require inspection when a result is unknown. |
| 05 · Job history and release evidence | Seven [pilot and privacy tests](../test/test_history.py) cover approval, rejection, restart, restoring settings and handling unavailable or unsafe records. | Existing jobs have no retroactive event log. Keep the original server records for investigations. |

## Release verification

v1.0.0 was made in the private development repository, which this public one is exported from: its revisions, tag and
workflow runs cannot be opened here. The runs below used
macOS 15, Python 3.13 and Node 22. Counts refer to test groups.

| Revision | Suite | Result |
|---|---|---|
| `405588c` | Fast | 227/228 · Only the history group failed before the CLI accepted a job argument. |
| `dea8d1c` | Fast | 228/228 · The same group passed with the implementation. |
| `6ce1522` | Full | 228/228 · 427 seconds on main. |

To repeat the pilots, run `python3 -I test/test_history.py` and compare [outcomes](#pilot-outcomes). Observation
timestamps change between runs.

## Trace one job

Run the following from the repository root, replacing the example with the job note filename.

```sh
python3 bin/office.py status
python3 bin/office.py status 2026-11-11-100000-blog
```

The first command prints the board. The second returns JSON with the requested job reference,
chronological events and a `missing` list for jobs without recorded events. Any workflow step can
retrieve the linked steps. The reference is a stable digest of the filename. Use the original
filename for lookups and substitute its stem for `<job>` below.
Paths use the default English directory names. Keep the original files intact.

| Question | Where to look | How to interpret it |
|---|---|---|
| Which job and worker? | `Office/Jobs/` and `state/jobs/<job>.json` | The note moves with status. Use the server record for session, model, limits and spending. |
| What did the server run? | `state/checks/<job>.json` and [acceptance evidence](developer/acceptance.md#diagnose-a-blocked-job) | Compare the command digest and any pinned suite with the attempt under investigation. |
| What happened during a restart? | [Pending Check and PID records](developer/server.md#interrupted-jobs) | Temporary files may disappear after recovery. A missing file alone cannot prove success. |
| Which attempt passed? | `state/checks/results/<job>.json` and the job's evidence blocks | The result file holds the latest pass. Match its attempt and time to the note before attributing it to a later run. |
| Was a replacement job created? | `escalated_to` on the original record and `escalated_from` on the successor | Follow both job IDs. A resume retains the original ID. |
| Who approved the change? | `state/workflows/<group>/akis.json` and the linked note in `Office/Decisions/` | Match the workflow, approval job and [card](developer/review.md#approval-after-restart). A recovery answer only requests inspection or waiting. |
| How much usage was recorded? | `Office/Scorecard/Records-YYYY-MM.md` | A resumed job updates its row. For [API credit](developer/api-credit-handoff.md#recovery-in-the-current-implementation), also match the ledger's run number. |

For example, a job can have a successful first Check followed by a review requesting changes.
If the next Check is interrupted, the earlier pass can still be visible. Inspect the review round,
the current job status and the latest decision before reporting completion.

Keep private paths, raw command output, credentials and vault text out of shared reports.
Use [the developer reference](DEVELOPER.md) for module details and [the test guide](../CONTRIBUTING.md#running-the-tests)
to reproduce results.

## Pilot outcomes

All three pilots used temporary state, fake workers and the real Check runner. The fixture supplies
two calls and USD 0.12 of illustrative spending. These numbers do not represent a live charge.
The three vaults reuse filenames and a fixed Check completion clock. Read each pilot separately,
even when job references match. The `approved` and `rejected` timelines each contain 15 events.
The `restarted` timeline has 16 events because it includes `check_recovered` before `check_passed`.

| Case | Evidence |
|---|---|
| Approved | The Check passed once. The reviewer approved the change and the owner's answer produced `approved`. |
| Declined | The reviewer approved the change. The owner's correction produced `not_approved` and left the approval job stuck. |
| Restarted | Execution stopped after the Check result was saved. Two new workers read the same state. Only one applied the result, without repeating the command. The owner approved the change. |

## Upgrading and going back

Finish active work first. Preserve the installed revision, configuration, local state and vault together.
After updating and restarting, use the status commands above. No database migration is required.
If you need the previous setup, stop the office, restore the saved revision and configuration, and
restart with matching state. Reconcile any newer work before restoring older data.

The rollback pilot changed a temporary project's acceptance setting, reloaded it and restored the
previous configuration byte for byte. It did not downgrade a live server. A changed runner can
invalidate existing acceptance pins. Keep old suites until outstanding jobs finish.

## Retention and limits

History stays alongside job records with no automatic deletion. The [event format](developer/jobs.md#job-history)
excludes free text. Existing notes and Check results can still contain private content.
History writes are separate from operational writes. A crash or storage failure can leave gaps.
The log cannot establish that a payment or external write was reversed. The live pilot used a separate
local configuration after publication. Installing the release leaves project isolation opt-in.
