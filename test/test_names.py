"""Tests for bin/names.py (the one table of the office's names and its readers; English infrastructure, step S0).

The table: no area maps one spelling to two names, new names are plain ASCII and unique in their area. The readers:
canon is per area, idempotent, round-trips in both write modes and passes unknown values through. Since stage 2 the
default write mode is "en" and every module constant equals the registry's write form; "tr" (a rollback) is tested by
setting it explicitly. Coverage: every key path of
office.example.json, every office.py command, sub-action, choice and flag. web/names.js is the generator's current output.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "bin"))
sys.path.insert(0, HERE)
import sahip_yasaklari  # noqa: E402,F401 (the tests' neutral config, test/sahip_yasaklari.py)
import names  # noqa: E402

NODE = shutil.which("node")
HID = "0123456789abcdef"


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def _load(rel):
    return json.loads(_read(rel))


def _tables():
    """(label, {ATTR: N}) of every area and every nested key table below it (CONFIG blocks, command sub-actions)."""
    out = []

    def walk(label, entries):
        out.append((label, entries))
        for attr, e in entries.items():
            children = e.children()
            if children:
                walk(f"{label}.{attr}", children)

    for key, (export, entries) in names._SPECS.items():
        walk(export, entries)
    return out


DEFAULT_WRITE = names.WRITE  # the registry's own default ("en" since stage 2)


class WriteModeCase(unittest.TestCase):
    def tearDown(self):
        names.set_write_mode(DEFAULT_WRITE)


class TableTest(WriteModeCase):
    def test_both_modes_build(self):
        for mode in names.MODES:
            names.set_write_mode(mode)
            self.assertEqual(names.WRITE, mode)
        with self.assertRaises(ValueError):
            names.set_write_mode("de")
        self.assertEqual(names.WRITE, "en")

    def test_no_spelling_names_two_entries(self):
        for label, entries in _tables():
            seen = {}
            for attr, e in entries.items():
                for s in e.spellings():
                    if s is None:
                        continue
                    self.assertNotIn(s, seen, f"{label}: {s!r} names {seen.get(s)} and {attr}")
                    seen[s] = attr

    def test_new_names_ascii_and_unique(self):
        for label, entries in _tables():
            news = [e.new for e in entries.values() if e.new is not None]
            self.assertEqual(len(news), len(set(news)), label)
            for new in news:
                text = new.replace("·", "") if label == "PREFIXES" else new  # the heads keep the plan's middle dot
                self.assertTrue(text.isascii(), f"{label}: {new!r}")
                self.assertTrue(new.strip(), label)

    def test_no_new_name_is_another_entrys_old_name(self):
        for label, entries in _tables():
            for attr, e in entries.items():
                for other_attr, other in entries.items():
                    if other is not e and e.new is not None:
                        self.assertNotIn(e.new, other.old, f"{label}: {attr} new = {other_attr} old")

    def test_area_objects_survive_a_flip(self):
        status = names.STATUS
        with names.write_mode("tr"):
            self.assertIs(names.STATUS, status)
            self.assertEqual(status.RUNNING, "calisiyor")
            self.assertEqual(names.CMD_FILE, "ofis.py")
            self.assertEqual(names.CONFIG.CEO_ROTATION, "ceo_yenileme")
            self.assertEqual(names.CONFIG.CEO_ROTATION.DAILY, "gunluk")
            self.assertEqual(names.COMMANDS.SCHEDULE.ADD, "ekle")
        self.assertEqual(names.WRITE, "en")
        self.assertEqual(status.RUNNING, "running")
        self.assertEqual(names.CMD_FILE, "office.py")
        self.assertEqual(names.CONFIG.CEO_ROTATION, "ceo_rotation")
        self.assertEqual(names.CONFIG.CEO_ROTATION.DAILY, "daily")
        self.assertEqual(names.COMMANDS.PARALLEL.DECIDE.MERGE, "merge")
        self.assertEqual(names.SESSION_NAME_PATTERN, "office-[a-z0-9-]{1,80}")
        self.assertEqual(names.AUTOSTART_LABEL, "local.office.server")

    def test_iteration_gives_write_forms(self):
        self.assertEqual(tuple(names.TIER), ("planning", "code", "review", "general", "easy", "approval"))
        with names.write_mode("tr"):
            self.assertEqual(tuple(names.TIER), ("planlama", "kod", "inceleme", "genel", "kolay", "onay"))
            self.assertEqual(names.STATUS.attrs()["DONE"], "bitti")
        self.assertEqual(names.STATUS.attrs()["DONE"], "done")
        self.assertIs(names.STATUS.entry("done"), names.STATUS.entry("bitti"))
        self.assertIsNone(names.STATUS.entry("nope"))


class CanonTest(WriteModeCase):
    def test_idempotent_and_round_trip_in_both_modes(self):
        for mode in names.MODES:
            names.set_write_mode(mode)
            for key, area in names._AREAS.items():
                for attr, e in area.entries().items():
                    want = e.write(mode)
                    for s in e.spellings():
                        got = names.canon(key, s)
                        self.assertEqual(got, want, f"{mode} {key} {s!r}")
                        self.assertEqual(names.canon(key, got), got)
                    self.assertEqual(names.spellings(key, want)[0], want)

    def test_unknown_values_pass_through(self):
        for value in ("nope", "", None, 5, ["kod"], "KOD", " kod"):
            self.assertEqual(names.canon("tier", value), value)
        self.assertEqual(names.spellings("tier", "nope"), ("nope",))
        with self.assertRaises(KeyError):
            names.canon("no_such_area", "kod")

    def test_area_by_name_or_object(self):
        self.assertEqual(names.canon("STATUS", "bitti"), "done")
        self.assertEqual(names.canon(names.STATUS, "bitti"), "done")

    def test_canon_is_per_area(self):
        with names.write_mode("en"):
            self.assertEqual(names.canon("tier", "kod"), "code")
            self.assertEqual(names.canon("step", "kod"), "code")
            self.assertEqual(names.canon("tier", "genel"), "general")
            self.assertEqual(names.canon("specialty", "genel"), "general")
            self.assertEqual(names.canon("fm_keys", "durum"), "status")
            self.assertEqual(names.canon("commands", "durum"), "status")
            self.assertEqual(names.canon("jarvis", "durum"), "status")
            self.assertEqual(names.canon("correction", "devam"), "resume")
            self.assertEqual(names.canon("commands", "iptal"), "cancel")
            self.assertEqual(names.canon("status", "iptal"), "cancelled")
            self.assertEqual(names.canon("status", "kod"), "kod")
            self.assertEqual(names.canon("card_status", "bitti"), "bitti")

    def test_canon_meta(self):
        meta = {"tags": ["ofis", "is"], "proje": "arge", "durum": "calisiyor", "katman": "kod", "uzmanlik": "mobil",
                "model_kaynagi": "elle", "deneme": "evet", "yurutucu": "deniz", "zzz": 1, "baslik": "Kod yaz"}
        with names.write_mode("tr"):
            self.assertEqual(names.canon_meta(meta), meta)
            self.assertEqual(list(names.canon_meta(meta)), list(meta))
        # the default write mode is "en"
        out = names.canon_meta(meta)
        self.assertEqual(out, {"tags": ["ofis", "is"], "project": "arge", "status": "running", "tier": "code",
                               "specialty": "mobile", "model_source": "manual", "selftest": "yes",
                               "runner": "owner", "zzz": 1, "title": "Kod yaz"})
        self.assertEqual(list(out)[:3], ["tags", "project", "status"])
        self.assertEqual(names.canon_meta({"durum": "bekliyor"}, kind="card"), {"status": "pending"})
        self.assertEqual(names.canon_meta({"durum": "aktif"}, kind="note"), {"status": "active"})
        self.assertEqual(names.canon_meta({"durum": "etkin"}, kind="schedule"), {"status": "active"})
        self.assertEqual(names.canon_meta({"durum": "bekliyor"}, kind="job"), {"status": "bekliyor"})
        self.assertEqual(names.canon_meta({"tur": "ceo-sorusu", "karar_veren": "deniz"}),
                         {"kind": "ceo-question", "decided_by": "owner"})
        self.assertEqual(names.canon_meta(out), out)
        with names.write_mode("tr"):
            self.assertEqual(names.canon_meta(names.canon_meta(meta)), meta)
        with self.assertRaises(ValueError):
            names.canon_meta({}, kind="other")

    def test_two_spellings_of_one_key(self):
        with names.write_mode("en"):
            self.assertEqual(names.canon_meta({"durum": "bitti", "status": "running"}),
                             {"durum": "bitti", "status": "running"})
            self.assertEqual(names.canon_meta({"status": "running", "durum": "bitti"}),
                             {"status": "running", "durum": "bitti"})
            self.assertEqual(names.canon_config({"dil": "tr", "language": "en"}), {"dil": "tr", "language": "en"})
        self.assertEqual(names.canon_meta({"durum": "bitti", "status": "running"}),
                         {"durum": "bitti", "status": "running"})

    def test_canon_record(self):
        rec = {"is": "2026-12-01-blog", "kota_devam": {"sayi": 1, "elle": 0, "x": 2},
               "kota_yedegi": {"asil": "opus", "yedek": "sonnet"}, "kimlik": "abonelik", "kontrol_sonuc": "kaldi",
               "akis_ilk": "evet", "risk": "yuksek", "adim_turu": "kod-inceleme", "guncellendi": "t"}
        with names.write_mode("tr"):
            self.assertEqual(names.canon_record(rec), rec)
        # the default write mode is "en"
        out = names.canon_record(rec)
        self.assertEqual(out, {"job": "2026-12-01-blog", "quota_resume": {"count": 1, "manual": 0, "x": 2},
                               "quota_fallback": {"primary": "opus", "backup": "sonnet"},
                               "billing": "subscription", "check_result": "failed", "workflow_first": "yes",
                               "risk": "high", "step_kind": "code-review", "updated": "t"})
        with names.write_mode("tr"):
            self.assertEqual(names.canon_record(out), rec)

    def test_canon_brief(self):
        brief = {"proje": "blog", "katman": "kod", "hedef": "kod yaz {{son_rapor}}", "gunler": "pzt,sal",
                 "uzmanlik": "mobil", "bicim": "uzun", "secenekler": [{"kod": "A", "metin": "evet"}], "zz": 1}
        with names.write_mode("tr"):
            self.assertEqual(names.canon_brief(brief), brief)
        # the default write mode is "en"
        out = names.canon_brief(brief)
        self.assertEqual(out, {"project": "blog", "tier": "code", "goal": "kod yaz {{son_rapor}}",
                               "days": "mon,tue", "specialty": "mobile", "format": "long",
                               "options": [{"code": "A", "text": "evet"}], "zz": 1})
        self.assertEqual(names.canon_brief({"gunler": ["pzt", "paz"]}), {"days": ["mon", "sun"]})
        with names.write_mode("tr"):
            self.assertEqual(names.canon_brief(out), brief)

    def test_brief_fields_of_ofis_are_known(self):
        import ofis
        import paralel
        import studyo
        for fields in (ofis.BRIEF_FILE_FIELDS, ofis.AKIS_FILE_FIELDS, ofis.ZAMANLA_FILE_FIELDS, ofis.SOR_FIELDS,
                       paralel.REQUEST_FIELDS, studyo.GIRDI_ALANLARI):
            for f in fields:
                self.assertIsNotNone(names.BRIEF_KEYS.entry(f), f)

    def test_canon_command(self):
        with names.write_mode("tr"):
            self.assertEqual(names.canon_command("zamanla", "ekle"), ("zamanla", "ekle"))
            self.assertEqual(names.canon_command("schedule", "add"), ("zamanla", "ekle"))
        # the default write mode is "en"
        self.assertEqual(names.canon_command("zamanla", "ekle"), ("schedule", "add"))
        self.assertEqual(names.canon_command("schedule", "devam"), ("schedule", "resume"))
        self.assertEqual(names.canon_command("paralel", "karar", "birlestir"), ("parallel", "decide", "merge"))
        self.assertEqual(names.canon_command("akis-karar", "devam"), ("workflow-decision", "resume"))
        self.assertEqual(names.canon_command("foo", "ekle"), ("foo", "ekle"))
        self.assertEqual(names.canon_command("ekle", "x"), ("add", "x"))

    def test_templates_and_roles(self):
        # the committed files are in the write form (stage 2: workflows/, roles/ with English names and keys); the
        # old spelling still converts both ways, so an old template or role file keeps working
        for rel in sorted(os.listdir(os.path.join(ROOT, names.REPO_DIRS.WORKFLOWS))):
            en = _load(f"{names.REPO_DIRS.WORKFLOWS}/{rel}")
            self.assertEqual(names.canon_template(en), en, rel)
            self.assertIn(en["name"], tuple(names.TEMPLATE))
            self.assertEqual(Path(rel).stem, en["name"])
            for step in en["steps"]:
                self.assertIn(step["kind"], tuple(names.STEP))
            with names.write_mode("tr"):
                tr = names.canon_template(en)
            self.assertNotEqual(tr, en, rel)
            self.assertEqual(names.canon_template(tr), en, rel)
        stems = sorted(Path(p).stem for p in os.listdir(os.path.join(ROOT, names.REPO_DIRS.WORKFLOWS)))
        self.assertEqual(stems, sorted(names.TEMPLATE))
        roles = sorted(Path(p).stem for p in os.listdir(os.path.join(ROOT, names.REPO_DIRS.ROLES)) if p.endswith(".json"))
        self.assertEqual(roles, sorted(names.SPECIALTY))
        for stem in roles:
            en = _load(f"{names.REPO_DIRS.ROLES}/{stem}.json")
            for k in en:
                self.assertIsNotNone(names.ROLE_KEYS.entry(k), f"{stem}: {k}")
            self.assertEqual(names.canon_role(en), en)
            self.assertEqual(en["name"], stem)
            with names.write_mode("tr"):
                tr = names.canon_role(en)
            self.assertEqual(names.canon_role(tr), en)

    def test_dirs(self):
        with names.write_mode("tr"):
            self.assertEqual(names.dirs("Isler"), ("Isler", "Jobs"))
            self.assertEqual(names.dirs("Jobs"), ("Isler", "Jobs"))
            self.assertEqual(names.dirs("durum"), ("durum", "state"))
            self.assertEqual(names.dirs("roller"), ("roller", "roles"))
        self.assertEqual(names.dirs("x"), ("x",))
        self.assertEqual(names.dirs("Isler"), ("Jobs", "Isler"))
        self.assertEqual(names.dirs("Jobs"), ("Jobs", "Isler"))
        self.assertEqual(names.dirs("durum"), ("state", "durum"))
        self.assertEqual(names.dirs("roller"), ("roles", "roller"))
        self.assertEqual(names.dirs("isler", "state_dirs"), ("jobs", "isler"))


class ModuleConstantTest(unittest.TestCase):
    """Every module constant equals the registry's write form (the modules take their names from bin/names.py)."""

    def setUp(self):
        self.assertEqual(names.WRITE, DEFAULT_WRITE)

    def test_jobs(self):
        import jobs
        self.assertEqual(jobs.ISLER, names.VAULT_DIRS.JOBS)
        self.assertEqual((jobs.QUEUED, jobs.ACTIVE, jobs.DONE),
                         (names.VAULT_DIRS.QUEUED, names.VAULT_DIRS.ACTIVE, names.VAULT_DIRS.FINISHED))
        self.assertEqual(tuple(jobs.STATUS_FOLDER), tuple(names.STATUS))
        self.assertTrue(set(jobs.FIELD_ORDER) <= set(names.FM_KEYS))
        for key, heading in jobs.ALL_BRIEF:
            self.assertIsNotNone(names.BRIEF_KEYS.entry(key), key)
            self.assertEqual(names.canon("brief_keys", key), key)
            self.assertIn(heading, tuple(names.HEADINGS))

    def test_records(self):
        import records
        self.assertEqual(records.FOLDER, names.STATE_DIRS.JOBS)
        self.assertEqual(set(records.FIELDS) | {names.RECORD_KEYS.JOB, names.RECORD_KEYS.CREATED,
                                                      names.RECORD_KEYS.UPDATED}, set(names.RECORD_KEYS))
        self.assertEqual(records.QUOTA_PAIR, names.RECORD_KEYS.QUOTA_FALLBACK)
        self.assertEqual(records.QUOTA_RESUME, names.RECORD_KEYS.QUOTA_RESUME)
        self.assertEqual(records.SESSION_IDS, names.RECORD_KEYS.SESSION_IDS)
        self.assertEqual(records.NOTICES, names.RECORD_KEYS.NOTIFIED)

    def test_owner_prefixes(self):
        import sahip
        p = names.PREFIXES
        self.assertEqual(sahip.CHAT_PREFIX, p.CHAT)
        self.assertEqual(sahip.ANSWER_PREFIX, p.ANSWER)
        self.assertEqual(sahip.JARVIS_PREFIX, p.JARVIS)
        self.assertEqual(sahip.ANSWER_HEAD, p.OWNER_ANSWER)
        self.assertEqual(sahip.DUYURU_HEAD, p.OWNER_ANNOUNCEMENT)
        self.assertEqual(sahip.ACIK_KARTLAR_PREFIX, p.OPEN_CARDS)
        self.assertEqual(sahip.VERDICT_SOR, names.verdict_line(names.VERDICTS.ASK_OWNER))
        for old, new in ((sahip.ESKI_CHAT_PREFIX, p.CHAT), (sahip.ESKI_ANSWER_PREFIX, p.ANSWER),
                         (sahip.ESKI_JARVIS_PREFIX, p.JARVIS)):
            self.assertEqual(names.canon("prefixes", old), new)

    def test_transcript(self):
        import transcript
        self.assertEqual(transcript.SYSTEM_PREFIX, names.PREFIXES.SYSTEM)
        self.assertEqual(transcript.handoff_markers(HID),
                         (names.PREFIXES.HANDOFF_START.format(id=HID), names.PREFIXES.HANDOFF_END.format(id=HID)))
        head = names.prefix_of(transcript.handoff_markers(HID)[0] + "x", "handoff_start")
        self.assertTrue(transcript.HANDOFF_START.fullmatch(head))

    def test_every_head_of_every_generation_is_a_forgery_outside_a_top_level_prompt(self):
        # deferred from S0 to S3: sahip.sahte_onek_re catches every [Owner·/[Office· head and every older one
        import sahip
        import uzmanlik
        pattern = sahip.sahte_onek_re(uzmanlik.katla, {"sahip_adi": "Ayşe"})
        for attr, entry in names.PREFIXES.entries().items():
            if attr == "WARNING":
                continue  # "UYARI:" / "WARNING:" is ofis.py's stderr word, not a message head
            for head in entry.spellings():
                text = "> quoted " + head.format(id=HID) + "x"
                with self.subTest(head=head):
                    self.assertTrue(pattern.search(uzmanlik.katla(text)))
                    self.assertTrue(pattern.search(uzmanlik.katla(head.replace(" · ", "·", 1).format(id=HID))))

    def test_launch_ofis_and_heads(self):
        import akis
        import kontrol
        import launch
        import ofis
        import postoffice
        # launch and ofis accept a session name of either prefix; new names use the write form's prefix
        self.assertEqual(launch.SESSION_NAME.pattern, names.session_name_re().pattern)
        self.assertEqual(ofis.SESSION_NAME.pattern, names.session_name_re().pattern)
        self.assertTrue(launch.SESSION_NAME.fullmatch(names.SESSION_PREFIX + 'blog-1'))
        self.assertEqual(launch.KOD_TIER, names.TIER.CODE)
        self.assertEqual(ofis.REPORT_TYPES, tuple(names.REPORT_KINDS))
        self.assertEqual(ofis.MUDUR_HEAD, names.PREFIXES.MANAGER_ANSWER)
        self.assertEqual(ofis.DEVAM_HEAD, names.PREFIXES.RESUME)
        self.assertEqual(ofis.CEO_YENILE, names.COMMANDS.CEO_RENEW)
        self.assertEqual(ofis.CEO_YENILE, names.STATE_DIRS.CEO_RENEW)
        self.assertEqual(ofis.SCRATCH, names.STATE_DIRS.DRAFTS)
        self.assertEqual(akis.FINDINGS_HEAD, names.PREFIXES.REVIEW_FINDINGS)
        self.assertEqual(akis.ONAY_TIER, names.TIER.APPROVAL)
        self.assertEqual(akis.ONAY_TIER, names.STEP.APPROVAL)
        self.assertEqual(akis.ONAY_MODEL, names.ACTOR.OWNER)
        self.assertTrue(akis.TEMPLATE_KEYS | akis.STEP_KEYS <= set(names.TEMPLATE_KEYS))
        self.assertEqual(kontrol.FAILED_HEAD, names.PREFIXES.CHECK_FAILED)
        self.assertEqual(postoffice.WARN_HEAD, names.PREFIXES.LIMIT_WARNING)
        # the contract is a template filled from names (launch.contract_names)
        self.assertIn(f"<<'{names.REPORT_MARKER}'", launch.contract("blog", names.SESSION_PREFIX + "blog-1"))
        with names.write_mode("en"):
            self.assertIn("<<'OFFICE_REPORT'", launch.contract("blog", "office-blog-1"))
        self.assertIn('f"{names.PREFIXES.WARNING} {text}', _read("bin/ofis.py"))

    def test_parallel_and_autostart(self):
        import autostart
        import paralel
        self.assertEqual(paralel.BRANCH_ROOT, names.BRANCH_ROOT)
        self.assertEqual(paralel.TUR_BOLME, names.KIND.PARALLEL_SPLIT)
        self.assertEqual(paralel.TUR_BIRLESTIRME, names.KIND.PARALLEL_MERGE)
        self.assertEqual(autostart.LABEL, names.AUTOSTART_LABEL)
        self.assertEqual(autostart.MARKER, names.AUTOSTART_MARKER)
        self.assertEqual(autostart.LOG_DIR, os.path.expanduser(names.AUTOSTART_LOG_DIR))

    def test_scorecard_and_enums(self):
        import api_kredisi
        import duyuru
        import karne
        import risk
        import zamanla
        self.assertEqual(karne.FOLDER, names.VAULT_DIRS.SCORECARD)
        self.assertEqual(karne.SUMMARY, names.NOTE_PREFIXES.SCORECARD_SUMMARY + ".md")
        self.assertEqual(karne.CHANGES, names.NOTE_PREFIXES.MAPPING_CHANGES + ".md")
        self.assertEqual(karne.CORRECTIONS, names.NOTE_PREFIXES.CORRECTIONS + "{}.md")
        self.assertTrue(karne.RECORDS.fullmatch(names.NOTE_PREFIXES.RECORDS + "2026-12.md"))
        self.assertEqual(karne.TRIAL, names.YESNO.YES)
        self.assertEqual(karne.CORRECTION_KINDS, tuple(names.CORRECTION))
        self.assertEqual(risk.LEVELS, tuple(names.RISK))
        self.assertEqual(zamanla.DAYS, tuple(names.DAYS))
        self.assertEqual((zamanla.ACTIVE, zamanla.PAUSED, zamanla.REMOVED), tuple(names.SCHEDULE_STATUS))
        self.assertEqual(duyuru.SURELER, tuple(names.DURATION))
        self.assertEqual(api_kredisi.KIMLIKLER, tuple(names.BILLING))

    def test_note_families(self):
        import arge
        import denetci
        import gunsonu
        import hafiza_saglik
        import jarvis
        import olaylar
        import studyo
        import talimat_denetimi
        import yakala
        v, n = names.VAULT_DIRS, names.NOTE_PREFIXES
        self.assertEqual((arge.FOLDER, arge.NOT_ONEK), (v.RESEARCH, n.RESEARCH))
        self.assertEqual((talimat_denetimi.FOLDER, talimat_denetimi.NOT_ONEK), (v.RESEARCH, n.PROMPT_AUDIT))
        self.assertEqual((yakala.FOLDER, yakala.NOT_ONEK), (v.RESEARCH, n.CAPTURE))
        self.assertEqual((gunsonu.FOLDER, gunsonu.NOT_ONEK), (v.END_OF_DAY, n.END_OF_DAY))
        self.assertEqual(gunsonu.GELISTIRICI_FOLDER, v.DEVELOPER)
        self.assertEqual(gunsonu.OFIS_PROJE, names.OFFICE_PROJECT)
        self.assertEqual(gunsonu.gelistirici_adi("2026-12-01"), f"{n.DEVELOPER}2026-12-01")
        self.assertEqual(hafiza_saglik.FOLDER, v.HEALTH)
        self.assertEqual((studyo.FOLDER, studyo.NOT_ONEK), (v.STUDIO, n.STUDIO))
        self.assertEqual(olaylar.FOLDER, v.SERVER)
        self.assertEqual(os.path.basename(olaylar.Olaylar("/v").path("2026-12")), f"{n.ERRORS}2026-12.md")
        self.assertEqual(denetci.FOLDER, names.STATE_DIRS.REVIEWERS)
        self.assertEqual(denetci.COPY_PREFIX, names.REVIEWER_COPY_PREFIX)
        self.assertIn("prefix=COPY_PREFIX", _read("bin/denetci.py"))
        j = names.JARVIS
        self.assertEqual(jarvis.KAPSAMLAR, (j.SCOPE_STATUS_DECISIONS, j.SCOPE_STATUS_DECISIONS_JOBS))
        for skill in jarvis.SKILLS:
            self.assertIsNotNone(names.JARVIS.entry(skill), skill)
        for arg in jarvis.ARG_ALANLARI:
            self.assertIsNotNone(names.JARVIS.entry(arg), arg)

    def test_example_config_defaults(self):
        # stage 2: the committed example and the CLI carry the English file names; their defaults are the write forms
        example = _load(names.EXAMPLE_FILE)
        self.assertEqual((names.CONFIG_FILE, names.EXAMPLE_FILE, names.CEO_SESSION, names.VAULT_FOLDER),
                         ("office.json", "office.example.json", "office-ceo", "Office"))
        self.assertEqual(example["ceo_session"], names.CEO_SESSION)
        self.assertTrue(example[names.CONFIG.VAULT_FOLDER].endswith("/" + names.VAULT_FOLDER))
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "bin", names.CMD_FILE)))
        self.assertFalse(os.path.exists(os.path.join(ROOT, "ofis.example.json")))
        self.assertEqual(names.canon_config(example), example)  # already canonical
        with names.write_mode("tr"):  # the old write form still names the old files
            self.assertEqual((names.CONFIG_FILE, names.EXAMPLE_FILE), ("ofis.json", "ofis.example.json"))


