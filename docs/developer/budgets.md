# Office budgets: limits, totals and what is really known

**Status (2026-12-22):** built, live and tried with real credit (`bin/credit_limits.py`, `bin/pricing.py`,
`bin/api_kredisi.py`, `bin/muhasebe.py`). Roadmap item
[06](../ROADMAP.md#06--plan-shared-budgets-and-api-credit-tests).

- Limits: office.json `api_credit.daily_limit_usd`, `weekly_limit_usd`, `monthly_limit_usd`, set on the Settings tab.
  `limits_since` is written when the first one is saved.
- Gate: `dispatcher.start_gate` calls `credit_limits.hold`. Notices and card: the `CreditLimits` thread, every 20 s.
  Its state is `state/api_credit/limits.json`.
- Totals: `credit_limits.totals`, in GET `/api/muhasebe` as `credit`. The last two Console readings are kept in
  `state/api_credit/console.json`.
- Tests: `test/test_credit_limits.py`.

## Before this change

| Money or usage | Recorded in | Limited by |
|---|---|---|
| API credit (real money) | the ledger, one line per run | the remaining credit; the job's own budget |
| Claude subscription (usage) | session transcripts at list price | the plan's own windows, notices at 80 % and 95 % |
| External coder (its own subscription) | tokens on the job's record | time and tokens per job |
| Video Studio (real money) | its own ledger | $2 per video, $20 per month |

There was no daily, weekly or monthly limit for the office. The ledger showed on 2026-12-22 that the CEO
had used more of the credit than all jobs together, and that most of it had gone in the first three days.

Gaps:

1. **The accounting card leaves the CEO out.** `muhasebe.py` counts jobs and the NPC chat. The largest user of the
   credit is on no total there.
2. **A new model can get an old model's price.** `pricing._rates` takes the longest matching prefix, so
   `claude-opus-5-6` is priced as `claude-opus-5` ($5 / $25, cache read $0.50) instead of $4 / $20 / $0.20, and
   `claude-sonnet-5-6` gets a cache read of $0.20 instead of $0.10. It never counts as `unpriced`, so nothing warns.
   The credit sessions checked since 2026-12-15 ran on the 5.5 models, which are priced correctly.
3. **A ledger line does not say how its amount is known.** A measured amount and a reservation booked because nothing
   could be measured look the same.
4. A ledger line has no project or model. The month's most expensive list has three jobs, and there is no weekly one.

## Three kinds of amount

Every amount carries a `basis`, and a total shows the kinds apart:

| Basis | Meaning | Shown as |
|---|---|---|
| `measured` | run cost from the CLI or the transcript at list price | the amount, "estimate" |
| `reserved` | could not be measured; the run's cap was booked | "unknown, at most $X" |
| `console` | the balance the owner read in the Console and entered on the Settings tab | "charged" |

No per-job amount is a confirmed charge: the CLI and the transcript both calculate at list price. The only charge
the office can know is the difference between two Console readings, for the whole account. Old ledger lines have no
basis and are shown as estimates.

## Limits

- **They count real API credit only.** Subscription usage already has the plan's windows, and adding its list-price
  dollars to real money would produce a number that means nothing. The studio and the external coder keep their limits.
- Day, week (from Monday) and month in the office time zone. A run counts on the day it ends.
- **Everything on the credit counts**, including the CEO, managers and reviewers.
- Off until the owner sets an amount; each period can be set alone, on the Settings tab. Counting starts when the limit
  is set, so December's earlier use does not close the month at once.

| Reached | What happens |
|---|---|
| 80 % | one notice per period |
| 100 % | new API credit jobs stay queued with the reason; one card asks the owner |
| the period ends | queued jobs start by themselves |

The card's choices: wait, raise the limit for this period only (by its own amount again), or start the queued jobs on
the subscription. An answer must be exactly the letter or the option line; anything else is refused and the card keeps
waiting. After a raise is used up, or when more credit jobs wait after the
move to the subscription, a new card asks again. After "wait" it does not ask again in that period. Changing a limit on the
Settings tab, or removing it and setting it again, ends a raise.

- **Never a silent move to the subscription.** Today a job the credit cannot cover starts there by itself. An office
  limit is the owner's brake, so it holds the job instead. The existing fallback stays for credit that has run out.
- Running jobs finish within their own budget. Their Checks, reviews and corrections go on.
- The CEO keeps answering, otherwise the owner could not reach the office. Its use can pass the limit and is shown.
- `office.py start` and `resume` are held too; the answer on the card is the only way past.

**The test at start:** booked amounts + what running work holds (the larger of its measured cost and its reservation)
must be below the limit. The new job's own budget is not added: jobs usually use far less, and a $6 budget would block a
$10 day at $4. One job can therefore pass the limit by at most its own budget. The test runs in the same job lock as the
credit reservation, so two jobs cannot both take the last share.

## Totals

- The accounting card gets an API credit block: today, this week and this month against the limits, split into jobs,
  CEO and other calls, with the unknown part apart.
- Breakdown by project and by model. The CEO is its own row, never a project.
- The week's five most expensive jobs, each with its basis. Real money and subscription usage are separate lists.
- New ledger lines carry project, model and basis. Old lines take project and model from the job's record when it has them.

## Reliability tests

Covered before: one booking per run, a run without a result, an unpriced meter booked at its reservation, a live run's
reservation, the resumed session's difference, the credit running out before and after tool use, the end date.

Added, or checked again, with fake runners and no paid call:

| Case | Must hold |
|---|---|
| two jobs, or a job and the CEO, start together on the last share | only one gets it |
| the server stops between the ledger line and removing the reservation | counted once after the restart |
| settling a dead run races with its late result | one line |
| a model newer than the price table | `unpriced`, one warning, never an older model's price |
| quota or credit ends, then `resume` | the new run books only its difference |
| a job moves from the credit to the subscription | only the credit part is in the limits |
| a run passes midnight, the week or the month | counted in one period, not two |
| a half-written ledger line | the others count, and the damage is reported |

The paid trial was a separate step with an amount the owner approved first; see its section below.

## Order of work

1. Prices: add the 5.6 models, and let only an exact id or its dated form match. A newer model becomes `unpriced`.
2. Basis, project and model on ledger lines, with the reliability tests.
3. The totals on the accounting card.
4. The limits, their Settings fields, the 80 % notice and the card.
5. The paid trial.

Steps 1-3 change no decision the office takes. Step 4 can hold jobs, so it comes after the numbers are trusted.

## Owner decisions (2026-12-22)

1. The amounts are the owner's own, set on the Settings tab: well above a normal day, below the first three days.
2. At the limit, new API credit jobs are held and a card asks.
3. The CEO goes on using the credit at the limit.

## Paid trial (2026-12-22)

Two small read-only Haiku jobs in the `arge` project, with the daily limit lowered to $0.28 for a few minutes. It cost
$0.76: about $0.02 for the two jobs and $0.74 for five CEO messages.

| Step | Result |
|---|---|
| first job | ran on the credit, $0.0096, one ledger line with its project and model |
| limit reached | the second job stayed queued with the reason on the page; one card and one notice |
| answer B on the page | the limit went from $0.28 to $0.56 |
| the queued job | still held: the CEO's handling of the answer cost $0.39 and filled the new limit; a new card opened |
| limit set back to its normal amount | the new card closed and the job started by itself and finished |

So a raise can be used up by the CEO's own messages when the limit is close to the price of one message. With a limit of
a few dollars a day this hardly matters.

**The limits see the office only.** The balance in the Console can be well below the office's estimate:
other sessions on the same account, such as Agent SDK sessions in a terminal, use the credit and the office cannot see
them. Correct the balance on the Settings tab from the Console from time to time, and give other uses of the account a
limit in the Console.
