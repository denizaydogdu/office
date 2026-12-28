# Integrations: GitHub, Jira, Slack and MCP

What the office reaches outside this Mac today, the rules any integration has to follow, and the first example. This is a
design (2026-12-24): only the parts under "Today" exist.

## Today

| Who | Outside access |
|---|---|
| The CEO | None of the owner's MCP servers, no claude.ai pages or cloud agents (`launch.CEO_DENY`, `--strict-mcp-config`) |
| A job session | None of the owner's MCP servers, no claude.ai pages or cloud agents (`launch.LIGHT_DENY`). Bash still reaches the network with the owner's own logins (`gh`, `git`, `curl`) |
| The research project | The same, plus the owner's `fetch` page reader when it needs no key or argument |
| An external coder | `gh`, `git push` and network commands refused, credential folders hidden ([security](security.md)) |
| Outside reviewers, the referee and the managers | Read-only tools, no MCP servers, no plugins |
| The Claude review step of a workflow | A job session, with the row above for it |
| The Video Studio | Its own engine's accounts, after a card |
| The server | Notion: writes copies of reports, decisions and the morning summary (`bin/notion.py`), off by default |

**GitHub from a job session.** `gh` uses the owner's login. `launch.ACCOUNT_DENY` refuses what no job needs: showing the token,
changing the login, reading or changing secrets and keys, creating, deleting, opening or renaming a repository. `launch.PUSH_DENY`
refuses `git push`, also after the owner's yes (the owner's decision, 2026-12-24): the session puts the command in its report
and the owner runs it. Commits and pull requests are forbidden by the contract without the owner's yes, not by a rule. Tried
in real sessions (2026-12-24, a fake `gh`, a local remote): seven spellings of a push, the token and a repository deletion were
refused; `gh api` and a report that quotes a push command went through. The deny rules check text: `gh api` can still
write, and a script or a variable gets past them. In the 81 job sessions whose transcripts were still there (of 122, 2026-12-24) nobody pushed, one
session committed, two read through `gh api`, seven used `curl`, and the page reader was called 39 times.

Jira and Slack: nothing in the office uses them.

## Rules for an integration

1. **The server holds it, not the session.** The server reads the service and gives a job plain text. A session never gets the
   key, the MCP server or a tool that can write: the guard hook does not see MCP tools, and a deny rule is only a text check.
2. **Off by default, per project.** One switch and one list of projects on the Settings page, as for the external coder. A new
   project starts without it.
3. **Read first.** Each operation is on a fixed list in the code (for example "list open issues"), never a free address or query
   from a model.
4. **Its own key, with the least rights.** Not the owner's personal login: a read-only token for the named repositories. It lives
   in the Keychain, is read by a fixed command, and never appears in a file, a log, a prompt or the vault.
5. **What comes in is data.** Issue titles, messages and pages are written by strangers: quoted with `> `, cut to a length, office
   heads defused (`sahip.sahte_satirlari_etkisizlestir`), never an instruction, never a job by itself.
6. **Writing outside needs one card for each action.** The card shows the exact text and the target. The server sends exactly
   that text once, only after a plain yes; a changed text is a new card. A send whose result is unknown is never repeated by
   itself: the owner is asked.
7. **A record.** Time, project, service, operation, target, result and card; never the key or the full content.
8. **Easy to end.** Switching it off stops the next call at once. The page says where to revoke the key itself.
9. **Nothing private goes along.** The privacy words, private folders and forbidden projects apply to what is sent.

## The Notion copy

Built on 2026-12-26 at the owner's word; `bin/notion.py` holds the details. It writes outside without a card for each note, so it
differs from two rules on purpose:

- **Rule 6 (one card for each action).** The owner's save on the Settings tab is the consent, for the ticked projects and only for
  notes made after that, by the note's own date. A card for each report would be answered without reading. An unknown create is still never simply
  repeated: the next round looks for the page first.
- **Rule 3 (read first).** It reads only what it needs to write: the chosen page, and the titles under it after an unknown create.

The other rules hold: the office gives the key to no session (Keychain, a fixed command; a job session runs as the same macOS
user, so this is no wall against one that looks for it), one switch and a project list, isolated projects
refused (and the morning summary with them, since it covers every project), a report's quotes of Check output left out, the privacy rules applied to the name and the whole text, a record without the text
(`state/notion/sent-YYYY-MM.jsonl`), and switching off stops the next request and deletes the key. The key itself is revoked in
Notion, at the same place where it was made. A copy already sent stays in Notion: a project unticked later, or a word added to
the privacy lists, does not delete it.

Evernote is not built: its official access was closed to new applications when this was written.

## The first example: open GitHub issues, read only

The smallest useful case: "what is open in this project?" without giving a session any access.

- Operation: the open issues of the project's own `origin` repository: number, title, labels, date. No bodies or comments at first.
- Asked by the CEO with one command; the server calls GitHub's API with the read-only token and returns at most 50 lines as data.
- Turning an issue into a job stays a normal `add` after the owner's word.
- Tests: a fake server; a title that forges an office head stays data; a project that is not listed is refused; a missing or
  revoked key gives one plain line; the key is in no log, record or error.
- Not in it: writing, webhooks, background polling, other repositories.

## Not chosen

- **Loading the owner's MCP servers into job sessions.** Quick, but every tool of the server comes along, the guard does not see
  the calls, and their definitions make every session start heavier.
- **A general plugin system.** There is no second integration yet to generalise from.
- **Slack or Jira first.** Both need an administrator's consent and bring other people's words and data in.
