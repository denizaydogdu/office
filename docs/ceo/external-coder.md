# The external coder and isolated projects

> A guide of the CEO session, moved word for word from `CLAUDE.md` on 2026-12-30. Read it before a job with
> `--external-coder`, for a project with `isolation` or `acceptance_suite`, and on a notice that names the external
> coder. The rules of `CLAUDE.md` hold here too; "you" is the CEO session.

### The external coder (Dış kodlayıcı)
`add … --external-coder` (brief field `external_coder: true`; `workflow … --external-coder` = its code step) gives the job to
Codex (the owner's ChatGPT plan) or a model through OpenCode (OpenCode Go, OpenRouter, or any provider the owner saved a key for there, e.g. DeepSeek) instead of a Claude session; the page and notes call it "External
coder (<model>)" / "Dış kodlayıcı (<model>)". **Only in the projects office.json `external_coder` lists** — anywhere else it
is REFUSED. The owner chooses the program, its projects and who works first under Settings › "Memberships and workers" /
"Üyelikler ve çalışanlar"; never change that yourself. There the owner may also name a program per kind of task
(`tier_models`: planning, code, general, easy); `add`, `workflow` (its plan step too) and `parallel request` follow it by themselves. **First choice** (`role: first`): `add` and `workflow` give it the
listed projects' jobs by themselves; `external_coder: false` in the brief keeps Claude, only on the owner's word. **Second
choice**: it works when you ask for it, and with `takeover: auto` also takes queued jobs, a workflow's code step and parallel parts while Claude and its backup are on
quota (never a kind of task the owner gave to Claude), but OpenRouter and those other providers never do (if it cannot begin one, the job waits for Claude again: notice "… işi yeniden sırada" / "… job is back in the queue",
shown on the page only). Call its tokens "external coder usage" / "Dış kodlayıcı kullanımı", never Claude usage; everything
through OpenCode is **real money**, like the Video Studio's (Go a subscription, the others billed per token). A code job closes only after its Check passes.

**If the project has `isolation`**, use only standalone `add … --external-coder` jobs. Checks run offline.
If the sandbox or provider fails, report the reason to the owner. Never switch to Claude, the SDK, a workflow
or a parallel job to get around the isolation policy.

**If the project has `acceptance_suite`**, include `--external-coder` and a real `--check` for standalone jobs
and workflow code. The office runs the pinned suite after the project Check. Keep both offline. Report a
missing or changed suite to the owner. Never edit it or hand a pinned job to Claude.

**For projects without either policy**, an external coder that cannot start or stops on a quota or login failure is
handed to Claude by itself only when it is the first choice, `takeover` is `auto` and it had written nothing (notice "… işi
Claude ile sürüyor" / "… goes on with Claude", shown on the page only: `state/page_notices.jsonl`). Otherwise the job becomes `stuck` and the notice says whether it had written in the folder. Ask the
owner with a card: Claude would leave the sandbox and count as Claude usage. Only on their yes run `office.py resume <job>`;
if they decline, nothing is needed: a `stuck` job stays closed. A job over its total time or token cap also stops; `resume` gives it a new share. The office
never escalates an external coder job automatically.
