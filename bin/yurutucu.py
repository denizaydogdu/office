"""Who runs a job's work (owner decisions 2026-11-27 and 2026-12-07): one shared answer for every place that branches on
it, so a new executor never scatters checks through the post office. The contract: docs/developer/runners.md.

    kind(rec) -> "dis" | "sdk" | "bg"

- "dis": the external coder (bin/dis_kodlayici.py) owns the job: from its start until a Claude session took it over
  (dis_durum claude). Its runs are opencode processes; no Claude transcript.
- "sdk": the API credit (bin/api_kredisi.py) owns the job's Claude session: started on it (sdk_durum set) and not handed
  to the subscription (abonelige_dondu). Its runs are bin/sdk_kosucu.py processes; the transcript is a normal Claude
  one (metered, limited), but there is no background session to resume through a channel or to stop by its id.
- "bg": a Claude Code background session on the subscription (resumed through bin/channel.py).

RUNNERS says what each can do; handover() is the one rule for moving a job to another runner; stop() stops whatever runs
a job, also when its record cannot be read.
"""
import contextlib
import os
import re
import signal
import time
from collections import namedtuple

import api_kredisi
import claude_cli
import dis_kodlayici
import jobs
import names
import records

DIS, SDK, BG = "dis", "sdk", "bg"
R = names.RECORD_KEYS

# module: the process runner's code (baslat_calisma, durdur, kurtar, arac_kullandi, CALISIYOR, GERI_DONUS, SORULDU);
# None for a session of the Claude daemon. state / fallback: its record keys. sandboxed: its work cannot leave the
# macOS sandbox. payer: who pays.
Runner = namedtuple("Runner", "kind module script state fallback sandboxed payer")
RUNNERS = {
    DIS: Runner(DIS, dis_kodlayici, "dis_kodlayici.py", R.EXTERNAL_STATE, R.EXTERNAL_FALLBACK, True, "external"),
    SDK: Runner(SDK, api_kredisi, "sdk_kosucu.py", R.SDK_STATE, R.API_FALLBACK, False, "credit"),
    BG: Runner(BG, None, "", "", "", False, "subscription"),
}
PAYER_CHANGES = {("credit", "subscription")}  # the ones the owner allowed without being asked (2026-12-07)
AUTO, ASK = "auto", "ask"

STOPPED, NOT_RUNNING, UNCONFIRMED = "stopped", "not-running", "unconfirmed"


def kind(rec):
    rec = rec or {}
    if rec.get(dis_kodlayici.KEY) and rec.get(names.RECORD_KEYS.EXTERNAL_STATE) != dis_kodlayici.CLAUDE:
        return DIS
    if api_kredisi.aktif(rec):
        return SDK
    return BG


def of_job(durum_dir, job_name):
    """kind() of a job's server record ("bg" when it cannot be read)."""
    try:
        return kind(records.load(durum_dir, job_name))
    except (OSError, ValueError):
        return BG


def handover(source, worked, target=BG, chosen=False):
    """AUTO when a job may move from one runner to another without the owner: no turn used a tool, and either the owner
    chose it for all jobs (chosen: "the second choice takes over by itself", bin/workers.py) or the new runner's
    permissions are not wider and the owner allowed the change of payer. Else ASK. What is left of the job's cap always
    goes with it (the record keeps its budget and its spending)."""
    if chosen and not worked:
        return AUTO
    old, new = RUNNERS[source], RUNNERS[target]
    wider = old.sandboxed and not new.sandboxed
    paid = old.payer == new.payer or (old.payer, new.payer) in PAYER_CHANGES
    return AUTO if not worked and not wider and paid else ASK


# --- stopping ---

def processes(durum_dir, job_name):
    """[(pid, runner, run number)] of the live wrappers whose command line names this office's job, whatever its record
    says. None when the process list cannot be read."""
    rows = api_kredisi._ps_rows()
    if rows is None:
        return None
    folders = "|".join(sorted({re.escape(p) for p in (durum_dir, os.path.abspath(durum_dir),
                                                      os.path.realpath(durum_dir))}))
    line = re.compile(rf"/(dis_kodlayici|sdk_kosucu)\.py calistir (?:{folders}) "
                      rf"{re.escape(jobs.stem(job_name))}(?:\.md)? (\d+)$")
    found = []
    for pid, _, command in rows:
        m = line.search(command.strip())
        if m and pid != os.getpid():
            found.append((pid, DIS if m.group(1) == "dis_kodlayici" else SDK, int(m.group(2))))
    return found


def stop_processes(durum_dir, job_name, wait=5):
    """Stops the job's wrappers: SIGTERM to each group (the wrapper ends its child and writes its result), then SIGKILL.
    Never call it under the job lock: the wrapper books its result under it."""
    found = processes(durum_dir, job_name)
    if found is None:
        return UNCONFIRMED
    if not found:  # a wrapper that is gone may have left its opencode running
        left = dis_kodlayici.yetimleri_oldur(durum_dir, job_name)
        return UNCONFIRMED if left is None else STOPPED if left else NOT_RUNNING
    for pid, _, _ in found:
        with contextlib.suppress(OSError):
            os.killpg(pid, signal.SIGTERM)
    deadline = time.monotonic() + wait
    left = found
    while left and time.monotonic() < deadline:
        time.sleep(0.2)
        api_kredisi.reap()
        dis_kodlayici.reap()
        left = processes(durum_dir, job_name)
        if left is None:
            return UNCONFIRMED
    for pid, runner, n in left:
        if runner == DIS:
            dis_kodlayici.cocugu_oldur(durum_dir, job_name, n)  # opencode has a group of its own
        with contextlib.suppress(OSError):
            os.killpg(pid, signal.SIGKILL)
    if left:
        time.sleep(0.3)
        api_kredisi.reap()
        dis_kodlayici.reap()
        left = processes(durum_dir, job_name)
    return STOPPED if left == [] else UNCONFIRMED


def stop_session(cli, session, ids):
    """Stops the job's background session: listed under its name and one of its own ids. A session of that name under
    another id, or of a job whose id is not known (an unconfirmed launch), is never stopped (UNCONFIRMED)."""
    ids = tuple(i for i in ids if isinstance(i, str) and len(i) >= 8)
    if not session:
        return NOT_RUNNING
    try:
        listed = [a for a in cli.agents(fresh=True) if a.get("name") == session and a.get("sessionId")]
    except claude_cli.ClaudeError:
        return UNCONFIRMED
    outcome = NOT_RUNNING
    for agent in listed:
        if not ids or not str(agent["sessionId"]).startswith(ids):
            return UNCONFIRMED
        try:
            cli.stop(agent["sessionId"][:8])
            outcome = STOPPED
        except claude_cli.ClaudeError:
            if agent.get("status") in ("busy", "idle", "waiting"):
                return UNCONFIRMED
    return outcome


def stop(durum_dir, job_name, cli=None, session="", ids=()):
    """Stops whatever runs the job: its wrappers, and with cli its background session. One word for all of it."""
    outcomes = [stop_processes(durum_dir, job_name)]
    if cli is not None:
        outcomes.append(stop_session(cli, session, ids))
    return next((o for o in (UNCONFIRMED, STOPPED) if o in outcomes), NOT_RUNNING)
