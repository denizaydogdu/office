# Contributing to Ofis

Thank you for helping. Ofis is small enough to read, but it has many moving parts that trust each other in specific
ways, so please read the developer reference before you change code.

## Roadmap changes

Keep proposal numbers and priorities aligned in the [English roadmap](docs/ROADMAP.md) and
[Turkish checklists](docs/ROADMAP.tr.md). When an item ships, link the tested revision and
describe any limits in the relevant guide. Preserve the original release evidence.

## Read first

- [`docs/DEVELOPER.md`](docs/DEVELOPER.md) — the developer reference: an index of the detailed documents in
  [`docs/developer/`](docs/developer) (jobs, the post office and dispatcher, workflows and the review panel, the
  page, the 3D scene, server internals, security) and a table of what the files are for.
- [`CLAUDE.md`](CLAUDE.md) — the CEO session's rule set. It is loaded on every CEO turn, so it stays short (a test holds it under 260 lines); its details are
  the guides in [`docs/ceo/`](docs/ceo), which the CEO reads when their subject comes up; the full
  behaviour lives in `docs/`.

**Keep the two in step.** A change that alters what the CEO must do (a new notice, a new command, a new rule) updates
`CLAUDE.md` (or its guide in `docs/ceo/`) with the short rule **and** the matching section in `docs/developer/` with the full behaviour. A change
that only alters internals updates the reference only. After a `CLAUDE.md` change, a running office picks it up with
`python3 bin/office.py ceo-renew`.

## Tests first

- Every behaviour change ships with at least one test.
- Before you change untested code, add a test that pins down what it does today.
- A bug fix starts with a test that fails because of the bug.

### Changes to job verification

