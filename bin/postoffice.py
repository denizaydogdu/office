"""The office server's post office: projects and the CEO never message each other directly.

Inbox (durum/gelen/*.json, written by `ofis.py bildir`), oldest first:
- a report is applied only when its id is one `bildir` writes, its sender (`oturum`) is the session of a job in
  Devam-Edenler and it was sent from that job's working folder (calisma_dizini, or a folder inside it). Anything
  else (unknown sender, finished job, foreign folder, malformed file, a job note found in two folders, a Kararlar
  name taken by another message) is moved to durum/gelen/reddedilen/ and logged — nothing else happens,
- bitti / tikandi: the text is appended to the job's Sonuç and the job gets that status (moves to Bitenler),
- soru: a pending Kararlar note is written (durum: bekliyor, kaynak_oturum, is) and the job becomes karar-bekliyor;
  with ofis.json mudur_karari on, a technical question goes to its manager first (bin/mudur.py yonlendir + the
  MudurWorker thread): its notice is then the worker's (the manager's answer, or "soruyor" when it falls back),
- then ONE notice ("[Ofis · sistem]" + a Turkish line + the project's text quoted with "> ") is queued for the CEO
  under the key gelen-<message id>, and only then the inbox file is deleted.
Project text written into the vault (Sonuç, ## Soru) is quoted with "> " on every line, so it can never open a
section of its own (e.g. a fake "## Cevap (Deniz)").
A transient error (anything that is not a rejection) keeps the file and holds back only the later files of the same
sender in that tick (their order matters); other senders go on. After MAX_ATTEMPTS failed ticks the file is
rejected, so one bad file can never block the inbox for good.
Idempotency: the message id is recorded in the job note (islenen_mesajlar) in the same atomic write as the change,
the Kararlar note name is derived from the message id, and the CEO channel queues a key at most once (also after
delivery, via its sent log). A crash at any step therefore never applies or notifies twice; the retry finishes it.

Outbox (durum/giden/*.json, written by `ofis.py cevapla`, name order = answer order): an answer is delivered only
while its job is running (ACTIVE_STATUSES); an answer for a finished or cancelled job goes to giden/reddedilen and
the session's queued answers are dropped, so a stopped job is never restarted. Each text goes to its session through
a project channel (stop+resume / queue, never a new session; cwd = the job's calisma_dizini) and every resume carries
the job's model, effort, permission mode, deny rules and report contract (launch.resume_flags). The session is found
by name + cwd in `claude agents --json` or by the job's kisa_id among the transcripts of that folder. The outbox file
is kept until the channel reports the message delivered; after MAX_ATTEMPTS failed attempts it goes to
giden/reddedilen. Errors are shown in status() and on the page.
Silent jobs: a `calisiyor` job whose session has been idle (or gone) for SILENT_SECONDS without a report is listed
in status()["silent"] (shown on the page as "sessiz"); checked at most every SILENT_CHECK_SECONDS, and only while
such a job exists.
Server record (phase 2 review): the session name, working folder, short id, tier, session options, limits and
recorded spending of a job are read from its server record durum/isler/<job>.json (bin/records.py), never from the
vault note, which is display only: inbox origin checks, outbox resumes, metering and limits all use
records.trusted(job). An active job from before the records gets one from its note, once (logged).
Kontrol (phase 2): a `bitti` report for a job whose trusted Kontrol exists (durum/kontroller, see bin/kontrol.py)
sets the job `kontrolde` instead of `bitti` and sends no notice yet; the KontrolWorker (its own thread) runs the
command and finishes the job. check_active() hands every `kontrolde` job to the worker, so a restart can reconcile the saved attempt.
A `kod` job whose trusted Kontrol is missing is never closed on the project's word: it becomes `tikandi`
("Güvenilir kontrol kaydı bulunamadı; iş kanıtsız kapatılmadı.") and the CEO is told.
Budget and call limit (phase 2): check_active() (every ACTIVE_CHECK_SECONDS) reads each active job's own session
transcript incrementally (bin/budget.py), records harcanan_usd / cagri on the note and the record when they changed
meaningfully, and stops a `calisiyor` / `baslatiliyor` / `kontrolde` job whose list-price cost is over butce_usd or
whose model calls are over max_cagri: under the job lock the job and its record are read again and the limit is
checked again (a budget raised meanwhile wins), then `claude stop` (only the job's own session id), the job becomes
`tikandi` with a Sonuç line, and the CEO gets one notice keyed by the job and the limit (a raised limit that is
exceeded again asks again). A failed stop of a busy/idle entry, or a session of the job's name listed under another
session id, leaves the job running with last_error set; it is retried on the next check. When the stop failed (a
leftover entry) or matched no listed session, the job's newest transcript decides (a fork runs under an id `claude
agents` does not list): written in the last WRITING_SECONDS, or an open turn written within channel.STALE_TURN_SECONDS,
means still running — the job stays as it is and is checked again. Only a stopped or clearly idle session is marked
`tikandi`; the Sonuç and the notice say what happened ("Oturum durduruldu." only after a successful stop; "Oturum
durdurulamadı, tekrar denenecek" — and the stop is retried at every check while the job stays that tikandi —, or
"Oturum çalışmıyordu"). A kontrol running meanwhile is discarded by
its attempt gate. A job whose launch was unconfirmed (kisa_id "-") gets its short id from `claude agents` (name +
working folder) on the record and the note, so it is metered too. The Sonuç of a job stopped over its limit keeps what
its session wrote last (_partial_output), and a job that reaches budget.warn_ratio of a limit first gets one "report
now" flag its session's PostToolUse hook hands over mid-turn (_warn_near_limit, bin/sinir_kancasi.py).
Scorecard (phase 2): process_karne() writes the karne row of every job marked `karne: bekliyor` (bin/karne.py), right
after a job finished in this process and otherwise every KARNE_CHECK_SECONDS (jobs finished by ofis.py bitir/iptal).
The final harcanan_usd / cagri go to the note and the record before the row. After `ofis.py devam` the job's row is
replaced in place at its next final status. Only cheap file checks run when there is nothing to do; no model is
ever called.
Workflows (phase 4, bin/akis.py): every `bitti` report of a workflow step is also kept in durum/kontroller/raporlar
(the trusted text the workflow engine stores as the step's output and reads the verdict from); the CEO notice of a
finished step says the workflow goes on by itself. dispatch() runs the workflow engine (akis.Engine.advance) before
and after the dispatcher pass; check_active() hands every `incelemede` Codex review to the CodexWorker (its own thread,
like the Kontrol worker), so a restart re-runs it.
Announcements (bin/duyuru.py): an outbox file with a `duyuru` id is one of the owner's announcements for one session; it is
delivered like an answer, and its outcome (iletildi, or iletilemedi when the job is no longer running or the file is
given up) is recorded per session on the trusted record durum/duyurular/<id>.json and in its vault note. Once no
session waits, process_duyurular() sends the CEO one notice ("N oturuma iletildi"). Every resume carries the
unexpired announcements in the contract (launch.resume_flags with durum_dir).
"""
import contextlib
import json
import os
import sys
import time
from datetime import datetime, timedelta

import akis
import api_kredisi
import ayarlar
import arge
import ariza
import bozuk
import budget
import channel
import claude_cli
import danisman
import dis_kodlayici
import duyuru
import dispatcher
import job_history
import jobs
import karne
import kontrol
import olaylar
import launch
import model_secimi
import model_durum
import mudur
import names
import ofis
import paralel
import rapor
import records
import sahip
import sahipsiz
import sinir_kancasi
import surtunme
import dil  # noqa: E402 — the CEO notices follow ofis.json `dil` (default Turkish)
import transcript
import workers
import yurutucu
import zamanla

MESSAGE_FILE_MAX = 64 * 1024
MAX_PER_TICK = 20
HANDOVER_WAIT_S = 7 * 86400  # a message waits this long for the owner's word on a handover
MAX_NOTICE_TEXT = 1500
REJECTED_SHOWN_S = 7 * 24 * 3600  # how long a rejected file keeps the page's warning; the file itself stays
MAX_ATTEMPTS = 20  # failed ticks before an inbox or outbox file is given up (moved to reddedilen)
SILENT_SECONDS = 120
GONE_SECONDS = 600  # a running job's session with no live process this long: the CEO is told once
SILENT_CHECK_SECONDS = 15
ACTIVE_CHECK_SECONDS = 10
ORPHAN_CHECK_SECONDS = 300  # orphan office sessions (bin/sahipsiz.py): notice only, never a stop
KARNE_CHECK_SECONDS = 30
DISPATCH_SECONDS = 5
FIRST_MINUTE_SECONDS = 120  # a started job with no tool use and no text after this long gets one CEO notice
WRITING_SECONDS = 30  # a transcript written this recently belongs to a session that may still run (limit stop)
# a session that may be spending (kontrolde: it may still run after its bitti; the kontrol result is then discarded);
# karar-bekliyor / incelemede wait for the owner
LIMITED_STATUSES = (names.STATUS.RUNNING, names.STATUS.STARTING, names.STATUS.CHECKING)
NO_TRUSTED_KONTROL = dil.N_("Güvenilir kontrol kaydı bulunamadı; iş kanıtsız kapatılmadı.")  # dil.t(…, cfg)
REPORT_TYPES = tuple(names.REPORT_KINDS)  # write forms; an inbox message's `tur` is read in any spelling (_validate)
SYSTEM_PREFIX = transcript.SYSTEM_PREFIX
QUOTA_RESUME_MARGIN = timedelta(minutes=2)  # after the usage limit's reset time
QUOTA_RESUME_MAX = 2  # automatic resumes per job; then the CEO asks the owner
QUOTA_RESUME_TEXT = "Kota döndü, kaldığın yerden devam et."
# The early "report now" warning (2026-11-25): once a job at work (WARN_STATUSES) has used budget.warn_ratio of its
# budget or call limit, a flag file durum/sinir_uyarisi/<session>.json is written; the session's PostToolUse hook
# (bin/sinir_kancasi.py, configured by launch.bg_settings) hands it to the model after its next tool call, mid-turn.
# Keyed on the record (records.add_notice): once per job and limit pair, also across restarts.
WARN_HEAD = names.PREFIXES.LIMIT_WARNING
WARN_STATUSES = (names.STATUS.RUNNING, names.STATUS.STARTING)
F = names.FM_KEYS
R = names.RECORD_KEYS
# commands named in notices and job notes (the CEO types them): built from names, unchanged text under "tr"
_RESUME_CMD = f"{names.CMD_FILE} {names.COMMANDS.RESUME}"
_BUDGET_CMD = f"{names.CMD_FILE} {names.COMMANDS.BUDGET}"
MAX_PARTIAL = 1500  # characters of the session's last words kept in the Sonuç of a job stopped over its limit


STOP_DONE, STOP_FAILED, STOP_NOT_RUNNING = "durduruldu", "durdurulamadi", "calismiyordu"
STOP_TEXT = {STOP_DONE: "Oturum durduruldu.",
             STOP_FAILED: "Oturum durdurulamadı, tekrar denenecek (claude stop hata verdi; oturum boşta görünüyor).",
             STOP_NOT_RUNNING: "Oturum çalışmıyordu (claude agents listesinde yok); durdurulacak bir şey yoktu."}


def _stop_notice_text(outcome, cfg=None):
    """STOP_TEXT in the display language (the CEO notice and the job note)."""
    if outcome == STOP_DONE:
        return dil.t("Oturum durduruldu.", cfg)
    if outcome == STOP_FAILED:
        return dil.t("Oturum durdurulamadı, tekrar denenecek (claude stop hata verdi; oturum boşta görünüyor).", cfg)
    return dil.t("Oturum çalışmıyordu (claude agents listesinde yok); durdurulacak bir şey yoktu.", cfg)


class _Reject(Exception):
    pass


class _Late(_Reject):
    """A report of an attempt that is over: kept in the inbox's late folder and logged, never told or shown."""


class _Wait(Exception):
    """A report whose attempt is not decided yet: it stays in the inbox, uncounted."""


# the outbox messages that send a job back to work in its session (ofis.py devam and the quota resume, a failed
# Kontrol, a code review's findings): each one starts a new attempt
REOPEN_PREFIXES = ("devam-", "kontrol-", "inceleme-")


def _reopens(path):
    return os.path.basename(path).partition("-")[2].startswith(REOPEN_PREFIXES)


def _owner_resumes(path):
    """`office.py resume`: only the owner's word writes it."""
    return os.path.basename(path).partition("-")[2].startswith("devam-")


def _written_at(name):
    """The time_ns that an inbox id, an outbox file name or attempt_since starts with, or 0."""
    head = os.path.basename(name).split("-", 1)[0]
    return int(head) if head.isdigit() else 0


def _quote(text, limit=None):
    """Every line prefixed with "> " (optionally cut to `limit` characters first)."""
    text = text.strip()
    if limit and len(text) > limit:
        text = text[:limit].rstrip() + " …"
    return "\n".join("> " + line for line in text.splitlines())


def _message_files(folder):
    try:
        entries = sorted(os.scandir(folder), key=lambda e: e.name)
    except OSError:
        return []
    return [e.path for e in entries
            if e.name.endswith(".json") and not e.name.startswith(".") and e.is_file(follow_symlinks=False)]


def _message_files_all(folders):
    """_message_files of every spelling of a folder (durum/gelen, durum/inbox), merged in name order."""
    out = []
    for folder in folders:
        out += _message_files(folder)
    return sorted(out, key=os.path.basename)


def _spelled(durum_dir, value):
    """durum/<value> in every spelling (names.STATE_DIRS), the write form first."""
    return [os.path.join(durum_dir, d) for d in names.dirs(value, "state_dirs")]


def _read_message(path):
    with open(path, "rb") as f:
        raw = f.read(MESSAGE_FILE_MAX + 1)
    if len(raw) > MESSAGE_FILE_MAX:
        raise _Reject("file too large")
    try:
        msg = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise _Reject("not valid JSON") from None
    if not isinstance(msg, dict):
        raise _Reject("not a JSON object")
    return msg


def _sender(path):
    """The `oturum` of an inbox file, or None when it cannot be read (then nothing after it may overtake it)."""
    try:
        msg = _read_message(path)
    except _Reject:
        return ""  # malformed: it is rejected, nobody waits for it
    except Exception:
        return None
    session = msg.get("oturum")
    return session if isinstance(session, str) else ""


def _inside(path, root):
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _recent(paths, now):
    """How many of the rejected files were moved there in the last REJECTED_SHOWN_S: a rename sets the change time, the
    modification time is still the message's own."""
    n = 0
    for path in paths:
        try:
            n += now - os.lstat(path).st_ctime < REJECTED_SHOWN_S
        except OSError:
            pass  # taken away meanwhile
    return n


def _move_unique(path, folder):
    os.makedirs(folder, exist_ok=True)
    base = os.path.basename(path)
    target, n = os.path.join(folder, base), 2
    while os.path.lexists(target):
        target = os.path.join(folder, f"{base[:-5]}-{n}.json")
        n += 1
    os.replace(path, target)
    return target


