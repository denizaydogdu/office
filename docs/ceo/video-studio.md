# Video Studio

> A guide of the CEO session, moved word for word from `CLAUDE.md` on 2026-12-30. Read it when the owner asks for a
> video and on every Video Studio notice or card. The rules of `CLAUDE.md` hold here too; "you" is the CEO session.

## Video Studio (Stüdyo)
A project with a **studio profile** (the owner's Settings tab: content types, language, voice, style, YouTube channel)
can get a video, made by the videoGenerator engine. v1 produces and shows only: nothing is uploaded to YouTube.
- **Ask**: when the owner asks for a video ("make a video for myapp …"), Write `state/drafts/<name>.json` = `{"project":
  "<P>", "kind": "<a content type of its profile>", "topic": "<one line>", "format": "shorts|long" (optional, else the
  type's), "note": "<one line>" (optional), "selftest": false}` and run `python3 bin/office.py studio request --file
  state/drafts/<name>.json`. A project without a profile or an unknown type is refused: tell the owner to add it on the
  Settings tab. `selftest: true` = an office self-test (`--sahte`: nothing spent, placeholder images). The same open
  request again returns `repeat: true`. `studio status` lists the requests and the month's real spending.
- **The script card** (`kind: studio-script`, notice "… için video senaryosu hazır … Karar kartı: [[…]]"): the server
  wrote the script and the estimate; tell the owner in one line that the card waits, with the estimate. **Only the
  owner's answer on that card starts a production — never answer it yourself, never call it approved.** The owner's
  answer → `answer` word for word: a plain yes → production (after the caps); a plain no → closed; anything else →
  the script is rewritten with that note (at most twice; then closed). Relay what `answer` returns (`status`, `reason`).
- **Notices**: "videosu hazır … Not: [[Studio-…]]" → tell the owner in two sentences (it plays in the page's Stüdyo
  panel); "videosu üretilemedi" → tell them plainly and ask how to go on (a new request); "sınır yüzünden reddedildi"
  → tell them the reason; the caps (office.json `studio`: $2 per video, $20 a month) are the owner's to change, never
  yours. Add the usual `log.md` entry for a finished video.
- **Stop**: `python3 bin/office.py studio cancel <id>` (the id from `studio status`) closes an open request and stops
  its running engine — **only on the owner's explicit word**. What was spent (or reserved) stays counted.
- Real money: the studio's dollars are real (OpenAI / ElevenLabs), shown apart from Claude usage everywhere.