class ConfigTest(WriteModeCase):
    def setUp(self):
        self.example = _load(names.EXAMPLE_FILE)

    def test_every_example_key_path_is_known(self):
        self.assertEqual(names.config_unknown(self.example), [])
        self.assertEqual(names.config_unknown({"zz": 1, "ceo_yenileme": {"y": 2}, "denetciler": [{"q": 1}]}),
                         ["ceo_yenileme.y", "denetciler[].q", "zz"])

    def test_canon_config_round_trip_keeps_order(self):
        # the example is in the write form; the old form converts back to it key for key, in the same order
        with names.write_mode("tr"):
            tr = names.canon_config(self.example)
        self.assertNotEqual(tr, self.example)
        self.assertEqual(names.canon_config(tr), self.example)
        self.assertEqual(json.dumps(names.canon_config(tr)), json.dumps(self.example))
        # the default write mode is "en"
        en = names.canon_config(self.example)
        self.assertEqual(names.config_unknown(en), [])
        self.assertEqual(len(en), len(self.example))
        self.assertEqual(names.canon_config(en), en)
        self.assertEqual(en["ceo_session"], self.example["ceo_session"])  # a live session's name: never rewritten
        self.assertIn("ceo_rotation", en)
        self.assertEqual(sorted(en["tiers"]), sorted(["planning", "code", "review", "general", "easy"]))
        self.assertTrue(all(t in names.TIER for t in en["ladder"]))
        self.assertEqual(set(en["reviewer_quorum"]), {"low", "normal", "high"})
        keys = json.dumps(en, ensure_ascii=False)
        for old in ("butce_usd", "acik", "kota_yedegi", "denetciler", "ceo_yenileme", "gun_sonu"):
            self.assertNotIn(f'"{old}"', keys)
        with names.write_mode("tr"):  # and back to the old form, key for key
            self.assertEqual(json.dumps(names.canon_config(en)), json.dumps(tr))

    def test_unknown_keys_stay_in_place(self):
        cfg = {"zz": 1, "max_running": 3, "ceo_yenileme": {"acik": True, "x": 2, "gunluk": True}, "tiers": {
            "kod": {"butce_usd": 6, "q": 1}, "custom": {"model": "x"}}, "projects": {"blog": {
                "path": "/p", "sorumlu": {"dur_sor": "a", "y": 1}, "tiers": {"kolay": {"model": "haiku"}}}},
            "api_kredisi": {"varsayilan": "abonelik"}, "studyo_profilleri": {"w": {"icerik_turleri": [
                {"ad": "a", "bicim": "uzun", "k": 0}]}}}
        out = names.canon_config(cfg)
        self.assertEqual(out, {"zz": 1, "max_running": 3, "ceo_rotation": {"enabled": True, "x": 2, "daily": True},
                               "tiers": {"code": {"budget_usd": 6, "q": 1}, "custom": {"model": "x"}},
                               "projects": {"blog": {"path": "/p", "lead": {"stop_and_ask": "a", "y": 1},
                                                     "tiers": {"easy": {"model": "haiku"}}}},
                               "api_credit": {"default": "subscription"},
                               "studio_profiles": {"w": {"content_types": [{"name": "a", "format": "long", "k": 0}]}}})
        self.assertEqual(list(out), ["zz", "max_running", "ceo_rotation", "tiers", "projects", "api_credit",
                                     "studio_profiles"])
        self.assertEqual(list(out["ceo_rotation"]), ["enabled", "x", "daily"])
        with names.write_mode("tr"):
            self.assertEqual(names.canon_config(out), cfg)
        self.assertEqual(names.canon_config("not a dict"), "not a dict")

    def test_config_path_and_state_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, new = os.path.join(tmp, "ofis.json"), os.path.join(tmp, "office.json")
            self.assertEqual(names.config_path(tmp), new)  # a fresh clone: the write form
            with names.write_mode("tr"):
                self.assertEqual(names.config_path(tmp), old)
            Path(old).write_text("{}")
            self.assertEqual(names.config_path(tmp), old)  # a live old config is read until the migration
            with names.write_mode("tr"):
                self.assertEqual(names.config_path(tmp), old)
            os.remove(old)
            Path(new).write_text("{}")
            with names.write_mode("tr"):
                self.assertEqual(names.config_path(tmp), new)  # rollback after the migration
            os.remove(new)
            self.assertEqual(names.state_dir(tmp), os.path.join(tmp, "state"))
            os.mkdir(os.path.join(tmp, "durum"))
            self.assertEqual(names.state_dir(tmp), os.path.join(tmp, "durum"))
            os.rmdir(os.path.join(tmp, "durum"))
            os.mkdir(os.path.join(tmp, "state"))
            with names.write_mode("tr"):
                self.assertEqual(names.state_dir(tmp), os.path.join(tmp, "state"))  # rollback after the migration

    def test_a_second_spelling_never_takes_over_a_live_one(self):
        # security review 2026-12-16: under "en" a stray state/ or office.json next to the live durum/ / ofis.json
        # took over every process before the migration. An empty second spelling is ignored; two filled ones are a
        # conflict every process refuses (fail closed), in either write mode.
        for mode in names.MODES:
            with self.subTest(mode=mode), names.write_mode(mode), tempfile.TemporaryDirectory() as tmp:
                old, new = os.path.join(tmp, "ofis.json"), os.path.join(tmp, "office.json")
                Path(old).write_text('{"office_name": "Ev"}')
                Path(new).write_text("")
                self.assertEqual(names.config_path(tmp), old)  # an empty office.json is ignored
                Path(new).write_text("{}")
                with self.assertRaises(names.NameConflict) as cm:
                    names.config_path(tmp)
                self.assertIn("ofis.json", str(cm.exception))
                self.assertIn("office.json", str(cm.exception))
                real = os.path.getsize
                try:
                    os.path.getsize = lambda p: (_ for _ in ()).throw(PermissionError(p))
                    Path(new).write_text("")
                    with self.assertRaises(names.NameConflict):  # an unreadable size is never "empty"
                        names.config_path(tmp)
                finally:
                    os.path.getsize = real
                Path(new).write_text("{}")
                os.remove(old)
                self.assertEqual(names.config_path(tmp), new)
                durum, state = os.path.join(tmp, "durum"), os.path.join(tmp, "state")
                os.makedirs(os.path.join(durum, "isler"))
                Path(durum, "isler", "a.json").write_text("{}")
                os.makedirs(os.path.join(state, "jobs"))  # an empty folder tree and a lock file: still empty
                Path(state, "jobs.lock").write_text("")
                Path(state, ".DS_Store").write_text("x")
                self.assertEqual(names.state_dir(tmp), durum)
                os.makedirs(os.path.join(state, "jobs", "a", "b", "c"))
                Path(state, "jobs", "a", "b", "c", "x.json").write_text("{}")  # data at any depth counts
                with self.assertRaises(names.NameConflict):
                    names.state_dir(tmp)
                shutil.rmtree(durum)
                self.assertEqual(names.state_dir(tmp), state)
                os.makedirs(os.path.join(durum, "isler"))  # an old-spelling folder planted after the migration
                self.assertEqual(names.state_dir(tmp), state)
                Path(durum, "sunucu.json").write_text("{}")
                with self.assertRaises(names.NameConflict):
                    names.state_dir(tmp)


