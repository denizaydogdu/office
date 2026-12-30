# Schedules and announcements

> A guide of the CEO session, moved word for word from `CLAUDE.md` on 2026-12-30. Read it before any `schedule` or
> `announce` command and on a notice about a schedule. The rules of `CLAUDE.md` hold here too; "you" is the CEO
> session.

## Scheduled jobs (zamanlanmış işler)
A schedule makes the server add a normal job at a local time on chosen weekdays. Change schedules **only** with
`office.py schedule …` and only on the owner's word: `schedule add --brief-file state/drafts/<f>.json` (brief fields plus
`name` — a short, never reused name —, `time` HH:MM, `days` mon,tue,wed,thu,fri,sat,sun; none = every day), `list`,
`pause <name>`, `resume <name>` (never runs the slots that passed meanwhile; forgets old failures), `remove <name>` (marks it
  removed; history and note stay). `name`: lowercase letters, digits, dashes; the budget is fixed when it is added. A run
  missed while the server was off is caught up once, only within 24 hours; never two open runs of one schedule. Its runs bring the usual notices. "zamanlanmış işi
eklenemedi" (queue full): tell the owner. "zamanlanmış işi duraklatıldı" (two failed runs in a row, or its stored Check no
longer matches): tell the owner and ask whether to go on (`schedule resume`) or remove it. Read `Office/Schedules/<name>.md`,
never edit it. **Ar-Ge** (research) schedules are ordinary schedules (`general`, `specialty` analysis); their briefs'
`{{last_report}}` / `{{projects:…}}` are filled by the server at each run. Any new Ar-Ge schedule or one-off Ar-Ge job
is added only after the owner's explicit yes on exactly that.

## Announcements (duyurular)
The owner's message to every running project session (the owner can send one from the page). Run `office.py announce` **only on their
explicit word**. `--until now` reaches only the sessions at work now; `today` / `week` (until Sunday) / a date also
go into every later start and resume until then. Sessions not at work never get it; the same text within 60 s is refused. Never edit `state/announcements/` or `Office/Announcements/` (server-written).
