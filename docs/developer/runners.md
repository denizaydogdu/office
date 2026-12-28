# Runners: one contract for whatever runs a job

**Status (2026-12-26):** the failure names, the handover rule, stopping, the external coder's cap, Codex, OpenRouter
and any other provider with a key in OpenCode as an external coder, and the owner's first and second choice are built. A local model and the CEO's continuity are not. Roadmap item
[05](../ROADMAP.md#05--unify-model-execution).

A job is run by one of three runners. `bin/yurutucu.py` `kind(rec)` names the one that owns a job. Reviewers, the
manager and the other one-shot calls answer a question and end; they are not runners and stay outside this contract.

## Today

| | Subscription (`bg`) | API credit (`sdk`) | External coder (`dis`) |
|---|---|---|---|
| Code | `claude_cli.py`, `channel.py` | `api_kredisi.py`, `sdk_kosucu.py` | `dis_kodlayici.py` |
| Shape | one session of the Claude daemon | one process per turn | one process per turn |
| Start confirmed by | the launch line | record + pid | record + pid |
| Resume | same session, may fork | session id | OpenCode session id / Codex thread id |
| Message while busy | waits in the channel | waits in the outbox | waits in the outbox |
| Announcements | delivered | in each turn's contract | at the start only |
| Report | the session runs `office.py report` | the same | last message, read by the wrapper |
| Usage | transcript meter | transcript meter + ledger | tokens, steps, seconds from its events |
| Limit enforced | dollars, calls | dollars, calls, remaining credit | time and tokens, per job |
| `cancel` / `finish` stops it | yes | yes | yes |
| Found when its record is damaged | by session name | by job name | by job name |
| Died without a result | one notice after 10 minutes, stays `running` | `stuck` | `stuck` |
| Permissions | deny rules + guard hook | the same | macOS sandbox + OpenCode rules / Codex's sandbox with the office's profile |
| Isolated project | refused | refused | allowed |

## The contract

`yurutucu.RUNNERS` holds, per runner, its module, its record keys, whether it is `sandboxed` and its `payer`. The two
process runners offer the same operations: `baslat_calisma` (a turn), `durdur`, `kurtar` (applies a finished turn once,
also after a restart), `arac_kullandi`, `devralma_metni`. One post office path (`_run_outbox`, `_run_failed`) serves both.
The subscription's session keeps its channel (`channel.py`): the Claude daemon owns that process, so its start and its
messages stay separate. A session that dies there is told to the CEO once and the job stays `running`: the daemon's list
is weaker evidence than a process the office started itself, and a late report must still count.

`yurutucu.stop` answers `stopped`, `not-running` or `unconfirmed` and needs no readable record: it finds a wrapper by the
state folder and the job name on its command line, and a background session by its name and one of its own ids.
A session of that name whose id is not the job's, or not known, is `unconfirmed` and never stopped. An OpenCode whose
wrapper is gone is stopped too, only while its pid still has the start time the wrapper recorded.

A message that cannot start a run is kept while the job is `stuck` (up to 7 days) and goes with the owner's
`office.py resume` in the same turn.

### Failures

| Failure | Meaning | The office does |
|---|---|---|
| `busy` | a turn is going | keeps the message, tries again |
| `unconfirmed` | it may have started or stopped | nothing more: never a second runner |
| `quota` | the provider's limit | waits for its reset or hands over (below) |
| `auth` | missing or refused login | hands over (below), never retries in a loop |
| `missing` | program, sandbox or folder not there | hands over (below) |
| `refused` | the office's own rule | stops, no handover |
| `closed` | the job takes no more turns | drops the message |
| `limit` | the job's cap | stops, the owner decides |
| `timeout` | the turn took too long | stops, the owner decides |
| `died` | ended without a result | stops as `stuck`, the owner decides |

### Handover

A handover is automatic only when all of these hold; otherwise the job stops and the owner gets a card:

- no turn used a tool, or that cannot be in doubt;
- the new runner's permissions are not wider;
- what is left of the job's cap goes with it, never a fresh one;
- the payer is the same, or the owner already allowed that change (API credit → subscription).

API credit → subscription passes: same rules, same guard, same cap. External coder → Claude leaves the sandbox and changes
the payer, so by default the job stops and the owner is asked (2026-12-22). The owner can allow it once for all with
`external_coder.takeover: "auto"` (2026-12-23), and then only while the external coder is the first choice for that kind of task and has
written nothing; a job it has touched always asks. With isolation or pinned acceptance no answer hands the job over.

Claude → external coder happens only before a job starts: with `role: "second"` and `takeover: "auto"`, a queued job goes
to the external coder when its Claude model and the backup model are both on quota. These wait for Claude instead:
jobs of a tier whose `tier_models` entry is `"claude"`, a workflow's other steps than the code step, jobs with an explicit `--model`, jobs whose brief says `external_coder: false` (record
key `claude_only`, kept on an escalation), jobs paid from the API credit (that credit is not the plan's quota) and jobs
counted in a model or advisor pilot. OpenRouter never takes a job this way: it bills every token.

If the external coder then fails before it used a tool, whatever the error, the job goes back to the queue as the Claude job it was
(`dispatcher.back_to_claude`: the record key `quota_second` holds its earlier model source, payer and runner). It does not
go to the external coder a second time, and for an hour no other job does.

## Two providers, one task

The comparison needs a throwaway project where both may run. An isolated project refuses Claude, so it cannot be used.

- One small Java or Python fix with a Check that fails before it, the same brief, two self-test jobs one after another.
- Same folder state at the start, same deny list for paths, same time limit. The permissions are **comparable, not
  identical**: one side has a sandbox, the other deny rules and a hook. The report says so.
- Recorded: Check result, turns, time, tokens, dollars and payer, files touched.
- Failure cases use fakes, not a real login or a spent quota: `quota`, `auth`, `missing` and `died` for each runner, and
  the test asserts that neither permissions nor the cap grew.
- A real run uses a paid plan or credit, so it needs the owner's yes with an amount.

**Trial, 22 and 23 December 2026.** The same small Python fix, 7 tests, 5 of them failing at the start. Claude ran as an
office job. Codex ran directly (`codex exec`, its own sandbox), not as a job, so this table does not test the office with
Codex.

| | Claude (Opus, high) | Codex (gpt-6.3-astra, medium) |
|---|---|---|
| Check | Passed the first time | Passed the first time |
| Time | 32 s | 34 s |
| Tokens reported | 176,139 | 82,964, of which 69,473 cached input |
| Files changed | `takvim.py` | `takvim.py` |
| 300 random cases, written afterwards | 300 right | 300 right |

One easy task: it shows that both can do it, not which one is better. The token counts are not measured the same way.

**Codex as an external coder, 23 December 2026.** Its ready-made `workspace-write` mode was not enough: the home folder
stayed readable, its own login file included, and the project's acceptance folder and the shared temp folder writable.
The office now writes a permission profile of its own for each run and tests it before the run
([security.md](security.md#codex-as-the-external-coder)). One real job ran through a throwaway office with it, then one
small self-test job through the live office: done in about 30 seconds, its Check passed the first time.

Since 24 December a workflow's code step and parallel parts go to Codex at quota too, and the token cap stops a run while
it works. Known limits: files inside the job's folder can be deleted, as by a Claude session; the profile is a beta
feature of Codex, so it is tested before every run; the token cap relies on Codex's session file, whose format may change
(then it holds between runs only). The hand-over at quota is tested with a fake Codex only.

**OpenRouter as an external coder, 24 December 2026.** Gemini 3.8 Flash did the same calendar task on 24 December through OpenRouter, as an external coder job in a throwaway
office: 7 of 7 tests at the first try, only `takvim.py` changed, 112 seconds, 146 thousand tokens, $0.06 of real money. One
easy task says nothing about which worker is better.

## Local model

OpenCode can talk to a local server, so a local model would be the external coder with `payer: local`, not a fourth
runner. Two things block it today: the sandbox closes every loopback port except OpenCode's own, and the isolation proxy
dials only public addresses on port 443. The change would be one configured loopback port, with outbound access closed.

An offline trial: a small model, one `easy` read-only job, network off, one job at a time; measure time, memory and
heat, and stop there. Installing a model server and downloading a model is a separate decision.

## CEO continuity

Separate from jobs. The CEO already moves between API credit and subscription; both are Claude. Without Claude, the page,
the queue, cards and Checks still work, but nobody reads notices or writes briefs. The smallest useful step is to show
undelivered notices on the page and accept card answers that need no judgement. No automatic switch to another model.

## Next

A local model and the CEO's continuity are the owner's decisions.
