# Contributing to Ofis

Thank you for helping. Ofis is small enough to read, but it has many moving parts that trust each other in specific
ways, so please read the developer reference before you change code.

## Read first

- [`docs/DEVELOPER.md`](docs/DEVELOPER.md) — the developer reference: an index of the detailed documents in
  [`docs/developer/`](docs/developer) (jobs, the post office and dispatcher, workflows and the review panel, the
  page, the 3D scene, server internals, security) and a table of what every file is for.
- [`CLAUDE.md`](CLAUDE.md) — the CEO session's rule set. It is loaded on every CEO turn, so it stays short; the full
  behaviour lives in `docs/`.

**Keep the two in step.** A change that alters what the CEO must do (a new notice, a new command, a new rule) updates
`CLAUDE.md` with the short rule **and** the matching section in `docs/developer/` with the full behaviour. A change
that only alters internals updates the reference only. After a `CLAUDE.md` change, a running office picks it up with
`python3 bin/office.py ceo-renew`.

## Tests first

- Every behaviour change ships with at least one test.
- Before you change untested code, add a test that pins down what it does today.
- A bug fix starts with a test that fails because of the bug.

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
- Tests never touch your real `office.json`, vault or `state/`. They use temporary folders and fakes (`test/fakes.py`),
  `OFIS_SAHIP_ADI` for the owner's name and `OFIS_EK_YASAKLAR` to add privacy rules.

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
