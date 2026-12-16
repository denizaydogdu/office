"""Tests for the setup script (install.sh, and kurulum.sh, its old name): run on a copy of the repository in a temp
folder with a temp HOME and answers on stdin; the answer 3 at the end never starts a server."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "bin"))
import names  # noqa: E402


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = os.path.realpath(self.tmp.name)
        self.home = os.path.join(base, "home")
        self.repo = os.path.join(base, "repo")
        os.makedirs(os.path.join(self.home, "Documents"))
        os.makedirs(self.repo)
        for name in ("install.sh", "kurulum.sh", names.EXAMPLE_FILE):
            shutil.copy2(os.path.join(ROOT, name), self.repo)
        shutil.copytree(os.path.join(ROOT, "bin"), os.path.join(self.repo, "bin"),
                        ignore=shutil.ignore_patterns("__pycache__"))

    def run_script(self, answers, script="install.sh"):
        python_dir = os.path.dirname(sys.executable)
        env = {"HOME": self.home, "PATH": f"{python_dir}:/usr/bin:/bin", "TMPDIR": self.tmp.name, "LANG": "C.UTF-8"}
        if not shutil.which("python3", path=env["PATH"]):
            self.skipTest("no python3 on PATH")
        p = subprocess.run(["/bin/bash", os.path.join(self.repo, script)], input="\n".join(answers) + "\n",
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, timeout=120)
        return p.returncode, p.stdout

    def config(self):
        with open(os.path.join(self.repo, names.CONFIG_FILE), encoding="utf-8") as f:
            return json.load(f)

    def test_english_by_default(self):
        code, out = self.run_script(["", "", "", "", "", "3"])
        self.assertEqual(code, 0, out)
        cfg = self.config()
        C = names.CONFIG
        self.assertEqual((cfg[C.LANGUAGE], cfg[C.OWNER_NAME], cfg[C.OFFICE_NAME]), ("en", "Owner", "Office"))
        self.assertEqual(cfg[C.VAULT_FOLDER], os.path.join(self.home, "Documents", "Obsidian Vault", "Office"))
        self.assertTrue(os.path.isdir(cfg[C.VAULT_FOLDER]))
        self.assertTrue(os.path.isdir(os.path.join(self.home, "ofis-arge")))
        self.assertIn("Language / Dil [en/tr] (en):", out.splitlines()[0])
        self.assertIn("Office setup", out)
        self.assertIn("~/Library/Logs/office/server.log", out)
        self.assertNotIn("Logs/ofis/", out)
        self.assertIn("Setup is done", out)

    def test_turkish(self):
        code, out = self.run_script(["tr", "~/Documents/Kasa/Ofis", "~/arge", "", "", "3"])
        self.assertEqual(code, 0, out)
        cfg = self.config()
        C = names.CONFIG
        self.assertEqual((cfg[C.LANGUAGE], cfg[C.OWNER_NAME], cfg[C.OFFICE_NAME]), ("tr", "Sahip", "Ofis"))
        self.assertEqual(cfg[C.VAULT_FOLDER], os.path.join(self.home, "Documents", "Kasa", "Ofis"))
        self.assertEqual(cfg[C.PROJECTS]["arge"]["path"], os.path.join(self.home, "arge"))
        self.assertIn("Ofis kurulumu", out)
        self.assertIn("Kurulum bitti", out)

    def test_a_vault_folder_directly_in_home_or_documents_is_refused(self):
        code, out = self.run_script(["en", "~/Office", "~/Documents/Office", "~/Documents/Vault/Office", "", "", "",
                                     "3"])
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count("Not accepted:"), 2, out)
        self.assertIn("~/Documents/Obsidian Vault/Office", out)
        self.assertEqual(self.config()[names.CONFIG.VAULT_FOLDER], os.path.join(self.home, "Documents", "Vault",
                                                                                "Office"))

    def test_names_of_1_to_40_characters(self):
        code, out = self.run_script(["en", "", "", "x" * 41, " Ayşe ", "y" * 41, "Lab", "3"])
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count("Not accepted: Use 1 to 40 characters."), 2, out)
        cfg = self.config()
        self.assertEqual((cfg[names.CONFIG.OWNER_NAME], cfg[names.CONFIG.OFFICE_NAME]), ("Ayşe", "Lab"))

    def test_only_a_leading_tilde_is_expanded(self):
        code, out = self.run_script(["en", "~/Documents/V~x/Office", "", "", "", "3"])
        self.assertEqual(code, 0, out)
        self.assertEqual(self.config()[names.CONFIG.VAULT_FOLDER],
                         os.path.join(self.home, "Documents", "V~x", "Office"))

    def test_an_existing_config_is_never_overwritten(self):
        path = os.path.join(self.repo, names.CONFIG_FILE)
        vault = os.path.join(self.home, "v", "Office")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"vault_ofis": vault, "projects": {"arge": {"path": "~/a~b"}}}, f)  # an old key spelling
        with open(path, encoding="utf-8") as f:
            before = f.read()
        code, out = self.run_script(["", "3"])
        self.assertEqual(code, 0, out)
        with open(path, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)
        self.assertIn("already exists", out)
        self.assertTrue(os.path.isdir(vault))
        self.assertTrue(os.path.isdir(os.path.join(self.home, "a~b")))

    def test_the_old_name_runs_the_same_script(self):
        code, out = self.run_script(["tr", "", "", "", "", "3"], script="kurulum.sh")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.config()[names.CONFIG.LANGUAGE], "tr")


if __name__ == "__main__":
    unittest.main()
