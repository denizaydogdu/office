"""The contract of whatever runs a job (bin/yurutucu.py, bin/ariza.py, docs/developer/runners.md): one rule for a
handover, one stop that needs no readable record, a cap for the whole job, a run that died ends the same way.
Fakes only: no model, no key, no real `claude`."""
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "bin"))
import fakes  # noqa: E402
import api_kredisi as api  # noqa: E402
import ariza  # noqa: E402
import ceo  # noqa: E402
import claude_cli  # noqa: E402
import dis_kodlayici as dis  # noqa: E402
import jobs  # noqa: E402
import names  # noqa: E402
import postoffice  # noqa: E402
import records  # noqa: E402
import test_api_kredisi  # noqa: E402
import test_dis_kodlayici  # noqa: E402
import yurutucu as y  # noqa: E402

R, F, S = names.RECORD_KEYS, names.FM_KEYS, names.STATUS
JOB = "2026-11-10-183820-blog.md"


class RuleTest(unittest.TestCase):
    def test_a_job_moves_by_itself_only_without_more_rights_and_with_an_allowed_payer(self):
        self.assertEqual(y.handover(y.SDK, worked=False), y.AUTO)
        for source, worked, target in ((y.SDK, True, y.BG), (y.DIS, False, y.BG), (y.DIS, True, y.BG),
                                       (y.DIS, False, y.SDK), (y.BG, False, y.SDK), (y.BG, False, y.DIS)):
            with self.subTest(source=source, worked=worked, target=target):
                self.assertEqual(y.handover(source, worked, target), y.ASK)

    def test_every_runner_names_its_failures_the_same_way(self):
        for module in (dis, api):
            self.assertTrue(issubclass(module.Hata, ariza.Ariza))
            self.assertEqual((module.Hata("x").tur, module.Belirsiz("x").tur), (ariza.ERROR, ariza.UNCONFIRMED))
        self.assertEqual((api.KrediYok("x").tur, api.Reddedildi("x").tur), (ariza.QUOTA, ariza.CLOSED))
        self.assertEqual({dis.FALLBACK_ERRORS[k] for k in ("provider.go-limit", "provider.auth", "baslatma")},
                         set(ariza.HANDOVER))

    def test_process_runners_offer_the_same_operations(self):
        for runner in y.RUNNERS.values():
            if runner.module is None:
                continue
            for name in ("baslat_calisma", "durdur", "kurtar", "arac_kullandi", "devralma_metni", "reap", "CALISIYOR",
                         "BEKLIYOR", "GERI_DONUS", "SORULDU"):
                self.assertTrue(hasattr(runner.module, name), (runner.kind, name))


class StopTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.durum = os.path.join(os.path.realpath(tmp.name), "durum")
        self.bin = os.path.join(os.path.realpath(tmp.name), "bin")
        os.makedirs(self.bin)
        self.fake = fakes.FakeClaude(os.path.join(tmp.name, "fake"))
        self.cli = claude_cli.ClaudeCLI(claude_bin=self.fake.path, cache_seconds=0)

    def wrapper(self, script, job=JOB, durum=None, stubborn=False):
        path = os.path.join(self.bin, script)
        with open(path, "w") as f:
            f.write("import signal, time\n" + ("signal.signal(signal.SIGTERM, signal.SIG_IGN)\n" if stubborn else "") +
                    "print('up', flush=True)\ntime.sleep(60)\n")
        proc = subprocess.Popen([sys.executable, "-I", path, "calistir", durum or self.durum, job, "1"],
                                start_new_session=True, stdout=subprocess.PIPE)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        proc.stdout.readline()
        (api if script == "sdk_kosucu.py" else dis)._CHILDREN.append(proc)
        return proc

    def test_a_wrapper_is_stopped_without_any_record_and_only_this_jobs(self):
        for script in ("dis_kodlayici.py", "sdk_kosucu.py"):
            with self.subTest(script=script):
                mine = self.wrapper(script, stubborn=script == "sdk_kosucu.py")
                other_job = self.wrapper(script, job="2026-11-10-183820-blog-2.md")
                other_office = self.wrapper(script, durum="/tmp/other/durum")
                self.assertEqual(y.stop_processes(self.durum, JOB, wait=1), y.STOPPED)
                self.assertIsNotNone(mine.poll())
                self.assertEqual((other_job.poll(), other_office.poll()), (None, None))
                self.assertEqual(y.stop_processes(self.durum, JOB, wait=1), y.NOT_RUNNING)

    def test_an_unreadable_process_list_is_never_reported_as_stopped(self):
        with mock.patch.object(api, "_ps_rows", return_value=None):
            self.assertEqual(y.stop(self.durum, JOB), y.UNCONFIRMED)

    def test_a_session_is_stopped_only_under_its_own_id(self):
        sid = "12345678-1234-4234-8234-123456789abc"
        self.fake.set_agents([fakes.agent("ofis-blog-1", "/x", sid, "busy")])
        self.assertEqual(y.stop_session(self.cli, "ofis-blog-1", ["-", None]), y.UNCONFIRMED)
        self.assertEqual(y.stop_session(self.cli, "ofis-blog-1", ["87654321"]), y.UNCONFIRMED)
        self.assertEqual(y.stop_session(self.cli, "ofis-blog-2", [sid]), y.NOT_RUNNING)
        self.assertEqual(self.fake.calls(), [])
        self.assertEqual(y.stop_session(self.cli, "ofis-blog-1", [sid[:8]]), y.STOPPED)
        self.assertEqual(self.fake.calls()[-1]["args"], ["stop", sid[:8]])


