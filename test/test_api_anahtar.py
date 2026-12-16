"""The API key's route into an API-credit session (bin/sdk_kosucu.py): the claude child gets the key only through
`apiKeyHelper` in its --settings, never through an environment, so a Bash tool, hook or MCP server the session starts
cannot read it (an `env` dump would land in the transcript the office quotes into notes).

The fake SDK here wraps test/fakes.py FakeSdk: like the real CLI, its client starts a "tool" subprocess with the merged
environment (the process environment + options.env) and runs the settings' apiKeyHelper through a shell. It logs names
and booleans only, never a value. The real SDK, Keychain and Anthropic are never touched."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import fakes  # noqa: E402
import sdk_kosucu  # noqa: E402
import test_api_kredisi  # noqa: E402

WRAPPER = r'''
import json, os, subprocess
from ._base import *  # noqa: F401,F403 — every fake name the runner uses
from ._base import ClaudeSDKClient as _Client, _D

SHELL_KEY = "inherited-key-from-the-shell"


class ClaudeSDKClient(_Client):
    async def __aenter__(self):
        me = await super().__aenter__()
        o = self.options
        env = dict(os.environ)
        env.update(o.env or {})  # what the claude child runs with, so what its Bash tool inherits
        dump = subprocess.run(["/usr/bin/env"], env=env, capture_output=True, text=True).stdout
        expected = open(os.path.join(_D, "beklenen")).read().strip()
        helper = json.loads(o.settings).get("apiKeyHelper") or ""
        if not helper.startswith(_D + os.sep):  # a test never runs the real Keychain command
            raise RuntimeError("apiKeyHelper is not the test's fake key command")
        got = subprocess.run(helper, shell=True, env=env, capture_output=True, text=True).stdout.strip() \
            if helper else ""
        row = {"tool_env_names": sorted(line.split("=", 1)[0] for line in dump.splitlines() if "=" in line),
               "tool_env_has_key": expected in dump or SHELL_KEY in dump,
               "options_env_has_key": any(expected in str(v) for v in (o.env or {}).values()),
               "helper": helper, "helper_gives_key": bool(got) and got == expected,
               "settings_has_key": expected in o.settings}
        with open(os.path.join(_D, "arac.jsonl"), "a") as f:
            f.write(json.dumps(row) + "\n")
        return me
'''


class KeyRouteTest(test_api_kredisi.Base):
    def setUp(self):
        super().setUp()
        pkg = os.path.join(self.sdk.package_dir, "claude_agent_sdk")
        with open(os.path.join(pkg, "_base.py"), "w") as f:
            f.write(fakes.FAKE_SDK)
        with open(os.path.join(pkg, "__init__.py"), "w") as f:
            f.write(WRAPPER)

    def tool_rows(self):
        with open(os.path.join(self.sdk.dir, "arac.jsonl")) as f:
            return [json.loads(line) for line in f]

    def test_a_tool_subprocess_never_sees_the_key_and_the_settings_carry_the_helper(self):
        name, _ = self.start()
        rec = self.wait(name)
        self.assertEqual(rec[test_api_kredisi.names.RECORD_KEYS.SDK_STATE], test_api_kredisi.api.BEKLIYOR, self.log_text(name))
        [row] = self.tool_rows()
        # the session's Bash tool: no key by name or by value (neither the Keychain's nor the server shell's)
        self.assertNotIn("ANTHROPIC_API_KEY", row["tool_env_names"])
        self.assertFalse(row["tool_env_has_key"])
        self.assertFalse(row["options_env_has_key"])
        for gone in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN"):
            self.assertNotIn(gone, row["tool_env_names"])
        self.assertIn("OFIS_OTURUMU", row["tool_env_names"])
        # the CLI gets the key from the helper command in --settings; the settings hold the command, not the key
        self.assertEqual(row["helper"], self.sdk.key_command)
        self.assertTrue(row["helper_gives_key"])
        self.assertFalse(row["settings_has_key"])
        [call] = self.sdk.calls()
        self.assertEqual(call["env_keys"], ["OFIS_OTURUMU"])
        self.assertFalse(call["key_given"])
        self.assertNotIn("ANTHROPIC_API_KEY", call["merged"])
        settings = json.loads(call["settings"])
        self.assertEqual(settings["worktree"], {"bgIsolation": "none"})  # launch.bg_settings is kept
        self.assertIn("PostToolUse", settings["hooks"])  # and so is the limit hook
        self.assertEqual(self.files_holding(fakes.FAKE_KEY), [])


class HelperSettingsTest(unittest.TestCase):
    def test_the_real_helper_is_the_keychain_command(self):
        out = json.loads(sdk_kosucu.helper_settings('{"worktree": {"bgIsolation": "none"}}',
                                                    list(sdk_kosucu.KEY_COMMAND)))
        self.assertEqual(out["apiKeyHelper"],
                         "/usr/bin/security find-generic-password -a anthropic -s anthropic-api-key -w")
        self.assertEqual(out["worktree"], {"bgIsolation": "none"})

    def test_a_path_with_spaces_is_quoted(self):
        out = json.loads(sdk_kosucu.helper_settings("{}", ["/a b/anahtar"]))
        self.assertEqual(out["apiKeyHelper"], "'/a b/anahtar'")

    def test_unreadable_settings_refuse(self):
        for bad in ("{", "[]"):
            with self.assertRaises(sdk_kosucu.Hata):
                sdk_kosucu.helper_settings(bad, ["/x"])


if __name__ == "__main__":
    unittest.main()
