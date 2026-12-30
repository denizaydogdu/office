"""The office under random orders of events: whatever the order, the promises about a job hold.

test_kesinti.py stops the office at chosen moments; here a seeded random walk adds, reports, answers, cancels, finishes,
releases and resumes jobs, runs the Check with a result that changes, stops the office in the middle of a write and
starts it again on the same files. After every step the promises (`promises`) are checked. A failure names its seed and
the steps so far. More walks: OFIS_RASTGELE=200 python3 -I test/test_rastgele.py; one walk: OFIS_TOHUM=17."""
import json
import os
import random
import signal
import sys
import threading
import time
import unittest
import warnings
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import dispatcher  # noqa: E402
import fakes  # noqa: E402
import jobs  # noqa: E402
import kontrol  # noqa: E402
import names  # noqa: E402
import records  # noqa: E402
import test_akis  # noqa: E402
from test_kesinti import restart  # noqa: E402

K, S, T, R = names.RECORD_KEYS, names.STATUS, names.TIER, names.CHECK_RESULT
WALKS = int(os.environ.get("OFIS_RASTGELE") or 12)
FIRST = int(os.environ.get("OFIS_ILK_TOHUM") or 1)  # the first seed, to run parts of a long hunt side by side
STEPS = 28
DIED = 77
# where the office is stopped: right after one of these returned (the write is on the disk, what follows is not done)
STOPS = ((jobs, "update"), (records, "update"), (kontrol, "save_report"))


SEEN, WALKED = set(), set()  # the states reached and the seeds that ran to their end