class CommandTest(unittest.TestCase):
    def _walk(self, parser, path, found):
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, sub in action.choices.items():
                    found["commands"].append(path + (name,))
                    self._walk(sub, path + (name,), found)
            elif action.option_strings:
                found["flags"].update(s for s in action.option_strings if s not in ("-h", "--help"))
            elif action.choices:
                found["commands"] += [path + (c,) for c in action.choices]

    def test_every_command_sub_action_choice_and_flag_is_known(self):
        import ofis
        found = {"commands": [], "flags": set()}
        self._walk(ofis.build_parser(), (), found)
        self.assertGreater(len(found["commands"]), 30)
        for path in found["commands"]:
            entries = names.COMMANDS.entries()
            for word in path:
                hit = [e for e in entries.values() if word in e.spellings()]
                self.assertEqual(len(hit), 1, f"{path}: {word!r}")
                entries = hit[0].sub
        for flag in sorted(found["flags"]):
            self.assertIsNotNone(names.FLAGS.entry(flag), flag)
        with names.write_mode("en"):
            for path in found["commands"]:
                self.assertTrue(all(w.isascii() for w in names.canon_command(*path)))


class DeniedCommandsTest(unittest.TestCase):
    def test_launch_denied_commands_cover_office_py_and_ofis_py_with_every_new_and_old_command_name(self):
        import launch
        rules = set(launch.deny_rules("/tmp/vault/OFIS"))
        bin_dir = os.path.join(launch.ROOT, "bin")
        for attr, entry in names.COMMANDS.entries().items():
            for spelling in entry.spellings():
                if attr == "REPORT":  # the one command a project session runs
                    self.assertNotIn(spelling, launch.DENIED_COMMANDS)
                    continue
                self.assertIn(spelling, launch.DENIED_COMMANDS)
                for cmd_file in ("ofis.py", "office.py"):
                    self.assertIn(f"Bash(python3 {os.path.join(bin_dir, cmd_file)} {spelling}:*)", rules)
        with names.write_mode("en"):  # both files and every spelling are still denied
            rules = launch.deny_rules("/tmp/vault/OFIS")
            for cmd in ("add", "ekle", "answer", "cevapla", "ceo-renew", "ceo-yenile"):
                for cmd_file in ("ofis.py", "office.py"):
                    self.assertIn(f"Bash(python3 {os.path.join(bin_dir, cmd_file)} {cmd}:*)", rules)


