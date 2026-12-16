"""Tests for bin/jobs.py: job notes in <vault>/Jobs/{Queued,Active,Finished} (written; the old
Isler/{Siradakiler,Devam-Edenler,Bitenler} are still read). Temp vault only."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fakes  # noqa: E402,F401 (isolates the job lock)
import jobs  # noqa: E402
import names  # noqa: E402
import records  # noqa: E402

NOW = datetime(2026, 11, 10, 18, 38, 20)


class JobsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = os.path.join(os.path.realpath(self.tmp.name), "OFIS")
        os.makedirs(self.vault)

    def tearDown(self):
        self.tmp.cleanup()

    def create(self, **kw):
        args = {"project": "blog", "title": "Durum özeti", "task": "Durum özeti.\nDal ve commitler.",
                "fields": {"katman": "genel", "model": "sonnet", "butce_usd": "3"}, "now": NOW}
        args.update(kw)
        return jobs.create(self.vault, **args)

    def folder(self, name):
        return os.path.join(self.vault, "Jobs", name)

    def old_folder(self, name):
        return os.path.join(self.vault, "Isler", name)

    def read(self, job):
        with open(job.path, encoding="utf-8") as f:
            return f.read()

    # --- create ---

    def test_create_writes_note_in_queued_with_fields_and_sections(self):
        job = self.create()
        self.assertEqual(job.name, "2026-11-10-183820-blog.md")
        self.assertEqual(job.folder, jobs.QUEUED)
        self.assertEqual(os.path.dirname(job.path), self.folder("Queued"))
        text = self.read(job)
        for expected in ("tags: [office, job, blog]", "project: blog", "title: Durum özeti", "status: queued",
                         "tier: general", "runner: claude", "model: sonnet", "budget_usd: 3",
                         "created: 2026-11-10T18:38:20", "# blog — Durum özeti",
                         "## Task\n\nDurum özeti.\nDal ve commitler.", "## Result", "## Related Decisions",
                         "## Related Pages\n- [[Office/README]]"):
            self.assertIn(expected, text)
        self.assertEqual(job.meta[names.FM_KEYS.STATUS], names.STATUS.QUEUED)
        # the fields came with the old Turkish keys and tier (katman: genel): written in the English form
        self.assertNotIn("katman", text)

    def test_create_never_overwrites_and_names_are_unique_across_folders(self):
        first = self.create()
        jobs.update(self.vault, first.name, status="calisiyor")  # an old spelling of running: now in Active
        second = self.create()
        third = self.create()
        self.assertEqual(len({first.name, second.name, third.name}), 3)
        self.assertEqual(second.name, "2026-11-10-183820-blog-2.md")

    def test_values_are_single_line_and_quoted_when_needed(self):
        job = self.create(title="Durum: özet\nikinci satır")
        text = self.read(job)
        self.assertIn('title: "Durum: özet ikinci satır"', text)
        self.assertEqual(jobs.load(self.vault, job.name).meta["title"], "Durum: özet ikinci satır")

    def test_a_kontrol_with_double_quotes_round_trips(self):
        # B3 audit: the note showed `test '$(git status …)' = 1` for a command written with double quotes
        for value in ('test "$(git status --porcelain | wc -l)" = 1', 'grep -q "a b" x && echo \'ok\'',
                      "it's: fine", '"quoted"', "plain"):
            job = self.create(fields={"check": value})
            self.assertEqual(jobs.load(self.vault, job.name).meta["check"], value)

    def test_invalid_field_names_are_refused(self):
        with self.assertRaises(jobs.JobError):
            self.create(fields={"status\nx": "y"})

    # --- find / load ---

    def test_find_and_load_by_name_with_or_without_extension(self):
        job = self.create()
        self.assertEqual(jobs.load(self.vault, job.name).path, job.path)
        self.assertEqual(jobs.load(self.vault, job.name[:-3]).path, job.path)

    def test_unsafe_names_are_refused(self):
        self.create()
        for bad in ("../x.md", "a/b.md", "a\\b.md", ".gizli.md", "..md", "", None, "x" * 300, "a.md\x00"):
            with self.subTest(bad=bad):
                with self.assertRaises(jobs.JobError):
                    jobs.load(self.vault, bad)

    def test_symlink_out_of_folder_is_not_a_job(self):
        outside = os.path.join(self.tmp.name, "outside.md")
        with open(outside, "w") as f:
            f.write("---\ndurum: calisiyor\n---\n")
        os.makedirs(self.folder("Active"))
        os.symlink(outside, os.path.join(self.folder("Active"), "link.md"))
        with self.assertRaises(jobs.JobError):
            jobs.load(self.vault, "link.md")
        self.assertEqual(jobs.list_jobs(self.vault), [])

    def test_find_by_session(self):
        job = self.create()
        jobs.update(self.vault, job.name, status="running", fields={"session": "office-blog-1110-183820-ab12"})
        found = jobs.find_by_session(self.vault, "office-blog-1110-183820-ab12")
        self.assertEqual(found.name, job.name)
        self.assertIsNone(jobs.find_by_session(self.vault, "office-yok"))

    # --- status changes move the file ---

    def test_status_change_moves_the_file_and_keeps_its_name(self):
        job = self.create()
        moved = jobs.update(self.vault, job.name, status="running", fields={"short_id": "abc12345"})
        self.assertEqual(moved.path, os.path.join(self.folder("Active"), job.name))
        self.assertFalse(os.path.exists(job.path))
        self.assertIn("short_id: abc12345", self.read(moved))
        done = jobs.update(self.vault, job.name, status="done", fields={"finished": "2026-11-10T19:00:00"})
        self.assertEqual(done.folder, jobs.DONE)
        self.assertEqual(done.path, os.path.join(self.folder("Finished"), job.name))
        self.assertEqual(os.listdir(self.folder("Active")), [])

    def test_every_status_has_a_folder(self):
        for status, folder in (("queued", "Queued"), ("starting", "Active"), ("running", "Active"),
                               ("awaiting-decision", "Active"), ("in-review", "Active"), ("done", "Finished"),
                               ("stuck", "Finished"), ("cancelled", "Finished"), ("failed", "Finished")):
            self.assertEqual(jobs.folder_for(status), folder)
        # the old spellings of every status are still read
        for status, folder in (("sirada", "Queued"), ("baslatiliyor", "Active"), ("calisiyor", "Active"),
                               ("karar-bekliyor", "Active"), ("incelemede", "Active"), ("bitti", "Finished"),
                               ("tikandi", "Finished"), ("iptal", "Finished"), ("basarisiz", "Finished")):
            self.assertEqual(jobs.folder_for(status), folder)
        with self.assertRaises(jobs.JobError):
            jobs.folder_for("uyuyor")

    def test_kontrolde_is_an_active_status(self):
        self.assertEqual(jobs.folder_for("checking"), "Active")
        self.assertEqual(jobs.folder_for("kontrolde"), "Active")
        self.assertIn(names.STATUS.CHECKING, jobs.ACTIVE_STATUSES)

    def test_reaching_a_final_status_marks_the_scorecard_row_pending_once(self):
        job = self.create()
        running = jobs.update(self.vault, job.name, status="running")
        self.assertNotIn(names.FM_KEYS.SCORECARD, running.meta)
        stuck = jobs.update(self.vault, job.name, status="stuck")
        self.assertEqual(stuck.meta[names.FM_KEYS.SCORECARD], names.NOTE_STATUS.PENDING)
        self.assertIn(f"{names.FM_KEYS.SCORECARD}: {names.NOTE_STATUS.PENDING}\n", self.read(stuck))
        jobs.update(self.vault, job.name, fields={"karne": "yazildi"})  # an old spelling of key and value
        jobs.update(self.vault, job.name, status="running")
        again = jobs.update(self.vault, job.name, status="done")
        self.assertEqual(again.meta[names.FM_KEYS.SCORECARD], names.NOTE_STATUS.WRITTEN, "a job gets one scorecard row")

    def test_move_never_overwrites_an_existing_file(self):
        job = self.create()
        os.makedirs(self.folder("Active"))
        squatter = os.path.join(self.folder("Active"), job.name)
        with open(squatter, "w") as f:
            f.write("başka not")
        with self.assertRaises(jobs.JobError):
            jobs.update(self.vault, job.name, status="calisiyor")
        with open(squatter) as f:
            self.assertEqual(f.read(), "başka not")

    def test_expected_status_guards_an_update(self):
        job = self.create()
        jobs.update(self.vault, job.name, status="starting")
        jobs.update(self.vault, job.name, status="done")
        with self.assertRaises(jobs.StatusConflict):
            jobs.update(self.vault, job.name, status="running", expect=("starting",))
        with self.assertRaises(jobs.StatusConflict):
            jobs.update(self.vault, job.name, status="running", expect=("baslatiliyor",))  # an old spelling too
        self.assertEqual(jobs.load(self.vault, job.name).meta["status"], "done")

    def test_misplaced_note_is_settled(self):
        # A crash between the in-place write and the move leaves a done job in Active.
        job = self.create()
        jobs.update(self.vault, job.name, status="running")
        path = os.path.join(self.folder("Active"), job.name)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace("status: running", "status: done"))
        settled = jobs.settle(self.vault, job.name)
        self.assertEqual(settled.folder, jobs.DONE)

    # --- body sections ---

    def test_append_result_replaces_placeholder_then_appends(self):
        job = self.create()
        jobs.update(self.vault, job.name, append_result="İlk sonuç.")
        jobs.update(self.vault, job.name, append_result="İkinci sonuç.")
        text = self.read(jobs.load(self.vault, job.name))
        self.assertIn("## Result\n\nİlk sonuç.\n\nİkinci sonuç.\n\n## Related Decisions", text)
        self.assertNotIn(jobs.PLACEHOLDER, text)

    def test_decision_link_is_added_once_by_bare_name(self):
        job = self.create()
        jobs.update(self.vault, job.name, add_decision="2026-11-10-blog-soru-1.md")
        jobs.update(self.vault, job.name, add_decision="2026-11-10-blog-soru-1.md")
        text = self.read(jobs.load(self.vault, job.name))
        self.assertEqual(text.count("[[2026-11-10-blog-soru-1]]"), 1)
        self.assertIn("## Related Decisions\n- [[2026-11-10-blog-soru-1]]", text)

    def test_processed_message_ids_are_recorded_with_the_change(self):
        job = self.create()
        jobs.update(self.vault, job.name, status="bitti", add_message="m1")
        job = jobs.load(self.vault, job.name)
        self.assertTrue(jobs.has_message(job, "m1"))
        self.assertFalse(jobs.has_message(job, "m2"))

    def test_unknown_frontmatter_lines_are_kept(self):
        # an old note in the old folder, keys and headings (back-compat input)
        os.makedirs(self.old_folder("Devam-Edenler"))
        path = os.path.join(self.old_folder("Devam-Edenler"), "eski.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write("---\ntags: [ofis, is, blog]\nproje: blog\ndurum: calisiyor\nworktree: x\n---\n\n"
                    "# eski\n\n## Görev\n\nx\n\n## Sonuç\n\n(bitince CEO yazar)\n")
        jobs.update(self.vault, "eski.md", status="done", append_result="Tamam.")
        self.assertFalse(os.path.exists(path))
        with open(os.path.join(self.folder("Finished"), "eski.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("tags: [ofis, is, blog]\n", text)
        self.assertIn("worktree: x\n", text)
        self.assertIn("status: done\n", text)
        self.assertIn("proje: blog\n", text)  # a key nobody wrote stays as it is
        self.assertIn("## Result\n\nTamam.\n", text)

    # --- brief (Hedef / Neden / Kısıtlar / Kapsam dışı / Kontrol) ---

    BRIEF = {"hedef": "Giriş ekranındaki hatayı düzelt.", "neden": "Kullanıcılar giriş yapamıyor.",
             "kisitlar": "API sözleşmesi değişmez.", "kapsam_disi": "", "kontrol": "./gradlew test --tests Login*"}

    def test_brief_sections_are_rendered_under_gorev_in_order_and_empty_ones_omitted(self):
        job = self.create(task=None, brief=self.BRIEF)
        gorev = jobs.section(job.body, "Task")
        self.assertEqual(gorev, "### Goal\n\nGiriş ekranındaki hatayı düzelt.\n\n### Why\n\nKullanıcılar giriş "
                                "yapamıyor.\n\n### Constraints\n\nAPI sözleşmesi değişmez.\n\n### Check\n\n"
                                "./gradlew test --tests Login*")
        self.assertEqual(jobs.section(job.body, "Görev"), gorev)  # the old heading finds it too
        self.assertNotIn("Out of scope", job.body)
        self.assertEqual(job.meta["check"], "./gradlew test --tests Login*")

    def test_brief_round_trip(self):
        brief = dict(self.BRIEF, kapsam_disi="Tasarım değişikliği.\nİkinci satır.", kontrol="pytest -q\nve gözle bak")
        job = jobs.load(self.vault, self.create(task=None, brief=brief).name)
        self.assertEqual(jobs.read_brief(job.body), names.canon_brief(brief))  # old keys in, write-form keys out
        self.assertEqual(jobs.read_brief(job.body)["out_of_scope"], "Tasarım değişikliği.\nİkinci satır.")
        self.assertEqual(job.meta["check"], "pytest -q ve gözle bak", "frontmatter copy is one line")

    def test_prompt_is_assembled_in_order_with_the_write_form_headings(self):
        job = self.create(task=None, brief=dict(self.BRIEF, neden="", kapsam_disi="Tasarım."))
        self.assertEqual(jobs.prompt(job), "## Goal\nGiriş ekranındaki hatayı düzelt.\n\n## Constraints\nAPI "
                                           "sözleşmesi değişmez.\n\n## Out of scope\nTasarım.\n\n## Check\n"
                                           "./gradlew test --tests Login*")

    def test_prompt_of_a_note_without_brief_is_its_whole_task(self):
        job = self.create()
        self.assertEqual(jobs.prompt(job), "Durum özeti.\nDal ve commitler.")
        self.assertEqual(jobs.read_brief(job.body)["goal"], "Durum özeti.\nDal ve commitler.")

    def test_prompt_of_a_hedef_only_brief_has_no_heading(self):
        job = self.create(task=None, brief={"hedef": "Yalnız hedef."})
        self.assertEqual(jobs.prompt(job), "Yalnız hedef.")

    # --- the optional Bağlam / Dokunulacak dosyalar (the owner, 2026-11-27) ---

    def test_baglam_and_dosyalar_are_their_own_sections_after_neden(self):
        brief = dict(self.BRIEF, baglam="Form src/auth/signup.ts içinde.", dosyalar="src/auth/signup.ts\n__init__.py")
        job = jobs.load(self.vault, self.create(task=None, brief=brief).name)
        self.assertEqual(jobs.section(job.body, "Task"),
                         "### Goal\n\nGiriş ekranındaki hatayı düzelt.\n\n### Why\n\nKullanıcılar giriş "
                         "yapamıyor.\n\n### Context\n\nForm src/auth/signup.ts içinde.\n\n### Files to touch"
                         "\n\n- `src/auth/signup.ts`\n- `__init__.py`\n\n### Constraints\n\nAPI sözleşmesi "
                         "değişmez.\n\n### Check\n\n./gradlew test --tests Login*")
        # the stored form comes back (one path per line), under the write-form keys
        self.assertEqual(jobs.read_brief(job.body), names.canon_brief(brief))
        self.assertEqual(jobs.prompt(job).split("\n\n## ")[2:4],
                         ["Context\nForm src/auth/signup.ts içinde.",
                          "Files to touch\n- `src/auth/signup.ts`\n- `__init__.py`"])

    def test_without_them_read_brief_has_no_such_keys(self):
        job = jobs.load(self.vault, self.create(task=None, brief=self.BRIEF).name)
        self.assertNotIn("context", jobs.read_brief(job.body))
        self.assertNotIn("files", jobs.read_brief(job.body))
        self.assertNotIn("Files to touch", jobs.prompt(job))

    def test_dosya_listesi(self):
        self.assertEqual(jobs.dosya_listesi(["a.py", " b/c.ts ", "", "a.py"]), ["a.py", "b/c.ts"])
        self.assertEqual(jobs.dosya_listesi("- `a.py`\n\n* b.py\nc d.py", not_bicimi=True), ["a.py", "b.py", "c d.py"])
        # the stored form is taken as is: a real path that starts with "- " keeps its name
        self.assertEqual(jobs.dosya_listesi("- a.py\n* b.py"), ["- a.py", "* b.py"])
        stored = jobs.dosyalar_metni(["- a.py", "b.py"])
        self.assertEqual(jobs.dosya_listesi(stored), ["- a.py", "b.py"])
        shown = jobs.brief_metni("files", stored)
        self.assertEqual(jobs.dosya_listesi(shown, not_bicimi=True), ["- a.py", "b.py"])
        self.assertEqual(jobs.brief_metni("dosyalar", stored), shown)  # the key in any spelling
        self.assertEqual(jobs.dosya_listesi(None), [])
        self.assertEqual(jobs.dosyalar_metni(["a.py", "b.py"]), "a.py\nb.py")
        for bad in (3, {"a": 1}, ["a", 3], ["a`b"], ["a\tb"], ["a\u2028b"], ["x" * 301], [f"f{i}" for i in range(101)]):
            with self.subTest(bad=str(bad)[:30]):
                with self.assertRaises(jobs.JobError):
                    jobs.dosya_listesi(bad)

    def test_brief_needs_a_hedef(self):
        with self.assertRaises(jobs.JobError):
            self.create(task=None, brief=dict(self.BRIEF, hedef="  "))
        with self.assertRaises(jobs.JobError):
            self.create(task=None, brief={"goal": "  "})

    # --- listing ---

    def test_list_jobs_across_folders_and_legacy(self):
        a = self.create()
        b = self.create()
        jobs.update(self.vault, b.name, status="done")
        os.makedirs(self.old_folder(""), exist_ok=True)
        with open(os.path.join(self.old_folder(""), "2026-11-09-1-blog.md"), "w", encoding="utf-8") as f:
            f.write("---\nproje: blog\ndurum: bitti\n---\n")
        names = {j.name: j.folder for j in jobs.list_jobs(self.vault)}
        self.assertEqual(names, {a.name: jobs.QUEUED, b.name: jobs.DONE})
        legacy = {j.name: j.folder for j in jobs.list_jobs(self.vault, legacy=True)}
        self.assertEqual(legacy["2026-11-09-1-blog.md"], jobs.LEGACY)

    # --- lock (review findings 10 and 11) ---

    def test_lock_file_is_state_jobs_lock_under_the_repo_root_not_in_tmpdir(self):
        # The CEO runs with a sandboxed TMPDIR; a lock there is not the server's lock.
        saved = os.environ.pop("OFIS_JOBS_LOCK")
        try:
            root = os.path.dirname(os.path.dirname(os.path.abspath(jobs.__file__)))
            # the state folder as names.state_dir finds it (a live durum/ is kept until the migration)
            self.assertEqual(jobs.lock_path(), os.path.join(names.state_dir(root), "jobs.lock"))
            if not os.path.isdir(os.path.join(root, "durum")):
                self.assertEqual(jobs.lock_path(), os.path.join(root, "state", "jobs.lock"))
        finally:
            os.environ["OFIS_JOBS_LOCK"] = saved
        self.assertEqual(jobs.lock_path(), saved, "tests point the lock at a temp file, never the real durum/")

    def test_lock_is_reentrant_within_one_thread(self):
        done = threading.Event()
        held = []

        def work():
            with jobs.locked(self.vault):
                held.append(jobs.lock_held())
                with jobs.locked(self.vault):
                    job = self.create()
                    jobs.update(self.vault, job.name, status="calisiyor")
            held.append(jobs.lock_held())
            done.set()

        t = threading.Thread(target=work, daemon=True)
        t.start()
        t.join(10)
        self.assertTrue(done.is_set(), "a nested lock deadlocked")
        self.assertEqual(held, [True, False])

    def test_lock_still_excludes_another_thread(self):
        order = []
        inside = threading.Event()

        def other():
            inside.wait(5)
            with jobs.locked(self.vault):
                order.append("other")

        t = threading.Thread(target=other, daemon=True)
        t.start()
        with jobs.locked(self.vault):
            inside.set()
            t.join(0.3)
            order.append("first")
        t.join(5)
        self.assertEqual(order, ["first", "other"])


# English names (stage 2 of the English infrastructure, names.py WRITE = "en"): readers accept every spelling, writers
# write the English form. Back-compat (an old Turkish note or record read by today's office) and rollback (a note the
# English office wrote, read by an office switched back to "tr") both come down to these.
EN_NOTE = """---
tags: [office, job, blog]
project: blog
title: English note
status: running
tier: code
runner: claude
session: office-blog-1110-183820-a6c4
check: 'pytest -q'
created: 2026-11-10T18:38:20
---

