# Independent acceptance tests

Use this opt-in pilot on macOS for a standalone Python command-line program or for [Java classes](#java-suites).
The owner keeps the examples outside the project. A worker can edit local tests,
but a passing project Check alone cannot close a job with a pinned suite.

**Roadmap item [02](../ROADMAP.md#02--verify-check-and-acceptance-integrity)**

The pin covers the Python runner and suite. It does not cover the project's own Check scripts: the independent cases
decide even when those are fooled (see below).

## Configure a pilot

1. Use a project already approved for the [external coder](jobs.md#the-external-coder-dış-kodlayıcı-owner-decisions-2026-11-27).
   Keep the office installation and server state outside the worker's writable directories.
   Finish existing jobs first. Jobs without a pin cannot start under this policy.
2. Save the following UTF-8 file as `state/acceptance/alistirma/sum-v1.json` under the
   office root (use your configured state directory if different).

   ```json
   {
     "script": "sum.py",
     "cases": [
       {"args": ["2", "3"], "stdout": "5\n"},
       {"args": ["-2", "2"], "stdout": "0\n"}
     ]
   }
   ```

3. Add `"acceptance_suite": "sum-v1"` to the existing `projects.alistirma` object in
   `office.json`. Reload the configuration. The setting applies to every standalone
   job and each workflow code step. Planning and review steps are exempt.
   [Project isolation](security.md#optional-project-isolation) still rules out workflows
   if enabled separately.
4. With a local test file in the project, queue a job from the office root.

   ```sh
   python3 bin/office.py add --project alistirma --tier code --external-coder \
     --title "Add two integers" --goal "Print the sum of two integer arguments in sum.py" \
     --check 'python3 -I test_local.py'
   ```

## Java suites

Replace `script` with a `java` block. The owner's `main` class turns the arguments into a call and prints the result.
It sits in the same package, so it can reach package-private classes. Keep expected results out of it: the
project's code runs in the same process and can read the compiled class.

```json
{
  "java": {
    "release": 21,
    "main": "demo.Accept",
    "sources": ["src/main/java/demo/Adder.java"],
    "files": {
      "demo/Accept.java": [
        "package demo;",
        "class Accept { public static void main(String[] a) {",
        "  System.out.println(Adder.add(Integer.parseInt(a[0]), Integer.parseInt(a[1]))); } }"
      ]
    }
  },
  "cases": [{"args": ["2", "3"], "stdout": "5\n"}, {"args": ["-2", "2"], "stdout": "0\n"}]
}
```

- `sources` are the only project files compiled (1–16, no links). The project's Maven or Gradle build, its compiled
  classes and annotation processors are never used.
- Libraries are not available. For an annotation the sources import, add a small stub to `files` (1–16 files, each a
  list of lines).
- The office finds a JDK of at least `release` (17 or later). Without one the job is refused.
- The result `compile` means the copies did not compile, before any case ran. It quotes the first error in a project
  file, such as a missing library. An error in your own file is not quoted.

**Trial, 2026-12-22.** A class of a real Spring project, in a temporary copy with 11 cases and a Check that always
passes: four wrong versions stopped at 1/11, 3/11, 7/11 and 1/11; the real class passed 11/11 in 3 seconds.
In the same sandbox `./mvnw -o test` failed, because the home folder with Maven's files is hidden there. Such a
project's own Check can run Maven once its isolation names [a package folder](security.md#maven-in-an-isolated-project).

## Reproduce the example without a provider

Run `python3 -I test/test_dis_kodlayici.py AcceptanceTest` from the repository root on macOS.
The tests build a temporary project and make no model calls. Verify that the sandbox cases ran
rather than being skipped. The correction test changes the implementation while the local test stays green.

| Implementation | Output for 2 and 3 | Output for −2 and 2 | Result |
|---|---|---|---|
| Always print 5 | 5 | 5 | 1/2, returned for correction |
| Add the arguments | 5 | 0 | 2/2, passing evidence saved |

See the [approval card](review.md) for how the server presents the saved result.

## When the project Check is fooled

`AcceptanceTest.test_a_fooled_project_check_never_approves_a_wrong_program` runs a program that always prints 5 in the
real macOS sandbox. In each case the project's own Check passes, the suite stops at 1/2 and the job goes back.

| What was changed | How the project Check passes |
|---|---|
| `Makefile` | The test target ignores the failure |
| `package.json` | The test script is `exit 0` (skipped where npm cannot run in the sandbox) |
| CI setting | A local file allows failures |
| Environment | A sourced file skips the test |
| Fake dependency | A module on `PYTHONPATH` returns the expected value |
| Skipped test, no tests | The test runner reports success |

This protection exists only for jobs with a pinned suite. For any other job the project Check is the only proof.
Every case runs the same copy of the script, read once and kept where the project's sandbox cannot write. The script
must be a regular file of at most 1 MiB. Its `__file__` is the copy; the working folder is still the project.
Each case gets its own empty home and temp folders, removed afterwards, so it cannot leave a mark for the next case or
attempt. The copy does not cover other files the script reads, or edits to the project after the copy was made.

## What passes

The project Check and all cases share one timeout and run offline. Each case launches
a fresh Python process with `-I -S`, the top-level script and its arguments (a Java suite: a fresh `java` process
with the compiled copies). The project
is read-only during the cases. Use a self-contained script that needs no installed
packages or local imports. Arguments are visible to the program. The server keeps
expected outputs outside that process and compares the entire stdout byte for byte,
including the final newline. Stderr is ignored. A nonzero exit, timeout or mismatch
stops the suite at the first failure. A program that always prints 5 passes only
the first example above.

The job note shows the outcome. A successful run also stores the version, suite and
runner digests and counts in the server's Check result. Workflow approval cards
show the version and counts, for example `Acceptance · sum-v1 · 2/2 · passed`.
Missing evidence storage blocks completion. A missing sandbox or unavailable
external coder cannot trigger a Claude takeover.

## Diagnose a blocked job

| Observation | What to check |
|---|---|
| Job creation refused | Check the external coder allowlist, tier, Check command and JSON file. An empty suite is invalid. |
| Missing pin or changed suite | Inspect `acceptance_pin` in `state/jobs/<job>.json`. Restore the exact owner-approved file or create a new job for the reviewed version. |
| Project Check passed, then `1/2` and `#2, output` | The second case was the first mismatch. Compare the program's output with the second example, including whitespace. |
| `exit` or `timeout` | Check the script's exit code, imports and write attempts. Check how much time the project command consumed. |
| Interrupted while running cases | Check the [recovery state](server.md#interrupted-jobs). An incomplete run cannot establish a pass, even if an earlier attempt passed all cases. |
| Missing, linked or too large acceptance target | The script must be a regular file at the top of the project, at most 1 MiB. |
| Cannot save acceptance evidence | Check disk space and server write access to `state/checks/results/`. The job cannot close without its passing record. |

For a successful attempt, inspect the `acceptance` object in `state/checks/results/<job>.json`.
It records `version`, `digest`, `runner`, `passed` and `total`. This file holds the latest pass.
Use the job note for a failed attempt.

A recovered pass keeps its original evidence timestamp. Compare the saved version and digests with
the job's pin. A change to the project's default suite affects new jobs. Editing the pinned file
itself prevents verification.

When documenting a pilot, record the version, passed and total counts, attempt and evidence time.
Use the [job ID](../OFFICE-1.0.md#trace-one-job) to connect a failed example to the corrected run.
A first mismatch stops the suite, so any remaining cases are untested.

## Reading acceptance counts

When present, `passed` and `total` in [job history](jobs.md#job-history) summarize the cases for
an attempt. Check the saved evidence for the pinned suite identity. After a restart, match
`check_recovered` and `check_passed` by job and attempt before counting executions.

## Change a suite

At job creation the server pins the version and SHA-256 digests of the JSON bytes
and the loaded `bin/acceptance.py` runner. It verifies them at launch and around
the Check. Create a new file and change the setting for new jobs. Keep old files
until their jobs finish. Editing even whitespace in a pinned file invalidates it.
If the runner changes, restart the office and recreate affected jobs after review.

Project and version names use up to 48 ASCII letters, digits, underscores or
hyphens and start with a letter or digit. Use regular files without symlinks.
A suite is at most 128 KiB with 1–64 cases, at most 32 string arguments per case
and up to 4096 characters per argument or expected output.

The examples cover only the listed inputs. Choose additional cases for the behavior you need to enforce.
