"""Tests for the setup script (install.sh, and kurulum.sh, its old name): run on a copy of it in a temp folder whose
bin/server.py only says that it was started. The setup page itself: test_first_run.py."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = "import os, sys\nprint('SERVER', os.path.realpath(os.getcwd()), sys.argv[1:])\n"


class InstallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = os.path.realpath(tmp.name)
        self.repo = os.path.join(self.base, "my repo")  # a space in the path
        os.makedirs(os.path.join(self.repo, "bin"))
        for name in ("install.sh", "kurulum.sh"):
            shutil.copy2(os.path.join(ROOT, name), self.repo)
        with open(os.path.join(self.repo, "bin", "server.py"), "w", encoding="utf-8") as f:
            f.write(SERVER)
        self.tools = os.path.join(self.base, "tools")  # the only python3 / claude the script can find
        os.mkdir(self.tools)

    def tool(self, name, body):
        path = os.path.join(self.tools, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\n" + body + "\n")
        os.chmod(path, 0o755)

    def run_script(self, script="install.sh"):
        for name in ("dirname", "uname", "cut", "bash"):
            if not os.path.exists(os.path.join(self.tools, name)):
                os.symlink(shutil.which(name), os.path.join(self.tools, name))
        p = subprocess.run(["/bin/bash", os.path.join(self.repo, script)], stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60, cwd=self.base,
                           env={"HOME": self.base, "PATH": self.tools, "LANG": "C.UTF-8"})
        return p.returncode, p.stdout

    def python(self):
        self.tool("python3", f'exec "{sys.executable}" "$@"')

    def test_it_starts_the_server_from_its_own_folder_without_a_question(self):
        self.python()
        self.tool("claude", "exit 0")
        for script in ("install.sh", "kurulum.sh"):
            code, out = self.run_script(script)
            self.assertEqual(code, 0, out)
            self.assertEqual(out.splitlines()[-1], f"SERVER {self.repo} []")
            self.assertNotIn("WARNING: the 'claude'", out)
        self.assertEqual(sorted(os.listdir(self.repo)), ["bin", "install.sh", "kurulum.sh"])  # it writes nothing

    def test_a_missing_claude_is_said_and_the_page_still_opens(self):
        self.python()
        code, out = self.run_script()
        self.assertEqual(code, 0, out)
        self.assertIn("https://code.claude.com/docs/en/setup", out)
        self.assertIn("SERVER", out)

    def test_no_python_or_an_old_one_stops_it(self):
        code, out = self.run_script()
        self.assertEqual((code, "python3 was not found" in out, "SERVER" in out), (1, True, False), out)
        self.tool("python3", 'case "$1" in -V) echo "Python 3.8.1";; *) exit 1;; esac')
        code, out = self.run_script()
        self.assertEqual((code, "python3 is 3.8.1" in out, "SERVER" in out), (1, True, False), out)


if __name__ == "__main__":
    unittest.main()