# blog — English note

## Task

### Goal

Ship it.

### Why

Users wait.

### Check

pytest -q

### Files to touch

- `bin/a.py`

## Result

(henüz yok)

## Related Decisions

## Related Pages
"""
# the same note as the office wrote it before stage 2
TR_NOTE = """---
tags: [ofis, is, blog]
proje: blog
baslik: English note
durum: calisiyor
katman: kod
yurutucu: claude
oturum: ofis-blog-1110-183820-a6c4
kontrol: 'pytest -q'
olusturuldu: 2026-11-10T18:38:20
---

# blog — English note

## Görev

### Hedef

Ship it.

### Neden

Users wait.

### Kontrol

pytest -q

### Dokunulacak dosyalar

- `bin/a.py`

## Sonuç

(henüz yok)

## İlgili Kararlar

## İlgili Sayfalar
"""


class EnglishNamesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = os.path.join(os.path.realpath(self.tmp.name), "Office")
        os.makedirs(self.vault)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, rel, text=EN_NOTE):
        path = os.path.join(self.vault, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def read(self, path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    def test_parse_reads_english_and_old_keys_and_values_as_the_write_form(self):
        for text in (EN_NOTE, TR_NOTE):
            _, meta, _ = jobs.parse(text)
            self.assertEqual((meta["project"], meta["status"], meta["tier"], meta["check"], meta["runner"]),
                             ("blog", "running", "code", "pytest -q", "claude"))
            self.assertNotIn("durum", meta)
            self.assertNotIn("proje", meta)
        self.assertEqual(jobs.parse(EN_NOTE)[1]["session"], "office-blog-1110-183820-a6c4")
        self.assertEqual(jobs.parse(TR_NOTE)[1]["session"], "ofis-blog-1110-183820-a6c4")  # a value stays as written

    def test_the_english_and_the_old_job_folders_are_scanned(self):
        self.put("Jobs/Active/2026-11-10-183820-blog.md")
        self.put("Jobs/Queued/2026-11-10-183821-blog.md", EN_NOTE.replace("status: running", "status: queued"))
        self.put("Isler/Bitenler/2026-11-10-183822-blog.md", TR_NOTE.replace("durum: calisiyor", "durum: bitti"))
        job = jobs.find(self.vault, "2026-11-10-183820-blog")
        self.assertEqual((job.folder, job.meta["status"]), (jobs.ACTIVE, "running"))
        old = jobs.find(self.vault, "2026-11-10-183822-blog")
        self.assertEqual((old.folder, old.meta["status"]), (jobs.DONE, "done"))
        self.assertEqual(sorted(j.folder for j in jobs.list_jobs(self.vault)),
                         sorted([jobs.ACTIVE, jobs.QUEUED, jobs.DONE]))
        self.assertEqual(jobs.find_by_session(self.vault, "office-blog-1110-183820-a6c4").name,
                         "2026-11-10-183820-blog.md")

    def test_a_name_in_both_spellings_of_the_job_folders_is_refused(self):
        self.put("Jobs/Active/2026-11-10-183820-blog.md")
        self.put("Isler/Bitenler/2026-11-10-183820-blog.md")
        with self.assertRaises(jobs.JobError):
            jobs.find(self.vault, "2026-11-10-183820-blog")

    def test_a_status_change_moves_an_old_note_to_the_write_form_folder_and_keys(self):
        src = self.put("Isler/Devam-Edenler/2026-11-10-183820-blog.md", TR_NOTE)
        job = jobs.update(self.vault, "2026-11-10-183820-blog", status="bitti", expect=("calisiyor",),
                          fields={"bitis": "2026-11-10T19:00:00"}, append_result="Bitti.")
        self.assertFalse(os.path.exists(src))
        self.assertEqual(os.path.dirname(job.path), jobs.folder_path(self.vault, jobs.DONE))
        self.assertEqual(os.path.dirname(job.path), os.path.join(self.vault, "Jobs", "Finished"))
        self.assertEqual((job.folder, job.meta["status"], job.meta["finished"], job.meta["scorecard"]),
                         (jobs.DONE, "done", "2026-11-10T19:00:00", "pending"))
        text = self.read(job.path)
        self.assertIn("status: done\n", text)
        self.assertIn("finished: 2026-11-10T19:00:00\n", text)
        self.assertNotIn("durum:", text)  # the other spelling of the key went with the write
        self.assertIn("## Result\n\nBitti.", text)  # the Result section is rewritten under the write-form heading
        self.assertNotIn("## Sonuç", text)
        self.assertEqual(jobs.section(job.body, "Sonuç"), "Bitti.")
        self.assertIn("proje: blog", text)  # keys nobody wrote stay as they are (they converge when written)

    def test_an_english_note_keeps_its_keys_on_an_update(self):
        src = self.put("Jobs/Active/2026-11-10-183820-blog.md")
        job = jobs.update(self.vault, "2026-11-10-183820-blog", status="done", expect=("running",),
                          append_result="Done.")
        self.assertFalse(os.path.exists(src))
        self.assertEqual(os.path.dirname(job.path), os.path.join(self.vault, "Jobs", "Finished"))
        text = self.read(job.path)
        self.assertIn("status: done\n", text)
        self.assertIn("## Result\n\nDone.", text)
        self.assertIn("project: blog", text)

    def test_settle_moves_a_note_from_the_old_folder_with_the_same_status(self):
        self.put("Isler/Devam-Edenler/2026-11-10-183820-blog.md", TR_NOTE)
        job = jobs.settle(self.vault, "2026-11-10-183820-blog")
        self.assertEqual(os.path.dirname(job.path), jobs.folder_path(self.vault, jobs.ACTIVE))
        self.assertEqual(os.path.dirname(job.path), os.path.join(self.vault, "Jobs", "Active"))
        self.assertEqual(job.folder, jobs.ACTIVE)

    def test_english_and_old_headings_are_read(self):
        for text in (EN_NOTE, TR_NOTE):
            _, _, body = jobs.parse(text)
            brief = jobs.read_brief(body)
            self.assertEqual((brief["goal"], brief["why"], brief["check"], brief["files"]),
                             ("Ship it.", "Users wait.", "pytest -q", "bin/a.py"))
            prompt = jobs.prompt(jobs.Job("x.md", jobs.ACTIVE, "", {}, body))
            self.assertTrue(prompt.startswith("## Goal\nShip it."))  # the session gets the write-form headings
            self.assertEqual(jobs.section(body, "Görev"), jobs.section(body, "Task"))
            self.assertEqual(jobs.set_section(body, "Result", "z", before="Related Decisions").count("\n## "),
                             body.count("\n## "))

    def test_set_line_writes_the_write_form_and_drops_the_other_spellings(self):
        lines = ["durum: calisiyor", "proje: blog", "project: other"]
        jobs._set_line(lines, "durum", "done")
        self.assertEqual(lines, ["status: done", "proje: blog", "project: other"])
        lines = ["durum: calisiyor", "status: queued", "x: 1"]
        jobs._set_line(lines, "status", "done")  # the write-form line is the one kept
        self.assertEqual(lines, ["status: done", "x: 1"])
        lines = ["x: 1"]
        jobs._set_line(lines, "katman", "code")
        self.assertEqual(lines, ["x: 1", "tier: code"])

    def test_create_takes_english_and_old_brief_and_field_keys(self):
        for fields, brief in (({"tier": "code", "budget_usd": "2"},
                               {"goal": "Ship it.", "check": "pytest -q", "files": ["bin/a.py"]}),
                              ({"katman": "kod", "butce_usd": "2"},
                               {"hedef": "Ship it.", "kontrol": "pytest -q", "dosyalar": ["bin/a.py"]})):
            job = jobs.create(self.vault, "blog", "T", fields=fields, now=NOW, brief=brief)
            self.assertEqual(os.path.dirname(job.path), jobs.folder_path(self.vault, jobs.QUEUED))
            self.assertEqual(os.path.dirname(job.path), os.path.join(self.vault, "Jobs", "Queued"))
            text = self.read(job.path)
            for expected in ("tier: code", "budget_usd: 2", "check: pytest -q", "### Goal\n\nShip it.",
                             "### Files to touch\n\n- `bin/a.py`"):
                self.assertIn(expected, text)
            for old in ("katman:", "butce_usd:", "kontrol:", "### Hedef"):
                self.assertNotIn(old, text)
            self.assertEqual(job.meta["check_digest"], jobs.kontrol_digest("pytest -q"))
        self.assertEqual(jobs.folder_for("queued"), jobs.QUEUED)
        self.assertEqual(jobs.folder_for("sirada"), jobs.QUEUED)

    def test_a_record_in_either_spelling_is_read_and_written_in_the_write_form(self):
        base = os.path.realpath(self.tmp.name)
        state_dir = os.path.join(base, "state")
        os.makedirs(os.path.join(state_dir, "jobs"))
        with open(os.path.join(state_dir, "jobs", "2026-11-10-183820-blog.json"), "w", encoding="utf-8") as f:
            json.dump({"job": "2026-11-10-183820-blog.md", "tier": "code", "spent_usd": "0.5", "depends_on": "a.md",
                       "billing": "subscription", "quota_resume": {"count": 1, "times": ["2026-11-10T19:00:00"]},
                       "quota_fallback": {"primary": "opus", "backup": "sonnet"}}, f)
        data = records.load(state_dir, "2026-11-10-183820-blog")
        self.assertEqual((data["job"], data["tier"], data["spent_usd"], data["billing"]),
                         ("2026-11-10-183820-blog.md", "code", "0.5", "subscription"))
        self.assertEqual(data["quota_resume"]["times"], ["2026-11-10T19:00:00"])
        self.assertEqual(data["quota_fallback"], {"primary": "opus", "backup": "sonnet"})
        job = jobs.Job("2026-11-10-183820-blog.md", jobs.ACTIVE, "", {}, "")
        self.assertEqual(records.get(state_dir, job, "bagimli"), "a.md")
        self.assertEqual(records.server_value(state_dir, "2026-11-10-183820-blog", "katman"), "code")

        # an old record (the old state folder's isler/, Turkish keys and values): read, and a write moves it to the
        # write-form folder with the write-form keys
        old_state = os.path.join(base, "durum")
        os.makedirs(os.path.join(old_state, "isler"))
        with open(os.path.join(old_state, "isler", "2026-11-10-183820-blog.json"), "w", encoding="utf-8") as f:
            json.dump({"is": "2026-11-10-183820-blog.md", "katman": "kod", "harcanan_usd": "0.5",
                       "bagimli": "a.md", "kimlik": "abonelik",
                       "kota_devam": {"sayi": 1, "zamanlar": ["2026-11-10T19:00:00"]},
                       "kota_yedegi": {"asil": "opus", "yedek": "sonnet"}}, f)
        data = records.load(old_state, "2026-11-10-183820-blog")
        self.assertEqual((data["job"], data["tier"], data["spent_usd"], data["billing"]),
                         ("2026-11-10-183820-blog.md", "code", "0.5", "subscription"))
        self.assertEqual(data["quota_resume"]["times"], ["2026-11-10T19:00:00"])
        self.assertEqual(data["quota_fallback"], {"primary": "opus", "backup": "sonnet"})
        self.assertEqual(records.get(old_state, job, "depends_on"), "a.md")
        data = records.update(old_state, "2026-11-10-183820-blog", {"harcanan_usd": "0.7", "kota_devam": {"sayi": 2}},
                              create=False)
        self.assertEqual(data["spent_usd"], "0.7")
        self.assertEqual(records.path(old_state, "2026-11-10-183820-blog"),
                         os.path.join(old_state, "jobs", "2026-11-10-183820-blog.json"))
        with open(records.path(old_state, "2026-11-10-183820-blog"), encoding="utf-8") as f:
            stored = json.load(f)
        self.assertEqual((stored["job"], stored["spent_usd"], stored["quota_resume"]["count"], stored["billing"]),
                         ("2026-11-10-183820-blog.md", "0.7", 2, "subscription"))
        self.assertNotIn("harcanan_usd", stored)
        self.assertEqual(records.load(old_state, "2026-11-10-183820-blog")["spent_usd"], "0.7")

    def test_an_office_rolled_back_to_the_turkish_names_reads_the_english_notes(self):
        """Rollback (names.WRITE = "tr") in its own process: an English note in Jobs/Active is found and an update
        moves it to Isler/Bitenler with Turkish keys; a new job goes to Isler/Siradakiler with Turkish keys and
        headings. Then today's office reads both again."""
        self.put("Jobs/Active/2026-11-10-183820-blog.md")
        script = (
            "import os, sys, json\n"
            f"sys.path.insert(0, {os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'bin')!r})\n"
            "import names\n"
            "names.set_write_mode('tr')\n"
            "import jobs\n"
            "from datetime import datetime\n"
            "vault = sys.argv[1]\n"
            "job = jobs.find(vault, '2026-11-10-183820-blog')\n"
            "moved = jobs.update(vault, job.name, status='done', append_result='Bitti.')\n"
            "new = jobs.create(vault, 'blog', 'T', now=datetime(2026, 11, 11, 9, 0, 0),\n"
            "                  brief={'goal': 'Ship.', 'check': 'true'})\n"
            "print(json.dumps({'found': job.folder, 'moved': os.path.relpath(moved.path, vault),\n"
            "                  'status': moved.meta['durum'], 'new': os.path.relpath(new.path, vault),\n"
            "                  'moved_text': open(moved.path).read(), 'new_text': open(new.path).read()}))\n")
        env = dict(os.environ, OFIS_JOBS_LOCK=os.path.join(self.tmp.name, "jobs.lock"))
        out = subprocess.run([sys.executable, "-I", "-c", script, self.vault], capture_output=True, text=True,
                             env=env, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout)
        self.assertEqual((got["found"], got["status"]), ("Devam-Edenler", "bitti"))
        self.assertEqual(got["moved"], os.path.join("Isler", "Bitenler", "2026-11-10-183820-blog.md"))
        self.assertIn("durum: bitti\n", got["moved_text"])
        self.assertIn("## Sonuç\n\nBitti.", got["moved_text"])
        self.assertEqual(got["new"], os.path.join("Isler", "Siradakiler", "2026-11-11-090000-blog.md"))
        for expected in ("tags: [ofis, is, blog]", "proje: blog", "durum: sirada", "kontrol: true", "## Görev",
                         "### Hedef\n\nShip.", "## Sonuç", "## İlgili Sayfalar\n- [[OFIS/README]]"):
            self.assertIn(expected, got["new_text"])
        # and back: today's (English) office reads the rolled-back office's notes
        job = jobs.find(self.vault, "2026-11-11-090000-blog")
        self.assertEqual((job.folder, job.meta["status"], job.meta["check"]), (jobs.QUEUED, "queued", "true"))
        self.assertEqual(jobs.read_brief(job.body)["goal"], "Ship.")
        self.assertEqual(jobs.find(self.vault, "2026-11-10-183820-blog").meta["status"], "done")


if __name__ == "__main__":
    unittest.main()