class HelperTest(WriteModeCase):
    def test_is_office_session(self):
        for name in ("ofis-ceo", "office-ceo", "ofis-blog-1110-183820-ab12", "office-x"):
            self.assertTrue(names.is_office_session(name), name)
            self.assertTrue(names.session_name_re().fullmatch(name), name)
        for name in ("ofis", "office", "my-ofis-x", "Ofis-ceo", "", None, 3, "offices-x"):
            self.assertFalse(names.is_office_session(name), name)
        self.assertIsNone(names.session_name_re().fullmatch("ofis-UPPER"))

    def test_note_aliases(self):
        self.assertEqual(names.note_aliases("Kayitlar-2026-12"), ("Records-2026-12",))
        self.assertEqual(names.note_aliases("Records-2026-12.md"), ("Kayitlar-2026-12.md",))
        self.assertEqual(names.note_aliases("Ozet"), ("Scorecard-Summary",))
        self.assertEqual(names.note_aliases("Denetciler.md"), ("Reviewers.md",))
        self.assertEqual(names.note_aliases("ArGe-2026-12-01"), ("Research-2026-12-01",))
        self.assertEqual(names.note_aliases("Duzeltmeler-blog"), ("Corrections-blog",))
        self.assertEqual(names.note_aliases("Gelistirici-2026-12-01"), ("Developer-2026-12-01",))
        self.assertEqual(names.note_aliases("backend-hafiza"), ("backend-memory",))
        self.assertEqual(names.note_aliases("mobil-hafiza"), ("mobile-memory",))
        self.assertEqual(names.note_aliases("mobile-memory"), ("mobil-hafiza",))
        self.assertEqual(names.note_aliases("foo-hafiza"), ("foo-memory",))
        self.assertEqual(names.note_aliases("mobil"), ("mobile",))
        for stem in ("Foo", "", "Kayitlar-", "2026-12-01", None):
            self.assertEqual(names.note_aliases(stem), ())
        with names.write_mode("en"):
            self.assertEqual(names.note_aliases("Kayitlar-2026-12"), ("Records-2026-12",))
            self.assertEqual(names.note_aliases("mobile-memory"), ("mobil-hafiza",))
            self.assertEqual(names.note_aliases("mobil-hafiza"), ("mobile-memory",))
            self.assertEqual(names.note_aliases("Ozet.md"), ("Scorecard-Summary.md",))

    def test_prefix_of_every_generation(self):
        cases = (("chat", "[Deniz · ofis sayfası]\n"), ("chat", "[Sahip · ofis sayfası]\n"),
                 ("chat", "[Owner · office page]\n"), ("answer", "[Deniz · karar cevabı] "),
                 ("answer", "[Sahip · karar cevabı] "), ("answer", "[Owner · decision answer] "),
                 ("jarvis", "[Deniz · Jarvis]\n"), ("jarvis", "[Sahip · Jarvis]\n"), ("JARVIS", "[Owner · Jarvis]\n"),
                 ("system", "[Ofis · sistem]\n"), ("system", "[Office · system]\n"),
                 ("open_cards", "[Ofis · açık kartlar] "), ("open_cards", "[Office · open cards] "),
                 ("owner_answer", "[Ofis · Deniz'in cevabı]"), ("owner_answer", "[Ofis · Sahibin cevabı]"),
                 ("owner_answer", "[Office · owner's answer]"),
                 ("manager_answer", "[Ofis · Müdürün cevabı"), ("manager_answer", "[Office · manager's answer"),
                 ("owner", "[Deniz · "), ("owner", "[Sahip · "), ("owner", "[Owner · "),
                 ("office", "[Ofis · "), ("office", "[Office · "),
                 ("handoff_start", f"[Ofis · devir notu · {HID}]\n"),
                 ("handoff_start", f"[Office · handoff · {HID}]\n"),
                 ("handoff_end", f"\n[Ofis · devir notu sonu · {HID}]\n"),
                 ("handoff_end", f"\n[Office · handoff end · {HID}]\n"), ("warning", "UYARI:"), ("warning", "WARNING:"))
        for mode in names.MODES:
            names.set_write_mode(mode)
            for kind, head in cases:
                self.assertEqual(names.prefix_of(head + "text", kind), head, (mode, kind, head))
        names.set_write_mode(DEFAULT_WRITE)
        self.assertIsNone(names.prefix_of("hello [Ofis · sistem]\n", "system"))
        self.assertIsNone(names.prefix_of("[Ofis · devir notu · xyz]\n", "handoff_start"))
        self.assertIsNone(names.prefix_of("[Selin · ofis sayfası]\n", "chat"))
        self.assertIsNone(names.prefix_of(None, "chat"))
        with self.assertRaises(KeyError):
            names.prefix_of("x", "nope")

    def test_heading_aliases(self):
        with names.write_mode("tr"):
            self.assertEqual(names.heading_aliases("Görev"), ("Görev", "Task"))
            self.assertEqual(names.heading_aliases("Kontrol (kanıt)"), ("Kontrol (kanıt)", "Check (evidence)"))
            self.assertEqual(names.heading_aliases("Cevap (Selin)"), ("Cevap (Selin)", "Answer (Selin)"))
            self.assertEqual(names.heading_aliases("Cevap (Müdür kararı · Kıdemli)"),
                             ("Cevap (Müdür kararı · Kıdemli)", "Cevap (Manager decision · Kıdemli)",
                              "Answer (Müdür kararı · Kıdemli)", "Answer (Manager decision · Kıdemli)"))
            self.assertEqual(names.answer_heading("Selin"), "Cevap (Selin)")
            self.assertEqual(names.manager_answer_heading("Kıdemli"), "Cevap (Müdür kararı · Kıdemli)")
        self.assertEqual(names.heading_aliases("Foo"), ("Foo",))
        self.assertEqual(names.heading_aliases("Foo (bar)"), ("Foo (bar)",))
        self.assertEqual(names.heading_aliases("Görev"), ("Task", "Görev"))
        self.assertEqual(names.heading_aliases("Kontrol (kanıt)"), ("Check (evidence)", "Kontrol (kanıt)"))
        self.assertEqual(names.heading_aliases("Answer (Selin)")[0], "Answer (Selin)")
        self.assertEqual(set(names.heading_aliases("Cevap (Selin)")), {"Cevap (Selin)", "Answer (Selin)"})
        self.assertEqual(names.answer_heading("Selin"), "Answer (Selin)")
        self.assertEqual(names.manager_answer_heading("Senior"), "Answer (Manager decision · Senior)")

    def test_verdicts(self):
        good = (("KARAR: ONAY", "ONAY", "APPROVE"), ("VERDICT: approve", "ONAY", "APPROVE"),
                ("karar: düzelt", "DÜZELT", "FIX"), ("KARAR: DUZELT", "DÜZELT", "FIX"),
                ("VERDICT: FIX.", "DÜZELT", "FIX"), ("KARAR：ONAY", "ONAY", "APPROVE"),
                ("KARAR: CEVAP", "CEVAP", "ANSWER"), ("verdict: answer", "CEVAP", "ANSWER"),
                ("KARAR: SAHIBE_SOR", "SAHIBE_SOR", "ASK_OWNER"), ("karar: sahibe sor", "SAHIBE_SOR", "ASK_OWNER"),
                ("KARAR: DENIZE_SOR", "SAHIBE_SOR", "ASK_OWNER"), ("VERDICT: ASK_OWNER", "SAHIBE_SOR", "ASK_OWNER"),
                ("verdict: ask-owner", "SAHIBE_SOR", "ASK_OWNER"))
        for line, tr, en in good:
            m = names.verdict_re().match(line)
            self.assertTrue(m, line)
            self.assertEqual(names.verdict_of(m.group("word")), en, line)
            with names.write_mode("tr"):
                m = names.verdict_re().match(line)
                self.assertTrue(m, line)
                self.assertEqual(names.verdict_of(m.group("word")), tr, line)
        for line in ("KARAR: ONAYLA", "VERDICT: APPROVED", "KARAR: belki", "KARAR ONAY", "ONAY", "KARAR: "):
            self.assertIsNone(names.verdict_re().match(line), line)
        self.assertEqual(names.verdict_head_re().match("Verdict: ??").group("rest"), "??")
        self.assertIsNone(names.verdict_of("KARAR"))
        self.assertIsNone(names.verdict_of(None))
        self.assertEqual(names.verdict_line(names.VERDICTS.APPROVE), "VERDICT: APPROVE")
        with names.write_mode("tr"):
            self.assertEqual(names.verdict_line(names.VERDICTS.APPROVE), "KARAR: ONAY")

    def test_verdicts_cover_akis_lines(self):
        import akis
        for line in ("KARAR: ONAY", "karar: düzelt", "Karar : DÜZELT"):
            self.assertTrue(akis.VERDICT_LINE.match(line))
            self.assertTrue(names.verdict_re().match(line), line)


