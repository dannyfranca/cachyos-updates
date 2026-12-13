import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
updates = runpy.run_path(str(ROOT / "bin/cachyos-updates"))
preferences = runpy.run_path(str(ROOT / "config/preferences.py"))


class Policy(unittest.TestCase):
    def test_minimum_age_and_changed_version(self):
        now = 2_000_000
        cutoff = now - 604800
        rows = [("ok", cutoff, "2"), ("new", cutoff + 1, "2"),
                ("changed", cutoff, "3"), ("source-git", 1, "2"), ("unknown", 0, "2")]
        records = [dict(Name=name, LastModified=date, Version=v) for name, date, v in rows]
        candidates = {name: ("1", "2") for name, _, _ in rows}
        self.assertEqual(updates["eligible"](candidates, records, now), ["ok"])

    def test_explicit_targets_and_dependency_guard(self):
        args = updates["review_command"](["example"])
        self.assertEqual(args, ["paru", "-S", "--aur", "--needed", "--review",
                                "--minimumreleaseage", "7d", "--", "example"])

    def test_no_eligible_updates(self):
        weekly = updates["weekly"]
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
                weekly.__globals__, aur_updates=lambda: {}, app_updates=lambda: [], CACHE=Path(tmp)):
            with patch.object(subprocess, "check_output") as call:
                self.assertEqual(weekly("notify"), 0)
                call.assert_not_called()

    def test_passive_notice_only_for_new_versions(self):
        weekly = updates["weekly"]
        pending = {"example": ("1", "2")}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
                weekly.__globals__, aur_updates=lambda: pending, app_updates=lambda: [], CACHE=Path(tmp)):
            with patch.object(subprocess, "check_output", return_value="") as call:
                weekly("notify")
                weekly("notify")
                call.assert_called_once()
                self.assertEqual(call.call_args.args[0][0], "notify-send")
                self.assertNotIn("-A", call.call_args.args[0])
                pending["example"] = ("1", "3")
                weekly("notify")
                self.assertEqual(call.call_count, 2)

    def test_skip_ledger_in_weekly_report(self):
        check = updates["app_updates"]
        data = '{"schema_version":1,"updates":[{"name":"Ledger Wallet"},{"name":"Editor"}]}'
        with patch.dict(check.__globals__, output=lambda *a, **kw: data):
            self.assertEqual(check(), ["Editor"])

    def test_preserve_paru_settings(self):
        change = preferences["with_age"]
        config = "[options]\nProvides\n[bin]\nFileManager = vim\n"
        expected = "[options]\nMinimumReleaseAge = 7d\nProvides\n[bin]\nFileManager = vim\n"
        self.assertEqual(change(config), expected)
        self.assertEqual(change(expected), expected)
        self.assertRaises(ValueError, change, config + "MinimumReleaseAgeExclude = *\n")

    def test_restart_threshold_and_alert_limit(self):
        health = updates["health"]
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            pending = state / "pending"
            pending.touch()
            start = pending.stat().st_mtime
            messages = []
            with patch.dict(health.__globals__, STATE=state, CACHE=state,
                            alert=lambda _, body: messages.append(body)):
                with patch.object(Path, "is_symlink", return_value=True):
                    health(start + 72 * 3600 - 1)
                    self.assertEqual(messages, [])
                    health(start + 72 * 3600)
                    self.assertEqual(len(messages), 1)
                    seen = state / "last-alert"
                    import os
                    os.utime(seen, (start + 72 * 3600,) * 2)
                    health(start + 73 * 3600)
                    self.assertEqual(len(messages), 1)
                pending.unlink()
                (state / "pacman-offline.failed").touch()
                health(start + 74 * 3600)
                self.assertIn("pacman-offline", messages[-1])
                self.assertIn("full system upgrade", messages[-1])


if __name__ == "__main__":
    unittest.main()
