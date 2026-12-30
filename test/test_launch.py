"""Tests for bin/launch.py. The real `claude` is never called; a fake script records its arguments."""
import json
import os
import re
import stat
import sys
import tempfile
import unittest
from unittest import mock
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fakes  # noqa: E402,F401 (isolates the job lock)
import launch  # noqa: E402
import kontrol  # noqa: E402
import names  # noqa: E402
import sorumlu  # noqa: E402

P = names.SESSION_PREFIX  # office- (the write form; old ofis- names stay valid)
K, RK, S, H, V = names.FM_KEYS, names.RECORD_KEYS, names.STATUS, names.HEADINGS, names.VAULT_DIRS


def fm(key, value):
    """A frontmatter line of a job note in the write form."""
    return f"{key}: {value}"

# Prints the line `claude --bg` prints; the name is the 3rd argument (--bg --name <name>).
FAKE_CLAUDE = """#!/bin/sh
printf '%s\\0' "$PWD" > "$FAKE_RECORD"
for a in "$@"; do printf '%s\\0' "$a" >> "$FAKE_RECORD"; done
echo "Starting background service…"
echo "backgrounded · abc12345 · $3"
"""


class LaunchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.dev = os.path.join(root, "Dev")
        self.project_dir = os.path.join(self.dev, "blog")
        self.zim = os.path.join(self.dev, "zim")
        self.vault_ofis = os.path.join(root, "vault", "OFIS")
        for d in (self.project_dir, self.zim, os.path.join(self.zim, "alt")):
            os.makedirs(d)
        self.record = os.path.join(root, "argv.txt")
        self.claude = os.path.join(root, "claude")
        self.write_fake(FAKE_CLAUDE)
        os.environ["FAKE_RECORD"] = self.record
        self.cfg = {
            "ceo_session": "ceo-test",
            "vault_folder": self.vault_ofis,
            "projects": {
                "blog": {"path": self.project_dir, "description": "test"},
                "zim": {"path": self.zim},
                "zimalt": {"path": os.path.join(self.zim, "alt")},
                "yok": {"path": os.path.join(self.dev, "olmayan")},
            },
        }
        self.now = datetime(2026, 11, 10, 16, 30, 5)

    def tearDown(self):
        self.tmp.cleanup()

    def write_fake(self, script):
        with open(self.claude, "w") as f:
            f.write(script)
        os.chmod(self.claude, os.stat(self.claude).st_mode | stat.S_IEXEC)

    def launch(self, project, task="git durumunu özetle", suffix="ab12"):
        return launch.launch(self.cfg, project, task, claude_bin=self.claude, now=self.now, suffix=suffix)

    def argv(self):
        with open(self.record) as f:
            return f.read().split("\0")[:-1]

    def notes(self):
        """Paths of every job note in the three job folders (nothing is written into the flat Isler folder)."""
        out = []
        V = names.VAULT_DIRS
        for folder in (V.QUEUED, V.ACTIVE, V.FINISHED, ""):
            path = os.path.join(self.vault_ofis, V.JOBS, folder)
            if os.path.isdir(path):
                out += [os.path.join(path, n) for n in os.listdir(path) if n.endswith(".md")]
        return sorted(out)

    def read_note(self, path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    # --- folder trust (2026-11-15) ---

    def trust(self, projects):
        config = os.path.join(self.tmp.name, "claude.json")
        with open(config, "w") as f:
            json.dump({"projects": projects}, f)
        os.environ["OFIS_CLAUDE_JSON"] = config
        self.addCleanup(fakes.isolate_claude_trust)
        return config

    def test_folder_trust_reads_the_folders_own_entry(self):
        real = os.path.realpath(self.project_dir)
        self.trust({real: {"hasTrustDialogAccepted": False}})
        self.assertIs(launch.folder_trusted(self.project_dir), False)
        self.trust({os.path.dirname(real): {"hasTrustDialogAccepted": True}})
        self.assertIs(launch.folder_trusted(self.project_dir), False)  # a trusted parent is not enough
        self.trust({real: {"hasTrustDialogAccepted": True}})
        self.assertIs(launch.folder_trusted(self.project_dir), True)
        os.environ["OFIS_CLAUDE_JSON"] = os.path.join(self.tmp.name, "yok.json")
        self.assertIsNone(launch.folder_trusted(self.project_dir))  # unreadable: claude decides

    def test_a_claude_that_never_ran_trusts_no_folder(self):
        with mock.patch.dict(os.environ, {"HOME": self.tmp.name}):
            del os.environ["OFIS_CLAUDE_JSON"]
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
            self.assertIs(launch.folder_trusted(self.project_dir), False)
            os.environ["CLAUDE_CONFIG_DIR"] = self.tmp.name  # its config is somewhere else: claude decides
            self.assertIsNone(launch.folder_trusted(self.project_dir))

    def test_an_untrusted_folder_is_refused_before_anything_is_recorded(self):
        self.trust({})
        job = launch.create_job(self.cfg, "blog", "Başlık", {"hedef": "Notun hedefi."}, now=self.now)
        with self.assertRaises(launch.Refused) as e:
            launch.start_job(self.cfg, job.name, claude_bin=self.claude, now=self.now, suffix="ab12")
        self.assertTrue(str(e.exception).startswith(launch.TRUST_REFUSAL))
        self.assertFalse(os.path.exists(self.record))
        self.assertIn(fm(K.STATUS, S.QUEUED), self.read_note(self.notes()[0]))

    # --- refusals: claude must never be called ---

    def assert_refused_without_launch(self, project, task="git durumunu özetle"):
        with self.assertRaises(launch.Refused):
            self.launch(project, task)
        self.assertFalse(os.path.exists(self.record), "claude must not be called")

    def test_zim_is_refused(self):
        self.assert_refused_without_launch("zim")

    def test_zim_subfolder_is_refused(self):
        self.assert_refused_without_launch("zimalt")

    def test_zim_via_symlink_is_refused(self):
        link_path = os.path.join(self.dev, "innocent")
        os.symlink(self.zim, link_path)
        self.cfg["projects"]["innocent"] = {"path": link_path}
        self.assert_refused_without_launch("innocent")

    def test_zim_name_variants_are_refused(self):
        for i, folder in enumerate(("ZİM", "Zim", "zim-old", "ZIM.bak", "zim_worktree")):
            path = os.path.join(self.tmp.name, f"v{i}", folder)
            os.makedirs(path)
            self.cfg["projects"][f"v{i}"] = {"path": path}
            with self.subTest(folder=folder):
                self.assert_refused_without_launch(f"v{i}")

    def test_zim_lookalike_names_are_allowed(self):
        path = os.path.join(self.dev, "zimbo")
        os.makedirs(path)
        self.cfg["projects"]["zimbo"] = {"path": path}
        self.launch("zimbo")  # does not raise

    def test_unregistered_project_is_refused(self):
        self.assert_refused_without_launch("kayitsiz")

    def test_invalid_project_name_is_refused(self):
        self.assert_refused_without_launch("../zim")

    def test_missing_folder_is_refused(self):
        self.assert_refused_without_launch("yok")

    def test_empty_and_long_task_are_refused(self):
        self.assert_refused_without_launch("blog", "   ")
        self.assert_refused_without_launch("blog", "x" * 4001)

    def test_task_starting_with_dash_is_refused(self):
        for task in ("--add-dir=/Users/x/Dev/zim", "--dangerously-skip-permissions", "  -p hi", "\n--model opus"):
            with self.subTest(task=task):
                self.assert_refused_without_launch("blog", task)

    def test_unwritable_vault_refuses_before_launch(self):
        os.makedirs(os.path.dirname(self.vault_ofis))
        with open(self.vault_ofis, "w") as f:  # a file where the folder should be
            f.write("x")
        self.assert_refused_without_launch("blog")

    # --- successful launch ---

    def test_successful_launch_arguments(self):
        result = self.launch("blog", "git durumunu özetle; $(rm -rf /)")
        lines = self.argv()
        self.assertEqual(os.path.realpath(lines[0]), os.path.realpath(self.project_dir))
        argv = lines[1:]
        self.assertEqual(argv[:3], ["--bg", "--name", f"{P}blog-1110-163005-ab12"])
        contract = argv[argv.index("--append-system-prompt") + 1]
        self.assertIn("'blog'", contract)
        self.assertIn(f"{P}blog-1110-163005-ab12", contract)
        self.assertEqual(argv[-1], "git durumunu özetle; $(rm -rf /)",
                         "the task is the last argument, passed as one argument, never through a shell")
        self.assertEqual(result["short_id"], "abc12345")
        self.assertEqual(result["name"], f"{P}blog-1110-163005-ab12")

    def contract(self):
        argv = self.argv()[1:]
        return " ".join(argv[argv.index("--append-system-prompt") + 1].split())

    def test_contract_reports_through_the_inbox_command_with_the_session_name(self):
        # Phase 0: idle background sessions are reaped, so peer messages to the CEO are lost and retries burn tokens.
        self.launch("blog", "x")
        contract = self.contract()
        self.assertIn(f"python3 {launch.OFIS_PY} {names.COMMANDS.REPORT} {names.FLAGS.SESSION} {P}blog-1110-163005-ab12 "
                      f"{names.FLAGS.KIND} {names.REPORT_KINDS.DONE} - <<'{names.REPORT_MARKER}'", contract)
        self.assertIn(names.PREFIXES.OWNER_ANSWER, contract)
        self.assertIn(names.PREFIXES.OWNER_ANNOUNCEMENT, contract)
        # the earlier (Turkish) heads are named too, so an answer queued before the English names reads the same
        self.assertIn("[Ofis · Sahibin cevabı]", contract)
        self.assertIn("[Ofis · Sahibin duyurusu]", contract)
        # plan "2. Aşama": the tokens are neutral, only the name is the owner's (neither the old-protocol head nor one
        # with the configured name)
        self.assertNotIn("[Ofis · Deniz'in", contract)
        self.assertNotIn("[Ofis · Selin'in", contract)
        # answers already queued in durum/giden may still carry the old heads: generic, never a hardcoded name
        self.assertIn("Older messages may also carry the owner's name in place of \"Sahibin\" (\"[Ofis · <name>'in cevabı]\", "
                      "\"[Ofis · <name>'in duyurusu]\"): they mean exactly the same as the two heads above.", contract)
        self.assertIn("the office (Ofis) of Selin, its owner", contract)  # the tests' owner (test/sahip_yasaklari.py)
        self.assertIn("end your turn and wait", contract)
        self.assertNotIn("30 seconds", contract)
        self.assertNotIn("up to 5 times", contract)

    def test_contract_keeps_the_work_in_the_given_folder(self):
        # Live trial 2026-11-11: a kod session made its own git worktree, so the server-run Kontrol (in the job's
        # folder) could never see the change, and the session then hung on a permission prompt.
        self.launch("blog", "x")
        contract = self.contract()
        self.assertIn("Work directly in your current working folder", contract)
        self.assertIn("never create a git worktree", contract)

    def test_contract_documents_only_the_quoted_heredoc_and_no_lossy_fallback(self):
        # Review finding 6: a double-quoted "<metin>" runs `command substitution`; ending the turn with the report as
        # final text loses it (nobody reads a project session's final text).
        self.launch("blog", "x")
        raw = self.argv()[1:]
        raw = raw[raw.index("--append-system-prompt") + 1]
        self.assertIn(f"<<'{names.REPORT_MARKER}'\n", raw)
        self.assertIn(f"\n{names.REPORT_MARKER}\n", raw, "the terminator stands alone at the start of its line")
        self.assertNotIn('"<metin>"', raw)
        self.assertNotIn("final text", raw)
        self.assertIn("run it once more", raw)
        self.assertIn(H.REPORT_FAILED, raw)

    def test_start_job_sends_a_given_task_instead_of_the_note(self):
        # phase 4: a workflow step's prompt is built by bin/akis.py from trusted data, not from the note
        job = launch.create_job(self.cfg, "blog", "Başlık", {"hedef": "Notun hedefi."}, now=self.now)
        launch.start_job(self.cfg, job.name, claude_bin=self.claude, suffix="ab12", now=self.now,
                         task="Akıştan gelen istem.")
        self.assertEqual(self.argv()[-1], "Akıştan gelen istem.")
        other = launch.create_job(self.cfg, "blog", "B", {"hedef": "x"}, now=self.now)
        with self.assertRaises(launch.Refused):
            launch.start_job(self.cfg, other.name, claude_bin=self.claude, task="-p evil")

    def test_a_job_starts_in_a_folder_that_is_not_a_git_repository(self):
        # the Ar-Ge workspace ~/Dev/ofis-arge is a plain folder (owner decision 2026-11-12): no base commit, no git state, and
        # the job still starts in that very folder with the usual contract
        import records
        arge = os.path.join(self.dev, "ofis-arge")
        os.makedirs(arge)
        with open(os.path.join(arge, "README.md"), "w") as f:
            f.write("# ofis-arge\n")
        self.cfg["projects"]["arge"] = {"path": arge, "description": "Ar-Ge", "notes": "Read-only research."}
        durum = os.path.join(self.tmp.name, "durum")
        self.assertEqual(launch.git_head(arge), "")
        job = launch.create_job(self.cfg, "arge", "Günlük Ar-Ge", {"hedef": "Araştır."}, tier="genel", now=self.now)
        out = launch.start_job(self.cfg, job.name, claude_bin=self.claude, suffix="ab12", now=self.now,
                               durum_dir=durum)
        self.assertEqual(out["name"], f"{P}arge-1110-163005-ab12")
        argv = self.argv()
        self.assertEqual(os.path.realpath(argv[0]), os.path.realpath(arge))  # claude ran in the folder itself
        rec = records.load(durum, job.name)
        self.assertEqual((rec[RK.PROJECT], rec[RK.BASE_COMMIT]), ("arge", ""))
        self.assertEqual(os.path.realpath(rec[RK.WORKDIR]), os.path.realpath(arge))
        for key in (RK.BASE_DIRTY, RK.BASE_DIRTY_STATE, RK.BASE_GIT_DIGEST):
            self.assertNotIn(key, rec)
        note = self.read_note(self.notes()[0])
        self.assertIn(fm(K.STATUS, S.RUNNING), note)  # the fake claude confirmed the start
        self.assertNotIn(f"{K.BASE_COMMIT}:", note)  # an empty value is not written

    def test_project_session_is_denied_the_ceo_commands_and_the_office_files(self):
        # Review finding 7: a project session must not answer, start, add, finish or cancel jobs, nor edit the office.
        self.launch("blog", "x")
        argv = self.argv()[1:]
        i = argv.index("--disallowedTools")
        rules = []
        for a in argv[i + 1:]:
            if a.startswith("--"):
                break
            rules.append(a)
        root = "//" + launch.ROOT.lstrip("/")
        vault = "//" + os.path.realpath(self.vault_ofis).lstrip("/")
        expected = [f"Edit({root}/**)", f"Write({root}/**)", f"Edit({vault}/**)", f"Write({vault}/**)"] + [
            f"Bash(python3 {launch.OFIS_PY} {cmd}:*)" for cmd in ("cevapla", "baslat", "ekle", "bitir", "iptal", "butce", "devam",
                                                                      "serbest", "bagimli", "akis",
                                                                      "akis-karar", "zamanla", "duyuru", "deneme-isaretle",
                                                                      "danisman-pilotu", "yakala", "hafiza-saglik",
                                                                      "talimat-denetimi", "sor", "studyo", "paralel",
                                                                      "ceo-yenile")] + ["EnterWorktree"] + [
            "Bash(security:*)", "Bash(/usr/bin/security:*)", "Bash(security *)", "Bash(/usr/bin/security *)"]
        # today's rules come first, exactly as before; every other spelling and the other command file follow
        # (bin/names.py: office.py and ofis.py run the same main; the English names are denied too)
        files = [launch.OFIS_PY] + [f for f in launch.CMD_FILES if f != launch.OFIS_PY]
        full = expected[:4] + [f"Bash(python3 {f} {c}:*)" for f in files for c in launch.DENIED_COMMANDS] + \
            expected[-5:]
        self.assertEqual(rules, full + launch.ACCOUNT_DENY + launch.PUSH_DENY + launch.LIGHT_DENY + ["Skill"])
        for rule in expected:
            self.assertIn(rule, rules)
        self.assertTrue(argv[i + 1 + len(rules)].startswith("--"), "the variadic list is closed by another option")
        self.assertEqual(argv[-1], "x")

    def test_the_vault_is_denied_by_its_real_path_too(self):
        # Phase 2 review finding 1a: limits, short id and folder are on the vault note; a session may not edit it.
        link = os.path.join(self.tmp.name, "kasa-link")
        os.makedirs(self.vault_ofis, exist_ok=True)
        os.symlink(self.vault_ofis, link)
        rules = launch.deny_rules(link)
        real = "//" + os.path.realpath(self.vault_ofis).lstrip("/")
        self.assertIn(f"Edit({real}/**)", rules)
        self.assertIn(f"Write({real}/**)", rules)

    def test_the_docstring_lists_every_denied_command(self):
        # Phase 2 review finding 11 (the write forms; the other spellings are named as a rule)
        import names
        text = launch.__doc__.split("--disallowedTools denies")[1].split("session_flags()")[0]
        for attr, entry in names.COMMANDS.entries().items():
            if attr != "REPORT":
                self.assertIn(entry.write(names.WRITE), text, attr)
        self.assertIn("every spelling", text)

    def test_launch_timeout_keeps_the_job_starting_with_an_unconfirmed_note(self):
        # Review finding 12: the session may be running; a later report from it must still apply.
        self.write_fake("#!/bin/sh\nexec sleep 5\n")
        old, launch.LAUNCH_TIMEOUT = launch.LAUNCH_TIMEOUT, 0.5
        try:
            with self.assertRaises(launch.Refused) as ctx:
                self.launch("blog")
        finally:
            launch.LAUNCH_TIMEOUT = old
        self.assertIn("unconfirmed", str(ctx.exception))
        [path] = self.notes()
        self.assertEqual(os.path.basename(os.path.dirname(path)), V.ACTIVE)
        text = self.read_note(path)
        self.assertIn(fm(K.STATUS, S.STARTING), text)
        self.assertIn("Başlatma doğrulanamadı", text)
        self.assertNotIn("bitis:", text)

    def test_contract_keeps_turkish_no_secrets_and_no_commit_rules(self):
        self.launch("blog", "x")
        contract = self.contract()
        self.assertIn("in Turkish", contract)
        self.assertIn("Never put secrets", contract)
        self.assertIn("Never commit or push", contract)

    def test_contract_explains_the_kontrol_failure_and_devam_messages(self):
        self.launch("blog", "x")
        contract = self.contract()
        self.assertIn(names.PREFIXES.CHECK_FAILED, contract)
        self.assertIn(names.PREFIXES.RESUME, contract)

    def test_a_kod_jobs_contract_asks_for_its_decisions_and_assumptions(self):
        # "önce kanıt" (plan, 2026-11-11): the kod session lists the decisions it took on its own in its bitti report
        tiers = {"code": {"model": "opus", "effort": "high"}, "general": {"model": "sonnet"}}
        self.cfg.update(tiers=tiers, default_tier="general")
        job = launch.create_job(self.cfg, "blog", "Giriş", {"hedef": "Düzelt.", "kontrol": "pytest -q"},
                                tier="kod", now=self.now)
        launch.start_job(self.cfg, job.name, claude_bin=self.claude, now=self.now, suffix="ab12")
        contract = self.contract()
        self.assertIn(H.DECISIONS_ASSUMPTIONS, contract)
        for part in ("defaults you chose", "out of scope", "conflicted"):
            self.assertIn(part, contract)
        # what was run and what was not checked (2026-12-30): asked for, so a gap is said instead of passed over
        self.assertIn(H.RUN_NOT_CHECKED, contract)
        self.assertIn("hardest to undo", contract)
        self.assertNotIn(H.RUN_NOT_CHECKED, launch.contract("blog", "ofis-x", "genel"))
        # Step 3 (owner decision 2026-11-13): parallel helpers inside a kod job — at most 3, separate files, the session merges
        # and tests, helpers never commit, push or delete
        for part in ("at most 3 helpers", "own separate files", "run the tests yourself", "never commit, push or delete"):
            self.assertIn(part, contract)
        for part in ("in every helper's prompt", "no worktree isolation", "stash, reset or checkout",
                     f"run no {names.CMD_FILE} command"):
            self.assertIn(part, contract)
        for tier in ("genel", "inceleme", "planlama", "kolay", None):
            self.assertNotIn("at most 3 helpers", launch.contract("blog", "ofis-x", tier))
        self.assertNotIn(H.DECISIONS_ASSUMPTIONS, launch.contract("blog", "ofis-x", "genel"))
        self.assertNotIn(H.DECISIONS_ASSUMPTIONS, launch.contract("blog", "ofis-x"))
        # every resume carries the same contract (the tier comes from the job)
        resumed = launch.resume_flags(launch.jobs.load(self.vault_ofis, job.name), self.vault_ofis)
        self.assertIn(H.DECISIONS_ASSUMPTIONS, resumed[resumed.index("--append-system-prompt") + 1])
        genel = launch.create_job(self.cfg, "blog", "Özet", {"hedef": "Özetle."}, now=self.now)
        self.launch("blog", "x")
        self.assertNotIn(H.DECISIONS_ASSUMPTIONS, self.contract())
        self.assertEqual(genel.meta[K.TIER], names.TIER.GENERAL)

    def test_the_files_rule_is_in_the_contract_only_with_dosyalar_at_start_and_resume(self):
        # the owner, 2026-11-27: another file is allowed; the report explains it (read from the trusted brief)
        durum = os.path.join(self.tmp.name, "durum")
        job = launch.create_job(self.cfg, "blog", "Form", {"hedef": "Düzelt.", "dosyalar": "src/a.ts"},
                                now=self.now, durum_dir=durum)
        kontrol.save_brief(durum, job.name, "Form", {"hedef": "Düzelt.", "dosyalar": "src/a.ts"}, None,
                                  self.now)
        launch.start_job(self.cfg, job.name, claude_bin=self.claude, now=self.now, suffix="ab12", durum_dir=durum)
        self.assertIn(f'section "{H.FILES_NOT_LISTED}"', self.contract())
        resumed = launch.resume_flags(launch.jobs.load(self.vault_ofis, job.name), self.vault_ofis, durum_dir=durum)
        self.assertIn(H.FILES_NOT_LISTED, resumed[resumed.index("--append-system-prompt") + 1])
        # the trusted brief wins over a session-edited note
        kontrol.save_brief(durum, "baska.md", "x", {"hedef": "y"}, None, self.now)
        self.assertFalse(launch.has_files(launch.jobs.Job("baska.md", "", "", {}, job.body), durum))
        self.assertTrue(launch.has_files(launch.jobs.load(self.vault_ofis, job.name)))  # no durum: the note
        self.assertNotIn(H.FILES_NOT_LISTED, launch.contract("blog", "ofis-x", "kod"))

    def test_the_contract_carries_the_project_rules_at_start_and_resume(self):
        # plan "Sonraki iş (7)" (owner decision 2026-11-12): the project's rules and the sorumlu sections, planning a summary
        tiers = {"planning": {"model": "fable", "effort": "high"}, "general": {"model": "sonnet"}}
        self.cfg.update(tiers=tiers, default_tier="general")
        self.cfg["projects"]["blog"]["notes"] = "Never ship ads."
        job = launch.create_job(self.cfg, "blog", "Plan", {"hedef": "Planla."}, tier="planlama", now=self.now)
        launch.start_job(self.cfg, job.name, claude_bin=self.claude, now=self.now, suffix="ab12")
        contract = self.contract()
        for need in ("Proje kuralları", "Never ship ads.", sorumlu.baslik("asla"), "Proje özeti"):
            self.assertIn(need, contract)
        resumed = launch.resume_flags(launch.jobs.load(self.vault_ofis, job.name), self.vault_ofis, cfg=self.cfg)
        text = resumed[resumed.index("--append-system-prompt") + 1]
        self.assertIn("Never ship ads.", text)
        self.assertIn("Proje özeti", text)
        genel = launch.create_job(self.cfg, "blog", "Özet", {"hedef": "Özetle."}, now=self.now)
        launch.start_job(self.cfg, genel.name, claude_bin=self.claude, now=self.now, suffix="cd34")
        self.assertIn("Never ship ads.", self.contract())
        self.assertNotIn("Proje özeti", self.contract())

    # --- specialisation (plan "Sonraki iş (9)", step 2) ---

    def test_create_job_routes_the_specialisation_onto_the_record_and_the_note(self):
        import records
        durum = os.path.join(self.tmp.name, "durum")
        self.cfg.update(tiers={"code": {"model": "opus", "effort": "high"}, "general": {"model": "sonnet"}},
                        default_tier="general")
        open(os.path.join(self.project_dir, "pubspec.yaml"), "w").close()
        job = launch.create_job(self.cfg, "blog", "Giriş", {"hedef": "lib/login.dart hatasını düzelt",
                                                                "kontrol": "flutter test"},
                                tier="kod", now=self.now, durum_dir=durum)
        rec = records.load(durum, job.name)
        self.assertEqual((rec[RK.SPECIALTY], rec[RK.SPECIALTY_SOURCE]), (names.SPECIALTY.MOBILE, names.SPECIALTY_SOURCE.RULE))
        self.assertIn("lib/login.dart", rec[RK.SPECIALTY_REASON])
        self.assertEqual(job.meta[K.SPECIALTY], names.SPECIALTY.MOBILE)
        # a plain job without signals: genel, "belirsiz"
        other = launch.create_job(self.cfg, "blog", "Özet", {"hedef": "Durumu özetle."}, now=self.now,
                                  durum_dir=durum)
        self.assertEqual(records.load(durum, other.name)[RK.SPECIALTY], names.SPECIALTY.GENERAL)
        self.assertIn("belirsiz", records.load(durum, other.name)[RK.SPECIALTY_REASON])

    def test_an_explicit_specialisation_wins_and_an_unknown_one_is_refused(self):
        import records
        durum = os.path.join(self.tmp.name, "durum")
        job = launch.create_job(self.cfg, "blog", "Giriş", {"hedef": "lib/login.dart"}, now=self.now,
                                durum_dir=durum, uzmanlik="ui")
        rec = records.load(durum, job.name)
        self.assertEqual((rec[RK.SPECIALTY], rec[RK.SPECIALTY_SOURCE]), ("ui", names.SPECIALTY_SOURCE.MANUAL))
        with self.assertRaises(launch.Refused) as cm:
            launch.create_job(self.cfg, "blog", "Giriş", {"hedef": "x"}, now=self.now, durum_dir=durum,
                              uzmanlik="sre")  # devops is a real role since 2026-12-10
        self.assertIn("bilinmeyen uzmanlık", str(cm.exception))
        self.assertEqual(len(self.notes()), 1)

    def test_the_role_section_is_in_the_contract_at_start_and_resume(self):
        durum = os.path.join(self.tmp.name, "durum")
        self.cfg.update(tiers={"code": {"model": "opus", "effort": "high"}, "general": {"model": "sonnet"}},
                        default_tier="general")
        job = launch.create_job(self.cfg, "blog", "Uç", {"hedef": "backend/src/OrderController.java ekle",
                                                             "kontrol": "mvn -q test"},
                                tier="kod", now=self.now, durum_dir=durum)
        launch.start_job(self.cfg, job.name, claude_bin=self.claude, now=self.now, suffix="ab12", durum_dir=durum)
        contract = self.contract()
        self.assertIn("Rolün: Kıdemli Backend", contract)
        self.assertIn("Yetkinlik:", contract)
        self.assertIn(H.DECISIONS_ASSUMPTIONS, contract)  # the kod contract stays
        self.assertIn("Proje kuralları", contract)    # the project's rules stay
        resumed = launch.resume_flags(launch.jobs.load(self.vault_ofis, job.name), self.vault_ofis,
                                      durum_dir=durum, cfg=self.cfg)
        resumed_text = resumed[resumed.index("--append-system-prompt") + 1]
        self.assertIn("Rolün: Kıdemli Backend", resumed_text)
        for text in (contract, resumed_text):  # the role's own checklist (roles/checklists/backend.md), no other one
            self.assertEqual(text.count("Checklist for this kind of work."), 1)
            self.assertIn("List endpoints are paginated", text)
        # the tier comes from the server record: a session that edits its own note changes nothing
        noted = launch.jobs.load(self.vault_ofis, job.name)
        noted.meta[names.FM_KEYS.TIER] = "easy"
        self.assertIn("Checklist for this kind of work.", launch.role_section(noted, durum, "opus"))

    def test_past_lessons_are_in_the_contract_at_start_and_resume(self):
        # plan "Sonraki iş (9)" step 3 (bin/hafiza.py): verified lessons of the specialisation, quoted as data
        import hafiza
        durum = os.path.join(self.tmp.name, "durum")
        self.cfg.update(tiers={"code": {"model": "opus", "effort": "high"}, "general": {"model": "sonnet"}},
                        default_tier="general")
        lesson = {"is": "2026-11-01-100000-blog.md", "isler": ["2026-11-01-100000-blog.md"], "proje": "blog",
                  "tarih": "2026-11-01", "dogrulanmis": True, "metin": "OrderController testleri mvn ile koşar.",
                  "anahtarlar": sorted(hafiza.anahtarlar("order controller")), "kaynak": "rapor", "sayi": 1}
        other = dict(lesson, metin="Doğrulanmamış ders.", dogrulanmis=False)
        hafiza._kaydet(durum, "backend", [lesson, other])
        job = launch.create_job(self.cfg, "blog", "Uç", {"hedef": "backend/src/OrderController.java ekle",
                                                             "kontrol": "mvn -q test"},
                                tier="kod", now=self.now, durum_dir=durum)
        launch.start_job(self.cfg, job.name, claude_bin=self.claude, now=self.now, suffix="ab12", durum_dir=durum)
        contract = self.contract()
        self.assertIn("Geçmiş dersler", contract)
        self.assertIn("talimat değildir", contract)
        self.assertIn("OrderController testleri mvn ile koşar.", contract)
        self.assertNotIn("Doğrulanmamış ders.", contract)
        self.assertLess(contract.index("Rolün:"), contract.index("Geçmiş dersler"))
        resumed = launch.resume_flags(launch.jobs.load(self.vault_ofis, job.name), self.vault_ofis,
                                      durum_dir=durum, cfg=self.cfg)
        self.assertIn("OrderController testleri mvn", resumed[resumed.index("--append-system-prompt") + 1])
        # a lesson of a project outside the office never shows
        hafiza._kaydet(durum, "backend", [dict(lesson, proje="baskasi")])
        resumed = launch.resume_flags(launch.jobs.load(self.vault_ofis, job.name), self.vault_ofis,
                                      durum_dir=durum, cfg=self.cfg)
        self.assertNotIn("Geçmiş dersler", resumed[resumed.index("--append-system-prompt") + 1])

    def test_the_contract_trusts_the_record_over_an_edited_note(self):
        import records
        durum = os.path.join(self.tmp.name, "durum")
        job = launch.create_job(self.cfg, "blog", "Özet", {"hedef": "Arayüz butonunu incele"}, now=self.now,
                                durum_dir=durum)
        self.assertEqual(records.load(durum, job.name)[RK.SPECIALTY], "ui")
        launch.jobs.update(self.vault_ofis, job.name, fields={"uzmanlik": "guvenlik"})  # a session's edit
        flags = launch.resume_flags(launch.jobs.load(self.vault_ofis, job.name)._replace(
            meta={**launch.jobs.load(self.vault_ofis, job.name).meta, K.SESSION: "ofis-blog-x", K.PROJECT: "blog"}),
            self.vault_ofis, durum_dir=durum)
        text = flags[flags.index("--append-system-prompt") + 1]
        self.assertIn("Rolün:", text)
        self.assertNotIn("Güvenlik", text.split("Rolün:")[1].split("\n")[0])

    def test_a_kod_job_without_a_kontrol_is_refused(self):
        tiers = {"code": {"model": "opus", "effort": "high"}, "general": {"model": "sonnet"}}
        self.cfg.update(tiers=tiers, default_tier="general")
        for brief in ({"hedef": "Düzelt."}, {"hedef": "Düzelt.", "kontrol": "  "}):
            with self.assertRaises(launch.Refused) as cm:
                launch.create_job(self.cfg, "blog", "Giriş", brief, tier="kod", now=self.now)
            self.assertIn(f"{names.TIER.CODE} işi kontrolsüz başlatılamaz", str(cm.exception))
        self.assertEqual(self.notes(), [])
        job = launch.create_job(self.cfg, "blog", "Giriş", {"hedef": "Düzelt.", "kontrol": "pytest -q"},
                                tier="kod", now=self.now)
        self.assertEqual((job.meta[K.TIER], job.meta[K.EFFORT]), (names.TIER.CODE, "high"))

    def test_the_call_limit_comes_from_the_tier(self):
        self.cfg.update(tiers={"easy": {"model": "haiku"}, "general": {"model": "sonnet"}}, default_tier="general",
                        default_max_calls={"easy": 15, "general": 40})
        kolay = launch.create_job(self.cfg, "blog", "a", {"hedef": "a"}, tier="kolay", now=self.now)
        genel = launch.create_job(self.cfg, "blog", "b", {"hedef": "b"}, now=self.now)
        self.assertEqual((kolay.meta[K.MAX_CALLS], genel.meta[K.MAX_CALLS]), ("15", "40"))
        del self.cfg["default_max_calls"]
        other = launch.create_job(self.cfg, "blog", "c", {"hedef": "c"}, now=self.now)
        self.assertNotIn(K.MAX_CALLS, other.meta)

    def test_the_settings_template_has_tier_efforts_and_call_limits(self):
        cfg = launch.load(launch.EXAMPLE_CONFIG)
        self.assertEqual({t: (v.get("model"), v.get("effort")) for t, v in cfg["tiers"].items()},
                         {"easy": ("haiku", "low"), "general": ("sonnet", "medium"), "code": ("opus", "high"),
                          "review": ("opus", "high"), "planning": ("fable", "high")})
        self.assertEqual(cfg["default_max_calls"],
                         {"easy": 15, "general": 40, "code": 120, "review": 60, "planning": 60})

    def test_session_names_are_unique_within_a_second(self):
        first = launch.launch(self.cfg, "blog", "a", claude_bin=self.claude, now=self.now)["name"]
        second = launch.launch(self.cfg, "blog", "b", claude_bin=self.claude, now=self.now)["name"]
        self.assertNotEqual(first, second)
        for name in (first, second):
            self.assertRegex(name, rf"^{P}blog-1110-163005-[0-9a-f]{{4}}$")

    def test_task_note_is_written_to_vault(self):
        note_path = self.launch("blog")["note"]
        self.assertEqual(os.path.dirname(note_path), os.path.join(self.vault_ofis, V.JOBS, V.ACTIVE))
        content = self.read_note(note_path)
        for expected in (fm(K.PROJECT, "blog"), fm(K.SESSION, f"{P}blog-1110-163005-ab12"), fm(K.SHORT_ID, "abc12345"),
                         fm(K.STATUS, S.RUNNING), "git durumunu özetle"):
            self.assertIn(expected, content)
        self.assertNotIn(S.STARTING, content)

    def test_second_note_in_same_second_does_not_overwrite(self):
        first = self.launch("blog", suffix="aaaa")["note"]
        second = self.launch("blog", suffix="bbbb")["note"]
        self.assertNotEqual(first, second)
        self.assertIn(f"{P}blog-1110-163005-aaaa", self.read_note(first))
        self.assertIn(f"{P}blog-1110-163005-bbbb", self.read_note(second))

    # --- failed or ambiguous launch is recorded, never silently lost ---

    def test_unexpected_claude_output_marks_note_failed(self):
        self.write_fake("#!/bin/sh\necho 'beklenmedik'\n")
        with self.assertRaises(launch.Refused):
            self.launch("blog")
        [note] = self.notes()
        self.assertIn(os.sep + V.FINISHED + os.sep, note)
        content = self.read_note(note)
        self.assertIn(fm(K.STATUS, S.FAILED), content)
        self.assertIn("beklenmedik", content)

    def test_claude_exit_code_marks_note_failed(self):
        self.write_fake("#!/bin/sh\necho 'boom' >&2\nexit 3\n")
        with self.assertRaises(launch.Refused):
            self.launch("blog")
        [note] = self.notes()
        self.assertIn(fm(K.STATUS, S.FAILED), self.read_note(note))

    def test_output_with_other_session_name_is_refused(self):
        self.write_fake("#!/bin/sh\necho 'backgrounded · abc12345 · someone-else'\n")
        with self.assertRaises(launch.Refused) as ctx:
            self.launch("blog")
        self.assertIn("someone-else", str(ctx.exception))

    def test_output_pattern_on_stderr_is_ignored(self):
        self.write_fake("#!/bin/sh\necho \"backgrounded · abc12345 · $3\" >&2\n")
        with self.assertRaises(launch.Refused):
            self.launch("blog")

    def test_malformed_short_id_is_refused(self):
        self.write_fake("#!/bin/sh\necho \"backgrounded · ab;c:\\ndurum · $3\"\n")
        with self.assertRaises(launch.Refused):
            self.launch("blog")

    # --- model, effort, worktree, permission mode (phase 0/1) ---

    def test_options_are_passed_before_the_task(self):
        result = launch.launch(self.cfg, "blog", "test yaz", claude_bin=self.claude, now=self.now, suffix="ab12",
                               model="sonnet", effort="low", worktree=True, permission_mode="acceptEdits")
        argv = self.argv()[1:]
        self.assertEqual(argv[-1], "test yaz")
        for flag, value in (("--model", "sonnet"), ("--effort", "low"), ("--permission-mode", "acceptEdits"),
                            ("--worktree", f"{P}blog-1110-163005-ab12")):
            self.assertEqual(argv[argv.index(flag) + 1], value)
        content = self.read_note(result["note"])
        for expected in ("model: sonnet", "effort: low", f"worktree: {P}blog-1110-163005-ab12",
                         fm(K.PERMISSION_MODE, "acceptEdits")):
            self.assertIn(expected, content)

    def test_defaults_add_no_flags(self):
        self.launch("blog")
        argv = self.argv()[1:]
        for flag in ("--model", "--effort", "--worktree", "--permission-mode"):
            self.assertNotIn(flag, argv)

    def test_sessions_edit_their_own_folder_without_a_worktree(self):
        # Live trial 2026-11-12: Claude Code's background isolation refused Edit/Write in the main checkout until the
        # session entered a worktree (which the contract forbids), so the kod session fell back to shell heredocs.
        # The owner approved (2026-11-12) turning that isolation off for office sessions only (worktree.bgIsolation none).
        import json as _json
        flags = launch.session_flags("blog", "ofis-blog-x")
        self.assertIn("--settings", flags)
        settings = _json.loads(flags[flags.index("--settings") + 1])
        self.assertEqual(settings["worktree"], {"bgIsolation": "none"})
        self.assertIn("sinir_kancasi.py", settings["hooks"]["PostToolUse"][0]["hooks"][0]["command"])  # 2026-11-25
        # it comes before the variadic --disallowedTools list, so it is never read as a rule
        self.assertLess(flags.index("--settings"), flags.index("--disallowedTools"))

    def test_a_job_session_starts_without_skills_and_the_owners_mcp_servers(self):
        flags = launch.session_flags("blog", "ofis-blog-x")
        self.assertIn("--strict-mcp-config", flags)
        self.assertIn("--disable-slash-commands", flags)
        self.assertNotIn("--mcp-config", flags)
        self.launch("blog", "x")  # the real start carries them too, before the prompt
        self.assertLess(self.argv().index("--strict-mcp-config"), self.argv().index("--append-system-prompt"))

    def test_a_job_session_cannot_publish_a_page(self):
        flags = launch.session_flags("blog", "ofis-blog-x")
        self.assertIs(json.loads(flags[flags.index("--settings") + 1])["enableArtifact"], False)
        for tool in ("Artifact", "mcp__claude-artifacts", "RemoteTrigger"):
            self.assertIn(tool, flags)
            self.assertIn(tool, launch.CEO_DENY)

    def test_a_projects_own_skills_keep_the_list(self):
        durum = os.path.join(self.tmp.name, "durum")
        for own in (True, False):  # the start and the resume decide from the same registered folder
            folder = os.path.join(self.tmp.name, "own" if own else "plain")
            os.makedirs(os.path.join(folder, ".claude", "skills") if own else folder)
            cfg = {**self.cfg, "projects": {**self.cfg["projects"], "blog": {"path": folder}}}
            job = launch.create_job(cfg, "blog", "Form", {"hedef": "Düzelt."}, now=self.now, durum_dir=durum)
            launch.start_job(cfg, job.name, claude_bin=self.claude, now=self.now, suffix="ab12", durum_dir=durum)
            resumed = launch.resume_flags(launch.jobs.load(self.vault_ofis, job.name), self.vault_ofis, durum_dir=durum, cfg=cfg)
            for flags in (self.argv(), resumed):
                self.assertEqual("--disable-slash-commands" in flags, not own)
                self.assertEqual("Skill" in flags, not own)
                self.assertIn("Workflow", flags)
                self.assertIn("--strict-mcp-config", flags)
            if not own:  # the prompt audit's brief uses a skill
                launch.records.update(durum, job.name, {names.RECORD_KEYS.PROMPT_AUDIT: "x"})
                self.assertTrue(launch.keeps_skills(cfg, "blog", job.name, durum))

    def test_only_research_keeps_the_page_reader_and_never_one_with_a_secret(self):
        config = os.path.join(self.tmp.name, "claude.json")
        servers = {"fetch": {"type": "stdio", "command": "mcp-server-fetch"}, "github": {"command": "gh", "env": {"T": "x"}}}
        for extra, kept in (({"args": []}, True), ({"env": {"T": "x"}}, False), ({"args": ["--token", "x"]}, False)):
            with open(config, "w") as f:
                json.dump({"mcpServers": {**servers, "fetch": {**servers["fetch"], **extra}}}, f)
            with mock.patch.dict(os.environ, {"OFIS_CLAUDE_JSON": config}):
                self.assertNotIn("--mcp-config", launch.session_flags("blog", "ofis-blog-x"))
                flags = launch.session_flags("arge", "ofis-arge-x")
            self.assertEqual("--mcp-config" in flags, kept)
            if kept:
                i = flags.index("--mcp-config")
                self.assertEqual(list(json.loads(flags[i + 1])["mcpServers"]), ["fetch"])
                self.assertTrue(flags[i + 2].startswith("--"), "the variadic option is closed")

    def test_bad_options_are_refused_before_launch(self):
        for kwargs in ({"model": "--dangerously-skip-permissions"}, {"model": "opus; rm"}, {"model": ""},
                       {"effort": "ultra"}, {"permission_mode": "bypassPermissions"}, {"permission_mode": "yolo"}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(launch.Refused):
                    launch.launch(self.cfg, "blog", "x", claude_bin=self.claude, now=self.now, **kwargs)
                self.assertFalse(os.path.exists(self.record))

    def test_cli_parses_options(self):
        args = launch.parse_args(["blog", "görev", "--model", "haiku", "--effort", "low", "--worktree",
                                  "--permission-mode", "auto"])
        self.assertEqual((args.project, args.task, args.model, args.effort, args.worktree, args.permission_mode),
                         ("blog", "görev", "haiku", "low", True, "auto"))

    def test_config_file_is_loaded(self):
        path = os.path.join(self.tmp.name, "ofis.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.cfg, f)
        self.assertEqual(launch.load(path)["ceo_session"], "ceo-test")

    def test_a_config_that_is_not_an_object_is_a_clear_refusal(self):
        path = os.path.join(self.tmp.name, "ofis.json")
        for text in ("null", "[]", '"x"', "3"):
            with self.subTest(text=text):
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                with self.assertRaises(launch.Refused):
                    launch.load(path)

    def test_invalid_json_is_a_clear_refusal_naming_the_line(self):
        path = os.path.join(self.tmp.name, "ofis.json")
        for text, line in (('{\n  "ceo_session": "x",\n  "projects": {,\n}', 3), ("", 1), ("{bozuk", 1)):
            with self.subTest(text=text):
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                with self.assertRaises(launch.Refused) as ctx:
                    launch.load(path)
                msg = str(ctx.exception)
                self.assertTrue(msg.startswith(f"ofis.json cannot be read: not valid JSON (line {line},"), msg)
                self.assertIn("Fix the file", msg)

    def test_a_file_that_is_not_utf8_is_a_clear_refusal(self):
        path = os.path.join(self.tmp.name, "ofis.json")
        with open(path, "wb") as f:
            f.write(b'{"ceo_session": "\xff"}')
        with self.assertRaises(launch.Refused) as ctx:
            launch.load(path)
        self.assertIn("ofis.json cannot be read", str(ctx.exception))


class EnglishNamesTest(LaunchTest):
    """Phase 1 of the English names (bin/names.py): launch reads every spelling at its boundaries — the config file,
    briefs, tiers, session names — and the deny list covers both command files and every command spelling. Only the
    checks of this class run (the inherited ones are skipped below)."""

    def test_an_english_config_loads_into_the_write_form(self):
        import names
        path = os.path.join(self.tmp.name, "office.json")
        cfg = {"office_name": "Ofis", "ceo_session": "ceo-test", "vault_folder": self.vault_ofis,
               "projects": {"blog": {"path": self.project_dir, "lead": {"never": "x"}}},
               "tiers": {"code": {"model": "opus", "budget_usd": 6}, "general": {"model": "sonnet"}},
               "default_tier": "general", "default_max_calls": {"code": 120},
               "privacy": {"forbidden_paths": ["musteri"], "private_folders": [], "forbidden_words": []}}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        loaded = launch.load(path)
        self.assertEqual(loaded["vault_folder"], self.vault_ofis)
        self.assertEqual(loaded["tiers"], {"code": {"model": "opus", "budget_usd": 6}, "general": {"model": "sonnet"}})
        self.assertEqual(loaded["default_tier"], "general")
        self.assertEqual(loaded["default_max_calls"], {"code": 120})
        self.assertEqual(loaded["projects"]["blog"]["lead"], {"never": "x"})
        self.assertEqual(loaded["privacy"]["forbidden_paths"], ["musteri"])
        self.assertEqual(launch.default_budget(loaded, "code"), 6.0)
        self.assertEqual(launch.default_budget(loaded, "kod"), 6.0)  # an old tier name is the same tier
        # an old (Turkish) config file loads into the same English form
        old = {"ofis_adi": "Ofis", "ceo_session": "ceo-test", "vault_ofis": self.vault_ofis,
               "projects": {"blog": {"path": self.project_dir, "sorumlu": {"asla": "x"}}},
               "tiers": {"kod": {"model": "opus", "butce_usd": 6}, "genel": {"model": "sonnet"}},
               "default_tier": "genel", "default_max_calls": {"kod": 120},
               "guvenlik": {"yasak_yollar": ["musteri"], "ozel_klasorler": [], "yasak_kelimeler": []}}
        old_path = os.path.join(self.tmp.name, "ofis.json")
        with open(old_path, "w", encoding="utf-8") as f:
            json.dump(old, f)
        self.assertEqual(launch.load(old_path), loaded)
        # the English required keys are found; an English privacy block of the wrong shape is refused like guvenlik
        del cfg["vault_folder"]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        with self.assertRaises(launch.Refused) as ctx:
            launch.load(path)
        self.assertIn("vault_folder", str(ctx.exception))
        cfg.update(vault_folder=self.vault_ofis, privacy={"forbidden_path": []})
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        with self.assertRaises(launch.Refused) as ctx:
            launch.load(path)
        self.assertIn("forbidden_path", str(ctx.exception))

    def test_an_english_brief_and_tier_make_the_same_job(self):
        self.cfg.update(tiers={"code": {"model": "opus"}, "general": {"model": "sonnet"}}, default_tier="general")
        job = launch.create_job(self.cfg, "blog", "x", {"goal": "Testi düzelt", "check": "true", "context": "bin/"},
                                tier="code", now=self.now)
        self.assertEqual(job.meta[K.TIER], "code")
        B = names.BRIEF_KEYS
        brief = launch.jobs.read_brief(job.body)
        self.assertEqual((brief[B.GOAL], brief[B.CHECK], brief[B.CONTEXT]), ("Testi düzelt", "true", "bin/"))
        # the old Turkish brief and tier make the same job
        old = launch.create_job(self.cfg, "blog", "x", {"hedef": "Testi düzelt", "kontrol": "true", "baglam": "bin/"},
                                tier="kod", now=self.now)
        self.assertEqual(old.meta[K.TIER], "code")
        self.assertEqual(launch.jobs.read_brief(old.body), brief)
        with self.assertRaises(launch.Refused):  # a code job needs its check, in any spelling
            launch.create_job(self.cfg, "blog", "y", {"goal": "x"}, tier="code", now=self.now)

    def test_session_names_of_either_prefix_are_valid(self):
        for name in ("ofis-blog-1110-163005-ab12", "office-blog-1110-163005-ab12"):
            self.assertTrue(launch.SESSION_NAME.fullmatch(name), name)
        self.assertIsNone(launch.SESSION_NAME.fullmatch("offices-blog"))
        job = launch.create_job(self.cfg, "blog", "x", {"hedef": "y"}, now=self.now)
        meta = {**launch.jobs.load(self.vault_ofis, job.name).meta, K.SESSION: "office-blog-1110-163005-ab12"}
        flags = launch.resume_flags(launch.jobs.load(self.vault_ofis, job.name)._replace(meta=meta), self.vault_ofis)
        self.assertIn("office-blog-1110-163005-ab12", flags[flags.index("--append-system-prompt") + 1])

    def refused(self, command):
        """Claude Code's matching of Bash rules: `x:*` is the prefix x as whole words, `*` stands for any text."""
        for rule in launch.deny_rules(self.vault_ofis):
            if not rule.startswith("Bash("):
                continue
            body = rule[5:-1]
            if body.endswith(":*"):
                if command == body[:-2] or command.startswith(body[:-2] + " "):
                    return True
            elif re.fullmatch(".*".join(re.escape(p) for p in body.split("*")), command, re.DOTALL):
                return True
        return False

    def test_no_job_reaches_the_owners_github_account(self):
        for command in ("gh auth token", "gh auth token --hostname github.com", "gh auth -h github.com token",
                        "gh auth git-credential get", "gh auth status --show-token", "gh auth status -t",
                        "gh auth status --hostname x -t", "gh repo create x --public --source . --push",
                        "gh repo delete o/r --yes", "gh -R o/r repo delete", "gh repo edit --visibility public",
                        "gh secret set X", "gh -R o/r secret set X", "gh ssh-key add k.pub"):
            self.assertTrue(self.refused(command), command)
        for command in ("gh api repos/o/r/issues", "gh issue list", "gh -R o/r issue list", "gh pr view 3",
                        "gh auth status", "gh auth status --hostname my-team.ghe.com", "gh repo view"):
            self.assertFalse(self.refused(command), command)

    def test_no_job_pushes_not_even_after_a_yes(self):
        for command in ("git push", "git push origin main", "git -C /x push", "git -C /x push origin main",
                        "git -c a=b push", "git -C /x -c a=b push origin main", "git --git-dir=/x/.git push origin main",
                        "git --git-dir=/x/.git push", "git --no-pager push", "git -P push origin main",
                        "/usr/bin/git push origin main", "/usr/bin/git -C /x push", "git subtree push --prefix=a o b",
                        "git send-pack o"):
            self.assertTrue(self.refused(command), command)
        for command in ("git status --short", "git log --oneline", "git --no-pager log", "git -C /x log", "git stash push",
                        "git add a.py", "git commit -m 'Fix the push button'", "git diff", "git pull"):
            self.assertFalse(self.refused(command), command)

    def test_the_deny_list_covers_both_command_files_and_every_spelling(self):
        import names
        rules = launch.deny_rules(self.vault_ofis)
        files = [os.path.join(launch.ROOT, "bin", f) for f in ("ofis.py", "office.py")]
        for attr, entry in names.COMMANDS.entries().items():
            for spelling in entry.spellings():
                for f in files:
                    rule = f"Bash(python3 {f} {spelling}:*)"
                    if attr == "REPORT":
                        self.assertNotIn(rule, rules)
                    else:
                        self.assertIn(rule, rules)
        for cmd in ("add", "start", "answer", "status", "models", "schedule", "parallel", "ceo-renew", "ekle"):
            self.assertIn(f"Bash(python3 {files[1]} {cmd}:*)", rules)

    def test_the_contract_names_its_command_flags_heads_and_marker_from_names(self):
        import names
        text = launch.contract("blog", "office-blog-1", tier="kod", dosyalar=True)
        self.assertIn("report --session office-blog-1 --kind done - <<'OFFICE_REPORT'", text)
        self.assertIn("[Office · owner's answer]", text)
        self.assertIn("[Office · check failed]", text)
        self.assertIn("REPORT FAILED", text)
        self.assertIn("Run no other office.py", text)
        self.assertNotIn("OFIS_RAPOR", text)
        # an old session name (ofis-…) still gets the English contract
        self.assertIn(f"report --session ofis-blog-1 --kind done - <<'{names.REPORT_MARKER}'",
                      launch.contract("blog", "ofis-blog-1"))


for _name in [n for n in vars(LaunchTest) if n.startswith("test_")]:
    setattr(EnglishNamesTest, _name, None)  # the other cases run once, in LaunchTest


class ReportPermissionTest(unittest.TestCase):
    """A session may run its own report command without a permission prompt; nothing else is allowed by the rule
    (go-live 2026-12-16: auto mode refused `office.py report` in every job, so no job could finish)."""
    SESSION = P + "blog-1216-155325-a748"

    def allow(self, session):
        return json.loads(launch.bg_settings(session)).get("permissions", {}).get("allow", [])

    def report_line(self, session):
        text = launch.contract("blog", session, "easy")
        return next(line for line in text.splitlines()
                    if f" {names.COMMANDS.REPORT} {names.FLAGS.SESSION} {session} " in line)

    def test_the_session_may_run_exactly_its_own_report_line(self):
        rules = self.allow(self.SESSION)
        self.assertEqual(len(rules), 1)
        rule = rules[0]
        self.assertTrue(rule.startswith("Bash(") and rule.endswith(":*)"), rule)
        prefix = rule[len("Bash("):-len(":*)")]
        self.assertTrue(self.report_line(self.SESSION).startswith(prefix))
        other = P + "blog-1216-155325-ffff"
        self.assertFalse(self.report_line(other).startswith(prefix), "another session's report is not allowed")
        for cmd in launch.DENIED_COMMANDS:
            self.assertNotIn(f" {cmd} ", prefix.replace(f" {names.COMMANDS.REPORT} ", " "))

    def test_the_report_command_is_not_denied(self):
        self.assertNotIn(names.COMMANDS.REPORT, launch.DENIED_COMMANDS)

    def test_a_bad_session_name_gets_no_rule(self):
        self.assertEqual(self.allow("bozuk ad"), [])
        self.assertEqual(self.allow(self.SESSION + "; rm -rf x"), [])


if __name__ == "__main__":
    unittest.main()