class ExternalTest(test_dis_kodlayici.Base):
    start = test_dis_kodlayici.RunTest.start

    def setUp(self):
        super().setUp()
        cli = claude_cli.ClaudeCLI(claude_bin=self.fake.path, cache_seconds=0)
        kw = {"clock": time.monotonic, "sleep": lambda s: None, "find_attempts": 3}
        self.ceo = ceo.CeoController(cli, self.root, "ofis-ceo", self.durum, self.projects_dir, **kw)
        self.po = postoffice.PostOffice(self.cfg, cli, self.ceo, self.durum, self.projects_dir,
                                        now=lambda: test_dis_kodlayici.NOW, channel_kwargs=kw, log=io.StringIO())


    def message(self, name, kind="cevap"):
        import ofis
        rec = records.load(self.durum, name)
        n = time.time_ns()
        ofis.write_json_atomic(os.path.join(self.durum, names.STATE_DIRS.OUTBOX), f"{n:019d}-{kind}-x.json",
                               {"id": f"{kind}-{n}", "oturum": rec[R.SESSION], "is": name, "metin": "Mavi olsun."})

    def outbox(self):
        return [n for n in os.listdir(os.path.join(self.durum, names.STATE_DIRS.OUTBOX)) if n.endswith(".json")]

    def test_a_failure_before_the_start_changes_neither_rights_nor_cap(self):
        for flag in ("golimit", "bos"):
            with self.subTest(flag=flag):
                self.flag(flag)
                name = self.start()
                before = records.load(self.durum, name)
                self.wait(name)
                self.po.check_dis_kodlayici()
                rec = records.load(self.durum, name)
                self.assertEqual(rec[R.EXTERNAL_STATE], dis.SORULDU)
                self.assertEqual([rec.get(k) for k in (R.BUDGET_USD, R.MAX_CALLS, R.MODEL, R.EXTERNAL_CODER)],
                                 [before.get(k) for k in (R.BUDGET_USD, R.MAX_CALLS, R.MODEL, R.EXTERNAL_CODER)])
                self.assertEqual([c for c in self.fake.calls() if c["args"][:1] == ["--bg"]], [])
                os.unlink(os.path.join(self.fdir, flag))

    def test_a_message_waits_while_the_owner_is_asked(self):
        name = self.start()
        self.wait(name)
        records.update(self.durum, name, {R.EXTERNAL_SESSION: ""})
        self.message(name)
        self.po.process_outbox()
        self.po.check_dis_kodlayici()
        self.assertEqual(jobs.load(self.vault, name).meta[F.STATUS], S.STUCK)
        self.po.process_outbox()
        self.assertEqual(len(self.outbox()), 1, "the message is kept for whoever goes on")
        with mock.patch.object(postoffice, "HANDOVER_WAIT_S", 0):  # no answer from the owner: not for ever
            self.po.process_outbox()
        self.assertEqual(self.outbox(), [])

    def test_a_run_that_may_still_go_never_gets_a_second_runner(self):
        name = self.start()
        self.wait(name)
        self.message(name)
        with mock.patch.object(dis, "baslat_calisma", side_effect=dis.Belirsiz("süreç durmadı")):
            self.po.process_outbox()
        self.po.check_dis_kodlayici()
        self.assertEqual(records.load(self.durum, name)[R.EXTERNAL_STATE], dis.BEKLIYOR)
        self.assertEqual(len(self.outbox()), 1)
        self.assertEqual(sum("Claude'a geçirmedi" in q["text"] for q in self.ceo.queue()), 1)

    def test_the_whole_job_has_a_cap_and_only_the_owner_gives_a_new_share(self):
        self.cfg["external_coder"]["job_tokens"] = 1000  # the fake's first run takes more
        name = self.start()
        self.wait(name)
        self.message(name, "kontrol")  # a failed Check sends it back: no new share
        self.po.process_outbox()
        job = jobs.load(self.vault, name)
        self.assertEqual(job.meta[F.STATUS], S.STUCK)
        self.assertIn("toplam token sınırı doldu (1000)", job.body)
        self.assertEqual(records.load(self.durum, name)[R.EXTERNAL_RUN], "1")
        self.cli("devam", name)
        self.po.process_outbox()
        rec = self.wait(name)
        self.assertEqual(rec[R.EXTERNAL_RUN], "2")
        self.assertEqual(dis.istek(self.durum, name, 2)["pay_once"]["token"], 1580)

    def test_a_shorter_share_of_time_is_what_the_next_run_gets(self):
        s = {"zaman_asimi_s": 120, "is_suresi_s": 300, "is_token": 10}
        with mock.patch.object(dis, "toplamlar", return_value={R.EXTERNAL_TOKENS: "4", R.EXTERNAL_SECONDS: "200"}):
            pay = dis._pay(self.durum, JOB, 1, s, False)
            self.assertEqual((pay["zaman_asimi_s"], pay["is_siniri"], pay["azami_token"]), (100, True, 6))
            self.assertEqual(dis._pay(self.durum, JOB, 1, s, True)["zaman_asimi_s"], 120)
            with self.assertRaises(dis.Hata) as e:
                dis._pay(self.durum, JOB, 1, dict(s, is_suresi_s=230), False)
            self.assertEqual(e.exception.tur, ariza.LIMIT)

    def test_a_run_is_stopped_when_the_jobs_tokens_run_out(self):
        path = os.path.join(self.base, "events.jsonl")
        with open(path, "w") as f:
            f.write(json.dumps({"type": "step_finish", "part": {"tokens": {"input": 900}}}) + "\n" + '{"type": "step')
        counter = dis.Sayac(path)
        self.assertEqual((counter.oku(), counter.oku()), (900, 900))
        with open(path, "a") as f:
            f.write('_finish", "part": {"tokens": {"input": 200}}}\n')
        self.assertEqual(counter.oku(), 1100)
        child = subprocess.Popen(["/bin/sleep", "30"])
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        with mock.patch.object(dis, "TOKEN_CHECK_S", 0.05):
            self.assertEqual(dis._bekle(child, 20, path, 1000), "token")
            self.assertEqual(dis._bekle(child, 0.2, path, 5000), "sure")
        child.kill()
        self.assertEqual(dis._bekle(child, 5, path, 1000), "")

    def test_every_token_is_counted_in_bounded_memory(self):
        step = json.dumps({"type": "step_finish", "part": {"tokens": {"input": 7}}}) + "\n"
        path = os.path.join(self.base, "big.jsonl")
        with mock.patch.object(dis, "STDOUT_MAX", 500), mock.patch.object(dis, "READ_CHUNK", 64):
            with open(path, "w") as f:  # far more than the newest part, with one endless line in the middle
                f.write(step * 40 + '{"type": "tool_use", "x": "' + "a" * 5000)
            counter = dis.Sayac(path)
            self.assertEqual(counter.oku(), 280)
            self.assertLessEqual(len(counter.rest), 500)
            with open(path, "a") as f:
                f.write('a"}\n' + step * 3 + step.rstrip("\n"))
            self.assertEqual(counter.oku(), 301)
            seen = dis.olaylar(path)
        self.assertEqual((seen["token"]["toplam"], seen["adim"], seen["arac"]), (308, 44, 1))

    def test_a_run_that_ended_over_the_cap_keeps_its_report_and_gets_no_next_run(self):
        self.cfg["external_coder"]["job_tokens"] = 1000
        name = self.start()
        self.wait(name)
        self.assertNotIn("ariza", dis.sonuc(self.durum, name, 1))
        with self.assertRaises(dis.Hata) as e:
            dis.baslat_calisma(self.cfg, self.durum, name, "Devam.")
        self.assertEqual(e.exception.tur, ariza.LIMIT)

    def test_a_task_that_cannot_be_saved_fails_the_launch(self):
        name = self.add()[names.OUTPUT_KEYS.JOB]
        with mock.patch.object(dis, "gorev_yaz", side_effect=OSError("disk full")):
            self.assertIn("could not be saved", self.cli("baslat", name, ok=False))
        self.assertEqual(jobs.load(self.vault, name).meta[F.STATUS], S.FAILED)

    def test_an_unconfirmed_wrapper_is_the_only_one_on_every_tick(self):
        name = self.start()
        self.wait(name)
        self.flag("yavas")
        self.message(name)
        real, popen, started = records.update, subprocess.Popen, []

        def no_pid(durum_dir, job_name, fields, **kw):
            if R.EXTERNAL_PID in fields:
                raise OSError("disk full")
            return real(durum_dir, job_name, fields, **kw)

        def spawn(*a, **kw):
            proc = popen(*a, **kw)
            if "calistir" in a[0]:
                started.append(proc)
            return proc
        with mock.patch.object(records, "update", no_pid), mock.patch.object(dis.subprocess, "Popen", spawn), \
                mock.patch.object(dis, "geri_al", side_effect=dis.Belirsiz("süreç durmadı")):
            for _ in range(3):
                self.po.process_outbox()
        self.assertEqual((len(started), len(self.outbox())), (1, 1))
        self.assertEqual(y.stop_processes(self.durum, name), y.STOPPED)

    def test_an_answer_at_the_cap_goes_with_the_owners_resume(self):
        self.cfg["external_coder"]["job_tokens"] = 1000
        name = self.start()
        self.wait(name)
        self.message(name)
        self.po.process_outbox()
        self.assertEqual(jobs.load(self.vault, name).meta[F.STATUS], S.STUCK)
        self.po.process_outbox()
        self.assertEqual(len(self.outbox()), 1)
        self.cli("devam", name)
        self.po.process_outbox()
        self.wait(name)
        text = dis.istek(self.durum, name, 2)["mesaj"]
        self.assertIn("Mavi olsun.", text)
        self.assertIn("devam", text.lower())
        self.assertEqual(self.outbox(), [])

    def test_a_dead_wrappers_opencode_is_stopped(self):
        for how in ("kurtar", "stop"):
            with self.subTest(how=how):
                self.flag("yavas")
                name = self.start()
                child, deadline = None, time.time() + 10
                while time.time() < deadline and not child:
                    child = (dis._read_json(dis._path(self.durum, name, 1, "calisma.json")) or {}).get("cocuk_pid")
                    time.sleep(0.1)
                self.assertTrue(dis._alive(child))
                os.kill(int(records.load(self.durum, name)[R.EXTERNAL_PID]), 9)
                time.sleep(0.3)
                dis.reap()
                if how == "stop":
                    self.assertEqual(y.stop_processes(self.durum, name), y.STOPPED)
                else:
                    self.assertTrue(dis.kurtar(self.durum, name, grace_s=0))
                    self.po.process_inbox()  # stuck: the project is free for the next one
                deadline = time.time() + 5
                while dis._alive(child) and time.time() < deadline:
                    time.sleep(0.1)
                self.assertFalse(dis._alive(child))

    def test_a_reused_pid_is_never_killed(self):
        other = subprocess.Popen(["/bin/sleep", "30"], start_new_session=True)
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        for start in ("Mon Jan 1 00:00:00 2001", ""):
            dis._write_json(dis._path(self.durum, JOB, 1, "calisma.json"),
                            {"cocuk_pid": other.pid, "cocuk_baslangic": start})
            self.assertFalse(dis.yetimleri_oldur(self.durum, JOB))
        self.assertIsNone(other.poll())

    def test_an_opencode_ps_cannot_name_is_not_settled(self):
        self.flag("yavas")
        name = self.start()
        path, run, deadline = dis._path(self.durum, name, 1, "calisma.json"), {}, time.time() + 10
        while time.time() < deadline and not run.get("cocuk_pid"):
            run = dis._read_json(path) or {}
            time.sleep(0.1)
        os.kill(int(records.load(self.durum, name)[R.EXTERNAL_PID]), 9)
        time.sleep(0.3)
        dis.reap()
        with mock.patch.object(dis, "_identity", return_value=("", "")):
            self.assertFalse(dis.kurtar(self.durum, name, grace_s=0))
            self.assertEqual(y.stop_processes(self.durum, name), y.UNCONFIRMED)
        self.assertIsNone(dis.sonuc(self.durum, name, 1))
        dis._write_json(path, {**run, "cocuk_baslangic": ""})  # ps failed at the start: known by its command line
        self.assertEqual(y.stop_processes(self.durum, name), y.STOPPED)

    def test_only_a_missing_runner_is_offered_to_another_at_the_start(self):
        for kind in (ariza.BUSY, ariza.REFUSED, ariza.LIMIT, ariza.ERROR):
            with self.subTest(kind=kind):
                name = self.add()[names.OUTPUT_KEYS.JOB]
                with mock.patch.object(dis, "baslat_calisma", side_effect=dis.Hata("olmaz", kind)):
                    self.cli("baslat", name, ok=False)
                self.assertEqual(jobs.load(self.vault, name).meta[F.STATUS], S.FAILED)
                self.assertNotEqual(records.load(self.durum, name).get(R.EXTERNAL_STATE), dis.GERI_DONUS)

    def test_a_cancelled_job_gets_no_run(self):
        name = self.start()
        self.wait(name)
        self.cli("iptal", name)
        with self.assertRaises(dis.Hata) as e:
            dis.baslat_calisma(self.cfg, self.durum, name, "x")
        self.assertEqual(e.exception.tur, ariza.CLOSED)

    def test_the_same_fault_after_a_resume_is_told_again(self):
        name = self.start()
        self.wait(name)
        self.message(name)
        with mock.patch.object(dis, "baslat_calisma", side_effect=dis.Hata("klasör yok")):
            self.po.process_outbox()
            self.cli("devam", name)
            self.po.process_outbox()
        self.assertEqual(jobs.load(self.vault, name).meta[F.STATUS], S.STUCK)
        self.assertEqual(sum("klasör yok" in q["text"] for q in self.ceo.queue()), 2)

    def test_the_cap_defaults_and_bad_values(self):
        s = dis.ayarlar(self.cfg)
        self.assertEqual((s["is_suresi_s"], s["is_token"]), (360, dis.DEFAULT_JOB_TOKENS))
        for given, taken in ((90, 90), (10, 60), (-5, 360), (True, 360)):
            self.cfg["external_coder"].update(job_timeout_s=given, job_tokens=True)
            s = dis.ayarlar(self.cfg)
            self.assertEqual((s["is_suresi_s"], s["is_token"]), (taken, dis.DEFAULT_JOB_TOKENS))
        for broken in ({}, {"token": 5}, {"token": "x", "sure_s": None}, 7):
            with mock.patch.object(dis, "istek", return_value={"pay_once": broken}):
                self.assertEqual(dis._pay(self.durum, JOB, 2, s, False)["pay_once"], {"token": 0, "sure_s": 0})

    def test_a_running_coder_with_a_damaged_record_is_stopped(self):
        self.flag("yavas")
        name = self.start()
        deadline = time.time() + 10
        while not self.calls() and time.time() < deadline:
            time.sleep(0.1)
        with open(records.existing_path(self.durum, name), "w"):
            pass
        self.po.check_records()
        self.assertEqual(y.processes(self.durum, name), [])
        job = jobs.load(self.vault, name)
        self.assertEqual(job.meta[F.STATUS], S.STUCK)
        self.assertIn("Çalışan oturumu durduruldu", job.body)

    def test_a_worktree_start_is_refused_before_anything_is_recorded(self):
        name = self.add()[names.OUTPUT_KEYS.JOB]
        self.assertIn("--worktree", self.cli("baslat", name, "--worktree", ok=False))
        self.assertEqual(jobs.load(self.vault, name).meta[F.STATUS], S.QUEUED)


