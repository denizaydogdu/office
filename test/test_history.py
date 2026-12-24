"""Release pilots using temporary state, fake workers and the production dispatcher."""
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_akis as flow
import jobs
import kontrol
import launch
import names
import records


class HistoryTest(flow.Base):
    def pilot(self, approve=True, restart=False):
        self.cfg["codex_bin"] = ""
        out = self.start("kucuk-is", kontrol="echo PRIVATE_OUTPUT; test -d .")
        group, steps = out["grup"], out[flow.O.JOBS]
        code, review, approval = steps
        self.assertEqual(self.po.dispatch(), [code])
        records.update(self.durum, code, {"spent_usd": "0.12", "calls": "2"})
        self.report(code, "bitti", "PRIVATE_NOTE token=PRIVATE_KEY")
        if restart:
            with patch.object(self.po.kontrol, "_apply", side_effect=SystemExit), self.assertRaises(SystemExit):
                self.po.kontrol.run_pending()
            for _ in range(2):
                worker = kontrol.KontrolWorker(self.cfg, self.ceo, self.durum, log=io.StringIO(),
                                               runner=lambda *a, **kw: self.fail("duplicate Check"))
                worker.run_one(code)
        else:
            self.po.kontrol.run_pending()
        self.assertEqual(self.status(code), flow.S.DONE)
        self.po.dispatch()
        self.codex_review()
        self.po.dispatch()
        self.report(review, "bitti", "PRIVATE_REVIEW\nKARAR: ONAY")
        self.po.dispatch()
        note, _ = self.card(group)
        self.ok("cevapla", note, "Onaylıyorum" if approve else "PRIVATE_DECISION")
        self.assertEqual(self.status(approval), flow.S.DONE if approve else flow.S.STUCK)
        data = self.ok("status", jobs.stem(code))
        self.assertEqual(data, self.ok("durum", code))
        events = data["events"]
        kinds = [row["event"] for row in events]
        self.assertEqual(kinds.count("check_passed"), 1)
        self.assertEqual(kinds.count("check_recovered"), int(restart))
        self.assertEqual(kinds.count("approval_requested"), 1)
        self.assertIn("review_approved", kinds)
        self.assertEqual(kinds[-1], "approved" if approve else "not_approved")
        self.assertEqual([row["at"] for row in events], sorted(row["at"] for row in events))
        self.assertTrue(any(row.get("model") == "opus" for row in events))
        self.assertTrue(any(row.get("spent_usd") == "0.12" for row in events))
        self.assertEqual(len({row["job"] for row in events}), 3)
        self.assertEqual(data["job"], self.ok("status", code)["job"])
        self.assertEqual(self.ok("status", approval)["events"], events)
        files = list((Path(self.durum) / "history").glob("*.json"))
        self.assertEqual(len(files), 3)
        text = json.dumps(data) + "".join(f.read_text() for f in files)
        for private in ("PRIVATE_", self.project, "Giriş hatası", "echo ", "token=", "Onaylıyorum"):
            self.assertNotIn(private, text)

    def test_approved(self):
        self.pilot()

    def test_rejected(self):
        self.pilot(approve=False)

    def test_restarted(self):
        self.pilot(restart=True)

    def standalone(self):
        candidate = self.ok("add", "--project", "blog", "--title", "PRIVATE_TITLE", "--goal", "PRIVATE_GOAL",
                            "--tier", "general")
        return candidate[flow.O.JOB]

    def test_legacy_and_unavailable_history_do_not_fabricate_events(self):
        name = self.standalone()
        [path] = (Path(self.durum) / "history").glob("*.json")
        path.unlink()
        data = self.ok("status", name)
        self.assertEqual(data["events"], [])
        self.assertEqual(data["missing"], [data["job"]])
        self.assertFalse(path.exists())
        self.refused("status", "../private")
        self.refused("status", "missing")

    def test_malformed_or_linked_history_never_discloses_data_or_blocks_cancellation(self):
        name = self.standalone()
        [path] = (Path(self.durum) / "history").glob("*.json")
        row = json.loads(path.read_text())
        row["events"][0]["raw"] = "PRIVATE_NOTE"
        path.write_text(json.dumps(row))
        self.assertNotIn("PRIVATE_NOTE", self.refused("status", name))
        path.unlink()
        target = Path(self.root) / "private"
        target.write_text("PRIVATE_NOTE")
        path.symlink_to(target)
        self.assertNotIn("PRIVATE_NOTE", self.refused("status", name))
        with patch("sys.stderr", new=io.StringIO()):
            self.ok("cancel", name)
        self.assertEqual(self.status(name), flow.S.CANCELLED)
        self.assertEqual(target.read_text(), "PRIVATE_NOTE")

    def test_unversioned_history_keeps_the_v1_shape_and_goes_on(self):
        import job_history
        name = self.standalone()
        [path] = (Path(self.durum) / "history").glob("*.json")
        old = json.loads(path.read_text())
        # Office v1.0.0 refuses any other key: going back to it must keep working without a conversion
        self.assertEqual(set(old), {"job", "events"})
        job_history.record(self.durum, name, "cancelled")
        new = json.loads(path.read_text())
        self.assertEqual(set(new), {"job", "events"})
        self.assertEqual(new["events"][:-1], old["events"])
        self.assertEqual(len(new["events"]), len(old["events"]) + 1)

    def test_a_newer_history_is_refused_by_name_and_never_written_over(self):
        import job_history
        name = self.standalone()
        [path] = (Path(self.durum) / "history").glob("*.json")
        for schema in (2, 1, "PRIVATE_NOTE"):
            path.write_text(json.dumps(dict(json.loads(path.read_text()), schema=schema)))
            before = path.read_bytes()
            refused = self.refused("status", name)
            self.assertIn("newer office version", refused)
            self.assertNotIn("PRIVATE_NOTE", refused)
            with patch("sys.stderr", new=io.StringIO()) as err:
                job_history.record(self.durum, name, "cancelled")
            self.assertIn("history write failed", err.getvalue())
            self.assertEqual(path.read_bytes(), before)

    def test_no_private_record_value_reaches_the_file_or_the_export(self):
        import job_history
        name = self.standalone()
        private = "PRIVATE sk-ant-api03-x selin@example.com /Users/selin/blog"
        for event in sorted(job_history.EVENTS):
            with patch.object(records, "load", return_value={k: private for k in records.FIELDS}):
                job_history.record(self.durum, name, event, attempt=private,
                                   proof={"passed": private, "total": private, "output": private})
        [path] = (Path(self.durum) / "history").glob("*.json")
        data = self.ok("status", name)
        self.assertGreaterEqual({e["event"] for e in data["events"]}, job_history.EVENTS)
        for text in (path.read_text(), json.dumps(data)):
            for word in ("PRIVATE", "sk-ant", "selin", "/Users"):
                self.assertNotIn(word, text)

    def test_a_file_put_back_from_an_archive_gives_the_same_timeline(self):
        import tarfile
        name = self.standalone()
        [path] = (Path(self.durum) / "history").glob("*.json")
        before, archive = self.ok("status", name), Path(self.root) / "history.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(path, arcname=path.name)
        path.unlink()
        self.assertEqual(self.ok("status", name)["missing"], [before["job"]])
        with tarfile.open(archive) as tar:
            path.write_bytes(tar.extractfile(path.name).read())
        self.assertEqual(self.ok("status", name), before)

    def test_repeated_event_and_unknown_model(self):
        import job_history
        name = self.standalone()
        records.update(self.durum, name, {"model": "private-model", "spent_usd": "PRIVATE_KEY"})
        for _ in range(2):
            job_history.record(self.durum, name, "starting")
        data = self.ok("status", name)
        self.assertEqual([e["event"] for e in data["events"]], ["queued", "starting"])
        self.assertEqual(data["events"][-1]["model"], "other")
        self.assertNotIn("private", json.dumps(data).lower())

    def test_restore_previous_settings(self):
        path = Path(self.root) / "office.json"
        old = json.dumps(self.cfg).encode()
        path.write_bytes(old)
        initial = launch.load(str(path))
        pilot = json.loads(old)
        pilot["projects"]["blog"]["acceptance_suite"] = "pilot-v1"
        path.write_text(json.dumps(pilot))
        self.assertEqual(launch.load(str(path))["projects"]["blog"]["acceptance_suite"], "pilot-v1")
        path.write_bytes(old)
        self.assertEqual(launch.load(str(path)), initial)
        self.assertEqual(path.read_bytes(), old)


if __name__ == "__main__":
    unittest.main()
