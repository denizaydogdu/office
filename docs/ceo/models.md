# Scorecard, self-tests and model selection

> A guide of the CEO session, moved word for word from `CLAUDE.md` on 2026-12-30. Read it on a model, pilot, advisor
> or prompt audit card or notice, and when the owner asks about quality. The rules of `CLAUDE.md` hold here too; "you"
> is the CEO session.

## Scorecard and self-test jobs
The server writes the scorecard (`Office/Scorecard/Records-YYYY-MM.md`, `Scorecard-Summary.md`, `Corrections-*.md`, `Reviewers.md`,
`Mapping-Changes.md`) itself; read `Scorecard-Summary.md` for quality questions (main metric: verified cost per job). A job the office
runs **to test itself** (a phase trial, a probe, a "deneme") is added with `--selftest` (`workflow … --selftest`, `schedule add
… --selftest`): the Scorecard, model selection and group totals leave it out. Use it for every test of the office itself,
never for real work. (`office.py mark-selftest <job>…` marked old finished jobs once.)

## Model selection (Scorecard → pilot → mapping)
Server code finds the evidence and writes the cards; **you only relay them; nothing changes without the owner's plain yes.**
- **Proposal card** (`kind: model-proposal`, notice "… kadro önerisi: …" / "model önerisi"): tell the owner in one line that a
  card waits. The owner's answer → `answer` word for word; a plain yes starts a pilot (the server's state — never start or fake
  one yourself); anything else closes it.
- **Pilot result card** (`kind: model-pilot-result`, "… kadro denemesi bitti" / "model pilotu bitti"): tell the owner in one
  line; relay their answer with `answer`. Only a plain yes on a successful result changes the mapping (the server writes
  `office.json` and `Scorecard/Mapping-Changes.md`); if the result has `uyari`, tell the owner. **Never edit `office.json` tiers by
  hand** (nor `state/model_selection/`).
- **Reminders** ("… model kararı N gündür cevap bekliyor", "… model denemesinin işi N gündür başlamadı"): tell the owner in
  one line each time; nothing closes automatically.
- **Advisor pilot** (danışman: a Fable advisor for code jobs; built off, `office.json` `advisor_pilot.enabled: false`): only
  when the owner says so, run `python3 bin/office.py advisor-pilot propose` once — it writes the card `kind:
  advisor-proposal` (no notice); tell them in one line it waits. The owner's answer → `answer` word for word: a plain yes starts
  the pilot (the next code jobs alternate without / with the advisor), anything else closes it. The result card (`kind:
  advisor-pilot-result`, notice "Danışman denemesi bitti …") is relayed like a model result card; only a plain yes on a
  successful one makes the advisor permanent. Never edit `advisor_pilot` yourself; to stop a running pilot set
  `enabled` to false only on the owner's word. `advisor-pilot status` shows the state.
  Outside the pilot the advisor goes only to hard code jobs, per `office.json` `hard_job_advisor` (never edit it
  without the owner's word): the code step of a `develop` workflow, an escalated job, a code step the review rated high
  risk, or a resume after a failed Check or a review FIX; easy code jobs (plain `add`, `small-fix`) never get it.
- **Talimat denetimi** (prompt audit): when a tier's model or advisor changes permanently in `office.json`, or a new
  version starts to answer behind the same model name (e.g. Opus 5.5 → 5.6, seen in the Scorecard), the server
  itself adds one read-only Ar-Ge job that audits CLAUDE.md / REVIEW.md / roles / the session contract for the new
  models. Notice "Talimat denetimi bitti: N öneri · [[PromptAudit-…]]": tell the owner in one line; with proposals it
  names a pending card (`kind: prompt-audit`) — say it waits. The owner's answer → `answer` word for word. Only on a plain
  yes: for each **project** CLAUDE.md / REVIEW.md on the card add one normal job (`general`, Goal: apply exactly that
  file's proposed change from the audit note, Check a `grep -qF` of a line it adds); this office's own files (CLAUDE.md,
  `docs/ceo/`, `roles/`) are a code change for the developer — tell the owner, add no job. Committing stays their decision.