class CancelTest(test_dis_kodlayici.Base):
    def test_cancel_stops_a_subscription_session(self):
        name = self.cli("ekle", "--proje", "blog", "--baslik", "T", "--hedef", "H", "--katman", "genel")[
            names.OUTPUT_KEYS.JOB]
        self.cli("baslat", name)
        rec = records.load(self.durum, name)
        [agent] = [a for a in self.fake.agents() if a["name"] == rec[R.SESSION]]
        self.assertTrue(self.cli("iptal", name)["oturum_durdu"])
        self.assertEqual(self.fake.calls()[-1]["args"], ["stop", agent["sessionId"][:8]])


    def test_cancel_says_when_a_session_without_a_known_id_may_run(self):
        name = self.cli("ekle", "--proje", "blog", "--baslik", "T", "--hedef", "H", "--katman", "genel")[
            names.OUTPUT_KEYS.JOB]
        self.cli("baslat", name)
        records.update(self.durum, name, {R.SHORT_ID: "-", R.SESSION_IDS: []})
        self.assertIs(self.cli("iptal", name)["oturum_durdu"], False)
        self.assertFalse([c for c in self.fake.calls() if c["args"][:1] == ["stop"]])


class ApiTest(test_api_kredisi.Base):
    def test_a_dead_run_with_a_waiting_message_is_not_stopped(self):
        name, _ = self.start()
        rec = self.wait(name)
        n = rec[R.SDK_RUN]
        result = api.sonuc(self.durum, name, n)
        api.records._write(api._path(self.durum, name, n, "sonuc.json"), {**result, "ariza": ariza.DIED})
        import ofis
        path = os.path.join(self.durum, names.STATE_DIRS.OUTBOX)
        ofis.write_json_atomic(path, f"{time.time_ns()}-cevap-x.json",
                               {"id": "cevap-x", "oturum": rec[R.SESSION], "is": name, "metin": "Mavi."})
        self.po.check_api_kredisi()
        self.assertEqual(jobs.load(self.vault, name).meta[F.STATUS], S.RUNNING)

    def test_a_run_that_died_stops_the_job_once_and_can_go_on(self):
        name, _ = self.start()
        rec = self.wait(name)
        sid = rec[R.SDK_SESSION]
        n = int(rec[R.SDK_RUN])
        os.unlink(api._path(self.durum, name, n, "sonuc.json"))
        records.update(self.durum, name, {R.SDK_STATE: api.CALISIYOR, R.SDK_PID: "999999", R.SDK_SESSION: ""})
        old = time.time() - 120
        os.utime(api._path(self.durum, name, n, "istek.json"), (old, old))
        for _ in range(3):
            self.po.check_api_kredisi()
        self.assertEqual(jobs.load(self.vault, name).meta[F.STATUS], S.STUCK)
        self.assertEqual(sum("yarıda kesildi" in q["text"] for q in self.ceo.queue()), 1)
        self.assertEqual(records.load(self.durum, name)[R.SDK_SESSION], sid)
        self.cli("devam", name)
        self.po.check_api_kredisi()  # the same run is not told again
        self.assertEqual(jobs.load(self.vault, name).meta[F.STATUS], S.RUNNING)
        self.po.process_outbox()
        self.assertEqual(self.wait(name)[R.SDK_RUN], str(n + 1))


if __name__ == "__main__":
    unittest.main()
