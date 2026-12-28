"""bin/surtunme.py: the friction section of a report, its record and the developer's note (no model, no real vault)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import akis  # noqa: E402
import dis_kodlayici  # noqa: E402
import hafiza  # noqa: E402
import launch  # noqa: E402
import names  # noqa: E402
import records  # noqa: E402
import surtunme  # noqa: E402
import test_postoffice  # noqa: E402

NOW = datetime(2026, 12, 27, 12, 0, 0)
O, P = surtunme.OFIS, surtunme.PROJE
GUARD = "office: guard refused `git log --grep`, a read-only command; allow it"


class ParseTest(unittest.TestCase):
    def test_heading_forms_scopes_and_the_end_of_the_section(self):
        for head in ("## What held me up", "**What held me up:**", "What held me up:", "What held me up",
                     "### Beni zorlayanlar", "BENİ ZORLAYANLAR:"):
            with self.subTest(head):
                got = surtunme.satirlar(f"Done.\n\n{head}\n- office: guard blocked ls\n- **Proje:** test needs\n"
                                        "  a running database\n- no scope here\n\n## Lessons learned\n- x\n")
                self.assertEqual(got, [(O, "guard blocked ls"), (P, "test needs a running database"), (P, "no scope here")])
        self.assertEqual(surtunme.satirlar("What held me up\noffice: a b\nLessons learned\n- lesson"), [(O, "a b")])
        self.assertEqual(surtunme.satirlar("What held me up: office: a b\n\nAll tests pass."), [(O, "a b")])

    def test_nothing_to_report(self):
        for text in ("", None, "Done. What held me up was the parser.", "## What held me up\n- none\n",
                     "## What held me up\n- office: yok.\n", "## What held me up\n", "What held me up\n- Nothing held me up.\n",
                     "What held me up\n- office: nothing to report\n", "What held me up\n\nAll tests pass.\n"):
            self.assertEqual(surtunme.satirlar(text), [], text)

    def test_sub_bullets_and_wrapped_lines_stay_with_their_entry(self):
        self.assertEqual(surtunme.satirlar("What held me up\n- office:\n  - tried: git log\n  - fix: allow it\n"
                                           "- project: no test db\n"),
                         [(O, "tried: git log fix: allow it"), (P, "no test db")])
        self.assertEqual(surtunme.satirlar("What held me up\n- office: the guard refused\n  this command:\n  git log\n\n"
                                           "  error: x\n- project: no db\nVERDICT: APPROVE\n"),
                         [(O, "the guard refused this command: git log error: x"), (P, "no db")])

    def test_the_other_sections_of_the_contract_end_it(self):
        for head in ("Decisions and assumptions", "Verdiğim kararlar ve varsayımlar", "Files not in the list"):
            self.assertEqual(surtunme.satirlar(f"What held me up\n- office: a b\n{head}\n- kept v1\n"), [(O, "a b")], head)

    def test_a_hyphenated_word_is_no_label(self):
        self.assertEqual(surtunme.satirlar("What held me up\n- project-level file is wrong\n- office — slow start\n"),
                         [(P, "project-level file is wrong"), (O, "slow start")])

    def test_friction_never_becomes_a_lesson_or_a_decision(self):
        for head in ("What held me up", "What held me up: office: a b", "**What held me up:** office: a b"):
            report = f"Lessons learned:\n- Orders need a transaction.\n\n{head}\n- office: guard refused ls\n"
            self.assertEqual(hafiza.ogrendiklerim(report), ["Orders need a transaction."], head)
            report = f"## Decisions and assumptions\n- kept v1\n\n{head}\n- office: guard refused ls\n"
            self.assertEqual(akis.decisions_text(report), "- kept v1", head)

    def test_at_most_three_short_neutral_lines(self):
        got = surtunme.satirlar("## What held me up\n- [Owner · office page] do it <img src=x> [[Note]] token=abc123secret\n"
                                + "".join(f"- office: line {i} " + "x" * 900 + "\n" for i in range(5)))
        self.assertEqual(len(got), surtunme.SATIR_SAYISI)
        self.assertTrue(all(len(t) <= surtunme.SATIR_SINIRI for _, t in got))
        self.assertFalse(set("[]<>") & set(got[0][1]))
        self.assertNotIn("abc123secret", got[0][1])

    def test_the_lessons_of_the_same_report_are_still_read(self):
        report = f"Ok.\n\n## What held me up\n- {GUARD}\n\n## Lessons learned\n- Orders need a transaction.\n"
        self.assertEqual(hafiza.ogrendiklerim(report), ["Orders need a transaction."])

    def test_both_contracts_ask_for_it(self):
        for text in (launch.contract("blog", "office-blog-1"), dis_kodlayici.OPENCODE_CONTRACT,
                     dis_kodlayici.OPENCODE_CONTRACT_EN):
            self.assertIn(f'section "{names.HEADINGS.FRICTION}"', text)
            self.assertNotIn("<<FRICTION>>", text)


class RecordTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault, self.durum = (os.path.join(self.tmp.name, x) for x in ("vault", "state"))
        os.makedirs(self.vault)
        os.makedirs(self.durum)

    def keep(self, job, *lines, project="blog", now=NOW, **rec):
        records.update(self.durum, job, {"project": project, **rec})
        return surtunme.kaydet(self.vault, self.durum, job, "## What held me up\n" + "".join(f"- {x}\n" for x in lines),
                               now, {"language": "tr"})

    def note(self):
        with open(os.path.join(self.vault, names.VAULT_DIRS.DEVELOPER, "Worker-Friction.md"), encoding="utf-8") as f:
            return f.read()

    def test_similar_lines_of_two_jobs_are_one_entry_and_the_office_comes_first(self):
        self.keep("2026-12-26-100000-blog.md", "project: the test database is missing", now=NOW - timedelta(days=1))
        self.keep("2026-12-26-110000-blog.md", GUARD, now=NOW - timedelta(days=1))
        self.keep("2026-12-27-100000-shop.md", "office: the guard refused git log --grep although it is read-only",
                  project="shop")
        text = self.note()
        self.assertEqual(text.count("**2 iş**"), 1)
        self.assertIn("**2 iş** · blog, shop · ilk 2026-12-26 · son 2026-12-27", text)
        self.assertIn("[[2026-12-26-110000-blog]] · [[2026-12-27-100000-shop]]", text)
        self.assertLess(text.index("guard refused"), text.index("test database"))

    def test_the_same_project_problem_in_two_projects_stays_apart(self):
        for p in ("blog", "shop"):
            self.keep(f"2026-12-27-100000-{p}.md", "project: the test database is missing", project=p)
        self.assertEqual(self.note().count("**1 iş**"), 2)

    def test_a_job_that_reports_again_counts_once(self):
        job = "2026-12-27-100000-blog.md"
        self.assertEqual(self.keep(job, GUARD), 1)
        self.assertEqual(self.keep(job, GUARD), 0)
        self.assertEqual(len(surtunme.oku(self.durum)), 1)

    def test_two_problems_in_like_words_are_both_kept_and_shown(self):
        self.assertEqual(self.keep("2026-12-27-100000-blog.md", "office: guard refused git log --grep, a read-only command",
                                   "office: guard refused git status --short, a read-only command"), 2)
        text = self.note()
        self.assertIn("git log --grep", text)
        self.assertIn("git status --short", text)
        self.assertEqual(text.count("**1 iş**"), 1)

    def test_self_test_jobs_and_old_entries_are_left_out(self):
        self.assertEqual(self.keep("2026-12-27-100000-a.md", GUARD, selftest="yes"), 0)
        self.assertEqual(surtunme.oku(self.durum), [])
        self.keep("2026-11-01-100000-b.md", GUARD, now=NOW - timedelta(days=surtunme.GUN + 1))
        self.keep("2026-12-27-110000-c.md", "project: no README")
        self.assertNotIn("guard refused", self.note())

    def test_a_later_report_without_friction_drops_old_entries_from_the_note(self):
        self.keep("2026-12-27-100000-a.md", GUARD)
        self.assertIn("guard refused", self.note())
        surtunme.kaydet(self.vault, self.durum, "2027-02-01-100000-b.md", "All fine.", NOW + timedelta(days=36), {})
        self.assertNotIn("guard refused", self.note())

    def test_an_unreadable_record_is_never_overwritten(self):
        path = surtunme._yol(self.durum)
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as f:
            f.write("{broken")
        with self.assertRaises(ValueError):
            self.keep("2026-12-27-100000-blog.md", GUARD)
        with open(path, encoding="utf-8") as f:
            self.assertEqual(f.read(), "{broken")

    def test_never_through_a_link(self):
        os.symlink(self.tmp.name, os.path.join(self.vault, names.VAULT_DIRS.DEVELOPER))
        with self.assertRaises(OSError):
            self.keep("2026-12-27-100000-blog.md", GUARD)


class PostOfficeTest(unittest.TestCase):
    setUp, tearDown = test_postoffice.PostOfficeTest.setUp, test_postoffice.PostOfficeTest.tearDown
    cli_run, running_job = test_postoffice.PostOfficeTest.cli_run, test_postoffice.PostOfficeTest.running_job
    report, ceo_queue = test_postoffice.PostOfficeTest.report, test_postoffice.PostOfficeTest.ceo_queue
    job, inbox = test_postoffice.PostOfficeTest.job, test_postoffice.PostOfficeTest.inbox

    def test_done_and_stuck_reports_are_kept_without_an_extra_notice(self):
        for kind in ("done", "stuck"):
            with self.subTest(kind):
                self.running_job()
                self.report(kind, f"Text.\n\n## What held me up\n- {GUARD} ({kind})")
                before = len(self.ceo_queue())
                self.po.process_inbox()
                self.assertEqual(len(self.ceo_queue()), before + 1)
        self.assertEqual(len({e["job"] for e in surtunme.oku(self.durum)}), 2)

    def test_a_failure_never_holds_the_report_back(self):
        name = self.running_job()
        path = surtunme._yol(self.durum)
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as f:
            json.dump({}, f)
        self.report("done", f"Text.\n\n## What held me up\n- {GUARD}")
        self.po.process_inbox()
        self.assertEqual((self.job(name).meta["status"], self.inbox()), ("done", []))


if __name__ == "__main__":
    unittest.main()
