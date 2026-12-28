"""Tests for bin/plan_usage.py: Codex's plan from its session files, the other programs from `opencode stats`, and the
pill and the popup that show them (web/limitler.js under node). The real ~/.codex is never read, no program is run."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import dis_kodlayici  # noqa: E402
import kullanim  # noqa: E402
import names  # noqa: E402
import plan_usage  # noqa: E402
from test_kullanim import NODE, run_js  # noqa: E402

NOW = 1798320000
SECRET = "gizli-proje"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name
        self.cfg = self.config()
        plan_usage._codex_cache.clear()
        plan_usage._stats_cache.clear()

    def config(self, on=True, **members):
        return names.canon_config({"plan_limits": {"enabled": on}, "memberships": members, "projects": {}})

    def session(self, day, name, *readings, mtime=NOW, end=""):
        folder = os.path.join(self.home, "sessions", *day.split("-"))
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"rollout-{name}.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps({"type": "session_meta", "payload": {"cwd": f"/x/{SECRET}"}}) + "\n")
            for when, five, week, limit_id in readings:
                stamp = datetime.fromtimestamp(when, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
                f.write(json.dumps({"timestamp": stamp, "type": "event_msg", "payload": {"type": "token_count", "rate_limits": {
                    "limit_id": limit_id,
                    "primary": {"used_percent": five, "window_minutes": 300, "resets_at": NOW + 3600},
                    "secondary": {"used_percent": week, "window_minutes": 10080, "resets_at": NOW + 86400}}}}) + "\n")
            f.write(end)
        os.utime(path, (mtime, mtime))
        return path


class CodexTest(Base):
    def test_the_newest_reading_of_the_plan_wins(self):
        for day in range(10, 26):
            self.session(f"2026-12-{day}", "quiet", mtime=NOW - 9999)
        self.session("2026-11-20", "old-but-resumed", (NOW - 60, 21, 17, "codex"))
        self.session("2026-12-26", "a", (NOW - 900, 11, 15, "codex"), (NOW - 600, 15, 16, "codex"),
                     (NOW - 10, 99, 99, "another-model"), end='{"rate_limits" broken\n')
        r = plan_usage.codex(NOW, self.home)
        self.assertEqual((r["bes_saat"]["yuzde"], r["haftalik"]["yuzde"], r["olculdu"], r["eski"]), (21, 17, NOW - 60, False))
        self.assertNotIn(SECRET, json.dumps(plan_usage.page(self.cfg, NOW, home=self.home)))

    def test_an_unreadable_newest_reading_does_not_hide_the_one_before(self):
        self.session("2026-12-26", "a", (NOW - 60, 21, 17, "codex"), (NOW - 30, None, "x", "codex"))
        self.session("2026-12-26", "b", (NOW - 10, 250, -1, "codex"))
        self.assertEqual(plan_usage.codex(NOW, self.home)["bes_saat"]["yuzde"], 21)

    def test_a_passed_window_is_reset_and_an_old_reading_says_so(self):
        self.session("2026-12-26", "a", (NOW, 21, 17, "codex"))
        r = plan_usage.codex(NOW + 7200, self.home)
        self.assertEqual((r["bes_saat"]["yuzde"], r["bes_saat"]["gecti"], r["haftalik"]["yuzde"], r["eski"]), (None, True, 17, True))

    def test_nothing_told_switched_off_or_no_membership(self):
        self.assertIsNone(plan_usage.codex(NOW, self.home))
        self.session("2026-12-26", "a")
        self.assertIsNone(plan_usage.codex(NOW, self.home))
        self.session("2026-12-26", "b", (NOW, 21, 17, "codex"))
        self.assertEqual([p["ad"] for p in plan_usage.page(self.cfg, NOW, home=self.home)], ["Codex"])
        self.assertEqual(plan_usage.page(self.config(on=False), NOW, home=self.home), [])
        self.assertEqual(plan_usage.page(self.config(codex=False), NOW, home=self.home), [])


class ProgramsTest(Base):
    def rows(self, out, lang="tr"):
        run = lambda args, **kw: subprocess.CompletedProcess(args, 0, out, "")  # noqa: E731
        with patch.object(dis_kodlayici, "binary", lambda cfg: "/bin/opencode"):
            return plan_usage.programs(self.cfg, NOW, lang, run)

    def test_tokens_per_provider_and_real_money_only_where_tokens_are_billed(self):
        def row(provider, n, cost):
            return {"model": {"id": "m", "providerID": provider}, "cost": cost,
                    "tokens": {"input": n, "output": 0, "reasoning": 0, "cache": {"read": n, "write": 0}}}
        rows = self.rows(json.dumps({"models": [row("openrouter", 1000, 0.5), row("opencode-go", 400000, 3.0),
                                                row("openrouter", 1000, 0.25), {"model": None}, row("deepseek", 0, 0)]}))
        self.assertEqual([r["ad"] for r in rows], ["OpenCode Go", "OpenRouter"])
        self.assertNotIn("$", rows[0]["metin"])
        self.assertTrue(rows[1]["metin"].endswith("gerçek para ~$0.75"), rows[1])

    def test_a_login_that_may_be_a_subscription_is_not_called_spent(self):
        rows = self.rows(json.dumps({"models": [{"model": {"providerID": "openai"}, "cost": 2.0, "tokens": {"input": 5000}}]}))
        self.assertEqual(rows[0]["ad"], "OpenAI (OpenCode)")
        self.assertIn("API karşılığı", rows[0]["metin"])
        self.assertNotIn("gerçek para", rows[0]["metin"])

    def test_a_slow_opencode_does_not_hold_up_the_codex_reading(self):
        self.session("2026-12-26", "a", (NOW, 21, 17, "codex"))
        seen = []

        def run(args, **kw):
            seen.append(plan_usage._lock.locked())
            return subprocess.CompletedProcess(args, 0, "{}", "")
        with patch.object(dis_kodlayici, "binary", lambda cfg: "/bin/opencode"):
            plan_usage.programs(self.cfg, NOW, "tr", run)
        self.assertEqual(seen, [False])

    def test_an_answer_that_cannot_be_read_shows_nothing(self):
        for out in ("", "[]", "null", '{"models": 3}'):
            plan_usage._stats_cache.clear()
            self.assertEqual(self.rows(out), [])


@unittest.skipUnless(NODE, "node is not installed")
class ViewTest(unittest.TestCase):
    CLAUDE = {"haftalik": {"yuzde": 51, "gecti": False}, "metin": "Haftalık sınır %51"}

    def pill(self, claude, *others):
        return run_js(f"l.limitPill({json.dumps(claude)}, {json.dumps(list(others))})")

    def test_each_plan_shows_its_fullest_window(self):
        codex = {"ad": "Codex", "haftalik": {"yuzde": 17, "gecti": False}, "bes_saat": {"yuzde": 85, "gecti": False}, "metin": "x"}
        p = self.pill(self.CLAUDE, codex)
        self.assertEqual((p["metin"], p["ton"]), ("Abonelik: Claude haftalık %51 · Codex 5 saatlik %85", "uyari"))
        self.assertEqual(p["ipucu"].count("\n"), 1)
        self.assertEqual(self.pill(None, codex)["metin"], "Abonelik: Codex 5 saatlik %85")
        self.assertEqual(self.pill(self.CLAUDE)["metin"], "Abonelik: Claude haftalık %51")
        reset = {"ad": "Codex", "bes_saat": {"yuzde": None, "gecti": True}, "metin": "x"}
        self.assertEqual(self.pill(self.CLAUDE, reset, 7, None)["metin"], "Abonelik: Claude haftalık %51 · Codex sıfırlandı")

    def test_the_popup_lists_the_plans_and_the_programs(self):
        g = run_js("l.kullanimGorunumu({planlar: [{ad: 'Codex', olculdu: 'şimdi', pencereler: [{etiket: 'Haftalık', yuzde: 17}]}, "
                   "{ad: 'Boş', pencereler: []}, 5], programlar: [{ad: 'OpenCode Go', metin: '1 token'}, null]}, 'bes_saat')")
        self.assertEqual([(p["ad"], p["olcum"], p["pencereler"][0]["yuzdeMetni"]) for p in g["planlar"]], [("Codex", "şimdi", "%17")])
        self.assertEqual(g["programlar"], [{"ad": "OpenCode Go", "metin": "1 token"}])


class WiringTest(unittest.TestCase):
    def test_a_failure_leaves_the_claude_part_of_the_popup(self):
        with tempfile.TemporaryDirectory() as tmp:
            k = kullanim.Kullanim(tmp, tmp, diger_programlar=True)
            with patch.object(plan_usage, "plans", side_effect=RuntimeError):
                out = k.sayfa(names.canon_config({"projects": {}}), NOW)
        self.assertEqual((out["planlar"], out["programlar"]), ([], []))
        self.assertIn("haftalik", out["dagilim"])


if __name__ == "__main__":
    unittest.main()
