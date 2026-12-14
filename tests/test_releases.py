import subprocess
import tempfile
import unittest
from pathlib import Path

from tools import releases as rel

CHANGELOG = """# Changelog

## [1.2.0](https://example.invalid/compare/v1.1.0...v1.2.0) (2026-12-20)

### Features

* two

## [1.1.0](https://example.invalid/compare/v1.0.0...v1.1.0) (2026-12-14)

### Features

* one

## 1.0.0 (2026-12-13)

First.
"""


def quiet(*_a, **_k):
    pass


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


class VersionTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(rel.parse("v1.2.3"), (1, 2, 3))
        self.assertEqual(rel.parse("1.2.3"), (1, 2, 3))
        self.assertIsNone(rel.parse("v1.2"))
        self.assertIsNone(rel.parse("latest"))

    def test_notes_between(self):
        notes = rel.notes_between(CHANGELOG, (1, 0, 0), (1, 2, 0))
        self.assertIn("* one", notes)
        self.assertIn("* two", notes)
        self.assertNotIn("First.", notes)
        self.assertNotIn("* two", rel.notes_between(CHANGELOG, (1, 0, 0), (1, 1, 0)))

    def test_repo_version_file(self):
        self.assertIsNotNone(rel.local_version())


class RepoTests(unittest.TestCase):
    """A real git repo with an 'origin' that has a newer release tag."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home = root / "home"
        self.origin = root / "origin"
        self.repo = root / "clone"
        self.origin.mkdir()
        git(self.origin, "init", "-q", "-b", "main")
        git(self.origin, "config", "user.email", "t@example.invalid")
        git(self.origin, "config", "user.name", "t")
        self.commit(self.origin, "1.0.0", "# Changelog\n\n## 1.0.0 (2026-12-13)\n\nFirst.\n")
        git(self.origin, "tag", "v1.0.0")
        subprocess.run(["git", "clone", "-q", str(self.origin), str(self.repo)], check=True)
        self.commit(self.origin, "1.1.0", CHANGELOG)
        git(self.origin, "tag", "v1.1.0")

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self, repo, version, changelog):
        (repo / "version.txt").write_text(version + "\n")
        (repo / "CHANGELOG.md").write_text(changelog)
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", f"chore: release {version}")

    def test_notify_says_when_newer(self):
        lines = []
        rel.notify(self.repo, self.home, now=1e9, out=lines.append)
        self.assertEqual(len(lines), 1)
        self.assertIn("v1.1.0", lines[0])
        self.assertIn("v1.0.0", lines[0])

    def test_notify_checks_network_once_a_day(self):
        rel.notify(self.repo, self.home, now=1e9, out=quiet)
        self.assertEqual(rel.load_state(self.home)["last_check"], 1e9)
        rel.notify(self.repo, self.home, now=1e9 + 60, out=quiet)
        self.assertEqual(rel.load_state(self.home)["last_check"], 1e9)

    def test_notify_failed_fetch_still_waits_a_day(self):
        calls = []
        fail = lambda r: calls.append(r) or False
        rel.notify(self.repo, self.home, now=1e9, out=quiet, fetch=fail)
        rel.notify(self.repo, self.home, now=1e9 + 60, out=quiet, fetch=fail)
        self.assertEqual(len(calls), 1)

    def test_notify_dry_run_fetches_and_writes_nothing(self):
        calls = []
        rel.notify(self.repo, self.home, now=1e9, out=quiet, dry_run=True,
                   fetch=lambda r: calls.append(r) or True)
        self.assertEqual(calls, [])
        self.assertFalse(rel.state_path(self.home).exists())

    def test_notify_quiet_when_current(self):
        git(self.repo, "pull", "-q", "--ff-only")
        lines = []
        rel.notify(self.repo, self.home, now=1e9, out=lines.append)
        self.assertEqual(lines, [])

    def test_update_shows_notes_asks_and_fast_forwards(self):
        lines, ran = [], []
        code = rel.update(self.repo, inp=lambda _q: "y", out=lines.append,
                          install_rules=lambda: ran.append(True))
        self.assertEqual(code, 0)
        self.assertEqual(rel.local_version(self.repo), (1, 1, 0))
        self.assertTrue(any("* one" in l for l in lines))
        self.assertEqual(ran, [True])

    def test_rules_step_runs_new_code_from_disk(self):
        calls = []

        class Done:
            returncode = 0

        def fake_run(cmd, cwd=None):
            calls.append((cmd, cwd))
            return Done()

        self.assertEqual(rel.run_new_rules_step(self.repo, out=quiet, run=fake_run), 0)
        cmd, cwd = calls[0]
        self.assertEqual(cmd[1:], [str(self.repo / "machine_setup.py"), "rules"])
        self.assertEqual(cwd, str(self.repo))

    def test_rules_step_failure_is_reported(self):
        class Failed:
            returncode = 2
        lines = []
        self.assertEqual(rel.run_new_rules_step(self.repo, out=lines.append, run=lambda c, cwd=None: Failed()), 2)
        self.assertTrue(any("machine_setup.py rules" in l for l in lines))

    def test_update_no_leaves_checkout(self):
        code = rel.update(self.repo, inp=lambda _q: "n", out=quiet)
        self.assertEqual(code, 0)
        self.assertEqual(rel.local_version(self.repo), (1, 0, 0))

    def test_update_refuses_dirty_checkout(self):
        (self.repo / "scratch.txt").write_text("mine")
        code = rel.update(self.repo, inp=lambda _q: "y", out=quiet)
        self.assertEqual(code, 1)
        self.assertEqual(rel.local_version(self.repo), (1, 0, 0))

    def test_dry_run_changes_nothing(self):
        code = rel.update(self.repo, dry_run=True, inp=lambda _q: "y", out=quiet)
        self.assertEqual(code, 0)
        self.assertEqual(rel.local_version(self.repo), (1, 0, 0))


if __name__ == "__main__":
    unittest.main()
