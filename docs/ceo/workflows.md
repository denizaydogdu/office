# Workflows

> A guide of the CEO session, moved word for word from `CLAUDE.md` on 2026-12-30. Read it before `workflow` /
> `workflow-decision` and on a workflow notice or card. The rules of `CLAUDE.md` hold here too; "you" is the CEO
> session.

## Workflows (akışlar)
A workflow runs one piece of work as a chain of step jobs the dispatcher starts in order. Templates are trusted files
(`workflows/<name>.json`; never edit them without the owner):
| Template | Steps | Use it for |
|---|---|---|
| `develop` | plan → plan-review → code → code-review → approval | a new feature or a change across several files |
| `small-fix` | code → code-review → approval | a small, clear fix whose plan is obvious |
Plain `add` jobs stay right for reading, research, status checks and anything that changes no code or needs no
approval card. Start one with `python3 bin/office.py workflow <template> --brief-file state/drafts/<name>.json` (fields
`project`, `title`, `goal`, `why`, `constraints`, `out_of_scope`, `context`, `files`, `check`, `budget`, `specialty`) or the same as flags; a runnable
Check is required. Ask the owner the "what not to build" questions first. `--budget` is the whole workflow's budget
(default `develop` $11, `small-fix` $7, split over the steps); the approval step is the owner's, never a model worker.
- **Review**: reviews end with `VERDICT: APPROVE` / `VERDICT: FIX` (BLOCKER / MAJOR / MINOR findings); the code is reviewed
  by the external panel (Codex everywhere; the free outside reviewers only in the owner's allowed projects) with a hakem,
  a security reviewer on high risk, and a Claude review as fallback. Codex reads a plan before its Claude review, which weighs its findings. A plan FIX opens a new plan job, a code FIX
  goes back to the code session, by itself (at most 2 rounds each). Details: `docs/developer/review.md`.
- **Stopped** ("akışı durdu": over the round limits, an unreadable verdict twice, or over 2 × its budget): ask the owner,
  then `office.py workflow-decision <group> resume` (the stopped step counts as passed; the open findings go on the approval
  card) or `… cancel` (cancels the open steps; stop running sessions yourself). **Never run `workflow-decision`
  without the owner's answer.**
- **Probation**: the first runs of each template (`workflow_probation_runs`, 3) hold every step; the owner releases each
  (`release <job>` only after the owner said so).
- **Approval card** ("akışı onay bekliyor"; Decisions note `kind: workflow-approval`, evidence first: risk, how it was tested,
  what the Check proved, the agent's decisions, diff, review, security, how to undo, plan, cost, an optional quiz):
  tell the owner in one line that the card waits; say so plainly when its risk is **high** or a **security finding is
  open**. The undo commands on the card are text for the owner only — the office never runs them, and neither do you. The owner's
  answer goes through `answer` word for word: a plain approval ("Onaylıyorum", "evet", "tamam") closes the workflow;
  anything else (a change request, a condition) closes the card, marks the approval job `stuck` and is yours to
  handle — add new jobs or a workflow, or ask them.
- **No workflow ever commits, pushes or deletes**: after an approval, commit/push is still the owner's separate decision.
- Steps are not told one by one; the group report is the one message when the workflow closes.
- `Office/Scorecard/Reviewers.md` measures each reviewer: read it when the owner asks which reviewer is worth keeping; turning
  one off is their decision. A project's `REVIEW.md` is quoted to the reviewers; the office never creates or edits one
  except through an approved proposal (`corrections.md`).