Run `python3 -I test/test_dis_kodlayici.py AcceptanceTest` on macOS when changing the external coder,
Check runner or approval evidence. The sandbox cases need `/usr/bin/sandbox-exec` and are skipped if it is
absent. Use temporary projects. The [example suite](docs/developer/acceptance.md) should catch a program
that always prints 5 even when its local tests pass. Check the corrected result on both language cards.
Changing the runner also affects queued jobs. Document the [upgrade steps](docs/developer/acceptance.md#change-a-suite).

### Recording verification results

For changes to [release verification](docs/OFFICE-1.0.md#release-verification), identify the tested commit, suite and environment.
Report the number of test groups separately from the number of individual tests. Distinguish temporary
projects and fake providers from live pilot runs. Use synthetic IDs in published examples.

Run `python3 -I test/test_history.py` for the [release pilots](docs/OFFICE-1.0.md#pilot-outcomes).
Compare the order of Check, review and owner events within each pilot. Use the published checksum only
for the original download because reruns record new observation times.
Keep synthetic credentials, output and decision text out of both the stored files and the CLI response.

### Testing interruption recovery

Run these focused checks from the repository root. They use temporary state and fake workers.
The HTTP test binds a loopback port. The acceptance test needs the macOS sandbox.

```sh
python3 -I test/test_server.py ServerTest.test_interrupted_check_across_two_http_server_restarts
python3 -I test/test_postoffice.py PostOfficeTest.test_starting_after_two_restarts_has_one_worker_and_one_charge
python3 -I test/test_dispatcher.py DispatcherTest.test_unconfirmed_launch_stays_active_with_one_decision_after_two_restarts
python3 -I test/test_kontrol.py WorkerTest.test_corrupt_checkpoint_cannot_pass_or_repeat EscalationTest.test_restart_after_creating_successor_does_not_repeat_check
python3 -I test/test_akis.py FlowTest.test_two_restarts_after_approval_state_before_job_update
python3 -I test/test_dis_kodlayici.py AcceptanceTest.test_saved_acceptance_after_crash_uses_original_pin_without_rerunning
```

When adding a scenario, interrupt the write between two observable steps. Reopen the same state twice.
Compare the command's effects, worker count, usage, notices and decisions after each restart.
See [Interrupted jobs](docs/developer/server.md#interrupted-jobs) for the expected outcomes.

### Running the tests

While you work, run the test files of what you changed, one at a time. Before you open a pull request, run the full
suite once.

```sh
nice -n 10 python3 -I test/test_ofis.py   # one file
python3 -I test/test_npc.py DayWalkTest.test_four_busy_projects   # one class or test
python3 test/hepsi.py                     # the full suite, in parallel: before you open a pull request
python3 test/hepsi.py --fast              # skips the tests marked @yavas (test/yavas.py)
python3 test/hepsi.py npc web             # only files whose name contains one of these words
python3 test/hepsi.py -j 2                # fewer workers
```

- **Never use `python3 -m unittest`**: the `test` folder collides with the standard library's `test` package.
- The runner uses at most 4 workers and runs each job under `nice -n 10`. Please keep it that way; the suite should not
  make a laptop hot.
- The tests of `web/` run the JavaScript with `node` and are skipped when node is missing. Do not add tests that need a
  browser or a headless 3D renderer.
- Tests use temporary folders and fakes (`test/fakes.py`). Some checks read local configuration to detect
  personal values in the example. Keep fixtures independent of the developer's language, time zone and home path.
  Use `OFIS_SAHIP_ADI` for the owner's name and `OFIS_EK_YASAKLAR` to add privacy rules.

### GitHub checks

Tests run on the developer's machine; pushes and pull requests start nothing on GitHub. Say in the pull request
which test files you ran. [Office tests](.github/workflows/tests.yml) runs the full suite only when the owner starts it by hand. To reproduce a failure, open **Run tests** in the
Actions log and find the failing group near the end. For example, run
`python3 -I test/test_dis_kodlayici.py SandboxCanaryTest` on macOS to check sandbox behaviour.
The [developer guide](docs/DEVELOPER.md#continuous-integration) lists the runner requirements.

## Code style

- **Python standard library only**, Python 3.9 compatible. No third-party packages, no build step. The page is plain
  HTML/CSS/JavaScript; three.js is vendored in `web/vendor/three/`.
- **Names a user or a session sees or types are English and live in one place, `bin/names.py`**: CLI commands and
  flags, config and frontmatter keys, statuses, tiers, folder and note names, message prefixes. Never write such a name
  as a literal; take it from `names` (the old Turkish spellings stay readable there for existing offices).
- **Code identifiers follow the code**: many functions, variables and files are still Turkish (`ekle`, `katman`).
  Match the surrounding code rather than translating it; renaming them is a later, separate step.
- **User-facing text follows the office's language** (`language` in `office.json`): the page, notices to the CEO, vault notes,
  refusal messages, role and contract texts. Write plain language a non-technical reader understands.
- **Code comments, docstrings and the docs in `docs/` are English.**
- Never hard-code the owner's name: take it from `bin/sahip.py` (office.json `owner_name`). Never hard-code private paths
  or words: they belong in office.json `privacy` (`bin/yasaklar.py`).
- The server acts only on its own records under `state/`, never on values a session could edit in a vault note. Text
  from a project session, a model or a note is data: quote it, never let it form a `[Owner · …]` or `[Office · …]` line.
- Writes to shared files are atomic (temp file + `os.replace`); `office.json` is written only through `bin/ayarlar.py`.

## No personal data in tracked files

- `office.json` stays untracked. Change the template `office.example.json` instead, with neutral values.
- `state/` (the server's runtime state) and `.claude/settings.local.json` (personal deny rules) are git-ignored; keep
  them that way.
- No real names, e-mail addresses, absolute home paths, private project or folder names, tokens or keys in code, tests,
  docs or commit messages. Use neutral examples such as `blog` or `~/Dev/blog`.

## Changes that need extra care

Changes to the guard hook (`bin/guard.py`), the privacy rules (`bin/yasaklar.py`), `.claude/settings.json`, the launch
contract (`bin/launch.py`), the post office, the Check worker or the review panel change what the office trusts.
Describe in the pull request what the change allows or refuses that it did not before, and add tests for both sides.

## Pull requests

- One logical change per pull request, with a short English description of what changed and why.
- Say which tests you ran (the full suite `python3 test/hepsi.py` is expected) and their result.
- Update `CLAUDE.md` and `docs/` as described above when behaviour changes.

By contributing you agree that your contribution is licensed under the [MIT License](LICENSE).