class Walk(test_akis.Base):
    def setUp(self):
        super().setUp()
        self.fake.flag("unique-sid")
        self.cfg["max_running"] = 2
        second = os.path.join(os.path.dirname(self.project), "kasa")
        os.makedirs(second)
        self.cfg["projects"]["kasa"] = {"path": second}
        self.green = os.path.join(self.tmp.name, "green")  # the Check passes while this file exists
        self.jobs, self.held, self.closed_by_owner, self.cancelled = [], set(), set(), set()
        self.launches = 0
        self.steps = []
        self.rng = None

    # --- the events ---

    def pick(self, *statuses):
        found = [n for n in self.jobs if self.status(n) in statuses]
        return self.rng.choice(found) if found else None

    def command(self, *argv):
        """A command the office may refuse; a refusal changes nothing the promises care about."""
        code, out, _ = self.run_cli(*argv)
        return json.loads(out) if code == 0 else None

    def add(self):
        argv = ["add", "--project", self.rng.choice(["blog", "kasa"]), "--title", f"Is {len(self.jobs)}", "--goal", "H"]
        code = self.rng.random() < 0.6
        argv += ["--tier", T.CODE, "--check", f"test -f '{self.green}'"] if code else ["--tier", T.GENERAL]
        if self.jobs and self.rng.random() < 0.3:
            argv += ["--depends-on", self.rng.choice(self.jobs)]
        hold = self.rng.random() < 0.2
        out = self.command(*argv, *(["--hold"] if hold else []))
        if out:
            name = out[names.OUTPUT_KEYS.JOB]
            self.jobs.append(name)
            if hold:
                self.held.add(name)

    def report_as(self, kind):
        name = self.pick(S.RUNNING, S.AWAITING_DECISION)
        if name:
            session = records.load(self.durum, name)[K.SESSION]
            cwd = records.load(self.durum, name)[K.WORKDIR]
            self.run_cli("report", "--session", session, "--kind", kind, f"{kind} {name}", cwd=cwd)

    def done(self):
        self.report_as(names.REPORT_KINDS.DONE)

    def stuck(self):
        self.report_as(names.REPORT_KINDS.STUCK)

    def ask(self):
        self.report_as(names.REPORT_KINDS.QUESTION)

    def answer(self):
        folder = os.path.join(self.vault, names.VAULT_DIRS.DECISIONS)
        notes = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
        if notes:
            self.command("answer", self.rng.choice(notes), "Evet, devam.")

    def cancel(self):
        name = self.pick(S.QUEUED, S.RUNNING, S.CHECKING, S.AWAITING_DECISION)
        if name and self.command("cancel", name):
            self.cancelled.add(name)

    def finish(self):
        name = self.pick(S.RUNNING, S.AWAITING_DECISION)
        if name and self.command("finish", name):
            self.closed_by_owner.add(name)

    def release(self):
        if self.held:
            name = self.rng.choice(sorted(self.held))
            if self.command("release", name):
                self.held.discard(name)

    def resume(self):
        name = self.pick(S.STUCK)
        if name:
            self.command("resume", name)

    def flip(self):
        if os.path.exists(self.green):
            os.remove(self.green)
        else:
            open(self.green, "w").close()

    def pass_once(self):
        """What the server's threads do: read reports, run the Check, deliver, write the scorecard, start a job."""
        fakes.reopenings_delivered(self.durum)
        self.po.check_records()
        self.po.process_inbox()
        self.po.kontrol.run_pending()
        self.po.process_outbox()
        self.po.process_karne()
        self.po.dispatch()

    def restarted(self):
        self.t += 600
        restart(self)
        self.po.check_active()

    def stopped(self):
        """The office dies inside a pass, right after a random write, then starts again. A child process runs the pass
        and ends with os._exit: like a killed server it runs no `except` or `finally` on its way out."""
        module, name = self.rng.choice(STOPS)
        real, left = getattr(module, name), [self.rng.randint(1, 4)]

        def run(*args, **kw):
            out = real(*args, **kw)
            left[0] -= 1
            if left[0] == 0:
                os._exit(DIED)
            return out
        self.assertEqual(threading.active_count(), 1, "a lock another thread holds would stay locked in the child")
        with warnings.catch_warnings():  # macOS's own helper threads, not Python's
            warnings.simplefilter("ignore", DeprecationWarning)
            pid = os.fork()
        if pid == 0:
            try:
                with mock.patch.object(module, name, run):
                    self.pass_once()
                os._exit(0)
            finally:
                os._exit(1)
        end = time.monotonic() + 60  # a child that hangs fails with its seed instead of holding the run
        while not (ended := os.waitpid(pid, os.WNOHANG))[0]:
            if time.monotonic() > end:
                os.kill(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
                self.fail("the pass in the child process never ended")
            time.sleep(0.005)
        code = os.waitstatus_to_exitcode(ended[1])
        self.assertIn(code, (0, DIED), "the pass failed")
        SEEN.update({"died"} if code == DIED else ())
        self.restarted()

    @classmethod
    def tearDownClass(cls):
        """The default seeds are fixed, so they must reach the states the promises speak about (a hunt with other seeds
        promises nothing about that)."""
        super().tearDownClass()
        missing = {S.DONE, S.STUCK, S.CANCELLED, S.RUNNING, S.QUEUED, "check passed", "died"} - SEEN
        if WALKED >= set(range(1, 13)) and missing:
            raise AssertionError(f"the default walks no longer reach: {sorted(missing)}")

    # --- the promises ---

    def starts(self):
        return [c for c in self.fake.calls() if c["args"][:2] == ["--bg", "--name"] and c["args"][2] != "ofis-ceo"]

    def promises(self):
        starts = self.starts()
        sessions = [c["args"][2] for c in starts]
        self.assertEqual(len(sessions), len(set(sessions)), "a session was started twice")
        owner = {}
        busy = {}
        for name in [j.name for j in jobs.list_jobs(self.vault)]:
            copies = [folder for folder, _, files in os.walk(self.vault) if name in files]
            self.assertEqual(len(copies), 1, f"{name} is in {copies}")
            status, rec = self.status(name), records.load(self.durum, name) or {}
            if rec.get(K.SESSION):
                self.assertNotIn(rec[K.SESSION], owner, "two jobs share a session")
                owner[rec[K.SESSION]] = name
            if status == S.DONE and name not in self.closed_by_owner and rec.get(K.TIER) == T.CODE:
                self.assertEqual(rec.get(K.CHECK_RESULT), R.PASSED, f"{name} closed without its Check")
            if status in jobs.ACTIVE_STATUSES:
                busy[rec.get(K.PROJECT)] = busy.get(rec.get(K.PROJECT), 0) + 1
        for name in self.cancelled:
            self.assertEqual(self.status(name), S.CANCELLED, f"{name} came back after it was cancelled")
        # every start belongs to one job, and no job was started twice
        self.assertLessEqual(set(sessions), set(owner), "a started session belongs to no job")
        self.assertTrue(all(n <= 1 for n in busy.values()) and sum(busy.values()) <= 2, f"over the limits: {busy}")
        for call in starts[self.launches:]:
            name = owner[call["args"][2]]
            self.assertNotIn(name, self.held, f"{name} was started while it was held")
            for dep in dispatcher.dependencies(self.durum, self.job(name)):
                self.assertEqual(self.status(dep), S.DONE, f"{name} started before {dep} was done")
        self.launches = len(starts)
        queue = [q["text"] for q in self.ceo.queue()]
        final = [line for t in queue for line in t.split("\n")[1:2] if "işi bitti:" in line]
        self.assertEqual(len(final), len(set(final)), "the CEO is told twice that a job is done")


def _walk(seed):
    def test(self):
        self.rng = random.Random(seed)
        events = [(self.pass_once, 9), (self.add, 5), (self.done, 6), (self.stopped, 4), (self.flip, 3), (self.cancel, 2),
                  (self.stuck, 2), (self.ask, 2), (self.answer, 2), (self.resume, 2), (self.finish, 1),
                  (self.release, 1), (self.restarted, 1)]
        for _ in range(STEPS):
            event = self.rng.choices([e for e, _ in events], [w for _, w in events])[0]
            self.steps.append(event.__name__)
            try:
                event()
                self.promises()
            except Exception as e:
                raise AssertionError(f"OFIS_TOHUM={seed}, after {' '.join(self.steps)}: {type(e).__name__}: {e}") from e
        SEEN.update(self.status(n) for n in self.jobs)
        SEEN.update({"check passed"} if any((records.load(self.durum, n) or {}).get(K.CHECK_RESULT) == R.PASSED
                                            for n in self.jobs) else ())
        WALKED.add(seed)
    return test


SEEDS = [int(os.environ["OFIS_TOHUM"])] if os.environ.get("OFIS_TOHUM") else range(FIRST, FIRST + WALKS)
for _seed in SEEDS:
    setattr(Walk, f"test_walk_{_seed:04d}", _walk(_seed))


if __name__ == "__main__":
    unittest.main()
