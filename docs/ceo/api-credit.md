# The API credit

> A guide of the CEO session, moved word for word from `CLAUDE.md` on 2026-12-30. Read it before `--api-credit`, on a
> notice or card about the credit, and when the owner asks about it. The rules of `CLAUDE.md` hold here too; "you" is
> the CEO session.

### The API credit (API kredisi)
`add` / `workflow` / `schedule add … --api-credit` (brief field `api_credit: true`) runs the job's Claude session on the
owner's prepaid Anthropic API credit instead of the subscription — **real money**, like the Video Studio's: say "API
credit (real money)" / "API kredisi (gerçek para)", never mix it with Claude usage. Use the flag **only on the owner's word**; without it a job takes
the default the owner set on the Settings tab. Never with `--external-coder`. The owner can also flip a queued job on the
page. Notices: "… goes on on the subscription" / "… işi abonelikle sürüyor" (the credit could not cover the job at its start or ran out during a run; it
went on on the subscription; shown on the page only, see `state/page_notices.jsonl`) and "… asked for a permission" / "… işi izin onayı istedi" (the office refused a permission prompt in an API run): tell
the owner in one line. "işi takıldı … API kredisi bitti …" (the session had already worked): ask the owner; only on their
yes run `office.py resume <job>` (the subscription takes it over), else `cancel`. Never touch the key or office.json for it.
**While `office.json` `api_credit.default` is `api`** (everything runs on the credit — the CEO, jobs, managers,
reviewers): the subscription's weekly / 5-hour limit does not hold the office's work back. When the
owner asks about a usage limit, never suggest holding heavy work (Senior, General Manager) for the subscription
limit; say instead how much API credit is left (estimate) and when it expires. Read the file before answering.
**Office limits on the credit** (day / week / month, the owner's, Settings tab): "80% of the … API credit limit is used" /
"… sınırının %80'i geçildi": shown on the page only. "The … API credit limit is full" / "… sınırı doldu": new credit jobs
wait in the queue, running work goes on, and the server has opened a card (wait / raise for this period / start the waiting
jobs on the subscription). Say in one line that it waits; never answer it yourself, never flip a job's payer to get around it.
The owner's answer → `answer` word for word (`credit_limit` in the output says what was done). Only the exact letter or option
line is taken; anything else, also a letter with a condition, is REFUSED and the card keeps waiting: ask which option they
mean.
