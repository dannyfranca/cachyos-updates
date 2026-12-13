import io
import sys
import urllib.parse
import json
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
updates = runpy.run_path(str(ROOT / "bin/cachyos-updates"))
preferences = runpy.run_path(str(ROOT / "config/preferences.py"))


class Policy(unittest.TestCase):
    def test_daily_releases_and_pinned_build(self):
        scan = updates["scan_aur"]
        update = updates["update_batch"]
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.enterContext(patch.object(Path, "home", return_value=home))
            self.enterContext(patch.dict(scan.__globals__, CACHE=home, STATE=home))
            package = home / "upstream"
            package.mkdir()
            def git(*args):
                return subprocess.check_output(["git", "-C", str(package), *args], text=True).strip()
            git("init", "-q")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.com")
            git("config", "commit.gpgsign", "false")
            original = subprocess.run
            built = []
            installed = []
            def run(args, **kwargs):
                args = list(args)
                if args[0] == "paru":
                    return subprocess.CompletedProcess(args, 0, f"sample 1-1 -> {latest}-1\nheld 1 -> 2 [ignored]\nsource-git 1 -> 2\nother 1 -> 2\npart 1-1 -> {latest}-1\n", "")
                if args[:2] == ["pacman", "-Qp"]:
                    return subprocess.CompletedProcess(args, 0, Path(args[-1]).name.split(".")[0] + " 2-1", "")
                if args[:2] == ["pacman", "-Q"]:
                    return subprocess.CompletedProcess(args, 0, "sample 2-1\npart 2-1" if installed else "sample 1-1\npart 1-1", "")
                if args[0] == "sudo":
                    installed.append(args)
                    return subprocess.CompletedProcess(args, 0)
                if args[0] == "makepkg":
                    built.append((kwargs["cwd"] / "PKGBUILD").read_text())
                    for name in ("sample", "part", "unused"):
                        (Path(kwargs["env"]["PKGDEST"]) / (name + ".pkg.tar.zst")).touch()
                    return subprocess.CompletedProcess(args, 0)
                if args[0] == "git" and "fetch" in args:
                    args[args.index("https://aur.archlinux.org/suite.git")] = str(package)
                self.assertIn(args[0], ["git", "vercmp"])
                return original(args, **kwargs)

            def rpc(*args, **kwargs):
                requested = urllib.parse.parse_qs(urllib.parse.urlsplit(args[0]).query)["arg[]"]
                self.assertCountEqual(requested, ["sample", "other", "part"])
                rows = [dict(Name=name, PackageBase="suite", Version=f"{latest}-1", LastModified=100)
                        for name in ("sample", "part")]
                rows.append(dict(Name="other", PackageBase="other-git", Version="2", LastModified=100))
                return io.BytesIO(json.dumps({"results":rows}).encode())
            self.enterContext(patch.object(subprocess, "run", run))
            self.enterContext(patch("urllib.request.urlopen", rpc))
            for day in range(10):
                latest = day + 2
                (package / ".SRCINFO").write_text(f"pkgbase = suite\npkgver = {latest}\npkgrel = 1\npkgname = sample\npkgname = part\n")
                (package / "PKGBUILD").write_text(str(latest))
                git("add", ".")
                git("commit", "-qm", "Release")
                with patch("time.time", return_value=100 + day * 86400):
                    ready, waiting = scan()
                    if day < 3:
                        self.assertFalse(ready)
                        self.assertEqual(waiting["sample"], 100 + 72 * 3600)
                    else:
                        self.assertEqual(set(ready), {"sample", "part"})
                        self.assertEqual(ready["sample"][1], f"{latest - 3}-1")
                    if day == 3:
                        offer = ready
                    if day == 9:
                        update(offer)
                        self.assertEqual(built, ["2"])
                        self.assertCountEqual([Path(arg).name for arg in installed[0] if arg.endswith(".zst")],
                                              ["sample.pkg.tar.zst", "part.pkg.tar.zst"])
                        self.assertEqual(installed[0][:3], ["sudo", "pacman", "-U"])

    def test_replacement_revision_and_isolation(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
            classify = updates["classify"]
            row = dict(Name="sample", Version="2", PackageBase="sample", LastModified=1)
            def scan(now, revision):
                with patch.dict(classify.__globals__, fetch_recipe=lambda base: revision, validate_recipe=Mock()):
                    with patch("time.time", return_value=now):
                        return classify({"sample": ("1", "2")}, [row])[0]
            updates["observe"]("ledger", "3.0.0", "abc", 1)
            self.assertFalse(scan(1, "a"))
            self.assertFalse(scan(2, "b"))
            self.assertFalse(scan(2 + 72 * 3600 - 1, "b"))
            self.assertEqual(scan(2 + 72 * 3600, "b"), {"sample": ["1", "2", "sample", "b"]})
            self.assertEqual(updates["observe"]("ledger", "3.0.0", "abc", 3), [("3.0.0","abc",604801)])

    def test_mismatched_archives(self):
        build = updates["build_archives"]
        with tempfile.TemporaryDirectory() as tmp, patch.dict(build.__globals__, STATE=Path(tmp)):
            for metadata in [None, "other 2", "sample 3"]:
                if metadata:
                    (Path(tmp) / "archive.pkg.tar.zst").touch()
                with patch.dict(build.__globals__, output=Mock(return_value=metadata)):
                    with patch.object(subprocess, "run") as run:
                        self.assertRaises(RuntimeError, build, Path(tmp), Path(tmp), {"sample":"2"})
                        run.assert_called_once()
                        self.assertEqual(run.call_args.args[0][0], "makepkg")

    def test_retry_only_after_dependency_progress(self):
        layers = updates["build_layers"]
        jobs = [(name, None, {name:"2"}) for name in ("client", "lib")]
        missing = subprocess.CalledProcessError(8, ["makepkg"])
        build = Mock(side_effect=[missing, {"lib":"archive"}, {"client":"archive"}, missing])
        install = Mock()
        with patch.dict(layers.__globals__, build_archives=build, install_archives=install):
            layers(jobs, {})
            self.assertEqual([list(call.args[0]) for call in install.call_args_list], [["lib"], ["client"]])
            self.assertRaises(RuntimeError, layers, jobs[:1], {})
            self.assertEqual(install.call_count, 2)

    def test_offer_times_out(self):
        offer = updates["offer"]
        send = Mock(side_effect=subprocess.TimeoutExpired("notify-send", 86460))
        with patch.dict(offer.__globals__, output=send):
            offer({"sample": ["1", "2"]})
        self.assertLess(send.call_args.kwargs["timeout"], 604800)

    def test_empty_and_failed_queries(self):
        weekly = updates["weekly"]
        for status, out, error, result in [(1,"","",0),(1,"","offline",1),(0,"bad data","",1)]:
            with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([],status,out,error)):
                self.assertEqual(weekly("observe"), result)

    def test_manual_review(self):
        weekly = updates["weekly"]
        ready = {"sample": ["1", "2", "sample", "a"*40]}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
                weekly.__globals__, STATE=Path(tmp), aur_updates=lambda: ready):
            with patch.dict(weekly.__globals__, build_batch=Mock(return_value=3)):
                self.assertEqual(weekly("review"), 3)
                weekly.__globals__["build_batch"].assert_called_once_with(ready, manual=True)
            (Path(tmp) / "pacman-offline.failed").touch()
            with patch.object(subprocess, "run") as run:
                self.assertEqual(weekly("review"), 1)
                self.assertRaises(RuntimeError, updates["build_batch"], ready)
                ready.clear()
                self.assertEqual(weekly("review"), 0)
                run.assert_not_called()

    def test_no_eligible_updates(self):
        weekly = updates["weekly"]
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
                weekly.__globals__, aur_updates=lambda: {}, app_updates=lambda: [], CACHE=Path(tmp)):
            with patch.object(subprocess, "check_output") as call:
                self.assertEqual(weekly("notify"), 0)
                call.assert_not_called()

    def test_offer_again_next_week(self):
        weekly = updates["weekly"]
        pending = {"example": ("1", "2")}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
                weekly.__globals__, aur_updates=lambda: pending, app_updates=lambda: [], CACHE=Path(tmp)):
            with patch.object(subprocess, "check_output", return_value="") as call:
                weekly("notify")
                weekly("notify")
                self.assertEqual(call.call_count, 2)
                self.assertEqual(call.call_args.args[0][0], "notify-send")
                self.assertIn("update=Update", call.call_args.args[0])
                pending["example"] = ("1", "3")
                weekly("notify")
                self.assertEqual(call.call_count, 3)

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

    def test_preview_and_stale_offer_cannot_install(self):
        update = updates["update_batch"]
        with patch.dict(update.__globals__, scan_aur=lambda offered: ({}, {})):
            with patch.object(subprocess, "run") as run:
                update({})
                update({"stale": ["1", "2"]})
                self.assertEqual([call.args[0][0] for call in run.call_args_list], ["logger"])

    def test_skip_ledger_in_weekly_report(self):
        check = updates["app_updates"]
        data = '{"schema_version":1,"updates":[{"name":"Ledger Wallet"},{"name":"Editor"}]}'
        with patch.dict(check.__globals__, output=lambda *a, **kw: data):
            self.assertEqual(check(), ["Editor"])

    def test_preserve_paru_settings(self):
        change = preferences["with_age"]
        config = "[options]\nProvides\n[bin]\nFileManager = vim\n"
        expected = "[options]\nMinimumReleaseAge = 72h\nProvides\n[bin]\nFileManager = vim\n"
        self.assertEqual(change(config), expected)
        self.assertEqual(change(expected), expected)
        self.assertEqual(change(expected.replace("72h", "7d")), expected)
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
                    health(start + 96 * 3600)
                    self.assertEqual(len(messages), 2)
                    pending.unlink()
                    health(start + 96 * 3600)
                    self.assertFalse(seen.exists())
                    pending.touch()
                    os.utime(pending, (start, start))
                    health(start + 96 * 3600)
                    self.assertEqual(len(messages), 3)
                pending.unlink()
                (state / "pacman-offline.failed").touch()
                health(start + 74 * 3600)
                self.assertIn("pacman-offline", messages[-1])
                self.assertIn("full system upgrade", messages[-1])


if __name__ == "__main__":
    unittest.main()
