"""Tests for bin/paralel.py (parallel parts in git worktrees, the owner's decisions 2026-11-27): the split block, the
lines, the request, the split card, the parts in their own worktrees under the part cap, the post office's origin
check and the Kontrol there, the merge into the integration worktree with the combined Kontrol, the merge card, the
cleanup, a stopped group and the group report. Fake claude, temp vault/durum and temporary git repositories only."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import fakes  # noqa: E402
import names  # noqa: E402
import ceo  # noqa: E402
import claude_cli  # noqa: E402
import dispatcher  # noqa: E402
import jobs  # noqa: E402
import kontrol  # noqa: E402
import launch  # noqa: E402
import ofis  # noqa: E402
import paralel  # noqa: E402
import postoffice  # noqa: E402
import rapor  # noqa: E402
import records  # noqa: E402
import state as office_state  # noqa: E402

NOW = datetime(2026, 11, 27, 10, 0, 0)
K, S, T, C, V = names.FM_KEYS, names.STATUS, names.TIER, names.CONFIG, names.VAULT_DIRS  # write forms
P = C.PARALLEL
TIERS = {"planlama": {"model": "fable", "effort": "high"}, "kod": {"model": "opus", "effort": "high"},
         "inceleme": {"model": "opus", "effort": "high"}, "genel": {"model": "sonnet", "effort": "medium"},
         "kolay": {"model": "haiku", "effort": "low"}}
GIT_ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@x", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@x")


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd, *args], check=True, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, env=GIT_ENV).stdout


def block(parts):
    return "Bölme hazır.\n```ofis-parcalar\n" + json.dumps({"parcalar": parts}, ensure_ascii=False) + "\n```\n"


def part(code, files, after=(), check=None):
    return {"kod": code, "baslik": f"Parça {code}", "hedef": f"{code} yapılsın.",
            "kontrol": check or f"grep -q {code} {files[0]}", "dosyalar": list(files), "sonra": list(after)}


class SplitTest(unittest.TestCase):
    def test_a_valid_block_is_read_and_the_last_block_counts(self):
        text = block([part("P1", ["x.py"])]) + block([part("P1", ["a.py"]), part("P2", ["b.py", "./c/d.py"])])
        parts, errors = paralel.parse_split(text)
        self.assertEqual(errors, [])
        self.assertEqual([p["kod"] for p in parts], ["P1", "P2"])
        self.assertEqual(parts[1]["dosyalar"], ["b.py", "c/d.py"])

    def test_bad_blocks_are_refused_with_reasons(self):
        cases = {
            "no block": "bitti",
            "bad json": "```ofis-parcalar\n{nope\n```",
            "one part": block([part("P1", ["a.py"])]),
            "no files": block([part("P1", ["a.py"]), dict(part("P2", ["b.py"]), dosyalar=[])]),
            "always passes": block([part("P1", ["a.py"]), part("P2", ["b.py"], check="true")]),
            "two lines": block([part("P1", ["a.py"]), part("P2", ["b.py"], check="pytest\nrm -rf x")]),
            "unknown after": block([part("P1", ["a.py"]), part("P2", ["b.py"], after=["P7"])]),
            "cycle": block([part("P1", ["a.py"], after=["P2"]), part("P2", ["b.py"], after=["P1"])]),
            "absolute": block([part("P1", ["/etc/a.py"]), part("P2", ["b.py"])]),
            "dotdot": block([part("P1", ["../x.py"]), part("P2", ["b.py"])]),
            "extra key": block([dict(part("P1", ["a.py"]), komut="x"), part("P2", ["b.py"])]),
            "twice": block([part("P1", ["a.py"]), part("P1", ["b.py"])]),
        }
        for name, text in cases.items():
            with self.subTest(name=name):
                parts, errors = paralel.parse_split(text)
                self.assertEqual(parts, [])
                self.assertTrue(errors)

    def test_lines_join_overlapping_and_ordered_parts(self):
        parts, _ = paralel.parse_split(block([
            part("P1", ["a.py"]), part("P2", ["b.py"]), part("P3", ["pkg/a.py", "a.py"]),
            part("P4", ["d.py"], after=["P2"]), part("P5", ["e.py"])]))
        lines, reasons = paralel.lines_of(parts)
        self.assertEqual([ln["parcalar"] for ln in lines], [["P1", "P3"], ["P2", "P4"], ["P5"]])
        self.assertTrue(any("P1 ile P3" in r and "a.py" in r for r in reasons), reasons)
        self.assertTrue(any("P4, P2" in r for r in reasons), reasons)

    def test_a_folder_overlaps_the_files_inside_it(self):
        parts, _ = paralel.parse_split(block([part("P1", ["pkg"]), part("P2", ["pkg/b.py"])]))
        lines, _ = paralel.lines_of(parts)
        self.assertEqual(len(lines), 1)

    def test_order_inside_a_line_follows_sonra(self):
        parts, _ = paralel.parse_split(block([part("P1", ["a.py"], after=["P2"]), part("P2", ["a.py"])]))
        lines, _ = paralel.lines_of(parts)
        self.assertEqual(lines[0]["parcalar"], ["P2", "P1"])

    def test_a_contract_is_optional_and_checked(self):
        parts = [part("P1", ["a.py"]), part("P2", ["b.py"])]

        def text(contract):
            return "```ofis-parcalar\n" + json.dumps({"parcalar": parts, "sozlesme": contract}) + "\n```"
        self.assertEqual(paralel.parse_contract(block(parts)), (None, []))
        good = text({"metin": " tutar_kurus: int ", "dosyalar": ["./a.py"]})
        self.assertEqual(paralel.parse_contract(good), ({"metin": "tutar_kurus: int", "dosyalar": ["a.py"]}, []))
        self.assertEqual([p["kod"] for p in paralel.parse_split(good)[0]], ["P1", "P2"])
        self.assertEqual(paralel.parse_contract(text({"metin": "x"}))[0]["dosyalar"], [])
        for bad in ("x", {"metin": ""}, {"metin": "x" * 1501}, {"metin": "x", "dosyalar": ["../a"]},
                    {"metin": "x", "dosyalar": "a.py"}, {"metin": "x", "komut": "y"}, {"dosyalar": ["a.py"]}):
            with self.subTest(bad=str(bad)[:40]):
                contract, errors = paralel.parse_contract(text(bad))
                self.assertIsNone(contract)
                self.assertTrue(errors)

    def test_outside_files_are_compared_per_line(self):
        state = {"parcalar": [part("P1", ["a.py", "pkg"]), part("P2", ["b.py"]), part("P3", ["c.py"])],
                 "hatlar": [{"ad": "h1", "parcalar": ["P1"]}, {"ad": "h2", "parcalar": ["P2"]},
                            {"ad": "h3", "parcalar": ["P3"]}],
                 "sozlesme": {"metin": "x", "dosyalar": ["tur.py"]}}
        got = paralel.outside_files(state, {"h1": ["a.py", "pkg/x.py", "b.py", "pkgx.py", "tur.py"], "h2": ["b.py"],
                                            "h3": None})
        self.assertEqual([o["hat"] for o in got], ["h1", "h3"])
        self.assertEqual([(f["yol"], f["hatlar"], f["sozlesme"]) for f in got[0]["dosyalar"]],
                         [("b.py", ["h2"], False), ("tur.py", [], True), ("pkgx.py", [], False)])
        self.assertTrue(got[1]["hata"])
        many = paralel.outside_files(state, {"h2": [f"n{i:02}.py" for i in range(40)] + ["zz/tur.py", "tur.py"]})
        self.assertEqual((many[0]["n"], len(many[0]["dosyalar"]), many[0]["dosyalar"][0]["yol"]), (42, 30, "tur.py"))

    def test_a_split_that_uses_the_whole_room_still_fits(self):
        st = {"grup": "alistirma-1224-120000", "baslik": "Üç modül", "hedef": "h" * 700, "kontrol": "pytest -q",
              "kisitlar": "k" * 300, "neden": "n"}
        room = paralel.part_room(st)
        self.assertIn(f"at most {room} characters together", paralel.plan_prompt(st))
        contract = {"metin": "m" * (room // 2 - 10), "dosyalar": ["ortak.py"]}
        p = dict(part("P1", ["a.py"], check="pytest -q a.py"), hedef="")
        p["hedef"] = "g" * (room - len(contract["metin"]) - len("ortak.py" + "a.py" + p["kontrol"]))
        size = len(paralel.part_prompt({**st, "sozlesme": contract}, p, "h1", f"{paralel.BRANCH_ROOT}/{st['grup']}/h1"))
        self.assertLessEqual(size, launch.MAX_TASK)
        self.assertGreater(size, launch.MAX_TASK - 400)  # the number is not needlessly small

    def test_parts_are_told_that_other_tests_run_at_the_same_time(self):
        st = {"grup": "g", "baslik": "b", "hedef": "h", "kontrol": "pytest -q"}
        self.assertIn("no fixed port", paralel.plan_prompt(st))
        p, branch = part("P1", ["a.py"]), f"{paralel.BRANCH_ROOT}/g/h1"
        text = paralel.part_prompt(st, p, "h1", branch)
        self.assertIn(paralel.SHARED_MAC_NOTE, text)
        # a split approved before the note existed: the note is dropped, the prompt still fits
        full = dict(p, hedef=p["hedef"] + "g" * (launch.MAX_TASK - len(text) + 10))
        text = paralel.part_prompt(st, full, "h1", branch)
        self.assertNotIn(paralel.SHARED_MAC_NOTE, text)
        self.assertLessEqual(len(text), launch.MAX_TASK)

    def test_the_merge_card_puts_the_risky_files_first_in_both_languages(self):
        def row(path, lines=()):
            return {"yol": path, "hatlar": list(lines), "sozlesme": False}
        st = {"grup": "g", "proje": "blog", "baslik": "b", "kontrol": "pytest -q", "parcalar": [], "hatlar": [],
              "birlestirme": {"liste_disi": [
                  {"hat": "h1", "parcalar": ["P1"], "n": 45, "dosyalar": [row(f"n{i}") for i in range(30)]},
                  {"hat": "h2", "parcalar": ["P2"], "n": 1, "dosyalar": [row("a.py", ["h1"])]},
                  {"hat": "h3", "parcalar": ["P3"], "hata": True}]}}
        for lang, first, more, unread in (("tr", "başka hat da", "35 dosya daha", "liste karşılaştırması eksik"),
                                          ("en", "another line also", "35 more files", "comparison is incomplete")):
            cfg = names.canon_config({"vault_ofis": "/nonexistent", "dil": lang, "projects": {}})
            text = paralel.merge_card(cfg, "/nonexistent", st, NOW)
            self.assertLess(text.index("- Hat h2" if lang == "tr" else "- Line h2"), text.index("`n0`"))
            for part_ in (first, more, unread):
                self.assertIn(part_, text)
        old = paralel.merge_card(names.canon_config({"vault_ofis": "/nonexistent", "projects": {}}), "/nonexistent",
                                 {**st, "birlestirme": {}}, NOW)
        self.assertIn("- Karşılaştırılmadı.", old)

    def test_config(self):
        self.assertEqual(paralel.ayarlar({}), {"acik": False, "projeler": [], "max_parca": 2})
        self.assertEqual(paralel.ayarlar({"paralel": {"acik": True, "projeler": ["a", "B!"], "max_parca": 9}}),
                         {"acik": True, "projeler": ["a"], "max_parca": 2})
        self.assertIsNotNone(paralel.izin_reddi({"paralel": {"acik": True, "projeler": ["a"]}}, "b"))
        self.assertIsNone(paralel.izin_reddi({"paralel": {"acik": True, "projeler": ["a"]}}, "a"))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.root = os.path.join(base, "ajan-ofisi")
        self.durum = os.path.join(self.root, "durum")
        self.project = os.path.join(base, "Dev", "alistirma")
        self.vault = os.path.join(base, "vault", "OFIS")
        self.projects_dir = os.path.join(base, "projects")
        for d in (self.root, self.project, self.vault):
            os.makedirs(d)
        git(self.project, "init", "-q", "-b", "main")
        with open(os.path.join(self.project, "README"), "w") as f:
            f.write("alistirma\n")
        with open(os.path.join(self.project, "ortak.py"), "w") as f:
            f.write("X = 1\n")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "-m", "ilk")
        self.head = git(self.project, "rev-parse", "HEAD").strip()
        self.fake = fakes.FakeClaude(os.path.join(base, "fake"))
        # the old Turkish config as input; launch.load gives it canonical (here: canon_config)
        self.cfg = names.canon_config({"ceo_session": "ofis-ceo", "vault_ofis": self.vault, "default_budget_usd": 3,
                    "projects": {"alistirma": {"path": self.project}, "blog": {"path": self.project}},
                    "tiers": TIERS, "default_tier": "genel",
                    "default_max_calls": {"kod": 120, "inceleme": 60, "planlama": 60, "genel": 40, "kolay": 15},
                    "kontrol_timeout_s": 30, "paralel": {"acik": True, "projeler": ["alistirma"], "max_parca": 2}})
        self.cli = claude_cli.ClaudeCLI(claude_bin=self.fake.path, cache_seconds=0)
        self.t = 1000.0
        kw = {"clock": lambda: self.t, "sleep": lambda s: None, "find_attempts": 3}
        self.ceo = ceo.CeoController(self.cli, self.root, "ofis-ceo", self.durum, self.projects_dir, **kw)
        self.po = postoffice.PostOffice(self.cfg, self.cli, self.ceo, self.durum, self.projects_dir,
                                        now=lambda: NOW, channel_kwargs=kw, log=io.StringIO(), clock=lambda: self.t)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *argv, cwd=None):
        out, err = io.StringIO(), io.StringIO()
        code = ofis.main(["ofis.py", *argv], cfg=self.cfg, durum_dir=self.durum, claude_bin=self.fake.path,
                         now=lambda: NOW, out=out, err=err, cwd=cwd or self.project)
        return code, out.getvalue(), err.getvalue()

    def ok(self, *argv, **kw):
        code, out, err = self.run_cli(*argv, **kw)
        self.assertEqual(code, 0, err)
        try:
            return json.loads(out)
        except ValueError:
            return out

    def refused(self, *argv):
        code, out, err = self.run_cli(*argv)
        self.assertEqual(code, 1, out)
        self.assertTrue(err.startswith("REFUSED: "), err)
        return err

    def draft(self, name, data):
        folder = os.path.join(self.durum, "taslak")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) if not isinstance(data, str) else data)
        return path

    def request(self, **extra):
        data = {"proje": "alistirma", "baslik": "Üç modül", "hedef": "Üç küçük modül yazılsın.",
                "kontrol": "python3 -c 'import a, b'", **extra}
        return self.ok("paralel", "iste", "--dosya", self.draft("p.json", data))

    def status(self, name):
        return jobs.load(self.vault, name).meta[K.STATUS]

    def state(self, grup):
        return paralel.load_state(self.durum, grup)

    def report(self, name, tur, text, cwd=None):
        rec = records.load(self.durum, name)
        fakes.reopenings_delivered(self.durum)
        self.ok("bildir", "--oturum", rec[K.SESSION], "--tur", tur, text, cwd=cwd or rec[K.WORKDIR])
        self.po.process_inbox()

    def ceo_queue(self):
        return [q["text"] for q in self.ceo.queue()]

    def card(self, name):
        with open(os.path.join(self.vault, V.DECISIONS, name), encoding="utf-8") as f:
            return f.read()

    def answer(self, note, text):
        return self.ok("cevapla", note, text)

    def starts(self):
        return [c for c in self.fake.calls() if c["args"][:2] == ["--bg", "--name"] and c["args"][2] != "ofis-ceo"]

    def plan(self, parts):
        """Request → the planlama job starts → it reports the block → the split card."""
        out = self.request()
        grup = out["grup"]
        self.assertEqual(self.po.dispatch(), [out["plan_isi"]])
        self.report(out["plan_isi"], "bitti", block(parts))
        self.po.dispatch()
        return grup, out["plan_isi"]

    def work(self, name, files):
        """The part's session writes its files in its worktree."""
        folder = records.load(self.durum, name)[K.WORKDIR]
        for path, text in files.items():
            full = os.path.join(folder, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w") as f:
                f.write(text)
        return folder

    def finish(self, name, files):
        self.work(name, files)
        self.report(name, "bitti", "Parça bitti; test geçti.")
        self.assertEqual(self.status(name), S.CHECKING)
        self.po.kontrol.run_pending()
        return self.status(name)


class RequestTest(Base):
    def test_a_request_writes_the_state_and_one_planlama_job(self):
        out = self.request()
        st = self.state(out["grup"])
        self.assertEqual(st["durum"], "plan")
        rec = records.load(self.durum, out["plan_isi"])
        self.assertEqual((rec[K.TIER], rec[K.PARALLEL], rec[K.PARALLEL_ROLE], rec[K.GROUP]),
                         (T.PLANNING, out["grup"], names.PARALLEL_ROLE.PLAN, out["grup"]))
        self.assertIsNone(kontrol.load(self.durum, out["plan_isi"]), "the combined Kontrol is not the plan's Kontrol")
        self.assertFalse(os.path.exists(os.path.join(self.durum, "taslak", "p.json")))

    def test_refusals(self):
        self.cfg[P][P.ENABLED] = False
        self.assertIn("kapalı", self.refused("paralel", "iste", "--dosya", self.draft("a.json", {
            "proje": "alistirma", "baslik": "x", "hedef": "y", "kontrol": "pytest -q"})))
        self.cfg[P][P.ENABLED] = True
        self.assertIn("açık değil", self.refused("paralel", "iste", "--dosya", self.draft("b.json", {
            "proje": "blog", "baslik": "x", "hedef": "y", "kontrol": "pytest -q"})))
        self.assertIn(f"{names.BRIEF_KEYS.CHECK} gerekli", self.refused("paralel", "iste", "--dosya", self.draft("c.json", {
            "proje": "alistirma", "baslik": "x", "hedef": "y"})))
        self.assertIn("hiç başarısız olamaz", self.refused("paralel", "iste", "--dosya", self.draft("d.json", {
            "proje": "alistirma", "baslik": "x", "hedef": "y", "kontrol": "true"})))
        self.assertIn("bilinmeyen", self.refused("paralel", "iste", "--dosya", self.draft("e.json", {
            "proje": "alistirma", "baslik": "x", "hedef": "y", "kontrol": "pytest -q", "katman": "kod"})))

    def test_a_project_session_may_not_run_it(self):
        self.assertIn("paralel", launch.DENIED_COMMANDS)

    def test_the_plan_prompt_carries_the_split_rules_and_its_done_notice_is_withheld(self):
        out = self.request()
        self.po.dispatch()
        prompt = self.starts()[-1]["args"][-1]
        self.assertIn("ofis-parcalar", prompt)
        self.assertIn("python3 -c 'import a, b'", prompt)
        self.report(out["plan_isi"], "bitti", "blok yok")
        self.assertEqual(self.status(out["plan_isi"]), S.DONE)
        self.assertFalse(any("işi bitti" in t for t in self.ceo_queue()), self.ceo_queue())
        self.po.dispatch()
        st = self.state(out["grup"])
        self.assertEqual((st["durum"], st["durdu_nedeni"]), ("durdu", "bolme"))
        self.assertTrue(any("bölmesi okunamadı" in t for t in self.ceo_queue()))


class FlowTest(Base):
    PARTS = [part("P1", ["a.py"]), part("P2", ["b.py"]), part("P3", ["a.py", "c.py"], check="grep -q P3 c.py")]

    def test_the_split_card_and_its_evidence(self):
        grup, plan_job = self.plan(self.PARTS)
        st = self.state(grup)
        self.assertEqual(st["durum"], "bolme-karti")
        self.assertEqual([ln["parcalar"] for ln in st["hatlar"]], [["P1", "P3"], ["P2"]])
        text = self.card(st["bolme_karti"])
        self.assertIn(f"{K.KIND}: {names.KIND.PARALLEL_SPLIT}", text)
        self.assertIn("P1 ile P3 aynı dosyalara dokunuyor (a.py)", text)
        self.assertIn("aynı anda en çok 2 parça", text)
        self.assertIn("- A) Onaylıyorum", text)
        self.assertTrue(any("bölmesi hazır" in t and "cevabı sen verme" in t for t in self.ceo_queue()))
        cards = [d for d in office_state.pending_decisions(self.vault) if d["kind"] == names.KIND.PARALLEL_SPLIT]
        self.assertEqual([o["kod"] for o in cards[0]["options"]], ["A", "B"])
        self.assertTrue(any(e["title"] == "Hatlar" for e in cards[0]["evidence"]))
        self.assertFalse(any(records.server_value(self.durum, n[:-5], K.PARALLEL_ROLE) == names.PARALLEL_ROLE.PART
                             for n in os.listdir(os.path.join(self.durum, names.STATE_DIRS.JOBS))), "nothing starts before the card")

    def test_free_text_goes_to_the_ceo_and_no_closes_it(self):
        grup, _ = self.plan(self.PARTS)
        out = self.answer(self.state(grup)["bolme_karti"], "P3 olmasın, gerisi tamam")
        self.assertEqual((out["durum"], out[names.OUTPUT_KEYS.APPROVED]), ("ceo", False))
        grup2, _ = self.plan([part("P1", ["x.py"]), part("P2", ["y.py"])])
        self.assertEqual(self.answer(self.state(grup2)["bolme_karti"], "Hayır")["durum"], "iptal")  # the group's state
        self.refused("cevapla", self.state(grup2)["bolme_karti"], "Onaylıyorum")

    def test_the_whole_flow(self):
        grup, plan_job = self.plan(self.PARTS)
        self.assertEqual(self.answer(self.state(grup)["bolme_karti"], "A) Onaylıyorum — parçalar başlasın")["durum"],
                         "onaylandi")
        started = self.po.dispatch()
        st = self.state(grup)
        self.assertEqual(st["durum"], "parcalar")
        self.assertEqual(st["taban"], self.head)
        job_of = {p["kod"]: p["is"] for p in st["parcalar"]}
        self.assertEqual(started, [job_of["P1"]])
        self.assertEqual(self.po.dispatch(), [job_of["P2"]], "the second line starts while P1 works (one per pass)")
        self.assertEqual(self.po.dispatch(), [], "P3 waits for P1 on its line")
        self.assertEqual(records.load(self.durum, job_of["P3"])[K.DEPENDS_ON], job_of["P1"])
        # each part runs in its own office worktree inside the project, never in the project folder itself
        h1 = os.path.join(self.project, ".claude", "worktrees", f"{grup}-h1")
        h2 = os.path.join(self.project, ".claude", "worktrees", f"{grup}-h2")
        cwds = {c["args"][2]: c["cwd"] for c in self.starts()}
        self.assertEqual(os.path.realpath(cwds[records.load(self.durum, job_of["P1"])[K.SESSION]]), h1)
        self.assertEqual(os.path.realpath(cwds[records.load(self.durum, job_of["P2"])[K.SESSION]]), h2)
        self.assertNotIn("--worktree", self.starts()[-1]["args"])
        self.assertEqual(git(h1, "rev-parse", "--abbrev-ref", "HEAD").strip(), f"{paralel.BRANCH_ROOT}/{grup}/h1")
        self.assertEqual(records.load(self.durum, job_of["P1"])[K.WORKDIR], h1)
        # a report from the project folder is not the part's
        self.work(job_of["P1"], {"a.py": "P1 = 1\n"})
        rec = records.load(self.durum, job_of["P1"])
        self.ok("bildir", "--oturum", rec[K.SESSION], "--tur", "bitti", "bitti", cwd=self.project)
        self.po.process_inbox()
        self.assertEqual(self.status(job_of["P1"]), S.RUNNING)
        self.assertEqual(self.finish(job_of["P1"], {"a.py": "P1 = 1\n"}), S.DONE)
        self.assertEqual(self.po.dispatch(), [job_of["P3"]])
        self.assertEqual(os.path.realpath(records.load(self.durum, job_of["P3"])[K.WORKDIR]), h1)
        self.assertEqual(self.finish(job_of["P2"], {"b.py": "P2 = 2\n"}), S.DONE)
        self.assertEqual(self.finish(job_of["P3"], {"c.py": "P3 = 3\n", "a.py": "P1 = 1\nimport c\n"}), S.DONE)
        self.assertFalse(any("işi bitti" in t for t in self.ceo_queue()), "the parts' done notices are withheld")
        self.po.dispatch()
        self.assertEqual(self.state(grup)["durum"], "birlestiriliyor")
        self.po.birlestirici.run_pending()
        st = self.state(grup)
        self.assertEqual(st["durum"], "birlestirme-karti", st.get("hatalar"))
        m = st["birlestirme"]
        self.assertEqual((m["birlesen"], m["cakismalar"], m["kontrol"]["cikis"]), (["h1", "h2"], [], 0))
        merged = m["klasor"]
        for name in ("a.py", "b.py", "c.py"):
            self.assertTrue(os.path.isfile(os.path.join(merged, name)), name)
        # the project's own branch and folder are untouched; the office committed only on its own branches
        self.assertEqual(git(self.project, "rev-parse", "main").strip(), self.head)
        self.assertFalse(os.path.exists(os.path.join(self.project, "a.py")))
        self.assertEqual(git(self.project, "log", "--format=%an", "-1", f"{paralel.BRANCH_ROOT}/{grup}/h1").strip(), "Ofis")
        text = self.card(st["birlestirme_karti"])
        self.assertIn(f"{K.KIND}: {names.KIND.PARALLEL_MERGE}", text)
        self.assertIn("GEÇTİ", text)
        self.assertIn("Kontrol geçti (çıkış 0,", text)
        self.assertIn("Yok: her hat yalnız listesindeki dosyaları değiştirdi.", text)
        cards = [d for d in office_state.pending_decisions(self.vault) if d["kind"] == names.KIND.PARALLEL_MERGE]
        self.assertTrue(any(e["title"] == "Değişiklik özeti" and "a.py" in e["text"] for e in cards[0]["evidence"]))
        self.assertIn(f"git merge --no-ff {paralel.BRANCH_ROOT}/{grup}/birlesik-1", text)
        self.assertTrue(any("birleştirildi, onay bekliyor" in t for t in self.ceo_queue()))
        # no group report before the card is answered
        self.po.process_karne()
        self.assertFalse(rapor.read_report(self.vault, grup))
        out = self.answer(st["birlestirme_karti"], "B) Onaylıyorum — çalışma kopyalarını kaldır (dallar kalır)")
        self.assertEqual((out["durum"], out["temizlik"]), ("bitti", "istendi"))
        self.po.dispatch()
        self.assertFalse(os.path.exists(h1) or os.path.exists(h2) or os.path.exists(merged))
        self.assertIn(f"{paralel.BRANCH_ROOT}/{grup}/h1", git(self.project, "branch", "--list", f"{paralel.BRANCH_ROOT.split('/')[0]}/*"), "branches stay")
        self.assertEqual(self.state(grup)["temizlik"], "yapildi")
        self.po.process_karne()
        report = rapor.read_report(self.vault, grup)["metin"]
        self.assertIn("## Paralel iş", report)
        self.assertIn("— Üç modül (", report)
        self.assertIn(f"[[{jobs.stem(plan_job)}]]", report)
        self.assertEqual(sum(1 for t in self.ceo_queue() if f"Rapor: [[{grup}]]" in t), 1)

    def test_the_contract_reaches_every_part_and_a_file_outside_the_list_is_on_the_merge_card(self):
        out = self.request()
        grup = out["grup"]
        self.po.dispatch()
        data = {"parcalar": [part("P1", ["a.py"]), part("P2", ["b.py"])],
                "sozlesme": {"metin": "tutar_kurus: int, kuruş", "dosyalar": ["ortak.py"]}}
        self.report(out["plan_isi"], "bitti", "```ofis-parcalar\n" + json.dumps(data) + "\n```")
        self.po.dispatch()
        split = self.card(self.state(grup)["bolme_karti"])
        self.assertIn("> tutar_kurus: int, kuruş", split)
        self.assertIn("Tutan dosyalar: `ortak.py`", split)
        self.answer(self.state(grup)["bolme_karti"], "Onaylıyorum")
        self.po.dispatch()
        self.po.dispatch()
        prompts = [c["args"][-1] for c in self.starts()[-2:]]
        for text in prompts:
            self.assertIn("tutar_kurus: int, kuruş", text)
            self.assertIn("ortak.py", text)
        job_of = {p["kod"]: p["is"] for p in self.state(grup)["parcalar"]}
        self.finish(job_of["P1"], {"a.py": "P1\n", "ortak.py": "X = 2\n", "çok yeni.py": "1\n",
                                    ".claude/tsc-cache/x/edited.log": "hook\n"})  # a hook's leftovers are not a change
        self.finish(job_of["P2"], {"b.py": "P2\n"})
        self.po.dispatch()
        self.po.birlestirici.run_pending()
        st = self.state(grup)
        self.assertEqual(st["durum"], "birlestirme-karti")  # a warning, never a stop
        self.assertEqual(st["birlestirme"]["cakismalar"], [])
        self.assertEqual([f["yol"] for f in st["birlestirme"]["liste_disi"][0]["dosyalar"]], ["ortak.py", "çok yeni.py"])
        merge = self.card(st["birlestirme_karti"])
        self.assertIn("Onayladığın listelerin dışında 2 dosya değişti.", merge)
        self.assertIn("- Hat h1 (P1): `ortak.py` — **ortak sözleşme dosyası**", merge)
        self.assertTrue(any("listede olmayan 2 dosya değişmiş" in t for t in self.ceo_queue()))

    def test_a_conflict_is_recorded_and_the_kontrol_does_not_run(self):
        grup, _ = self.plan([part("P1", ["a.py"]), part("P2", ["b.py"])])
        self.answer(self.state(grup)["bolme_karti"], "Onaylıyorum")
        self.po.dispatch()
        self.po.dispatch()
        job_of = {p["kod"]: p["is"] for p in self.state(grup)["parcalar"]}
        # both parts also changed a file outside their list: the merge conflicts there
        self.finish(job_of["P1"], {"a.py": "P1\n", "ortak.py": "X = 'P1'\n"})
        self.finish(job_of["P2"], {"b.py": "P2\n", "ortak.py": "X = 'P2'\n"})
        self.po.dispatch()
        self.po.birlestirici.run_pending()
        m = self.state(grup)["birlestirme"]
        self.assertEqual(m["cakismalar"][0]["hat"], "h2")
        self.assertIn("ortak.py", m["cakismalar"][0]["dosyalar"])
        self.assertNotIn("kontrol", m)
        text = self.card(self.state(grup)["birlestirme_karti"])
        self.assertIn("Kontrol çalıştırılmadı: birleştirmede çakışma var", text)
        self.assertIn(f"{K.CHECK}: {names.CHECK_RESULT.FAILED}", text)  # before R0 the card wrote "gecmedi"

    def test_the_part_cap_holds_but_the_folder_limit_does_not(self):
        self.cfg["max_running"] = 5
        grup, _ = self.plan([part("P1", ["a.py"]), part("P2", ["b.py"]), part("P3", ["c.py"])])
        self.answer(self.state(grup)["bolme_karti"], "evet")
        # a normal job of the same project works in the project folder meanwhile
        other = self.ok("ekle", "--proje", "alistirma", "--baslik", "Başka iş", "--hedef", "Oku.")[names.OUTPUT_KEYS.JOB]
        started = []
        for _ in range(5):
            started += self.po.dispatch()
        job_of = {p["kod"]: p["is"] for p in self.state(grup)["parcalar"]}
        self.assertIn(other, started)
        self.assertEqual(sorted(n for n in started if n != other), sorted([job_of["P1"], job_of["P2"]]))
        self.assertEqual(self.status(job_of["P3"]), S.QUEUED)
        gate = dispatcher.start_gate(self.cfg, self.durum)
        with self.assertRaises(dispatcher.LimitReached) as e:
            gate(jobs.load(self.vault, job_of["P3"]))
        self.assertIn("en çok 2 paralel parça", str(e.exception))
        self.finish(job_of["P1"], {"a.py": "P1\n"})
        self.assertEqual(self.po.dispatch(), [job_of["P3"]])

    def test_two_concurrent_starts_never_exceed_the_part_cap(self):
        # the cap is checked in the start gate under the job lock, in the same critical section that sets the job
        # baslatiliyor (launch.start_job), and part_count counts baslatiliyor: two starters cannot share a free slot
        import threading
        self.cfg[P][P.MAX_PARTS] = 1
        grup, _ = self.plan([part("P1", ["a.py"]), part("P2", ["b.py"])])
        self.answer(self.state(grup)["bolme_karti"], "Onaylıyorum")
        self.po.paralel.advance()  # the parts are written; nothing started yet
        job_of = [p["is"] for p in self.state(grup)["parcalar"]]
        self.assertEqual([self.status(n) for n in job_of], [S.QUEUED, S.QUEUED])
        barrier, results = threading.Barrier(2), {}

        def start(name):
            barrier.wait()
            try:
                ofis.start_job(self.cfg, name, self.durum, claude_bin=self.fake.path, now=NOW)
                results[name] = "started"
            except dispatcher.LimitReached:
                results[name] = "limit"
        threads = [threading.Thread(target=start, args=(n,)) for n in job_of]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        self.assertEqual(sorted(results.values()), ["limit", "started"], results)
        self.assertEqual(sorted(self.status(n) for n in job_of), sorted([S.RUNNING, S.QUEUED]))

    def test_a_stuck_part_stops_the_group_and_only_complete_lines_merge(self):
        grup, _ = self.plan([part("P1", ["a.py"]), part("P2", ["b.py"])])
        self.answer(self.state(grup)["bolme_karti"], "Onaylıyorum")
        self.po.dispatch()
        self.po.dispatch()
        job_of = {p["kod"]: p["is"] for p in self.state(grup)["parcalar"]}
        self.finish(job_of["P1"], {"a.py": "P1\n"})
        self.report(job_of["P2"], "tikandi", "Yapamadım.")
        self.po.dispatch()
        st = self.state(grup)
        self.assertEqual((st["durum"], st["durdu_nedeni"]), ("durdu", "parca"))
        self.assertTrue(any("paralel işi durdu" in t for t in self.ceo_queue()))
        self.refused("paralel", "temizle", grup)
        self.assertEqual(self.ok("paralel", "karar", grup, "birlestir")["durum"], "birlestiriliyor")
        self.po.dispatch()  # the engine hands it to the merge worker
        self.po.birlestirici.run_pending()
        m = self.state(grup)["birlestirme"]
        self.assertEqual(m["birlesen"], ["h1"])
        self.assertTrue(os.path.isfile(os.path.join(m["klasor"], "a.py")))
        self.assertFalse(os.path.exists(os.path.join(m["klasor"], "b.py")))
        self.assertIn("Birleşmeyen parçalar: P2", self.card(self.state(grup)["birlestirme_karti"]))

    def test_cancel_closes_the_card_and_the_queued_parts(self):
        grup, _ = self.plan([part("P1", ["a.py"]), part("P2", ["a.py"])])
        self.answer(self.state(grup)["bolme_karti"], "Onaylıyorum")
        self.po.dispatch()
        job_of = {p["kod"]: p["is"] for p in self.state(grup)["parcalar"]}
        out = self.ok("paralel", "karar", grup, "iptal")
        self.assertEqual(out["calisan_isler"], [job_of["P1"]])
        self.assertEqual(self.status(job_of["P2"]), S.CANCELLED)
        self.assertEqual(self.state(grup)["durum"], "iptal")  # the group's own state (internal)
        self.assertIn(grup, self.ok("paralel", "durum"))

    def test_cleanup_after_cancel_keeps_the_unmerged_work_on_its_branch(self):
        grup, _ = self.plan([part("P1", ["a.py"]), part("P2", ["b.py"])])
        self.answer(self.state(grup)["bolme_karti"], "Onaylıyorum")
        self.po.dispatch()
        job_of = {p["kod"]: p["is"] for p in self.state(grup)["parcalar"]}
        folder = self.work(job_of["P1"], {"a.py": "yarım iş\n"})
        self.ok("iptal", job_of["P1"])
        self.ok("paralel", "karar", grup, "iptal")
        out = self.ok("paralel", "temizle", grup)
        self.assertEqual(out["hatalar"], [])
        self.assertFalse(os.path.exists(folder))
        self.assertEqual(git(self.project, "show", f"{paralel.BRANCH_ROOT}/{grup}/h1:a.py"), "yarım iş\n")
        self.assertEqual(git(self.project, "rev-parse", "main").strip(), self.head)

    def test_a_choice_with_a_condition_goes_to_the_ceo(self):
        self.assertEqual(paralel._choice("A", paralel.TUR_BOLME), "A")
        self.assertEqual(paralel._choice("b)", paralel.TUR_BOLME), "B")
        self.assertEqual(paralel._choice("A) Onaylıyorum — parçalar başlasın", paralel.TUR_BOLME), "A")
        self.assertEqual(paralel._choice("A - ama P3 olmasın", paralel.TUR_BOLME), "")
        self.assertEqual(paralel._choice("B: kopyaları şimdi silme", paralel.TUR_BIRLESTIRME), "")
        grup, _ = self.plan([part("P1", ["a.py"]), part("P2", ["b.py"])])
        self.assertEqual(self.answer(self.state(grup)["bolme_karti"], "A - ama P2 olmasın")["durum"], "ceo")

    def test_a_merge_failure_stops_once_and_can_be_retried(self):
        grup, _ = self.plan([part("P1", ["a.py"]), part("P2", ["b.py"])])
        self.answer(self.state(grup)["bolme_karti"], "Onaylıyorum")
        self.po.dispatch()
        self.po.dispatch()
        job_of = {p["kod"]: p["is"] for p in self.state(grup)["parcalar"]}
        self.finish(job_of["P1"], {"a.py": "P1\n"})
        self.finish(job_of["P2"], {"b.py": "P2\n"})
        self.po.dispatch()
        real = paralel._write_card
        paralel._write_card = lambda *a: (_ for _ in ()).throw(paralel.Refused("Kararlar bozuk"))
        try:
            self.po.birlestirici.run_pending()
        finally:
            paralel._write_card = real
        st = self.state(grup)
        self.assertEqual((st["durum"], st["durdu_nedeni"]), ("durdu", "birlestirme"))
        self.assertEqual([m["dal"] for m in st["birlestirmeler"]], [f"{paralel.BRANCH_ROOT}/{grup}/birlesik-1"],
                         "the integration copy is recorded before it is made, so cleanup finds it")
        self.po.dispatch()
        self.po.birlestirici.run_pending()
        self.assertEqual(self.state(grup)["durum"], "durdu", "no endless retry")
        self.assertEqual(len(self.state(grup)["birlestirmeler"]), 1)
        self.assertEqual(self.ok("paralel", "karar", grup, "yeniden")["durum"], "birlestiriliyor")
        self.po.dispatch()
        self.po.birlestirici.run_pending()
        self.assertEqual(self.state(grup)["durum"], "birlestirme-karti")

    def test_a_queued_job_without_its_record_role_never_starts_as_a_plain_job(self):
        out = self.request()
        records.update(self.durum, out["plan_isi"], {K.PARALLEL: "", K.PARALLEL_ROLE: ""})
        with self.assertRaises(dispatcher.LimitReached):
            ofis.start_job(self.cfg, out["plan_isi"], self.durum, claude_bin=self.fake.path, now=NOW)
        self.assertEqual(self.status(out["plan_isi"]), S.QUEUED)

    def test_a_part_does_not_start_while_its_line_is_busy_or_the_group_stopped(self):
        grup, _ = self.plan([part("P1", ["a.py"]), part("P2", ["a.py"])])
        self.answer(self.state(grup)["bolme_karti"], "Onaylıyorum")
        self.po.dispatch()
        job_of = {p["kod"]: p["is"] for p in self.state(grup)["parcalar"]}
        self.assertEqual(self.status(job_of["P1"]), S.RUNNING)
        self.assertIn("aynı hattın P1", self.refused("baslat", job_of["P2"]))
        st = self.state(grup)
        st.update(durum="durdu", durdu_nedeni="ekleme")
        paralel.save_state(self.durum, st)
        self.ok("iptal", job_of["P1"])
        self.assertIn("parça başlatılmaz", self.refused("baslat", job_of["P2"]))

    def test_a_part_never_escalates_and_is_not_started_with_worktree(self):
        grup, _ = self.plan([part("P1", ["a.py"]), part("P2", ["b.py"])])
        self.answer(self.state(grup)["bolme_karti"], "Onaylıyorum")
        self.po.dispatch()
        job_of = {p["kod"]: p["is"] for p in self.state(grup)["parcalar"]}
        self.assertIn("--worktree", self.refused("baslat", job_of["P2"], "--worktree"))
        for _ in range(2):
            self.report(job_of["P1"], "bitti", "bitti")  # a.py was never written: the Kontrol fails
            self.po.kontrol.run_pending()
            if self.status(job_of["P1"]) != S.RUNNING:
                break
        self.assertEqual(self.status(job_of["P1"]), S.STUCK)
        self.assertFalse(records.server_value(self.durum, job_of["P1"], "yukseltildi"))
        self.assertTrue(any("ayrı bir çalışma kopyasında" in t for t in self.ceo_queue()))

    def test_queue_limit_counts_one_entry_per_parallel_job(self):
        self.cfg["max_queued_per_project"] = 2
        grup, _ = self.plan([part("P1", ["a.py"]), part("P2", ["a.py"]), part("P3", ["a.py"])])
        self.answer(self.state(grup)["bolme_karti"], "Onaylıyorum")
        self.po.dispatch()
        self.assertEqual(len(self.state(grup)["parcalar"]), 3)
        self.assertIsNone(dispatcher.queue_full(self.cfg, self.vault, "alistirma"))


class LaunchTest(Base):
    def test_an_office_worktree_must_be_inside_the_projects_worktree_folder(self):
        with self.assertRaises(launch.Refused):
            launch.office_worktree(self.project, self.project)
        outside = os.path.join(os.path.dirname(self.project), "x")
        os.makedirs(outside)
        with self.assertRaises(launch.Refused):
            launch.office_worktree(self.project, outside)
        path = os.path.join(self.project, ".claude", "worktrees", "g-h1")
        paralel.ensure_worktree(self.project, path, "ofis/paralel/g/h1", self.head)
        self.assertEqual(launch.office_worktree(self.project, path), path)
        self.assertEqual(paralel.ensure_worktree(self.project, path, "ofis/paralel/g/h1", self.head), path,
                         "an existing worktree on its branch is reused")
        with self.assertRaises(paralel.GitError):
            paralel.ensure_worktree(self.project, path, "ofis/paralel/g/h2", self.head)
        with self.assertRaises(paralel.GitError):
            paralel.ensure_worktree(self.project, outside, "ofis/paralel/g/h3", self.head)

    def test_a_symlinked_worktree_folder_is_refused(self):
        os.makedirs(os.path.join(self.project, ".claude"))
        elsewhere = os.path.join(os.path.dirname(self.project), "baska")
        os.makedirs(elsewhere)
        os.symlink(elsewhere, os.path.join(self.project, ".claude", "worktrees"))
        with self.assertRaises(paralel.GitError):
            paralel.ensure_worktree(self.project, os.path.join(self.project, ".claude", "worktrees", "g-h1"),
                                    "ofis/paralel/g/h1", self.head)
        self.assertEqual(os.listdir(elsewhere), [])

    def test_merge_drivers_from_the_config_are_turned_off(self):
        git(self.project, "config", "merge.kotu.driver", "touch /tmp/never %O")
        self.assertEqual(paralel.merge_overrides(self.project), ("merge.kotu.driver=false",))


class EnglishSpellingTest(Base):
    """names boundary (S4): both branch roots, the config block, the request keys and the state folder."""

    def test_both_branch_roots_are_office_branches(self):
        self.assertTrue(paralel.is_office_branch("ofis/paralel/g/h1"))
        self.assertTrue(paralel.is_office_branch("office/parallel/g/h1"))
        self.assertFalse(paralel.is_office_branch("main"))
        self.assertFalse(paralel.is_office_branch("ofis/paralelx/g"))
        path = os.path.join(self.project, ".claude", "worktrees", "g-h1")
        self.assertEqual(paralel.ensure_worktree(self.project, path, "office/parallel/g/h1", self.head), path)
        with self.assertRaises(paralel.GitError):
            paralel.ensure_worktree(self.project, os.path.join(self.project, ".claude", "worktrees", "g-h2"), "main",
                                    self.head)

    def test_english_config_keys(self):
        a = paralel.ayarlar({"parallel": {"enabled": True, "projects": ["blog"], "max_parts": 3}})
        self.assertEqual(a, {"acik": True, "projeler": ["blog"], "max_parca": 3})

    def test_english_request_keys_are_read(self):
        with self.assertRaises(paralel.Refused) as cm:
            paralel.iste({}, self.durum, {"project": "blog", "title": "x", "goal": "y", "check": "pytest -q",
                                          "nonsense": 1}, datetime(2026, 11, 27, 10))
        self.assertIn("nonsense", str(cm.exception))
        self.assertNotIn("goal", str(cm.exception).split("(")[0])

    def test_a_group_in_the_english_state_folder_is_listed_and_read(self):
        grup = "paralel-blog-1127-100000"
        folder = os.path.join(self.durum, "parallel", grup)
        os.makedirs(folder)
        with open(os.path.join(folder, paralel.STATE_FILE), "w", encoding="utf-8") as f:
            json.dump({"grup": grup, "durum": "plan"}, f)
        self.assertIn(grup, paralel.groups(self.durum))
        self.assertEqual(paralel.load_state(self.durum, grup)["durum"], "plan")


if __name__ == "__main__":
    unittest.main()