class LegacyHookTest(WriteModeCase):
    def setUp(self):
        self.calls = []
        names._reset_legacy()
        self.previous = names.set_legacy_hook(lambda *a: self.calls.append(a))

    def tearDown(self):
        names.set_legacy_hook(self.previous)
        names._reset_legacy()
        super().tearDown()

    def test_first_hit_per_day(self):
        names.set_write_mode("tr")
        names.canon("status", "calisiyor")  # the write form under "tr": no hit
        self.assertEqual(self.calls, [])
        names.canon("prefixes", "[Deniz · ofis sayfası]\n")  # an older generation: a hit in both modes
        names.canon("prefixes", "[Deniz · ofis sayfası]\n")
        self.assertEqual(self.calls, [("prefixes", "[Deniz · ofis sayfası]\n", "[Sahip · ofis sayfası]\n")])
        names.set_write_mode("en")
        names.canon("status", "calisiyor")
        names.canon("status", "calisiyor")
        names.canon("status", "running")
        names.canon_meta({"durum": "bitti"})
        self.assertEqual(self.calls[1:], [("status", "calisiyor", "running"), ("fm_keys", "durum", "status"),
                                          ("status", "bitti", "done")])

    def test_a_failing_hook_never_breaks_a_read(self):
        def boom(*a):
            raise RuntimeError("x")
        names.set_legacy_hook(boom)
        with names.write_mode("en"):
            self.assertEqual(names.canon("status", "bitti"), "done")


