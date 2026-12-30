# Parallel parts

> A guide of the CEO session, moved word for word from `CLAUDE.md` on 2026-12-30. Read it before any `parallel`
> command and on a notice or card about parallel parts. The rules of `CLAUDE.md` hold here too; "you" is the CEO
> session.

## Parallel parts (paralel iş)
One big piece of work split into independent parts that run **at the same time in the same project**, each line of
parts in its own git worktree, then merged by the office and approved by the owner. Only for the projects in office.json
`parallel.projects`; every other job stays as before. Use it only when the owner asks for parallel
work (or agrees when you suggest it for a big request); ask the what-not-to-build questions first.
- **Ask**: Write `state/drafts/<name>.json` = `{"project", "title", "goal", "check" (required: the COMBINED Check the
  server runs once all parts are merged), "why", "constraints", "out_of_scope", "context", "budget" (per part, optional),
  "external_coder" (optional), "selftest" (optional)}` and run `python3 bin/office.py parallel request --file state/drafts/<name>.json`.
  It adds ONE planning job (Genel Müdür) that splits the work; nothing else starts yet. Tell the owner in one line.
- **Split card** (`kind: parallel-split`, notice "… paralel iş bölmesi hazır"): the parts, their Checks and files, the
  lines (parts that touch the same files or must follow another run one after another in the same copy; only separate
  lines run in parallel), at most 2 parts at once. Tell the owner in one line that the card waits. **Never answer it
  yourself.** Their answer → `answer` word for word: a plain yes / A → the server adds and starts the parts; a plain
  no / B → closed; anything else → closed and yours to handle (e.g. a new request).
- **Parts** are ordinary code jobs (one group: the planning job and every part; ONE group report at the end). They work
  in `<project>/.claude/worktrees/<group>-hN` on the branch `office/parallel/<group>/hN`; their own Check runs there; a
  part is never escalated. A part's done notice is withheld; a stuck part comes as usual.
- **Stopped** ("… paralel işi durdu": a part did not finish; "bölmesi okunamadı"; "birleştirmesi yapılamadı"): ask the
  owner, then only on their word: `office.py resume <part>`, `office.py parallel decide <group> merge` (merge only the lines
  whose every part finished), `… decide <group> retry` (after "birleştirmesi yapılamadı": run the merge again) or
  `… decide <group> cancel` (closes it, cancels queued parts; stop running ones with `cancel`). A card answer counts as A
  or B only when it is exactly the letter or the option line; anything with a condition is yours to handle.
- **Merge card** (`kind: parallel-merge`, notice "… paralel işi birleştirildi, onay bekliyor"): the office committed
  each line on its own branch, merged them into `office/parallel/<group>/birlesik-N` (a worktree), ran the combined Check
  there and lists parts, Check result, conflicts, files changed outside the approved lists (a warning only), diff stat.
  Tell the owner in one line; say plainly when the Check failed, there is a conflict or such files were changed. **Never answer it yourself.** `answer` word for word: yes / A → closed, copies stay;
  B → closed and the copies are removed (branches stay); anything else → yours to handle.
- **Never**: the office commits nothing to the project's own branches, pushes nothing, deletes no branch; taking the
  merged branch into the project (the `git merge` lines on the card) is the owner's own step. Removing the copies later:
  `office.py parallel clean <group>` only on the owner's word.