class PostOffice:
    def __init__(self, cfg, cli, ceo, durum_dir, projects_dir, now=datetime.now, channel_kwargs=None, log=None,
                 clock=time.monotonic, wallclock=time.time, config_path=None):
        self.cfg = cfg
        self.cli = cli
        self.ceo = ceo
        self.vault = os.path.expanduser(cfg[names.CONFIG.VAULT_FOLDER])
        self.durum_dir = durum_dir
        self.projects_dir = projects_dir
        self.now = now
        self.clock = clock
        self.wallclock = wallclock  # compared with transcript mtimes (the limit stop)
        self._pending_stops = {}  # job name -> (session ids, devam_sayisi): a stop that failed for an idle session
        self.channel_kwargs = channel_kwargs or {}
        self.log_file = log or sys.stderr
        # written in the write form; read in every spelling (process_inbox / process_outbox)
        self.inbox_dir = os.path.join(durum_dir, names.STATE_DIRS.INBOX)
        self.rejected_dir = os.path.join(self.inbox_dir, "reddedilen")
        self.late_dir = os.path.join(self.inbox_dir, "late")
        self._before_send = {}  # message key: the job's attempt_since before the last try to send it
        self.outbox_dir = os.path.join(durum_dir, names.STATE_DIRS.OUTBOX)
        self.outbox_rejected_dir = os.path.join(self.outbox_dir, "reddedilen")
        self.channels = {c.name: c for c in channel.load_project_channels(cli, durum_dir, projects_dir,
                                                                           **self.channel_kwargs)}
        for ch in self.channels.values():
            ch.log = self.log  # an unrecognised launch's output reaches the log (and the server's error record)
        if getattr(ceo, "log", None) is None:
            ceo.log = self.log
        self.errors = {}  # session name -> outbox error
        self.last_error = None  # an error of the latest tick (reset at the start of each tick)
        self.attempts = {}  # inbox file name -> failed ticks
        self.out_attempts = {}  # outbox file name -> failed attempts
        self.silent = {}  # job name -> {is, oturum, proje, seconds}
        self._idle_since = {}  # job name -> clock() when its session was first seen idle/gone
        self._gone_since = {}  # job name -> ((session, attempt), clock() when it was first seen gone)
        self._waiting_since = {}  # job name -> (clock(), wall stamp) when its session was first seen "waiting"
        self._silent_checked_at = None
        self.orphans = sahipsiz.Sahipsiz(cfg, durum_dir, ceo, now=now, log=self.log)
        self._orphans_checked_at = None
        self.meter = budget.UsageMeter(projects_dir)  # used by this thread only
        self.kontrol = kontrol.KontrolWorker(cfg, ceo, durum_dir, now=now, log=self.log_file,
                                             on_finish=self._karne_soon)
        self._active_checked_at = None
        self._karne_checked_at = None
        self._karne_due = True
        self.dispatcher = dispatcher.Dispatcher(cfg, durum_dir, ceo, start=self._start_job, now=now, log=self.log_file)
        self.schedules = zamanla.Scheduler(cfg, durum_dir, ceo, add=self._add_job, now=now, log=self.log_file)
        self._dispatched_at = None
        self.akis = akis.Engine(cfg, durum_dir, ceo, now=now, log=self.log_file)
        # parallel parts in worktrees (bin/paralel.py): the merge worker runs in its own thread, the engine here
        self.birlestirici = paralel.Birlestirici(cfg, durum_dir, ceo, now=now, log=self.log_file)
        self.paralel = paralel.Engine(cfg, durum_dir, ceo, now=now, log=self.log_file, worker=self.birlestirici)
        # the review panel (bin/denetci.py); its hakem runs `claude -p` with the office's claude binary
        self.codex = akis.DenetciHeyeti(cfg, durum_dir, now=now, log=self.log_file, on_finish=self._karne_soon,
                                        claude_bin=getattr(cli, "claude_bin", None))
        # step 4 (bin/mudur.py): a technical question goes to its manager first; one `claude -p` call in its own thread
        self.mudur = mudur.MudurWorker(cfg, durum_dir, ceo, now=now, log=self.log_file,
                                       claude_bin=getattr(cli, "claude_bin", None))
        self.reports = rapor.Reporter(cfg, durum_dir, ceo, now=now, log=self.log)
        # phase 8: model proposals and pilot results after the Karne rows; the per-project tier overrides that
        # `ofis.py cevapla` writes into ofis.json are taken into this cfg (config_path: the file the server loaded)
        self.models = model_secimi.Advisor(cfg, durum_dir, ceo, now=now, log=self.log)
        # the advisor pilot (bin/danisman.py): its result card once every pilot job is settled
        self.danisman = danisman.Pilot(cfg, durum_dir, ceo, now=now, log=self.log)
        self.config_path = config_path
        self._duyuru_done = set()  # announcement ids whose CEO notice went out (not read again)
        # the live settings (bin/ayarlar.py): projects added, changed or removed in ofis.json (the Ayarlar page, a
        # hand edit, `ofis.py cevapla`'s tier overrides) reach this shared cfg without a restart
        self.ayarlar = ayarlar.Yenileyici(cfg, config_path, durum_dir, log=self.log)
        self.ayarlar.yenile()

    def log(self, text):
        try:
            self.log_file.write(f"ofis post office: {text}\n")
            self.log_file.flush()
        except (OSError, ValueError):
            pass

    def _trusted(self, job):
        """The job with its server record's session, folder, limits and spending (records.trusted)."""
        return records.trusted(self.durum_dir, job, self.log)

    def _record(self, job_name, fields):
        """Sets fields on an existing server record (a job without one is left alone)."""
        try:
            records.update(self.durum_dir, job_name, fields, create=False)
        except FileNotFoundError:
            pass

    # --- inbox ---

    def _attempt(self, job_name):
        """(time_ns, message id) of the job's newest attempt: when it began and the reopen message that began it ("" for
        a new run or a takeover). (0, "") for a job never sent back to work."""
        value = str(records.server_value(self.durum_dir, job_name, R.ATTEMPT_SINCE) or "")
        return _written_at(value), value.partition("-")[2]

    def _check_attempt(self, job, msg):
        """A report counts only for the attempt that wrote it. Raises _Late for one written before the newest attempt
        began, and _Wait while a message that sends the job back to work is undelivered: once it is delivered the
        report is late, and if it is given up the report counts."""
        since, began_by = self._attempt(job.name)
        ch = self.channels.get(msg["oturum"])
        for path in _message_files_all(_spelled(self.durum_dir, names.STATE_DIRS.OUTBOX)):
            if not _reopens(path):
                continue
            try:
                waiting = _read_message(path)
            except (_Reject, OSError):
                continue
            if waiting.get("is") != job.name:
                continue
            if waiting.get("id") != began_by and _written_at(path) <= since:
                continue  # a newer run or a takeover already began
            if waiting.get("id") == began_by:
                # sent, or the server stopped while sending it (a try that failed for certain takes its mark back):
                # a report written since then can be the new attempt's and counts
                if (ch is not None and ch.was_sent(f"giden-{began_by}")) or _written_at(msg["id"]) >= since:
                    continue
            raise _Wait(job.name)
        if _written_at(msg["id"]) < since:
            if ch is not None and f"giden-{began_by}" in ch.unconfirmed_keys:
                # the message may never have arrived: the page's warning says a report was not taken
                raise _Reject(f"{job.name} was sent back to work after it was written, but that delivery is unconfirmed")
            raise _Late(f"{job.name} was sent back to work after it was written")

    def _sending(self, job_name, key):
        """The channel is about to send `key`: a reopen message begins the job's next attempt now. Before the send, as
        the resumed session may report before the send is confirmed."""
        msg_id = key[len("giden-"):] if isinstance(key, str) and key.startswith("giden-") else ""
        if msg_id.startswith(REOPEN_PREFIXES):
            self._before_send[key] = str(records.server_value(self.durum_dir, job_name, R.ATTEMPT_SINCE) or "")
            records.update(self.durum_dir, job_name, {R.ATTEMPT_SINCE: f"{time.time_ns():019d}-{msg_id}"}, create=False)

    def _not_sent(self, job_name, key):
        """The try `_sending` announced sent nothing: the job is still in its earlier attempt."""
        before = self._before_send.pop(key, None)
        if before is not None:
            records.update(self.durum_dir, job_name, {R.ATTEMPT_SINCE: before}, create=False)

    def _reopening_given_up(self, path):
        """A reopen message that is never delivered began no attempt: the reports it held back count."""
        try:
            msg = _read_message(path)
            name, msg_id = msg.get("is"), msg.get("id")
            if isinstance(name, str) and msg_id and self._attempt(jobs.check_name(name))[1] == msg_id:
                records.update(self.durum_dir, name, {R.ATTEMPT_SINCE: ""}, create=False)
        except (_Reject, OSError, ValueError, jobs.JobError) as e:
            self.log(f"attempt of {os.path.basename(path)} not cleared: {type(e).__name__}")

    def _reject(self, path, reason, late=False):
        if late:
            _move_unique(path, self.late_dir)
            self.log(f"late report ignored: {reason}")
            return
        _move_unique(path, self.rejected_dir)
        self.log(f"rejected {os.path.basename(path)}: {reason}")

    @staticmethod
    def _validate(msg, path):
        msg_id = msg.get("id")
        if not isinstance(msg_id, str) or not ofis.MESSAGE_ID.fullmatch(msg_id) or \
                os.path.basename(path) != f"{msg_id}.json":
            raise _Reject("invalid id (or it does not match the file name)")
        if not isinstance(msg.get("oturum"), str) or not channel.SESSION_NAME.fullmatch(msg["oturum"]):
            raise _Reject("invalid session name")
        if isinstance(msg.get("tur"), str):
            msg["tur"] = names.canon("report_kinds", msg["tur"])  # any spelling ("bitti", "done", …) -> the write form
        if msg.get("tur") not in REPORT_TYPES:
            raise _Reject("invalid type")
        text = msg.get("metin")
        if not isinstance(text, str) or not text.strip() or len(text) > ofis.MAX_REPORT:
            raise _Reject("invalid text")
        where = msg.get("cwd_gercek")
        if not isinstance(where, str) or not os.path.isabs(where):
            raise _Reject("no working folder recorded (not sent with `ofis.py bildir`)")

    @staticmethod
    def _check_origin(job, msg):
        """The report must come from the job's own working folder (or a folder inside it)."""
        root = job.meta.get(names.FM_KEYS.WORKDIR) or ""
        if not os.path.isabs(root):
            raise _Reject(f"job {job.name} has no calisma_dizini")
        if not _inside(msg["cwd_gercek"], root):
            raise _Reject(f"sent from {msg['cwd_gercek']}, outside the job's working folder {root}")

    def _asked_at(self, msg_id):
        try:
            return datetime.fromtimestamp(int(msg_id.split("-")[0]) / 1e9)
        except (ValueError, OverflowError, OSError):
            return self.now()

    def _write_question(self, job, msg):
        """The pending Kararlar note for a `soru`; its name comes from the message id (idempotent)."""
        project = job.meta.get(names.FM_KEYS.PROJECT, "")
        asked = self._asked_at(msg["id"])
        name = f"{asked:%Y-%m-%d}-{project}{names.NOTE_PARTS.QUESTION}{msg['id'][-8:]}.md"
        folder = os.path.join(self.vault, names.VAULT_DIRS.DECISIONS)
        path = os.path.join(folder, name)
        if os.path.lexists(path):
            with open(path, encoding="utf-8") as f:
                _, meta, _ = jobs.parse(f.read(64 * 1024))
            if meta.get(names.FM_KEYS.MESSAGE) != msg["id"]:
                raise _Reject(f"{names.VAULT_DIRS.DECISIONS}/{name} exists for another message")
            return name
        text = msg["metin"].strip()
        title = " ".join(text.splitlines()[0].split())[:80]
        lines = [f"{F.TAGS}: [{names.TAGS.OFFICE}, {names.TAGS.DECISION}, {project}]"]
        for key, value in ((F.PROJECT, project), (F.STATUS, names.CARD_STATUS.PENDING),
                           (F.ASKED, f"{asked:%Y-%m-%dT%H:%M:%S}"), (F.SOURCE_SESSION, msg["oturum"]),
                           (F.JOB, job.name), (F.MESSAGE, msg["id"])):
            jobs._set_line(lines, key, value)
        body = (f"# {project} — {title}\n\n## {names.HEADINGS.QUESTION}\n{_quote(text)}\n\n"
                f"## {names.HEADINGS.RELATED_PAGES}\n- [[{jobs.stem(job.name)}]]\n- [[{names.VAULT_FOLDER}/README]]\n")
        os.makedirs(folder, exist_ok=True)
        with open(path, "x", encoding="utf-8") as f:
            f.write(jobs.render(lines, body))
        return name

    def _step_head(self, job):
        """"<project> akış adımı bitti (2/5 · plan-inceleme)" for a workflow step (server record), else None."""
        grup = records.server_value(self.durum_dir, job.name, names.RECORD_KEYS.WORKFLOW)
        state = akis.load_state(self.durum_dir, grup) if grup else None
        if state is None:
            return None
        kind = records.server_value(self.durum_dir, job.name, names.RECORD_KEYS.STEP_KIND)
        step = records.server_value(self.durum_dir, job.name, names.RECORD_KEYS.STEP)
        return dil.t("{proje} akış adımı bitti ({adim}/{toplam} · {turu})", self.cfg,
                     proje=job.meta.get(names.FM_KEYS.PROJECT, ""), adim=step, toplam=len(state["adimlar"]), turu=kind)

    def _notice(self, job, msg, decision):
        project = job.meta.get(names.FM_KEYS.PROJECT, "")
        title = job.meta.get(names.FM_KEYS.TITLE) or jobs.stem(job.name)
        what = f"{title} ({jobs.stem(job.name)})"
        v = dict(proje=project, what=what, sahip=sahip.ad(), sahip_e=sahip.e(), sahip_in=sahip.in_(),
                 nok=dil.t("Güvenilir kontrol kaydı bulunamadı; iş kanıtsız kapatılmadı.", self.cfg))
        step_head = self._step_head(job) if msg["tur"] == names.REPORT_KINDS.DONE and job.meta.get(names.FM_KEYS.STATUS) == names.STATUS.DONE else None
        if step_head:
            head = dil.t("{step_head}: {what}. Akış kendiliğinden ilerler (sonraki adım, inceleme kararı ya da en "
                         "sonda {sahip_in} onay kartı); {sahip_e} ayrıca bildirmen gerekmez. Rapor:",
                         None, step_head=step_head, **v)
        elif msg["tur"] == names.REPORT_KINDS.DONE and job.meta.get(names.FM_KEYS.STATUS) == names.STATUS.STUCK:
            head = dil.t("{proje} işi takıldı: {what}. {nok} {sahip_e} bildir. Projenin raporu:", self.cfg, **v)
        elif msg["tur"] == names.REPORT_KINDS.DONE:
            head = dil.t("{proje} işi bitti: {what}. Kontrol yok (yalnız projenin kendi raporu). Özet:", self.cfg, **v)
        elif msg["tur"] == names.REPORT_KINDS.STUCK:
            head = dil.t("{proje} işi takıldı: {what}. Neden:", self.cfg, **v)
        else:
            return mudur.soru_bildirimi(project, decision, what, msg["metin"])
        return f"{SYSTEM_PREFIX}{head}\n{_quote(msg['metin'], MAX_NOTICE_TEXT)}"

    def _has_kontrol(self, job):
        if kontrol.load(self.durum_dir, job.name) is not None:
            return True
        import acceptance
        rec = records.load(self.durum_dir, job.name) or {}
        return bool(rec.get(names.RECORD_KEYS.ACCEPTANCE_PIN) or
                    acceptance.required(self.cfg, job.meta.get(F.PROJECT), rec))

    def _needs_proof(self, job):
        """A kod job, or one the server record says was added with a Check, never closes without its Kontrol."""
        return job.meta.get(names.FM_KEYS.TIER) == launch.KOD_TIER or \
            bool(records.server_value(self.durum_dir, job.name, names.RECORD_KEYS.CHECK_DIGEST))

    def _apply(self, job, msg):
        """Applies a report to its job once. Returns (job, decision note name or None).
        Holds the job lock throughout, so `ofis.py cevapla` sees a question and its status change together."""
        with jobs.locked(self.vault):
            # re-read the job under the lock: a Kontrol may have finished it since the caller loaded it
            job = self._trusted(jobs.settle(self.vault, job.name))  # the server record's fields, never the note's
            decision = None
            if not jobs.has_message(job, msg["id"]) and job.meta.get(F.STATUS) in jobs.ACTIVE_STATUSES:
                self._check_attempt(job, msg)
            if msg["tur"] == names.REPORT_KINDS.QUESTION:
                decision = self._write_question(job, msg)
            if jobs.has_message(job, msg["id"]):
                # a retry of an already applied report: its Ar-Ge record (kept on the first pass) still owns the notice
                if self._arge_job(job, msg) and arge.kaydi_var(self.durum_dir, job.name):
                    self._arge_rid = arge.rapor_kimligi(job.name, msg["metin"])
                return job, decision
            if job.meta.get(names.FM_KEYS.STATUS) not in jobs.ACTIVE_STATUSES:
                raise _Late(f"job {job.name} is '{job.meta.get(F.STATUS)}', not running")
            # The Ar-Ge report is kept here, under the job lock and only after the status check (2026-11-13): it is on
            # record before the new status is visible, and a report the job no longer accepts (a Kontrol finished
            # meanwhile) never replaces the pending one. Raises when it cannot be kept: the inbox file stays.
            self._arge_rid = self._arge(job, msg)
            stamp = f"{self.now():%Y-%m-%dT%H:%M:%S}"
            if msg["tur"] == names.REPORT_KINDS.QUESTION:
                job = jobs.update(self.vault, job.name, status=names.STATUS.AWAITING_DECISION, add_decision=decision,
                                  add_message=msg["id"], expect=jobs.ACTIVE_STATUSES)
            elif msg["tur"] == names.REPORT_KINDS.DONE and self._has_kontrol(job):
                kontrol.save_report(self.durum_dir, job.name, msg["metin"])
                job = jobs.update(self.vault, job.name, status=names.STATUS.CHECKING, append_result=_quote(msg["metin"]),
                                  add_message=msg["id"], expect=jobs.ACTIVE_STATUSES)
            elif msg["tur"] == names.REPORT_KINDS.DONE and records.server_value(self.durum_dir, job.name, names.RECORD_KEYS.WORKFLOW) and \
                    not self._needs_proof(job):
                # a workflow step without a Kontrol: its report is its output (the engine reads it from here)
                kontrol.save_report(self.durum_dir, job.name, msg["metin"])
                with records.mirrored(self.durum_dir, job.name, {F.CHECK_RESULT: names.CHECK_RESULT.NONE}):
                    job = jobs.update(self.vault, job.name, status=names.STATUS.DONE, append_result=_quote(msg["metin"]),
                                      fields={F.FINISHED: stamp, F.CHECK_RESULT: names.CHECK_RESULT.NONE}, add_message=msg["id"],
                                      expect=jobs.ACTIVE_STATUSES)
            elif msg["tur"] == names.REPORT_KINDS.DONE and self._needs_proof(job):
                # never closed without its proof: the trusted Kontrol is missing or unreadable
                with records.mirrored(self.durum_dir, job.name, {F.CHECK_RESULT: names.CHECK_RESULT.NO_RECORD}):
                    job = jobs.update(self.vault, job.name, status=names.STATUS.STUCK, add_message=msg["id"],
                                      fields={F.FINISHED: stamp, F.CHECK_RESULT: names.CHECK_RESULT.NO_RECORD},
                                      append_result=f"{_quote(msg['metin'])}\n\n> "
                                                    f"{dil.t(NO_TRUSTED_KONTROL, self.cfg)}",
                                      expect=jobs.ACTIVE_STATUSES)
                self.log(f"{job.name}: bitti without a trusted kontrol record; marked tikandi")
            else:
                quoted = _quote(msg["metin"])
                result = quoted if msg["tur"] == names.REPORT_KINDS.DONE else \
                    dil.t("Takıldı:", self.cfg) + f"\n{quoted}"
                fields = {F.FINISHED: stamp}
                if msg["tur"] == names.REPORT_KINDS.DONE:
                    fields[F.CHECK_RESULT] = names.CHECK_RESULT.NONE  # no trusted Kontrol: the project's word only
                    # kept server-side for the worker memory (bin/hafiza.py: its "Öğrendiklerim" lines stay unverified)
                    kontrol.save_report(self.durum_dir, job.name, msg["metin"])
                with records.mirrored(self.durum_dir, job.name, fields):
                    status = names.STATUS.DONE if msg["tur"] == names.REPORT_KINDS.DONE else names.STATUS.STUCK
                    job = jobs.update(self.vault, job.name, status=status, fields=fields,
                                      append_result=result, add_message=msg["id"], expect=jobs.ACTIVE_STATUSES)
            if job.meta.get(F.STATUS) in jobs.FINAL_STATUSES:
                job_history.record(self.durum_dir, job.name, "done" if job.meta[F.STATUS] == names.STATUS.DONE else "stuck")
            return job, decision

    def _handle_inbox(self, path):
        try:
            msg = _read_message(path)
            self._validate(msg, path)
            job = jobs.find_by_session(self.vault, msg["oturum"])
            if job is None:
                raise _Reject(f"no job has session {msg['oturum']}")
            job = self._trusted(job)
            if job.meta.get(names.FM_KEYS.SESSION) != msg["oturum"]:
                raise _Reject(f"job {job.name} has session {job.meta.get(F.SESSION)!r} on its server record")
            self._check_origin(job, msg)
            if not jobs.has_message(job, msg["id"]) and job.folder != jobs.ACTIVE:
                raise _Late(f"job {job.name} is '{job.meta.get(F.STATUS)}', not running")
            self._arge_rid = None  # set by _apply (the Ar-Ge report is kept there, under the job lock)
            job, decision = self._apply(job, msg)
            arge_rid = self._arge_rid
        except (_Reject, jobs.JobError) as e:  # JobError: a note in two folders, a bad name, a status conflict
            self._reject(path, str(e), late=isinstance(e, _Late))
            return
        if msg["tur"] in (names.REPORT_KINDS.DONE, names.REPORT_KINDS.STUCK):
            try:  # what held the worker up, for the developer's note; never holds the report back
                surtunme.kaydet(self.vault, self.durum_dir, job.name, msg["metin"], self.now(), self.cfg)
            except Exception as e:  # noqa: BLE001
                self.log(f"friction lines of {job.name} not kept: {type(e).__name__}: {e}")
        checking = job.meta.get(names.FM_KEYS.STATUS) == names.STATUS.CHECKING
        # the status _apply set decides: the trusted file may have gone or come back since then
        if msg["tur"] == names.REPORT_KINDS.DONE and (checking or self._has_kontrol(job) and
                                                      job.meta.get(F.CHECK_RESULT) != names.CHECK_RESULT.NO_RECORD):
            if checking:
                self.kontrol.submit(job.name)  # the worker tells the CEO once the Kontrol has run
        else:
            if msg["tur"] == names.REPORT_KINDS.DONE and job.meta.get(names.FM_KEYS.STATUS) == names.STATUS.DONE and rapor.quiet_done(self.durum_dir,
                                                                                           job.name, self.vault):
                self.log(f"notice withheld for {job.name}: its group report will tell the CEO")
            elif arge_rid and job.meta.get(names.FM_KEYS.STATUS) == names.STATUS.DONE:
                # the Ar-Ge writer sends this report's one notice with the note's link (bin/arge.py yaz_ve_bildir)
                self.log(f"notice left to the Ar-Ge writer for {job.name}")
            elif msg["tur"] == names.REPORT_KINDS.DONE and job.meta.get(names.FM_KEYS.STATUS) == names.STATUS.DONE and \
                    records.server_value(self.durum_dir, job.name, names.RECORD_KEYS.END_OF_DAY):
                # the end-of-day review job: bin/gunsonu.py writes its suggestions into the day's note and sends the
                # one notice ("Gün sonu önerileri eklendi …"); its report is kept by the branch above (save_report)
                self.log(f"notice left to the end-of-day writer for {job.name}")
            elif msg["tur"] == names.REPORT_KINDS.DONE and job.meta.get(names.FM_KEYS.STATUS) == names.STATUS.DONE and \
                    records.server_value(self.durum_dir, job.name, names.RECORD_KEYS.CAPTURE):
                # a Yakala research job: bin/yakala.py writes the OFIS/ArGe/Yakala-… note and sends the one notice
                # ("Yakalanan bağlantı incelendi …"); its report is kept by the branch above (save_report)
                self.log(f"notice left to the Yakala writer for {job.name}")
            elif msg["tur"] == names.REPORT_KINDS.DONE and job.meta.get(names.FM_KEYS.STATUS) == names.STATUS.DONE and \
                    records.server_value(self.durum_dir, job.name, names.RECORD_KEYS.PROMPT_AUDIT):
                # a prompt-audit job: bin/talimat_denetimi.py writes the OFIS/ArGe/TalimatDenetimi-… note, the card and
                # the one notice ("Talimat denetimi bitti …"); its report is kept by the branch above (save_report)
                self.log(f"notice left to the prompt-audit writer for {job.name}")
            elif msg["tur"] == names.REPORT_KINDS.QUESTION and decision and \
                    mudur.yonlendir(self.cfg, self.durum_dir, job, msg, decision, self.now()):
                # a technical question: its manager answers first (the worker sends the one notice: the answer, or
                # the usual "soruyor" when the manager leaves it to the owner)
                self.mudur.submit(msg["id"])
                self.log(f"question {msg['id']} of {job.name} went to its manager")
            else:
                self.ceo.enqueue(self._notice(job, msg, decision), f"gelen-{msg['id']}")
            if job.meta.get(names.FM_KEYS.STATUS) in jobs.FINAL_STATUSES:
                self._karne_soon()
        os.unlink(path)
        self.log(f"{msg['tur']} from {msg['oturum']} applied to {job.name}")

    def _arge_job(self, job, msg):
        """A `bitti` from a job of the arge project (by its server record) — never the end-of-day review job, which
        also works in the arge workspace (bin/gunsonu.py writes its report into the day's GunSonu note), and never a
        Yakala research job (bin/yakala.py writes its own OFIS/ArGe/Yakala-… note), and never a prompt-audit job
        (bin/talimat_denetimi.py writes its own OFIS/ArGe/TalimatDenetimi-… note)."""
        return msg["tur"] == names.REPORT_KINDS.DONE and records.server_value(self.durum_dir, job.name, names.RECORD_KEYS.PROJECT) == arge.PROJE and \
            not records.server_value(self.durum_dir, job.name, names.RECORD_KEYS.END_OF_DAY) and \
            not records.server_value(self.durum_dir, job.name, names.RECORD_KEYS.CAPTURE) and \
            not records.server_value(self.durum_dir, job.name, names.RECORD_KEYS.PROMPT_AUDIT)

    def _arge(self, job, msg):
        """The inbox path's only Ar-Ge step (bin/arge.py): a `bitti` from a job of the arge project (its server record)
        is kept as the job's pending report; the Ar-Ge thread's writer alone writes the note, the cards and the one
        notice once the job is bitti. Returns the report id, else None. When the report cannot be kept the error is
        logged once and raised: the inbox file stays for the post office's retry (never lost)."""
        if not self._arge_job(job, msg):
            return None
        try:
            return arge.bekleyen_kaydet(self.durum_dir, job.name, job.meta.get(names.FM_KEYS.TITLE) or jobs.stem(job.name),
                                        msg["metin"], self.now)
        except Exception as e:
            self._arge_log(job, "kaydet", f"{job.name}: Ar-Ge raporu kaydedilemedi: {type(e).__name__}: {e}")
            raise

    def _arge_log(self, job, kind, line):
        """One line per job and kind in the server's error record (the inbox retries may repeat the failure)."""
        seen = self.__dict__.setdefault("_arge_logged", set())
        if (job.name, kind) not in seen:
            seen.add((job.name, kind))
            self.log(line)

    def process_inbox(self):
        held = set()  # senders with a transient error in this tick: their later files wait (order matters)
        hold_all = False  # a file whose sender is unknown failed: nothing may overtake it in this tick
        handled = 0
        for path in _message_files_all(_spelled(self.durum_dir, names.STATE_DIRS.INBOX)):
            if handled >= MAX_PER_TICK:
                break
            sender = _sender(path)
            if hold_all or (sender and sender in held):
                continue
            base = os.path.basename(path)
            handled += 1
            try:
                self._handle_inbox(path)
                self.attempts.pop(base, None)
            except _Wait:  # not an error and not one of this tick's files
                handled -= 1
                held.add(sender)
            except Exception as e:  # keep the file; retried next tick, in order
                self.last_error = f"inbox {base}: {type(e).__name__}: {e}"
                self.log(self.last_error)
                n = self.attempts.get(base, 0) + 1
                if n >= MAX_ATTEMPTS:
                    self.attempts.pop(base, None)
                    try:
                        self._reject(path, f"gave up after {n} attempts ({type(e).__name__}: {e})")
                    except OSError as move_error:
                        self.log(f"cannot move {base} to reddedilen: {move_error}")
                    continue
                self.attempts[base] = n
                if sender is None:
                    hold_all = True
                else:
                    held.add(sender)

    # --- outbox ---

    def _job_of(self, session, job_name=None):
        """The job an answer belongs to: by its `is` field when that job has this session, else by session."""
        if isinstance(job_name, str) and job_name:
            try:
                job = jobs.find(self.vault, job_name)
            except jobs.JobError:
                job = None
            job = self._trusted(job)
            if job is not None and job.meta.get(names.FM_KEYS.SESSION) == session:
                return job
        job = self._trusted(jobs.find_by_session(self.vault, session))
        return job if job is None or job.meta.get(names.FM_KEYS.SESSION) == session else None

    def _session_moved(self, job_name, sid, ids):
        """A resume continued the job's session under a new id (a fork, see channel.py): the record gets every id and
        the new short id, the note the short id (display)."""
        with jobs.locked(self.vault):
            if records.add_session_ids(self.durum_dir, job_name, ids, current=sid) is None:
                return
            try:
                jobs.update(self.vault, job_name, fields={F.SHORT_ID: sid[:8]})
            except jobs.JobError:
                pass
        self.log(f"session of {job_name} continues as {sid[:8]} (ids: {', '.join(i[:8] for i in ids)})")

    def _answer_unknown(self, job, key):
        """The office stopped while sending a message to a project session: the CEO tells the owner, nothing is re-sent."""
        stem = jobs.stem(job.name)
        self.ceo.enqueue(SYSTEM_PREFIX + dil.t(
            "Bir oturuma giden mesajın ulaşıp ulaşmadığı bilinmiyor: {proje}, {baslik} ({stem}). Ofis onu iletirken "
            "kapandı; yeniden göndermedi. Oturum ilerlemiyorsa {sahip_e} sor: mesaj yeniden mi gönderilsin?",
            self.cfg, proje=job.meta.get(F.PROJECT, ""), baslik=job.meta.get(F.TITLE) or stem, stem=stem,
            sahip_e=sahip.e(self.cfg)), f"yarim-cevap-{key}")

    def _prepare(self, ch, job):
        """The job's options and fork hook on its channel; the channel follows the job's current session id."""
        ch.resume_args = launch.resume_flags(job, self.vault, durum_dir=self.durum_dir, now=self.now(), cfg=self.cfg)
        ch.log = self.log
        ch.on_send = lambda key, name=job.name: self._sending(name, key)
        ch.on_send_failed = lambda key, name=job.name: self._not_sent(name, key)
        ch.on_interrupted = lambda key, job=job: self._answer_unknown(job, key)
        ch.on_session = lambda sid, ids, name=job.name: self._session_moved(name, sid, ids)
        known = ch.known_ids()
        current = self._current_id(job, known)
        # only an id the channel has not seen (found by _discover_sessions): never back to an older one
        if current and ch.session_id() and current not in known and ch.follow(current):
            self.log(f"channel {ch.name} follows {current[:8]}")
        return ch

    def _current_id(self, job, extra=()):
        """The full id of the job's current session (kisa_id among its recorded ids), or None."""
        short = job.meta.get(names.FM_KEYS.SHORT_ID) or ""
        if not transcript.valid_session_id(short) or len(short) < 8:
            return None
        ids = list(budget.listed_ids(job)) + list(extra)
        cwd = job.meta.get(names.FM_KEYS.WORKDIR) or ""
        found = {i for i in ids if i.startswith(short)
                 and os.path.isfile(transcript.transcript_path(self.projects_dir, cwd, i))}
        return next(iter(found)) if len(found) == 1 else None

    def _channel(self, session, job):
        ch = self.channels.get(session)
        if job is None:
            raise LookupError(f"no job has session {session}")
        launch.resume_flags(job, self.vault, durum_dir=self.durum_dir)  # refuses a job without valid options before anything else
        if ch is not None and ch.session_id():
            return self._prepare(ch, job)
        cwd = job.meta.get(names.FM_KEYS.WORKDIR) or ""
        if not cwd or not os.path.isabs(cwd) or not os.path.isdir(cwd) or state_forbidden(cwd):
            raise LookupError(f"job {job.name} has no usable calisma_dizini")
        if ch is None or not os.path.samefile(ch.root, cwd):
            ch = channel.project_channel(self.cli, session, cwd, self.durum_dir, self.projects_dir,
                                         **self.channel_kwargs)
        if not ch.adopt(job.meta.get(names.FM_KEYS.SHORT_ID, "")):
            raise LookupError(f"session {session} not found (not running, no transcript for its short id)")
        self.channels[session] = ch
        return self._prepare(ch, job)

    def _handle_outbox(self, path):
        """Returns True when delivered, False when still waiting without error, None when the attempt failed."""
        msg = _read_message(path)
        session, text, msg_id = msg.get("oturum"), msg.get("metin"), msg.get("id")
        if not isinstance(session, str) or not channel.SESSION_NAME.fullmatch(session) or \
                not isinstance(msg_id, str) or not msg_id or "\n" in msg_id or \
                not isinstance(text, str) or not text.strip() or text.lstrip().startswith("-"):
            raise _Reject("invalid outbox message")
        key = f"giden-{msg_id}"
        job = self._job_of(session, msg.get("is"))
        if msg.get("duyuru") and job is not None and job.meta.get(names.FM_KEYS.STATUS) in jobs.ACTIVE_STATUSES and \
                job.meta.get(names.FM_KEYS.STATUS) not in duyuru.DELIVER_STATUSES:
            # an announcement only for a session at work (never during a Kontrol, a question or a review: it would run
            # outside the limits); an unexpired one still reaches it through the contract at its next resume
            ch = self.channels.get(session)
            if ch is not None:
                ch.drop_pending({key})
            raise _Reject(f"{duyuru.NOT_WORKING} (iş '{job.meta.get(F.STATUS)}')")
        rec = records.load(self.durum_dir, job.name) if job is not None else None
        executor = yurutucu.kind(rec) if rec is not None else yurutucu.BG
        runner = yurutucu.RUNNERS[executor]
        if job is not None and job.meta.get(names.FM_KEYS.STATUS) not in jobs.ACTIVE_STATUSES:
            if runner.module and (rec.get(runner.state) == runner.module.SORULDU or msg.get("bekletildi")) and \
                    job.meta.get(names.FM_KEYS.STATUS) == names.STATUS.STUCK and not msg.get("duyuru") and \
                    time.time_ns() - _written_at(path) < HANDOVER_WAIT_S * 1_000_000_000:
                return False  # the owner is asked whether the job goes on: the next run gets this message too
            ch = self.channels.get(session)
            if ch is not None:
                ch.drop_pending()
            self.errors.pop(session, None)
            raise _Reject(f"job {job.name} is '{job.meta.get(F.STATUS)}'; an answer never restarts a stopped job")
        if executor == yurutucu.DIS:
            return self._run_outbox(path, msg, job, rec, runner)
        if job and launch.isolated(self.cfg, (rec or {}).get(names.RECORD_KEYS.PROJECT) or job.meta.get(F.PROJECT)):
            raise _Reject(launch.ISOLATION_REFUSAL)
        if executor == yurutucu.SDK:
            return self._run_outbox(path, msg, job, rec, runner)
        try:
            ch = self._channel(session, job)
        except (LookupError, launch.Refused) as e:
            self.errors[session] = str(e)
            raise
        if not ch.was_sent(key):
            ch.enqueue(text, key)
            ch.drain_once()
        if ch.was_sent(key):
            if not ch.settled(key):
                self.errors[session] = ch.last_error or "delivery of a message not recorded"
                return False  # delivered, but a restart would forget it: the file stays until it is on disk
            os.unlink(path)
            self.errors.pop(session, None)
            self.log(f"delivery to {session} unconfirmed" if key in ch.unconfirmed_keys
                     else f"answer delivered to {session}")
            self._duyuru_sonuc(msg, duyuru.ILETILDI)
            return True
        if ch.last_error:
            self.errors[session] = ch.last_error
            return False if ch.holding else None  # a session at work keeps its message, whatever an old warning says
        return False

    def _run_outbox(self, path, msg, job, rec, runner):
        """A message for a job whose runner is a process per turn (yurutucu.RUNNERS): a new run (n+1) of the same
        conversation once the previous run is over; waits (False) while a run goes or a handover is pending."""
        session, module = job.meta.get(names.FM_KEYS.SESSION) or "", runner.module
        dis = runner.kind == yurutucu.DIS
        if msg.get("duyuru"):
            raise _Reject("dış kodlayıcıya duyuru iletilmez (geçerli duyurular işin başında sözleşmesindeydi)" if dis else
                          "API kredisiyle çalışan oturuma duyuru ayrıca iletilmez (geçerli duyurular her turun "
                          "sözleşmesinde)")
        if rec.get(runner.state) in (module.CALISIYOR, module.GERI_DONUS, module.SORULDU):
            return False  # a run goes, or a handover comes first (then the channel delivers this message)
        batch = self._with_resume(path, msg)
        resumed = any(_owner_resumes(p) for p, _ in batch)
        try:
            n = module.baslat_calisma(self.cfg, self.durum_dir, job.name, "\n\n".join(m["metin"] for _, m in batch),
                                      now=self.now(), yeni_deneme=any(_reopens(p) for p, _ in batch),
                                      **({"yeni_pay": resumed} if dis else {}))
        except ariza.Ariza as e:
            return self._run_failed(path, msg, job, rec, runner, session, e)
        for sent, _ in batch:
            os.unlink(sent)
        self.errors.pop(session, None)
        self.log(f"message delivered to the {'external coder' if dis else 'API-credit session'} of {job.name} (run {n})")
        return True

    def _with_resume(self, path, msg):
        """[(path, message)] of one run: the message, and when the owner's resume waits for the same job everything up to
        it, so that a message held while the job was stopped arrives with the resume."""
        waiting = []
        for other in _message_files_all(_spelled(self.durum_dir, names.STATE_DIRS.OUTBOX)):
            try:
                m = msg if other == path else _read_message(other)
            except (_Reject, OSError, ValueError):
                continue
            if m.get("oturum") == msg["oturum"] and m.get("is") == msg.get("is") and not m.get("duyuru") and \
                    isinstance(m.get("metin"), str) and m["metin"].strip():
                waiting.append((other, m))
        last = max((i for i, (p, _) in enumerate(waiting) if _owner_resumes(p)), default=-1)
        return waiting[:last + 1] if any(p == path for p, _ in waiting[:last + 1]) else [(path, msg)]

    def _run_failed(self, path, msg, job, rec, runner, session, e):
        """A message could not start a run: what the office does depends on the failure's kind only (bin/ariza.py)."""
        if e.tur == ariza.BUSY:
            return False
        if e.tur == ariza.UNCONFIRMED:
            # a runner may still be going: never a second executor — the state and the message stay, the CEO is told
            dis = runner.kind == yurutucu.DIS
            self.last_error = f"{'external coder' if dis else 'API credit'} of {job.name}: {e}"
            self.errors[session] = str(e)
            self.log(self.last_error)
            self._dis_notice(job, dil.t(
                "Dış kodlayıcının turu başlatıldı ama kaydı yazılamadı ve süreci durdurulamadı ({hata}); iş çalışıyor "
                "olabilir. Ofis Claude'a geçirmedi; mesaj bekliyor.", self.cfg, hata=e) if dis else dil.t(
                "API kredisi turu başlatıldı ama kaydı yazılamadı ve koşucu durdurulamadı ({hata}); iş çalışıyor "
                "olabilir. Ofis aboneliğe geçirmedi; mesaj bekliyor.", self.cfg, hata=e),
                "dis-belirsiz" if dis else "api-belirsiz")
            return None
        if e.tur == ariza.CLOSED:
            raise _Reject(str(e)) from e
        if e.tur in ariza.HANDOVER and not launch.takeover_refusal(self.cfg, rec, job):
            # this runner cannot take it: another one may (check_dis_kodlayici / check_api_kredisi, yurutucu.handover)
            # and gets this message afterwards through its channel
            self.log(f"{job.name}: {runner.kind} cannot take the message ({e}); waiting for a handover")
            records.update(self.durum_dir, job.name, {runner.state: runner.module.GERI_DONUS,
                                                      runner.fallback: str(e)[:300]}, create=False)
            return False
        # any other fault: the job stops with the real reason and the CEO asks the owner; the message is kept and goes with
        # the owner's resume (_with_resume)
        if not _owner_resumes(path):
            records._write(path, {**msg, "bekletildi": True})
        self._run_fault(job, rec, runner, e)
        if _owner_resumes(path):
            raise _Reject(str(e)) from e
        return False

    def _run_fault(self, job, rec, runner, error):
        """A run could not start for a reason another runner would not cure: the job stops `tikandi` with that reason and
        the CEO gets one notice."""
        if runner.kind == yurutucu.DIS:
            text, shown = self._iki_dilde(dil.N_(
                "Dış kodlayıcı devam edemedi ({hata}); iş Claude'a devredilmedi. Sahip isterse `{devam}` ile yeniden "
                "denenir; istemezse iş böyle kalır."), hata=str(error)[:200], devam=_RESUME_CMD)
        else:
            text, shown = self._iki_dilde(dil.N_(
                "API kredisi turu başlatılamadı ({hata}); bu kredinin bitmesi değil, iş aboneliğe devredilmedi. Sahip "
                "isterse `{devam}` ile yeniden denenir; istemezse iş böyle kalır."), hata=str(error)[:200], devam=_RESUME_CMD)
        self.log(f"{job.name}: a {runner.kind} run could not start ({error.tur}): {error}")
        with jobs.locked(self.vault):
            try:
                jobs.update(self.vault, job.name, status=names.STATUS.STUCK, append_result=text,
                            fields={F.FINISHED: f"{self.now():%Y-%m-%dT%H:%M:%S}"}, expect=jobs.ACTIVE_STATUSES)
            except jobs.JobError:
                return
        run = rec.get(R.EXTERNAL_RUN if runner.kind == yurutucu.DIS else R.SDK_RUN) or 0
        self._dis_notice(job, shown, f"{runner.kind}-hata-{run}")
        self._karne_soon()

    def check_api_kredisi(self):
        """The API credit's jobs (bin/api_kredisi.py): a run whose result was not applied, or whose runner died, is
        settled (kurtar); a job whose credit ran out during a run goes to the subscription (launch.devral) at once when
        no run used a tool, else it stops and the CEO asks the owner (`ofis.py devam` then hands it over); a job that
        started on the subscription because the credit could not cover it, and a permission the office denied, give
        the CEO one notice each."""
        api_kredisi.reap()
        # the credit's end and its switch turned off stop the same way: running job runs go to the subscription (the
        # geri_donus path), and the CEO's and the one-shot calls' runners are stopped (they book their run; the
        # sweep below books any that could not)
        if api_kredisi.kalan(self.cfg, self.durum_dir, self.now())["suresi_doldu"]:
            stop_reason = "API kredisinin süresi doldu"
        elif not api_kredisi.ayarlar(self.cfg)["acik"]:
            stop_reason = "API kredisi kapatıldı"
        else:
            stop_reason = ""
        if stop_reason:
            stopped = api_kredisi.rezerv_durdur(self.durum_dir)
            if stopped:
                self.log(f"{stop_reason}: stopped {len(stopped)} CEO / one-shot runner(s)")
        expired = bool(stop_reason)
        seen = set()
        for note in jobs.list_jobs(self.vault, (jobs.ACTIVE,)):
            seen.add(note.name)
            rec = records.load(self.durum_dir, note.name)
            if not rec or not (rec.get(names.RECORD_KEYS.BILLING) == api_kredisi.API or rec.get(names.RECORD_KEYS.API_FALLBACK)):
                continue
            status = note.meta.get(names.FM_KEYS.STATUS)
            try:
                if rec.get(names.RECORD_KEYS.API_FALLBACK) and rec.get(names.RECORD_KEYS.BILLING) == api_kredisi.ABONELIK:
                    self._api_fallback_notice(note, rec)
                if status not in jobs.ACTIVE_STATUSES or rec.get(names.RECORD_KEYS.BILLING) != api_kredisi.API:
                    continue
                if rec.get(names.RECORD_KEYS.SDK_PERMISSION):
                    self._api_permission_notice(note, rec)
                state = rec.get(names.RECORD_KEYS.SDK_STATE)
                if state == api_kredisi.CALISIYOR and expired:
                    # the credit's end came during a run: stop it, settle it, hand the job over (geri_donus path)
                    api_kredisi.durdur(self.durum_dir, note.name)
                    api_kredisi.kurtar(self.durum_dir, note.name, grace_s=0)
                    if api_kredisi.suresi_dolu_devret(self.durum_dir, note.name, stop_reason):
                        self.log(f"{stop_reason} during a run of {note.name}; handing it over")
                elif state == api_kredisi.CALISIYOR:
                    if api_kredisi.kurtar(self.durum_dir, note.name):
                        self.log(f"API credit run of {note.name} settled")
                elif state == api_kredisi.BEKLIYOR and status in (names.STATUS.STARTING, names.STATUS.RUNNING):
                    self._api_died(note, rec)
                elif state == api_kredisi.GERI_DONUS and status in (names.STATUS.STARTING, names.STATUS.RUNNING):
                    worked = api_kredisi.arac_kullandi(self.durum_dir, note.name)
                    if launch.takeover_refusal(self.cfg, rec, note) or \
                            yurutucu.handover(yurutucu.SDK, worked) == yurutucu.AUTO:
                        self._dis_takeover(note, api=True)
                    else:
                        self._api_ask_owner(note, rec)
                elif state == api_kredisi.SORULDU and status == names.STATUS.RUNNING:
                    self._dis_takeover(note, api=True)  # the owner let it go on (`ofis.py devam`)
            except (OSError, ValueError, jobs.JobError) as e:
                self.last_error = f"API credit of {note.name}: {type(e).__name__}: {e}"
                self.log(self.last_error)
        # a run of a job that is no longer active (cancelled, finished, stopped for its limit): settled too, so its
        # cost is booked, its reservation released and an orphaned claude child stopped
        for stem in api_kredisi._job_folders(self.durum_dir):
            name = stem + ".md"
            if name in seen:
                continue
            try:
                rec = records.load(self.durum_dir, name) or {}
                if rec.get(names.RECORD_KEYS.BILLING) == api_kredisi.API and rec.get(names.RECORD_KEYS.SDK_STATE) == api_kredisi.CALISIYOR and \
                        api_kredisi.kurtar(self.durum_dir, name):
                    self.log(f"API credit run of {name} settled")
            except (OSError, ValueError, jobs.JobError) as e:
                self.last_error = f"API credit of {name}: {type(e).__name__}: {e}"
                self.log(self.last_error)
        # the CEO's and the one-shot calls' runners that died without booking (a caller's timeout SIGKILLs them)
        try:
            if api_kredisi.rezerv_kurtar(self.durum_dir, projects_dir=self.projects_dir):
                self.log("API credit: reservations of finished runners settled")
        except (OSError, ValueError, api_kredisi.Hata) as e:
            self.last_error = f"API credit reservations: {type(e).__name__}: {e}"
            self.log(self.last_error)

    def _api_fallback_notice(self, note, rec):
        key = "api-abonelik"
        if records.notice_sent(self.durum_dir, note.name, key):
            return
        stem = jobs.stem(note.name)
        self.ceo.enqueue(SYSTEM_PREFIX + dil.t(
            "{proje} işi abonelikle sürüyor: {baslik} ({stem}). API kredisi yetmedi ya da kullanılamadı ({neden}); "
            "iş beklemeden abonelikle çalışan oturuma geçti. {sahip_e} tek satırla söyle.", self.cfg,
            proje=note.meta.get(names.FM_KEYS.PROJECT, ""), baslik=note.meta.get(names.FM_KEYS.TITLE) or stem, stem=stem,
            neden=rec.get(names.RECORD_KEYS.API_FALLBACK) or "?", sahip_e=sahip.e(self.cfg)), f"api-abonelik-{stem}")
        records.add_notice(self.durum_dir, note.name, key)

    def _api_permission_notice(self, note, rec):
        """A permission the office denied in an API run (nobody can answer a prompt in it): one notice per run."""
        mark = str(rec.get(names.RECORD_KEYS.SDK_PERMISSION) or "")
        key = f"api-izin-{mark.split(':', 1)[0]}"
        if records.notice_sent(self.durum_dir, note.name, key):
            return
        stem = jobs.stem(note.name)
        self.ceo.enqueue(SYSTEM_PREFIX + dil.t(
            "{proje} işi izin onayı istedi: {baslik} ({stem}). API kredisiyle çalışan oturum bir araç için izin istedi "
            "({arac}); başında kimse olmadığından ofis reddetti ve oturuma bunu soru olarak bildirmesini söyledi. "
            "Soru gelirse {sahip_e} sor; iptal ancak onun kararıyla.", self.cfg,
            proje=note.meta.get(names.FM_KEYS.PROJECT, ""), baslik=note.meta.get(names.FM_KEYS.TITLE) or stem, stem=stem,
            arac=mark.split(":", 1)[-1] or "?", sahip_e=sahip.e(self.cfg)), f"{key}-{stem}")
        records.add_notice(self.durum_dir, note.name, key)

    def _api_ask_owner(self, note, rec):
        """The credit ran out after an API run had worked in the folder: the job stops and the owner decides;
        `ofis.py devam` then hands it to a subscription session."""
        reason = rec.get(names.RECORD_KEYS.API_FALLBACK) or "?"
        text, shown = self._iki_dilde(dil.N_(
            "API kredisi bitti ya da yetmedi ({neden}); API oturumu klasörde çalışmıştı. İş kendiliğinden aboneliğe "
            "devredilmedi. Sahip isterse `{devam}` ile iş abonelikle sürer; istemezse iş böyle kalır."), neden=reason,
            devam=_RESUME_CMD)
        with jobs.locked(self.vault):
            try:
                jobs.update(self.vault, note.name, status=names.STATUS.STUCK, append_result=text,
                            fields={F.FINISHED: f"{self.now():%Y-%m-%dT%H:%M:%S}"}, expect=(names.STATUS.STARTING, names.STATUS.RUNNING))
            except jobs.JobError:
                return
            records.update(self.durum_dir, note.name, {"sdk_durum": api_kredisi.SORULDU}, create=False)
        self._dis_notice(note, shown, "api-sor")
        self._karne_soon()

    def _api_died(self, note, rec):
        """The job's last run ended without a result (its runner died, the Mac restarted) and the session reported
        nothing: the job stops, like an external coder's, and the owner decides. Once per run: after `office.py resume`
        the same run is not told again."""
        n = str(rec.get(R.SDK_RUN) or "")
        key = f"api-kesildi-{n}"
        if (api_kredisi.sonuc(self.durum_dir, note.name, n) or {}).get("ariza") != ariza.DIED or \
                records.notice_sent(self.durum_dir, note.name, key) or self._mail_waits(rec.get(R.SESSION)):
            return
        text, shown = self._iki_dilde(dil.N_(
            "API oturumu yarıda kesildi, rapor gelmedi; klasörde yarım değişiklik olabilir. Sahip isterse `{devam}` ile "
            "kaldığı yerden sürer; istemezse iş böyle kalır."), devam=_RESUME_CMD)
        with jobs.locked(self.vault):
            try:
                jobs.update(self.vault, note.name, status=names.STATUS.STUCK, append_result=text,
                            fields={F.FINISHED: f"{self.now():%Y-%m-%dT%H:%M:%S}"},
                            expect=(names.STATUS.STARTING, names.STATUS.RUNNING))
            except jobs.JobError:
                return
            records.add_notice(self.durum_dir, note.name, key)
        self._dis_notice(note, shown, key)
        self._karne_soon()

    def _mail_waits(self, session):
        """True while a report of this session is not applied yet, or a message for it waits (the next run starts)."""
        for path in _message_files_all([*_spelled(self.durum_dir, names.STATE_DIRS.INBOX),
                                        *_spelled(self.durum_dir, names.STATE_DIRS.OUTBOX)]):
            try:
                if _read_message(path).get("oturum") == session:
                    return True
            except (_Reject, OSError, ValueError):
                continue
        return False

    def check_dis_kodlayici(self):
        """The external coder's jobs (bin/dis_kodlayici.py): a run whose result was not applied, or whose wrapper died,
        is settled (kurtar); a job waiting for a takeover (Go's limit, opencode could not start) stops and the CEO asks
        the owner (2026-12-22, before that it went to Claude at once when no tool was used): a Claude session leaves
        the sandbox (yurutucu.handover). `office.py resume` then starts it (launch.devral). Every job that went to
        Claude gets one CEO notice."""
        dis_kodlayici.reap()
        for note in jobs.list_jobs(self.vault, (jobs.ACTIVE,)):
            rec = records.load(self.durum_dir, note.name)
            if not rec or not rec.get(dis_kodlayici.KEY):
                continue
            status = note.meta.get(names.FM_KEYS.STATUS)
            try:
                if rec.get(names.RECORD_KEYS.EXTERNAL_STATE) == dis_kodlayici.CLAUDE:
                    self._dis_fallback_notice(note, rec)
                if status not in jobs.ACTIVE_STATUSES:
                    continue
                if rec.get(names.RECORD_KEYS.EXTERNAL_STATE) == dis_kodlayici.CALISIYOR:
                    if dis_kodlayici.kurtar(self.durum_dir, note.name):
                        self.log(f"external coder run of {note.name} settled")
                elif rec.get(names.RECORD_KEYS.EXTERNAL_STATE) == dis_kodlayici.GERI_DONUS and status in (names.STATUS.STARTING, names.STATUS.RUNNING):
                    worked = dis_kodlayici.arac_kullandi(self.durum_dir, note.name)
                    # with isolation, pinned acceptance or a removed project no answer could hand it over: it stops with
                    # that reason
                    refusal = launch.takeover_refusal(self.cfg, rec, note)
                    if not refusal and not worked and self._dis_back_to_queue(note, rec):
                        continue
                    if refusal or \
                            yurutucu.handover(yurutucu.DIS, worked, chosen=self._dis_second(rec, note)) == yurutucu.AUTO:
                        self._dis_takeover(note)
                    else:
                        self._dis_ask_owner(note, rec, worked)
                elif rec.get(names.RECORD_KEYS.EXTERNAL_STATE) == dis_kodlayici.SORULDU and status == names.STATUS.RUNNING:
                    self._dis_takeover(note)  # the owner let it go on (`ofis.py devam`)
            except (OSError, ValueError, jobs.JobError) as e:
                self.last_error = f"external coder of {note.name}: {type(e).__name__}: {e}"
                self.log(self.last_error)

    def _dis_second(self, rec, note):
        """True when the owner chose on the Settings page that Claude, the second choice for this kind of task, takes
        over by itself."""
        return dis_kodlayici.once_dis(self.cfg, rec.get(R.TIER) or note.meta.get(F.TIER)) and workers.auto(self.cfg)

    def _dis_back_to_queue(self, note, rec):
        """A job the second choice took while Claude was on quota and could not begin waits for Claude again
        (dispatcher.back_to_claude). One CEO notice: the second choice then rests for an hour (dis_kodlayici.yedek)."""
        reason = rec.get(names.RECORD_KEYS.EXTERNAL_FALLBACK) or "?"
        coder = dis_kodlayici.unvan(rec.get(dis_kodlayici.KEY), self.cfg)
        line = dil.t("{unvan} başlayamadı ({neden}); iş yeniden sıraya girdi, Claude'un kotasını bekliyor.", self.cfg,
                     unvan=coder, neden=reason)
        if not dispatcher.back_to_claude(self.cfg, self.durum_dir, note.name, rec, line):
            return False
        stem = jobs.stem(note.name)
        self.ceo.enqueue(SYSTEM_PREFIX + dil.t(
            "{proje} işi yeniden sırada: {baslik} ({stem}). {unvan} başlayamadı ({neden}) ve klasöre bir şey yazmadı; iş "
            "Claude'un kotasını bekliyor. {sahip_e} tek satırla söyle.", self.cfg,
            proje=note.meta.get(F.PROJECT, ""), baslik=note.meta.get(F.TITLE) or stem, stem=stem, unvan=coder,
            neden=reason, sahip_e=sahip.e(self.cfg)), f"dis-sira-{stem}")
        return True

    def _iki_dilde(self, template, **values):
        """(the job note's text, the CEO notice's text) of one template, both in the display language (office.json
        `language`)."""
        return dil.t(template, self.cfg, **values), dil.t(template, self.cfg, **values)

    def _dis_notice(self, note, text, key):
        stem = jobs.stem(note.name)
        # once per attempt: the same fault after the owner's resume is told again
        rounds = str(note.meta.get(F.RESUME_COUNT) or "")
        again = f"-devam{rounds}" if rounds not in ("", "0") else ""
        self.ceo.enqueue(SYSTEM_PREFIX + dil.t(
            "{proje} işi takıldı: {baslik} ({stem}). {metin} {sahip_e} sor.", self.cfg,
            proje=note.meta.get(names.FM_KEYS.PROJECT, ""), baslik=note.meta.get(names.FM_KEYS.TITLE) or stem, stem=stem, metin=text,
            sahip_e=sahip.e(self.cfg)), f"{key}-{stem}{again}")

    def _dis_fallback_notice(self, note, rec):
        key = "dis-claude"
        if records.notice_sent(self.durum_dir, note.name, key):
            return
        stem = jobs.stem(note.name)
        asked = str(note.meta.get(F.RESUME_COUNT) or "0") != "0"
        self.ceo.enqueue(SYSTEM_PREFIX + dil.t(
            dil.N_("{proje} işi Claude ile sürüyor: {baslik} ({stem}). {unvan} başlayamadı ya da durdu ({neden}); iş "
                   "sahibin onayıyla Claude oturumuna geçti. {sahip_e} tek satırla söyle.") if asked else
            dil.N_("{proje} işi Claude ile sürüyor: {baslik} ({stem}). {unvan} başlayamadı ya da durdu ({neden}); bir "
                   "şey yazmamıştı, Ayarlar'daki seçime göre ikinci seçenek devraldı. {sahip_e} tek satırla söyle."),
            self.cfg,
            proje=note.meta.get(names.FM_KEYS.PROJECT, ""), baslik=note.meta.get(names.FM_KEYS.TITLE) or stem, stem=stem,
            unvan=dis_kodlayici.unvan(rec.get(dis_kodlayici.KEY), self.cfg), neden=rec.get(names.RECORD_KEYS.EXTERNAL_FALLBACK) or "?",
            sahip_e=sahip.e(self.cfg)), f"dis-claude-{stem}")
        records.add_notice(self.durum_dir, note.name, key)

    def _dis_ask_owner(self, note, rec, worked):
        """Go's limit, or a run that could not start: the job stops and the owner decides; `ofis.py devam` then hands it
        to a Claude session."""
        reason = rec.get(names.RECORD_KEYS.EXTERNAL_FALLBACK) or "?"
        tpl = dil.N_("{unvan} durdu ({neden}); klasörde onun yazdığı kod var. Claude'a devredilirse Claude oturumu o "
                     "kodu (testler dahil) tam yetkiyle çalıştırabilir, bu yüzden kendiliğinden devredilmedi. Sahip "
                     "isterse `{devam}` ile iş Claude ile sürer; istemezse iş böyle kalır.") if worked else \
            dil.N_("{unvan} başlayamadı ya da durdu ({neden}); klasöre bir şey yazmadı. Claude'a geçerse iş korumalı "
                   "alandan çıkar ve Claude'un kullanımına yazılır, bu yüzden kendiliğinden devredilmedi. Sahip isterse "
                   "`{devam}` ile iş Claude ile sürer; istemezse iş böyle kalır.")
        model = rec.get(dis_kodlayici.KEY)
        text = dil.t(tpl, self.cfg, unvan=dis_kodlayici.unvan(model, self.cfg), neden=reason, devam=_RESUME_CMD)
        shown = dil.t(tpl, self.cfg, unvan=dis_kodlayici.unvan(model, self.cfg), neden=reason, devam=_RESUME_CMD)
        with jobs.locked(self.vault):
            try:
                jobs.update(self.vault, note.name, status=names.STATUS.STUCK, append_result=text,
                            fields={F.FINISHED: f"{self.now():%Y-%m-%dT%H:%M:%S}"}, expect=(names.STATUS.STARTING, names.STATUS.RUNNING))
            except jobs.JobError:
                return
            records.update(self.durum_dir, note.name, {R.EXTERNAL_STATE: dis_kodlayici.SORULDU}, create=False)
        self._dis_notice(note, shown, "dis-sor")
        self._karne_soon()

    def _dis_takeover(self, note, api=False):
        """launch.devral for the external coder's job, or (api=True) for an API-credit job going to the subscription."""
        try:
            started = launch.devral(self.cfg, note.name, self.durum_dir,
                                    claude_bin=getattr(self.cli, "claude_bin", None), now=self.now())
        except launch.Refused as e:
            if str(e).startswith("launch unconfirmed") or "changed meanwhile" in str(e):
                self.log(f"{note.name}: Claude takeover not done: {e}")
                return
            # a rule known beforehand is no server error (olaylar reads "failed" as one)
            known = str(e) == launch.takeover_refusal(self.cfg, records.load(self.durum_dir, note.name) or {}, note)
            self.log(f"{note.name}: Claude takeover {'not possible' if known else 'failed'}: {e}")
            text, shown = self._iki_dilde(dil.N_("API kredisi yetmedi; iş abonelikle de başlatılamadı: {hata}") if api else
                                          dil.N_("Dış kodlayıcı başlayamadı; iş Claude ile de başlatılamadı: {hata}"),
                                          hata=e)
            try:
                with jobs.locked(self.vault):
                    jobs.update(self.vault, note.name, status=names.STATUS.STUCK, append_result=text,
                                fields={F.FINISHED: f"{self.now():%Y-%m-%dT%H:%M:%S}"},
                                expect=(names.STATUS.STARTING, names.STATUS.RUNNING))
            except jobs.JobError:
                return
            self._dis_notice(note, shown, "api-devral" if api else "dis-devral")
            self._karne_soon()
            return
        self.log(f"{note.name}: taken over by a Claude session ({started['short_id']})")

    def _reject_outbox(self, path, reason):
        if _reopens(path):
            self._reopening_given_up(path)
        _move_unique(path, self.outbox_rejected_dir)
        self.last_error = f"outbox {os.path.basename(path)}: {reason}"
        self.log(self.last_error)

    def process_outbox(self):
        for path in _message_files_all(_spelled(self.durum_dir, names.STATE_DIRS.OUTBOX))[:MAX_PER_TICK]:
            base = os.path.basename(path)
            if not os.path.exists(path):
                continue  # it went with another message of its job
            try:
                result = self._handle_outbox(path)
            except _Reject as e:
                self.out_attempts.pop(base, None)
                self._duyuru_sonuc(path, duyuru.ILETILEMEDI, str(e))
                self._reject_outbox(path, str(e))
                continue
            except Exception as e:  # keep the file, try again next tick
                self.last_error = f"outbox {base}: {e}"
                self.log(self.last_error)
                result = None
            if result is not None:
                self.out_attempts.pop(base, None)
                continue
            n = self.out_attempts.get(base, 0) + 1
            if n < MAX_ATTEMPTS:
                self.out_attempts[base] = n
                continue
            self.out_attempts.pop(base, None)
            session = None
            try:
                session = _read_message(path).get("oturum")
                ch = self.channels.get(session) if isinstance(session, str) else None
                msg_id = _read_message(path).get("id")
                if ch is not None and isinstance(msg_id, str):
                    ch.drop_pending({f"giden-{msg_id}"})
            except Exception:
                pass
            self._duyuru_sonuc(path, duyuru.ILETILEMEDI, f"{n} denemede iletilemedi")
            try:
                self._reject_outbox(path, f"not delivered after {n} attempts ({self.errors.get(session) or 'error'})")
            except OSError as e:
                self.log(f"cannot move {base} to giden/reddedilen: {e}")

    def _duyuru_sonuc(self, msg_or_path, state, reason=""):
        """Records an announcement's outcome for one session (msg: the outbox message or its file); never raises."""
        try:
            msg = msg_or_path if isinstance(msg_or_path, dict) else _read_message(msg_or_path)
            duyuru_id, session = msg.get("duyuru"), msg.get("oturum")
            if not isinstance(duyuru_id, str) or not duyuru.ID.fullmatch(duyuru_id) or not isinstance(session, str):
                return
            rec = duyuru.mark(self.durum_dir, duyuru_id, session, state, self.now(), reason)
            if rec is not None:
                duyuru.write_note(self.vault, rec, self.log, self.cfg)
        except Exception as e:  # the delivery itself already happened (or was refused); only the record failed
            self.log(f"announcement state not recorded: {type(e).__name__}: {e}")

    def process_duyurular(self):
        """One CEO notice per announcement once no session waits for it (bin/duyuru.py)."""
        try:
            for duyuru_id in duyuru.process(self.durum_dir, self.vault, self.ceo, self.now(), self._duyuru_done,
                                            self.log, self.cfg):
                self.log(f"announcement {duyuru_id}: CEO notified")
        except (OSError, ValueError, jobs.JobError) as e:
            self.last_error = f"duyuru: {type(e).__name__}: {e}"
            self.log(self.last_error)

    def clear_final_errors(self):
        """A delivery error or warning of a session whose job is final is dropped: an answer never reaches a
        finished job anyway, and a stale warning must not stay on the page forever (2026-11-13). Only the sessions
        that show one are looked up; an unknown job (vault unreadable) keeps its line."""
        adlar = set(self.errors) | {n for n, ch in self.channels.items() if ch.last_error}
        for name in sorted(adlar):
            job = self._trusted(jobs.find_by_session(self.vault, name))
            if job is None or job.meta.get(names.FM_KEYS.STATUS) not in jobs.FINAL_STATUSES:
                continue
            self.errors.pop(name, None)
            ch = self.channels.get(name)
            if ch is not None:
                ch.last_error = None

    def delivery_errors(self):
        """{session name: its current delivery error or warning} — what the page shows per session; sampled by the
        server's error record (bin/olaylar.py)."""
        errors = dict(self.errors)
        out = {name: errors.get(name) or ch.last_error for name, ch in list(self.channels.items())}
        out.update({name: e for name, e in errors.items() if name not in out})
        return {name: e for name, e in out.items() if e}

    def drain_channels(self):
        for name, ch in list(self.channels.items()):
            if not ch.pending():
                continue
            job = self._trusted(jobs.find_by_session(self.vault, name))
            if job is None:
                continue  # cannot tell (vault unreadable?): neither deliver nor drop
            if job.meta.get(names.FM_KEYS.STATUS) not in jobs.ACTIVE_STATUSES:
                dropped = ch.drop_pending()
                self.log(f"dropped {dropped} queued answer(s) for {name}: job {job.name} is '{job.meta.get(F.STATUS)}'")
                continue
            try:
                self._prepare(ch, job)
            except launch.Refused as e:
                self.errors[name] = str(e)
                continue
            try:
                ch.drain_once()
            except (OSError, ValueError) as e:  # one session's trouble never skips the rest of the tick
                self.errors[name] = f"{type(e).__name__}: {e}"
                self.log(f"queue of {name}: {type(e).__name__}: {e}")

    # --- silent jobs ---

    def check_silent(self):
        """Lists the `calisiyor` jobs whose session has been idle (or gone) for SILENT_SECONDS: such a session ended
        its turn without a report (e.g. `bildir` failed)."""
        now = self.clock()
        running = [j for j in jobs.list_jobs(self.vault, (jobs.ACTIVE,))
                   if j.meta.get(names.FM_KEYS.STATUS) == names.STATUS.RUNNING and channel.SESSION_NAME.fullmatch(j.meta.get(names.FM_KEYS.SESSION) or "")
                   and not dis_kodlayici.job_active(self.durum_dir, j.name)]  # no Claude session to watch
        if not running:
            self._idle_since.clear()
            self._waiting_since.clear()
            self._gone_since.clear()
            self.silent = {}
            return
        try:
            agents = self.cli.agents()
        except claude_cli.ClaudeError:
            self._gone_since.clear()  # an absence nobody could see does not count toward GONE_SECONDS
            return  # unknown: keep the last result
        silent, seen = {}, set()
        for job in running:
            session = job.meta[names.FM_KEYS.SESSION]
            seen.add(job.name)
            gone = False
            if yurutucu.of_job(self.durum_dir, job.name) == yurutucu.SDK:
                # an API-credit job (bin/api_kredisi.py): busy while its runner goes, idle once its turn ended; no
                # `claude agents` row and no permission prompt (the runner denies and records those)
                agent = None
                status = "busy" if api_kredisi.calisiyor_mu(self.durum_dir, job.name) else "idle"
            else:
                rows = [a for a in channel._live(agents) if a.get("name") == session]
                rows.sort(key=lambda a: a.get("status") is None)  # a row with a status says more than a bare pid
                agent = rows[0] if rows else None
                status = agent.get("status") if agent is not None else None
                # a forked session may work without a row of its own: its transcript is the signal then
                gone = agent is None and not self._undelivered(session) and self._writing(self._trusted(job)) is None
            if gone:
                run = (session, records.server_value(self.durum_dir, job.name, R.ATTEMPT_SINCE))
                if self._gone_since.get(job.name, (None,))[0] != run:  # a new session or attempt starts its own count
                    self._gone_since[job.name] = (run, now)
                since_gone = self._gone_since[job.name][1]
                if now - since_gone >= GONE_SECONDS:
                    self._tell_gone(job, int((now - since_gone) // 60))
            else:
                self._gone_since.pop(job.name, None)
            if status == "busy":
                self._idle_since.pop(job.name, None)
                self._waiting_since.pop(job.name, None)
                continue
            if status == "waiting":
                # A permission prompt nobody can answer in a background session: tell the CEO once per episode.
                self._waiting_since.setdefault(job.name, (now, self._episode(job, agent, now)))
            else:
                self._waiting_since.pop(job.name, None)
            since = self._idle_since.setdefault(job.name, now)
            if now - since >= SILENT_SECONDS and status == "idle" and agent is not None and \
                    job.name not in self._waiting_since:
                try:
                    self._quota_resume(job, agent)
                except (OSError, ValueError, jobs.JobError) as e:
                    self.log(f"quota resume of {job.name}: {type(e).__name__}: {e}")
            if now - since >= SILENT_SECONDS:
                waiting = job.name in self._waiting_since
                silent[job.name] = {"is": job.name, "oturum": session, "proje": job.meta.get(names.FM_KEYS.PROJECT, ""),
                                    "seconds": int(now - since), "izin": waiting}
                if waiting and now - self._waiting_since[job.name][0] >= SILENT_SECONDS:
                    self._tell_waiting(job, int((now - self._waiting_since[job.name][0]) // 60))
        for name in [n for n in self._idle_since if n not in seen]:
            del self._idle_since[name]
        for name in [n for n in self._waiting_since if n not in seen]:
            del self._waiting_since[name]
        for name in [n for n in self._gone_since if n not in seen]:
            del self._gone_since[name]
        self.silent = silent

    # --- Step 5: a running job that stopped on a usage limit goes on once the limit has reset ---

    def _quota_resume(self, job, agent):
        """Only on concrete evidence: the idle session's own transcript ends with a usage-limit record (model_durum
        .session_quota_end) whose reset time passed QUOTA_RESUME_MARGIN ago, while the job's model is not on quota now.
        Once per quota event (its key on the record's kota_devam), at most QUOTA_RESUME_MAX times per job; then the CEO
        is asked once ("… üçüncü kez kotaya takıldı; devam etsin mi?") and `ofis.py devam` takes it on the owner's word. The
        message goes through the answer path (durum/giden: delivered only to an idle session, stop + resume with the
        job's options). A job over its budget or call limit is never resumed (the meter stops it)."""
        sid = agent.get("sessionId") if isinstance(agent.get("sessionId"), str) else ""
        trusted = self._trusted(job)
        cwd = trusted.meta.get(names.FM_KEYS.WORKDIR) or ""
        if not transcript.valid_session_id(sid) or not os.path.isabs(cwd):
            return
        end = model_durum.session_quota_end(transcript.transcript_path(self.projects_dir, cwd, sid))
        kd_now = (records.load(self.durum_dir, job.name) or {}).get(records.QUOTA_RESUME) or {}
        QR = names.RECORD_KEYS.QUOTA_RESUME
        if kd_now.get(QR.ASKED) and (end is None or end["anahtar"] != kd_now[QR.ASKED]):
            # the session went on (or stopped otherwise) since the CEO was asked: the ask no longer opens `devam`
            records.update(self.durum_dir, job.name, {records.QUOTA_RESUME: dict(kd_now, **{QR.ASKED: ""})}, create=False)
        if end is None or end["resets_at"] is None:
            return  # no usage-limit record (or no reset time): never on a guess
        now = model_durum._aware(self.now())
        if now < end["resets_at"] + QUOTA_RESUME_MARGIN:
            return
        fam = model_durum.family(trusted.meta.get(F.MODEL) or "")
        live = self.dispatcher._quotas()
        if (fam and fam in live) or (not fam and live):
            return  # the model is still (or again) on quota
        rec = records.load(self.durum_dir, job.name) or {}
        kd = dict(rec.get(records.QUOTA_RESUME) or {})
        handled = list(kd.get(QR.KEYS) or [])
        key = end["anahtar"]
        if key in handled:
            return
        spend, calls = budget.limits(self.cfg, trusted)
        try:
            spent, used = float(trusted.meta.get(names.FM_KEYS.SPENT_USD) or 0), int(trusted.meta.get(names.FM_KEYS.CALLS) or 0)
        except ValueError:
            spent, used = 0.0, 0
        if (spend is not None and spent > spend) or (calls is not None and used > calls):
            return
        stem = jobs.stem(job.name)
        what = f"{job.meta.get(F.TITLE) or stem} ({stem})"
        kd[QR.KEYS] = handled + [key]
        if int(kd.get(QR.COUNT) or 0) >= QUOTA_RESUME_MAX:
            kd[QR.ASKED] = key
            records.update(self.durum_dir, job.name, {records.QUOTA_RESUME: kd}, create=False)
            # a dil.t key stays a literal (test_dil): its command / flag / key names are the English ones of bin/names.py
            self.ceo.enqueue(SYSTEM_PREFIX + dil.t(
                "{proje} işi: {stem} üçüncü kez kotaya takıldı; devam etsin mi? {what}: kota döndükten sonra iki kez "
                "kendiliğinden devam ettirildi, yine kotada durdu. {sahip_e} sor; yalnız onun sözüyle "
                "`office.py resume {stem}`.",
                self.cfg, proje=job.meta.get(names.FM_KEYS.PROJECT, ""), stem=stem, what=what, sahip_e=sahip.e(self.cfg)),
                f"kota-devam-sor-{stem}-{key[:40]}")
            self.log(f"{job.name} stopped on a quota again; the CEO asks the owner")
            return
        stamp = f"{self.now():%Y-%m-%dT%H:%M:%S}"
        msg_id = f"devam-{stem}-{time.time_ns():019d}"
        ofis.write_json_atomic(self.outbox_dir, f"{time.time_ns():019d}-{msg_id}.json",
                               {"id": msg_id, "oturum": trusted.meta.get(names.FM_KEYS.SESSION) or job.meta.get(names.FM_KEYS.SESSION),
                                "metin": f"{ofis.DEVAM_HEAD} {stem}\n{QUOTA_RESUME_TEXT}", "is": job.name,
                                "zaman": stamp})
        kd[QR.COUNT] = int(kd.get(QR.COUNT) or 0) + 1
        kd[QR.TIMES] = list(kd.get(QR.TIMES) or []) + [stamp]
        records.update(self.durum_dir, job.name, {records.QUOTA_RESUME: kd}, create=False)
        self.ceo.enqueue(SYSTEM_PREFIX + dil.t(
            "{proje} işi: {stem} kota döndüğü için kaldığı yerden devam ediyor ({what}). {sahip_e} tek satırla söyle.",
            self.cfg, proje=job.meta.get(names.FM_KEYS.PROJECT, ""), stem=stem, what=what, sahip_e=sahip.e(self.cfg)),
            f"kota-devam-{stem}-{key[:40]}")
        self.log(f"{job.name}: the quota is back; resume queued ({kd[QR.COUNT]}/{QUOTA_RESUME_MAX})")

    def _episode(self, job, agent, now):
        """The key part of one permission-prompt episode, stable across a server restart: the session id and the size
        of its transcript (a session waiting at a prompt writes nothing; it grows again once the prompt is answered).
        Without a readable transcript: the first-seen time (one repeat per restart then)."""
        sid = agent.get("sessionId") if isinstance(agent.get("sessionId"), str) else ""
        cwd = self._trusted(job).meta.get(names.FM_KEYS.WORKDIR) or ""
        if transcript.valid_session_id(sid) and cwd:
            try:
                size = os.stat(transcript.transcript_path(self.projects_dir, cwd, sid)).st_size
                return f"{sid[:8]}-{size}"
            except OSError:
                pass
        return f"{self.now():%Y%m%d%H%M%S}-{int(now)}"

    def _tell_waiting(self, job, minutes):
        stem = jobs.stem(job.name)
        key = f"izin-{stem}-{self._waiting_since[job.name][1]}"
        self.ceo.enqueue(SYSTEM_PREFIX + dil.t(
            "{proje} işi izin onayı bekliyor: {baslik} ({stem}). Oturum {dk} dakikadır bir izin sorusunda duruyor; "
            "arka planda onu onaylayacak kimse yok, iş kendiliğinden ilerlemez. Ofis onu durdurmaz: {sahip_e} sade "
            "bir dille söyle ve ne yapılacağını sor (oturuma kendisi bakabilir ya da iş iptal edilip yeniden "
            "açılabilir); iptal ancak onun kararıyla.",
            self.cfg, proje=job.meta.get(names.FM_KEYS.PROJECT, ""), baslik=job.meta.get(names.FM_KEYS.TITLE) or stem, stem=stem,
            dk=max(2, minutes), sahip_e=sahip.e(self.cfg)), key)

    def _undelivered(self, session):
        """True while a message for this session still waits: its delivery starts the session again."""
        ch = self.channels.get(session)
        if ch is not None and ch.pending():
            return True
        for path in _message_files_all(_spelled(self.durum_dir, names.STATE_DIRS.OUTBOX)):
            try:
                if _read_message(path).get("oturum") == session:
                    return True
            except (OSError, ValueError, AttributeError):
                continue
        return False

    def _tell_gone(self, job, minutes):
        """One notice per ended session, also across a restart: the key is the job's attempt and the size of its
        transcripts, which only grow when it works again. The job stays `running`: a report it still sends counts, and
        nothing is started again on a guess."""
        stem, size = jobs.stem(job.name), 0
        for path in self.meter.files(self._trusted(job)):
            with contextlib.suppress(OSError):
                size += os.stat(path).st_size
        attempt = records.server_value(self.durum_dir, job.name, R.ATTEMPT_SINCE)
        self.ceo.enqueue(SYSTEM_PREFIX + dil.t(
            "{proje} işinin oturumu kapanmış: {baslik} ({stem}). Oturum {dk} dakikadır çalışır görünmüyor ve "
            "rapor göndermedi; iş kendiliğinden ilerlemez. Yarım değişiklik kalmış olabilir. Ofis hiçbir şeyi yeniden "
            "başlatmadı: {sahip_e} söyle ve ne yapılacağını sor (iş iptal edilip yeniden eklenebilir); iptal ancak "
            "onun kararıyla.",
            self.cfg, proje=job.meta.get(F.PROJECT, ""), baslik=job.meta.get(F.TITLE) or stem, stem=stem, dk=minutes,
            sahip_e=sahip.e(self.cfg)), f"oturum-kapandi-{stem}-{attempt}-{size}")

    def _maybe_check_silent(self):
        now = self.clock()
        if self._silent_checked_at is not None and now - self._silent_checked_at < SILENT_CHECK_SECONDS:
            return
        self._silent_checked_at = now
        self.check_silent()

    def _maybe_check_orphans(self):
        """Every ORPHAN_CHECK_SECONDS: one CEO notice per `ofis-` session no job references (bin/sahipsiz.py), on the
        cached `claude agents` list. Never stops, kills or deletes a session."""
        now = self.clock()
        if self._orphans_checked_at is not None and now - self._orphans_checked_at < ORPHAN_CHECK_SECONDS:
            return
        self._orphans_checked_at = now
        try:
            self.orphans.check(self.cli.agents())
        except claude_cli.ClaudeError:
            return  # unknown: tried again on the next check
        except (OSError, ValueError, KeyError) as e:
            self.last_error = f"sahipsiz: {type(e).__name__}: {e}"
            self.log(self.last_error)

    # --- active jobs: Kontrol hand-off, spending, limits ---

    def check_active(self):
        self._retry_stops()
        for note in jobs.list_jobs(self.vault, (jobs.ACTIVE,)):
            status = note.meta.get(names.FM_KEYS.STATUS)
            if status not in jobs.ACTIVE_STATUSES:
                continue
            if status == names.STATUS.CHECKING:
                self.kontrol.submit(note.name)
            if status == names.STATUS.IN_REVIEW:
                if records.server_value(self.durum_dir, note.name, names.RECORD_KEYS.REVIEW_RUNNER) == "codex":
                    self.codex.submit(note.name)  # a workflow's Codex review (bin/akis.py)
                else:
                    try:
                        if akis.requeue_review(self.cfg, self.durum_dir, note.name):
                            continue
                    except (OSError, jobs.JobError) as e:
                        self.log(f"{note.name}: {type(e).__name__}: {e}")
            if dis_kodlayici.job_active(self.durum_dir, note.name):
                continue  # the external coder: no Claude transcript to meter, no session to stop (check_dis_kodlayici)
            try:
                job = self._discover_sessions(self._resolve_short_id(self._trusted(note)))
                status = job.meta.get(F.STATUS)
                if status in (names.STATUS.RUNNING, names.STATUS.STARTING):
                    self._check_first_minute(job)
                usage = self.meter.usage(job)
            except OSError as e:
                self.last_error = f"usage of {note.name}: {type(e).__name__}: {e}"
                continue
            if usage is None:
                continue
            if status in LIMITED_STATUSES and budget.exceeded(self.cfg, job, usage):
                self._stop_for_limit(job, usage)
                continue
            if status in WARN_STATUSES:
                try:
                    self._warn_near_limit(job, usage)
                except Exception as e:  # noqa: BLE001 — best effort: never stops the check (tried again next time)
                    self.last_error = f"limit warning of {note.name}: {type(e).__name__}: {e}"
                    self.log(self.last_error)
            fields = budget.record_fields(job.meta, usage)
            if fields:
                try:
                    with jobs.locked(self.vault):
                        jobs.update(self.vault, job.name, fields=fields, expect=(status,))
                        self._record(job.name, fields)
                except jobs.JobError:
                    pass  # changed meanwhile: recorded on the next check

    def _resolve_short_id(self, job):
        """A job whose launch was unconfirmed has kisa_id "-": its session is found in `claude agents` by name and
        working folder (a unique match only) and its short id written to the record and the note."""
        short = job.meta.get(names.FM_KEYS.SHORT_ID) or ""
        session, cwd = job.meta.get(names.FM_KEYS.SESSION) or "", job.meta.get(names.FM_KEYS.WORKDIR) or ""
        starting = job.meta.get(F.STATUS) == names.STATUS.STARTING
        known = transcript.valid_session_id(short) and len(short) >= 8
        if (known and not starting) or not channel.SESSION_NAME.fullmatch(session) \
                or not os.path.isabs(cwd):
            return job
        try:
            agents = self.cli.agents()
        except claude_cli.ClaudeError:
            return job
        matches = [a for a in agents if a.get("name") == session and channel._same_dir(a.get("cwd"), cwd)
                   and transcript.valid_session_id(a.get("sessionId"))]
        found = {a["sessionId"] for a in matches}
        if len(found) != 1:
            return job
        sid = next(iter(found))
        if known and not sid.startswith(short):
            return job
        short = sid[:8]
        confirmed = starting and any(a.get("kind") == "background" and a.get("status") in ("busy", "idle", "waiting")
                                     for a in matches)
        with jobs.locked(self.vault):
            current = jobs.find(self.vault, job.name)
            if not current or current.meta.get(F.STATUS) != job.meta.get(F.STATUS):
                return job
            self._record(job.name, {R.SHORT_ID: short})
            if confirmed:
                current = jobs.update(self.vault, job.name, status=names.STATUS.RUNNING,
                                      fields={F.SHORT_ID: short}, expect=(names.STATUS.STARTING,))
                job_history.record(self.durum_dir, job.name, "running")
                return self._trusted(current)
            jobs.update(self.vault, job.name, fields={F.SHORT_ID: short})
        self.log(f"short id of {job.name} resolved from claude agents: {short}")
        return job._replace(meta={**job.meta, F.SHORT_ID: short})

    def _check_first_minute(self, job):
        """Once per job, FIRST_MINUTE_SECONDS after its start: no tool use and no text in any of its transcripts since
        the start -> one keyed CEO notice and `ilk_dakika: sessiz`; otherwise `ilk_dakika: tamam`. Never stops it."""
        if records.get(self.durum_dir, job, names.RECORD_KEYS.FIRST_MINUTE):
            return
        try:
            started = datetime.fromisoformat(job.meta.get(names.FM_KEYS.STARTED) or "")
        except ValueError:
            return
        if (self.now() - started).total_seconds() < FIRST_MINUTE_SECONDS:
            return
        since = started.astimezone()
        moving = any(transcript.progress_since(path, since) for path in self.meter.files(job))
        mark = "tamam" if moving else "sessiz"
        with jobs.locked(self.vault):
            if not moving and job.meta.get(F.STATUS) == names.STATUS.STARTING:
                current = jobs.find(self.vault, job.name)
                if not current or current.meta.get(F.STATUS) != names.STATUS.STARTING:
                    return
                reason = dil.t("Oturumun başladığı doğrulanamadı. İkinci bir oturum başlatılmadı.", self.cfg)
                ofis.recovery_card(self.cfg, job, "launch", reason, self.now())
            self._record(job.name, {R.FIRST_MINUTE: mark})
            try:
                jobs.update(self.vault, job.name, fields={F.FIRST_MINUTE: mark})
            except jobs.JobError:
                pass
        if moving:
            return
        stem = jobs.stem(job.name)
        minutes = int((self.now() - started).total_seconds() // 60)
        self.log(f"{job.name}: no progress {minutes} min after its start")
        self.ceo.enqueue(SYSTEM_PREFIX + dil.t(
            "{proje} işi ilerlemiyor: {baslik} ({stem}). Oturum {dk} dakika önce başladı ama henüz hiçbir araç "
            "kullanmadı ve bir şey yazmadı. Ofis onu durdurmaz: oturuma bak (`claude agents`), {sahip_e} sor; iptal "
            "ancak onun kararıyla.",
            self.cfg, proje=job.meta.get(names.FM_KEYS.PROJECT, ""), baslik=job.meta.get(names.FM_KEYS.TITLE) or stem, stem=stem,
            dk=minutes, sahip_e=sahip.e(self.cfg)), f"ilk-dakika-{stem}")

    def _discover_sessions(self, job):
        """Every transcript in the job's folder whose head names the job's session (written since the job started)
        belongs to the job: a resume may have continued it under a new id while the server did not follow (a restart,
        a resume outside the post office). New ids go to the record (oturum_kimlikleri); the newest one becomes the
        current short id (record and note). Returns the job with the updated values."""
        session, cwd = job.meta.get(names.FM_KEYS.SESSION) or "", job.meta.get(names.FM_KEYS.WORKDIR) or ""
        if not channel.SESSION_NAME.fullmatch(session) or not os.path.isabs(cwd):
            return job
        since = _epoch(job.meta.get(names.FM_KEYS.STARTED))
        found = transcript.named_sessions(self.projects_dir, cwd, session,
                                          since=None if since is None else since - 60)
        if not found:
            return job
        known = budget.listed_ids(job)
        current = self._current_id(job, [sid for sid, _ in found])
        ids = known + [i for i in [current] + [sid for sid, _ in found] if i and i not in known]
        ids = list(dict.fromkeys(ids))
        newest = found[-1][0]  # the newest transcript of the session is where it goes on
        if ids == known and current == newest:
            return job
        new_ids = [i for i in ids if i not in known]
        with jobs.locked(self.vault):
            rec = records.add_session_ids(self.durum_dir, job.name, ids, current=newest)
            if rec is None:
                return job
            if newest[:8] != (job.meta.get(names.FM_KEYS.SHORT_ID) or ""):
                try:
                    jobs.update(self.vault, job.name, fields={F.SHORT_ID: newest[:8]})
                except jobs.JobError:
                    pass
        if new_ids:
            self.log(f"sessions of {job.name}: {', '.join(i[:8] for i in records.session_ids(rec))} "
                     f"(current {newest[:8]})")
        ch = self.channels.get(session)
        if ch is not None and ch.session_id():
            ch.follow(newest)
        return job._replace(meta={**job.meta, F.SHORT_ID: newest[:8],
                                  F.SESSION_IDS: ",".join(records.session_ids(rec))})

    def _limit_notice(self, job, kind, usage, outcome=STOP_DONE):
        spend, calls = budget.limits(self.cfg, job)
        stem = jobs.stem(job.name)
        what = f"{job.meta.get(F.TITLE) or stem} ({stem})"
        dil_kodu = dil.kod()
        if kind == names.STOP_REASON.BUDGET:
            tok = (budget.token_text_en(usage.tokens) if dil_kodu == "en" else budget.token_text(usage.tokens)) \
                if budget.token_text(usage.tokens) and usage.tokens else ""
            reason = dil.t("İşin kullanım sınırı aşıldı: API karşılığı ~${harcanan} / ~${sinir}; {token}" if tok
                           else "İşin kullanım sınırı aşıldı: API karşılığı ~${harcanan} / ~${sinir}",
                           self.cfg, harcanan=budget.usd(usage.cost), sinir=budget.usd(spend), token=tok)
            raise_it = f"`{_BUDGET_CMD} {stem} <usd>`"
        else:
            reason = dil.t("İşin çağrı sınırı aşıldı: {kullanilan} / {sinir} model çağrısı ({harcama})" if usage.tokens
                           else "İşin çağrı sınırı aşıldı: {kullanilan} / {sinir} model çağrısı",
                           None, kullanilan=usage.calls, sinir=calls,
                           harcama=budget.spend_text(usage.cost, usage.tokens, dil_kodu))
            raise_it = f"`{_BUDGET_CMD} {stem} {names.FLAGS.CALLS} <N>`"
        # a dil.t key stays a literal (test_dil): its command / flag / key names are the English ones of bin/names.py
        return (SYSTEM_PREFIX + dil.t("{proje} işi durduruldu: {what}. {reason}. {stop} İş takıldı olarak işaretlendi. "
                                      "{sahip_e} sor: daha yüksek kullanım sınırıyla devam edilsin mi? Evet derse önce "
                                      "{raise_it}, sonra `office.py resume {stem}`.",
                                      self.cfg, proje=job.meta.get(names.FM_KEYS.PROJECT, ""), what=what, reason=reason,
                                      stop=_stop_notice_text(outcome, self.cfg), sahip_e=sahip.e(), raise_it=raise_it,
                                      stem=stem))

    def _stop_bg_session(self, job, current, usage, session):
        """Stops a subscription job's background session for its limit (under the caller's job lock). Returns
        (outcome, stop_error, failed_ids), or None when the job must not be marked now (still running, a foreign
        session of the same name, `claude agents` unreadable)."""
        try:
            agents = self.cli.agents(fresh=True)
        except claude_cli.ClaudeError as e:
            self.last_error = f"limit of {job.name}: {e}"
            return None
        listed = [a for a in agents if a.get("name") == session]
        own = set(usage.session_ids) | {usage.session_id}  # a forked session stays listed under an older id
        stop_error, stopped_ids, failed_ids = None, [], []
        for agent in listed:
            if agent.get("sessionId") in own:
                try:
                    self.cli.stop(agent["sessionId"][:8])
                    stopped_ids.append(agent["sessionId"])
                except claude_cli.ClaudeError as e:
                    self.last_error = f"limit of {job.name}: {e}"
                    self.log(self.last_error)
                    if agent.get("status") in ("busy", "idle", "waiting"):
                        return None  # still running (also at a permission prompt): retried on the next check
                    stop_error = self.last_error  # a leftover entry (status None) of a forked session
                    failed_ids.append(agent["sessionId"])
        foreign = sorted(str(a.get("sessionId"))[:8] for a in listed if a.get("sessionId") not in own)
        if foreign:
            self.last_error = (f"limit of {job.name}: a session named {session} is listed under another session id "
                               f"({', '.join(foreign)}); the job is not marked stopped, checked again next time")
            self.log(self.last_error)
            return None
        if stop_error or not stopped_ids:
            # the stop failed or matched nothing: a fork goes on under a new id that `claude agents` does not list,
            # so the job's newest transcript decides; a session still writing is never marked stopped
            quiet = self._writing(current)
            if quiet is not None:
                self.last_error = (f"limit of {job.name}: the session is still running (its transcript was written "
                                   f"{quiet:.0f} s ago) and `claude stop` "
                                   f"{'failed' if stop_error else 'matched no listed session'}; the job is not "
                                   "marked stopped, checked again next time")
                self.log(self.last_error)
                return None
        outcome = STOP_FAILED if stop_error else STOP_DONE if stopped_ids else STOP_NOT_RUNNING
        return outcome, stop_error, failed_ids

    def _stop_for_limit(self, job, usage):
        """Under the job lock: reads the job and its record again and re-checks the limit (a budget raised meanwhile
        wins), stops the job's own session (when listed), marks the job tikandi; then asks the CEO once (keyed)."""
        with jobs.locked(self.vault):
            try:
                note = jobs.find(self.vault, job.name)
            except jobs.JobError as e:
                self.last_error = f"limit of {job.name}: {e}"
                return
            current = self._trusted(note)
            status = current.meta.get(names.FM_KEYS.STATUS) if current else None
            over = budget.exceeded(self.cfg, current, usage) if status in LIMITED_STATUSES else None
            if not over:
                return
            kind, line, key = over
            session = current.meta.get(names.FM_KEYS.SESSION)
            sdk_stop = yurutucu.of_job(self.durum_dir, job.name) == yurutucu.SDK
            if sdk_stop:
                # an API-credit run (bin/api_kredisi.py): no `claude stop` — its runner's process group is stopped
                # AFTER the lock is left (the runner books its result under the same lock, uygula)
                stop_error, failed_ids = None, []
                outcome = STOP_DONE if api_kredisi.calisiyor_mu(self.durum_dir, job.name) else STOP_NOT_RUNNING
            else:
                stopped_bg = self._stop_bg_session(job, current, usage, session)
                if stopped_bg is None:
                    return  # still running or not stoppable now: checked again next time
                outcome, stop_error, failed_ids = stopped_bg
            fields = budget.record_fields(current.meta, usage, force=True) or {}
            try:
                stopped = jobs.update(self.vault, job.name, status=names.STATUS.STUCK,
                                      append_result=f"{self._partial_output(current)}\n\n{line}\n> "
                                                    f"{_stop_notice_text(outcome, self.cfg)}",
                                      expect=(status,),
                                      fields={F.FINISHED: f"{self.now():%Y-%m-%dT%H:%M:%S}", F.STOP_REASON: kind,
                                              **fields})
            except jobs.JobError as e:
                self.log(f"limit of {job.name}: {e}")
                return
            if fields:
                self._record(job.name, fields)
        if sdk_stop:
            try:
                api_kredisi.durdur(self.durum_dir, job.name)
                api_kredisi.kurtar(self.durum_dir, job.name)
            except (OSError, ValueError, jobs.JobError) as e:
                self.last_error = f"limit of {job.name}: {type(e).__name__}: {e}"
                self.log(self.last_error)
        ch = self.channels.get(session)
        if ch is not None:
            ch.drop_pending()
        self._drop_warning(session)
        if stop_error:
            self.last_error = stop_error
            self._pending_stops[stopped.name] = (failed_ids, stopped.meta.get(names.FM_KEYS.RESUME_COUNT) or "")
        self.log(f"{stopped.name} is tikandi: {line[2:]}")
        self.ceo.enqueue(self._limit_notice(current, kind, usage, outcome), key)
        self._karne_soon()
        self.log(f"stopped {session}" if outcome == STOP_DONE else f"{session}: {STOP_TEXT[outcome]}")

    def _partial_output(self, job):
        """What the session wrote before its limit stop, for the job's Sonuç: its newest main transcript's last
        assistant texts (transcript.last_texts), the newest MAX_PARTIAL characters, quoted with "> " like every project
        text, under a server line; or one server line saying nothing was found. The stop line stays the Sonuç's last
        line (the group report shows it)."""
        texts, newest = [], None
        try:
            _, ids, folder = self.meter.session_ids(job)
            for sid in ids:
                path = os.path.join(folder, f"{sid}.jsonl")
                try:
                    mtime = os.stat(path).st_mtime
                except OSError:
                    continue
                if newest is None or mtime > newest[0]:
                    newest = (mtime, path)
            if newest is not None:
                texts = transcript.last_texts(newest[1])
            text = kontrol._clean(olaylar.maskele("\n\n".join(texts))).strip()
        except Exception as e:  # noqa: BLE001 — best effort: never blocks the stop
            self.log(f"last words of {job.name} not read: {type(e).__name__}: {e}")
            text = ""
        if not text:
            return "> " + dil.t("Oturumun durmadan önce yazdığı bir metin bulunamadı.", self.cfg)
        if len(text) > MAX_PARTIAL:
            text = "… " + text[-MAX_PARTIAL:].lstrip()
        return dil.t("Oturumun durmadan önce yazdığı son metin (rapor yazamadan durduruldu):", self.cfg) + \
            f"\n{_quote(text)}"

    def _warn_near_limit(self, job, usage):
        """Once per job and limit pair (budget.warning's key on the record's bildirilen): when the job has used
        budget.warn_ratio of its budget or call limit (measured from the spending at the owner's last raise,
        budget.limit_base), the flag file durum/sinir_uyarisi/<session>.json gets the "report now" text; the session's
        PostToolUse hook (bin/sinir_kancasi.py) hands it to the model after its next tool call. A new flag replaces an
        unclaimed older one. The key is recorded after the file is written: a crash in between writes the same flag
        again, which the hook gives once (it claims the file by renaming it)."""
        rec = records.load(self.durum_dir, job.name)
        if rec is None:
            return  # no record: nowhere to keep the key, so never sent (it would be sent at every check)
        warn = budget.warning(self.cfg, job, usage, budget.limit_base(rec))
        if warn is None:
            return
        kind, used, limit, key = warn
        if records.notice_sent(self.durum_dir, job.name, key):
            return
        session = job.meta.get(names.FM_KEYS.SESSION)
        if not isinstance(session, str) or not channel.SESSION_NAME.fullmatch(session):
            return
        stem = jobs.stem(job.name)
        if kind == names.STOP_REASON.BUDGET:
            what = dil.t("Bu iş kendi kullanım sınırının ~%{yuzde}'ini kullandı (API karşılığı ~${harcanan} / ~${sinir}).",
                         self.cfg, yuzde=int(round(100 * used / limit)), harcanan=budget.usd(used),
                         sinir=budget.usd(limit))
        else:
            what = dil.t("Bu iş kendi çağrı sınırının ~%{yuzde}'ini kullandı ({kullanilan} / {sinir} model çağrısı).",
                         self.cfg, yuzde=int(round(100 * used / limit)), kullanilan=used, sinir=limit)
        # a dil.t key stays a literal (test_dil): its command / flag / key names are the English ones of bin/names.py
        text = what + " " + dil.t(
            "Şimdi toparla ve elindekiyle raporla (bildiğin report komutuyla): iş bittiyse --kind done, bitmediyse "
            "--kind stuck ile neyin yapıldığını ve neyin kaldığını yaz. Sınır aşılırsa ofis oturumu durdurur; o "
            "zaman rapor yazılamaz.", self.cfg)
        # replaces an unclaimed older flag (temp file + os.replace, like the server records)
        records._write(sinir_kancasi.flag_path(self.durum_dir, session),
                       {"id": key, "is": job.name, "metin": f"{WARN_HEAD} {stem}\n{text}",
                        "zaman": f"{self.now():%Y-%m-%dT%H:%M:%S}"})
        if records.add_notice(self.durum_dir, job.name, key):
            self.log(f"{job.name}: {kind} at {used} of {limit}; the session is told to report now")

    def _drop_warning(self, session):
        """Removes an unclaimed limit warning of a session (its job was stopped: the text no longer applies)."""
        if not isinstance(session, str) or not channel.SESSION_NAME.fullmatch(session):
            return
        for folder in names.dirs(sinir_kancasi.FOLDER, "state_dirs"):  # every spelling of the flag folder
            try:
                os.unlink(os.path.join(self.durum_dir, folder, f"{session}.json"))
            except OSError:
                pass

    def _writing(self, job):
        """Seconds since the job's newest transcript was written when its session may still be running (written in
        the last WRITING_SECONDS, or an open turn written within channel.STALE_TURN_SECONDS), else None."""
        newest, newest_main = None, None
        mains = {os.path.join(self.meter.session_ids(job)[2] or "", f"{sid}.jsonl")
                 for sid in self.meter.session_ids(job)[1]}
        for path in self.meter.files(job):
            try:
                mtime = os.stat(path).st_mtime
            except OSError:
                continue
            if newest is None or mtime > newest:
                newest = mtime
            if path in mains and (newest_main is None or mtime > newest_main[0]):
                newest_main = (mtime, path)
        if newest is None:
            return None
        quiet = max(0.0, self.wallclock() - newest)
        if quiet < WRITING_SECONDS:
            return quiet
        if newest_main is not None and transcript.turn_open(newest_main[1]):
            quiet_main = max(0.0, self.wallclock() - newest_main[0])
            if quiet_main < channel.STALE_TURN_SECONDS:
                return quiet_main
        return None

    def _retry_stops(self):
        """Tries again the `claude stop` that failed for an idle session of a job stopped over its limit, while the
        job is still that `tikandi` (not gone on with `devam`) and the session is still listed. Kept in memory: after
        a restart an idle leftover entry is not stopped again (it does not run)."""
        if not self._pending_stops:
            return
        try:
            agents = self.cli.agents(fresh=True)
        except claude_cli.ClaudeError:
            return
        for name, (ids, rounds) in list(self._pending_stops.items()):
            try:
                job = jobs.find(self.vault, name)
            except jobs.JobError:
                job = None
            if job is None or job.meta.get(names.FM_KEYS.STATUS) != names.STATUS.STUCK or (job.meta.get(names.FM_KEYS.RESUME_COUNT) or "") != rounds:
                del self._pending_stops[name]
                continue
            left = [a["sessionId"] for a in agents if a.get("sessionId") in ids]
            if not left:
                del self._pending_stops[name]
                continue
            for sid in left:
                try:
                    self.cli.stop(sid[:8])
                    self.log(f"stopped the session {sid[:8]} of {name} (retry)")
                except claude_cli.ClaudeError as e:
                    self.last_error = f"stop of {name} (retry): {e}"

    def check_mudur(self):
        """Hands queued manager questions to the worker; an earlier process's unfinished call falls back to the owner."""
        self.mudur.scan()

    def _maybe_check_active(self):
        now = self.clock()
        if self._active_checked_at is not None and now - self._active_checked_at < ACTIVE_CHECK_SECONDS:
            return
        self._active_checked_at = now
        try:
            self.check_mudur()
        except Exception as e:  # noqa: BLE001 — the records stay; tried again on the next check
            self.last_error = f"mudur: {type(e).__name__}: {e}"
            self.log(self.last_error)
        self.check_dis_kodlayici()
        self.check_api_kredisi()
        self.check_active()

    # --- dispatcher ---

    def _start_job(self, name):
        return ofis.start_job(self.cfg, name, self.durum_dir, claude_bin=self.cli.claude_bin, now=self.now())

    def _add_job(self, project, title, brief, now, tier=None, model=None, effort=None, budget=None, group=None,
                 extra=None, uzmanlik=None, uzmanlik_secimi=None, kimlik=None):
        """dis_kodlayici None: a schedule's job goes to the first choice like any other."""
        try:
            return ofis.add_job(self.cfg, self.durum_dir, project, title, brief, now, tier=tier, model=model,
                                effort=effort, budget=budget, group=group, extra=extra, uzmanlik=uzmanlik,
                                uzmanlik_secimi=uzmanlik_secimi, kimlik=kimlik, dis_kodlayici=None)
        except ofis.Refused as e:  # e.g. "Sıradakiler dolu": the scheduler handles launch.Refused
            raise launch.Refused(str(e)) from None

    def dispatch(self):
        """One dispatcher pass now (see bin/dispatcher.py), with the workflow engine before it (finished steps,
        verdicts, new rounds) and after it (an approval card just written), and the scheduler (phase 6,
        bin/zamanla.py) right before it, so a job added for a due slot can start in the same pass. Returns the
        started job names."""
        self._dispatched_at = self.clock()
        self.akis.advance()
        self._paralel()
        try:
            self.schedules.run_once()  # catches its own errors per schedule (last_error)
        except Exception as e:  # never skip the dispatcher pass because of a schedule
            self.schedules.last_error = f"scheduler: {type(e).__name__}: {e}"
            self.log(self.schedules.last_error)
        try:
            started = self.dispatcher.run_once()
        except (OSError, jobs.JobError) as e:
            self.last_error = f"dispatcher: {type(e).__name__}: {e}"
            self.log(self.last_error)
            started = []
        self.akis.advance()
        self._paralel()
        return started

    def _paralel(self):
        """The parallel-job engine (bin/paralel.py); its own errors never skip a dispatcher pass."""
        try:
            self.paralel.advance()
        except Exception as e:  # noqa: BLE001
            self.paralel.last_error = f"paralel: {type(e).__name__}: {e}"
            self.log(self.paralel.last_error)

    def _maybe_dispatch(self):
        now = self.clock()
        if self._dispatched_at is not None and now - self._dispatched_at < DISPATCH_SECONDS:
            return
        self.dispatch()

    # --- scorecard ---

    def _karne_soon(self):
        self._karne_due = True

    def process_karne(self):
        """The scorecard rows of finished jobs, then the group reports (bin/rapor.py: a group is reported only once
        every job's row — its final spending — is written)."""
        self._karne_due = False
        try:
            done = karne.process_pending(self.vault, self._final_usage, now=self.now,
                                         on_final=self._record,
                                         record_of=lambda job: records.load(self.durum_dir, job.name),
                                         cfg=self.cfg)
        except (OSError, jobs.JobError) as e:
            self._karne_due = True
            self.last_error = f"karne: {type(e).__name__}: {e}"
            self.log(self.last_error)
            return []
        for name in done:
            job_history.record(self.durum_dir, name, "usage")
        try:
            self.reports.check()
        except (OSError, jobs.JobError, ValueError) as e:
            self.last_error = f"rapor: {type(e).__name__}: {e}"
            self.log(self.last_error)
        try:
            self.models.check()
        except (OSError, jobs.JobError, ValueError) as e:
            self.last_error = f"model seçimi: {type(e).__name__}: {e}"
            self.log(self.last_error)
        try:
            self.danisman.check()
        except (OSError, jobs.JobError, ValueError) as e:
            self.last_error = f"danışman pilotu: {type(e).__name__}: {e}"
            self.log(self.last_error)
        return done

    def _final_usage(self, job):
        """A finished job's usage for its Karne row; a job of the advisor pilot, or one whose transcript shows advisor
        calls, also gets the advisor counts on its server record (bin/danisman.py measures arm B from them)."""
        if dis_kodlayici.job_active(self.durum_dir, job.name):
            return None  # no Claude usage: the row takes the external coder's own numbers (bin/karne.py)
        usage = self.meter.usage(self._trusted(job))
        if usage is None:
            return None
        rec = records.load(self.durum_dir, job.name)
        if rec is not None and (rec.get(names.RECORD_KEYS.ADVISOR_PILOT) or rec.get(names.RECORD_KEYS.ADVISOR) or usage.danisman_cagri):
            records.update(self.durum_dir, job.name, budget.advisor_fields(usage), create=False)
        return usage

    def _maybe_process_karne(self):
        now = self.clock()
        if not self._karne_due and self._karne_checked_at is not None and \
                now - self._karne_checked_at < KARNE_CHECK_SECONDS:
            return
        self._karne_checked_at = now
        self.process_karne()

    def check_records(self):
        """Stops the jobs whose server record is damaged, before anything acts on it; its errors never skip a tick."""
        try:
            bozuk.scan(self.cfg, self.vault, self.durum_dir, self.ceo, self.now(), self.log, cli=self.cli)
        except (OSError, ValueError, jobs.JobError) as e:
            self.last_error = f"records: {type(e).__name__}: {e}"
            self.log(self.last_error)

    # --- loop ---

    def tick(self):
        self.last_error = None
        self.ayarlar.yenile()
        self.check_records()
        self.process_inbox()
        self.process_outbox()
        self.drain_channels()
        self.clear_final_errors()
        self.process_duyurular()
        self._maybe_check_silent()
        self._maybe_check_orphans()
        self._maybe_check_active()
        self._maybe_process_karne()
        self._maybe_dispatch()
        if self.ceo.pending():
            self.ceo.drain_once()

    def run(self, stop_event, interval=3.0):
        while not stop_event.wait(interval):
            try:
                self.tick()
            except Exception as e:  # keep the thread alive; the error is visible in state
                self.last_error = f"post office: {type(e).__name__}: {e}"

    def status(self):
        """A snapshot for the page. Runs on the HTTP threads while the post office thread changes its tables, so it
        works on copies only."""
        def count(folder):
            return len(_message_files(folder))
        channels = list(self.channels.items())
        errors = dict(self.errors)
        silent = list(dict(self.silent).values())
        last_error = self.last_error
        sessions = {name: {"queue": ch.pending(), "error": errors.get(name) or ch.last_error} for name, ch in channels}
        for name, error in errors.items():
            sessions.setdefault(name, {"queue": 0, "error": error})
        current = [e for e in (self.kontrol.last_error, self.codex.last_error, self.akis.last_error,
                               self.paralel.last_error, self.birlestirici.last_error,
                               self.schedules.last_error, self.dispatcher.last_error, last_error, *errors.values())
                   if e]
        return {"inbox": count(self.inbox_dir), "outbox": count(self.outbox_dir),
                "rejected": _recent(_message_files(self.rejected_dir), time.time()),
                "rejected_outbox": _recent(_message_files(self.outbox_rejected_dir), time.time()), "sessions": sessions,
                "last_error": current[-1] if current else None,
                "silent": sorted(silent, key=lambda s: s["is"]), "kontrol": self.kontrol.status(),
                "codex": self.codex.status()}


def _epoch(value):
    """A note time (local, ISO without zone) as epoch seconds, or None."""
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except (TypeError, ValueError):
        return None


def state_forbidden(path):
    return launch.is_forbidden_path(path) or launch.is_forbidden_path(os.path.realpath(path))