class R0EntriesTest(WriteModeCase):
    """The names the stage-1 steps left as TODO(names) (step R0): today's spelling is written, the English one is
    read, and under "en" the English one is written."""

    def test_today_and_english_spellings(self):
        cases = ((names.CHECK_RESULT, "NONE", "yok", "none"), (names.CHECK_RESULT, "NO_RECORD", "kayit-yok", "no-record"),
                 (names.YESNO, "NO", "hayır", "no"), (names.MODEL_SOURCE, "EXTERNAL", "dis", "external"),
                 (names.ACTOR, "PANEL", "heyet", "panel"), (names.NOTE_STATUS, "DELIVERED", "iletildi", "delivered"),
                 (names.STUDIO_STATUS, "READY", "hazir", "ready"),
                 (names.MANAGER_STATUS, "ANSWERED", "cevapladi", "answered"),
                 (names.SPECIALTY_SOURCE, "RULE", "kural", "rule"), (names.STOP_REASON, "BUDGET", "butce", "budget"),
                 (names.PARALLEL_ROLE, "PART", "parca", "part"),
                 (names.EXTERNAL_STATE, "FALLBACK", "geri_donus", "fallback"),
                 (names.SECURITY_STATE, "OPEN_FINDING", "acik-bulgu", "open-finding"),
                 (names.DIRECTION, "DOWN", "asagi", "down"), (names.GROUP_PREFIXES, "WORKFLOW", "akis-", "workflow-"),
                 (names.FM_KEYS, "MONTH", "ay", "month"), (names.FM_KEYS, "OPTIONS", "secenekler", "options"),
                 (names.OUTPUT_KEYS, "JOBS", "isler", "jobs"), (names.VERDICTS, "REPORT_HEAD", "RAPOR", "REPORT"),
                 (names.STATE_DIRS, "CHECK_RESULTS", "sonuclar", "results"),
                 (names.HEADINGS, "LESSONS_VERIFIED", "Dersler (doğrulanmış)", "Lessons (verified)"))
        for area, attr, tr, en in cases:
            self.assertEqual(getattr(area, attr), en)
            self.assertEqual(names.canon(area, tr), en)
            with names.write_mode("tr"):
                self.assertEqual(getattr(area, attr), tr)
                self.assertEqual(names.canon(area, en), tr)
        self.assertEqual(names.canon(names.YESNO, "hayir"), "no")  # the studio's spelling
        with names.write_mode("tr"):
            self.assertEqual(names.canon(names.YESNO, "hayir"), "hayır")
        self.assertEqual(names.canon(names.CHECK_RESULT, "gecmedi"), names.CHECK_RESULT.FAILED)

    def test_english_values_in_notes_and_records(self):
        names.set_write_mode("tr")  # English values read back into the old Turkish write form (a rollback)
        self.assertEqual(names.canon_meta({"status": "ready", "spend_usd": "1", "fake": "no"}, "studio"),
                         {"durum": "hazir", "harcama_usd": "1", "sahte": "hayır"})
        self.assertEqual(names.canon_meta({"status": "ready"})["durum"], "hazir")  # kind None tries every status area
        self.assertEqual(names.canon_meta({"status": "delivered"}, "note")["durum"], "iletildi")
        self.assertEqual(names.canon_meta({"security": "open-finding", "direction": "up", "success": "yes",
                                           "stop_reason": "calls", "written": "t"}, "card"),
                         {"guvenlik": "acik-bulgu", "yon": "yukari", "basari": "evet", "durdurma_nedeni": "cagri",
                          "yazildi": "t"})
        self.assertEqual(names.canon_record({"external_state": "handover-asked", "specialty_source": "escalation",
                                             "parallel_role": "plan", "check_result": "none", "model_source": "external"}),
                         {"dis_durum": "devir_soruldu", "uzmanlik_kaynagi": "yukseltme", "paralel_rol": "plan",
                          "kontrol_sonuc": "yok", "model_kaynagi": "dis"})
        self.assertEqual(names.heading_aliases("Lessons (unverified)")[0], "Dersler (doğrulanmamış)")
        self.assertIn("sonuclar", names.dirs("results", "state_dirs"))
        names.set_write_mode(DEFAULT_WRITE)
        self.assertEqual(names.canon_meta({"durum": "hazir", "harcama_usd": "1", "sahte": "hayır"}, "studio"),
                         {"status": "ready", "spend_usd": "1", "fake": "no"})
        self.assertEqual(names.canon_record({"dis_durum": "devir_soruldu", "kontrol_sonuc": "yok"}),
                         {"external_state": "handover-asked", "check_result": "none"})

    def test_modules_read_the_english_spellings(self):
        import adimlar
        import karne
        import mudur
        import studyo
        self.assertEqual(mudur._canon_state("skipped"), mudur.SKIPPED)
        with names.write_mode("tr"):
            self.assertEqual(studyo.durum_adi("uretiliyor"), "uretiliyor")
            self.assertEqual(studyo.durum_adi("producing"), "uretiliyor")
        line = json.dumps({"group": "workflow-1201-100000-blog", "jobs": ["2026-12-01-100000-blog.md"]})
        self.assertEqual([j["akis"] for j in adimlar.opened_jobs("workflow", line)], ["workflow-1201-100000-blog"])
        # the default write mode is "en"
        self.assertEqual(studyo.durum_adi("uretiliyor"), "producing")
        self.assertEqual(karne.first_round({"kontrol_deneme": "0"}), "none")
        self.assertEqual(karne.first_round({"check_attempt": "2", "check_result": "gecti"}), "no")


