import json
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
        ready, waiting = updates["classify"](candidates, records, now)
        self.assertEqual(ready, {"ok": ("1", "2")})
        self.assertEqual(waiting, {"new": now + 1})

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

    def test_offer_only_for_new_versions(self):
        weekly = updates["weekly"]
        pending = {"example": ("1", "2")}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
                weekly.__globals__, aur_updates=lambda: pending, app_updates=lambda: [], CACHE=Path(tmp)):
            with patch.object(subprocess, "check_output", return_value="") as call:
                weekly("notify")
                weekly("notify")
                call.assert_called_once()
                self.assertEqual(call.call_args.args[0][0], "notify-send")
                self.assertIn("update=Update", call.call_args.args[0])
                pending["example"] = ("1", "3")
                weekly("notify")
                self.assertEqual(call.call_count, 2)

    def test_open_konsole_only_on_update(self):
        offer = updates["offer"]
        with patch.object(subprocess, "run") as run:
            with patch.dict(offer.__globals__, output=lambda *a, **kw: ""):
                offer({"sample": ("1", "2")})
                run.assert_not_called()
            with patch.dict(offer.__globals__, output=lambda *a, **kw: "update"):
                offer({"sample": ("1", "2")})
                command = run.call_args.args[0]
                self.assertEqual(command[:3], ["konsole", "--nofork", "-e"])
                self.assertEqual(command[-2], "update")
                self.assertEqual(json.loads(command[-1]), {"sample": ["1", "2"]})

    def test_appimage_notice_has_no_button(self):
        report = updates["report"]
        with tempfile.TemporaryDirectory() as tmp, patch.dict(report.__globals__, CACHE=Path(tmp)):
            with patch.object(subprocess, "check_output", return_value="") as call:
                report({}, ["Editor"])
                self.assertNotIn("-A", call.call_args.args[0])

    def test_clicked_batch_excludes_new_or_changed_targets(self):
        update = updates["update_batch"]
        ready = {"keep": ("1", "2"), "new": ("1", "2"), "changed": ("1", "3")}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
                update.__globals__, STATE=Path(tmp), scan_aur=lambda: (ready, {}),
                output=lambda *a: "keep 2"):
            with patch.object(subprocess, "run") as run:
                update({"keep": ["1", "2"], "changed": ["1", "2"], "gone": ["1", "2"]})
                command = run.call_args.args[0]
                self.assertEqual(command[0], "paru")
                self.assertEqual(command[command.index("--") + 1:], ["keep"])
                self.assertEqual(command[command.index("--minimumreleaseage") + 1], "7d")
                self.assertIn("--batchinstall", command)
                self.assertIn("--noconfirm", command)
                self.assertIn("--skipreview", command)
                self.assertNotIn("--sudoloop", command)

    def test_preview_and_stale_offer_cannot_install(self):
        update = updates["update_batch"]
        with patch.dict(update.__globals__, scan_aur=lambda: ({"ready": ("1", "2")}, {})):
            with patch.object(subprocess, "run") as run:
                update({})
                update({"stale": ["1", "2"]})
                self.assertEqual([call.args[0][0] for call in run.call_args_list], ["logger"])

    def test_failed_offline_upgrade_blocks_install(self):
        update = updates["update_batch"]
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
                update.__globals__, STATE=Path(tmp), scan_aur=lambda: ({"sample": ("1", "2")}, {})):
            (Path(tmp) / "pacman-offline.failed").touch()
            with patch.object(subprocess, "run") as run:
                self.assertRaises(RuntimeError, update, {"sample": ["1", "2"]})
                run.assert_not_called()

    def test_check_installed_version_after_paru(self):
        update = updates["update_batch"]
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
                update.__globals__, STATE=Path(tmp), scan_aur=lambda: ({"sample": ("1", "2")}, {}),
                output=lambda *a: "sample 1"):
            with patch.object(subprocess, "run"):
                self.assertRaises(RuntimeError, update, {"sample": ["1", "2"]})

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