class WebTest(unittest.TestCase):
    def test_names_js_is_the_generated_text(self):
        self.assertEqual(names.WRITE, "en")
        self.assertEqual(_read("web/names.js"), names.js_text())
        out = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "bin", "names.py"), "--js"],
                             capture_output=True, text=True, timeout=60, check=True).stdout
        self.assertEqual(out, names.js_text())
        self.assertIn('export const WRITE = "en";', names.js_text("en"))

    @unittest.skipUnless(NODE, "node is not installed")
    def test_names_js_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(os.path.join(ROOT, "web", "names.js"), os.path.join(tmp, "names.mjs"))
            script = ("import * as n from './names.mjs';"
                      "console.log(JSON.stringify([n.WRITE, n.STATUS.RUNNING, n.canon('status', 'running'),"
                      "n.canon('tier', 'code'), n.canon('step', 'kod'), n.canon('status', 'nope'),"
                      "n.canon('nope', 'x'), n.canon('status', 'constructor'), Object.isFrozen(n.TIER)]));")
            Path(tmp, "t.mjs").write_text(script, encoding="utf-8")
            out = subprocess.run([NODE, "t.mjs"], cwd=tmp, capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertEqual(json.loads(out.stdout),
                             ["en", "running", "running", "code", "code", "nope", "x", "constructor", True])


    @unittest.skipUnless(NODE, "node is not installed")
    def test_names_js_spellings_and_page_areas(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "names.mjs").write_text(names.js_text("en"), encoding="utf-8")
            script = ("import * as n from './names.mjs';"
                      "console.log(JSON.stringify([n.VAULT_FOLDER, n.VAULT_FOLDER_SPELLINGS, n.VAULT_DIRS.JOBS,"
                      "n.canon('vault_dirs', 'Isler'), n.spellings('note_prefixes', '-hafiza'),"
                      "n.canon('actor', 'deniz'), n.canon('actor', 'heyet'), n.spellings('nope', 'x'),"
                      "n.spellings('actor', 'zzz')]));")
            Path(tmp, "t.mjs").write_text(script, encoding="utf-8")
            out = subprocess.run([NODE, "t.mjs"], cwd=tmp, capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertEqual(json.loads(out.stdout),
                             ["Office", ["Office", "OFIS"], "Jobs", "Jobs", ["-memory", "-hafiza"], "owner", "panel",
                              ["x"], ["zzz"]])


class NoShadowedModuleTest(unittest.TestCase):
    """A local called `names` (a parameter, an assignment, a loop target) hides the module in its whole function: a
    names.X read in that function then crashes at run time (rapor._complete did, 2026-12-16)."""

    def test_no_function_hides_the_names_module_it_uses(self):
        import ast
        bin_dir = Path(__file__).resolve().parent.parent / "bin"
        hits = []
        for path in sorted(bin_dir.glob("*.py")):
            if path.name == "names.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            if not any(isinstance(n, ast.Import) and any(a.name == "names" for a in n.names) for n in ast.walk(tree)):
                continue
            for fn in ast.walk(tree):
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                a = fn.args
                bound = {x.arg for x in a.args + a.kwonlyargs + a.posonlyargs + [v for v in (a.vararg, a.kwarg) if v]}
                bound |= {n.id for n in ast.walk(fn) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
                if "names" not in bound:
                    continue
                for n in ast.walk(fn):
                    if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "names" \
                            and n.attr[:1].isupper() or (isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                                                          and n.value.id == "names" and hasattr(names, n.attr)
                                                          and callable(getattr(names, n.attr))):
                        hits.append(f"{path.name}:{n.lineno} {fn.name}() uses names.{n.attr}")
                        break
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
