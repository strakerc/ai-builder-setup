import subprocess
import tempfile
import unittest
from pathlib import Path

from tools import releases as rel

WEEK = 7 * 24 * 60 * 60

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

        self.offers = []
        self._run_new_offers = rel.run_new_offers
        rel.run_new_offers = lambda repo, out=print, run=None, list_only=False, dry_run=False: self.offers.append(list_only) or 0

    def tearDown(self):
        rel.run_new_offers = self._run_new_offers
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

    def test_notify_speaks_once_a_week(self):
        lines = []
        rel.notify(self.repo, self.home, now=1e9, out=lines.append)
        rel.notify(self.repo, self.home, now=1e9 + WEEK - 1, out=lines.append)
        self.assertEqual(len(lines), 1)
        self.assertEqual(rel.load_state(self.home)["last_check"], 1e9)
        rel.notify(self.repo, self.home, now=1e9 + WEEK, out=lines.append)
        self.assertEqual(len(lines), 2)
        self.assertEqual(rel.load_state(self.home)["last_check"], 1e9 + WEEK)

    def test_notify_status_line_waits_a_week_too(self):
        git(self.repo, "pull", "-q", "--ff-only")
        lines = []
        for now in (1e9, 1e9 + 60):
            rel.notify(self.repo, self.home, now=now, out=lines.append,
                       status=lambda _h: [rel.machine_status.Todo("rules", "w", "c", False)])
        self.assertEqual(len(lines), 1)

    def test_notify_failed_fetch_still_waits_a_week(self):
        calls = []
        fail = lambda r: calls.append(r) or False
        rel.notify(self.repo, self.home, now=1e9, out=quiet, fetch=fail)
        rel.notify(self.repo, self.home, now=1e9 + WEEK - 1, out=quiet, fetch=fail)
        self.assertEqual(len(calls), 1)

    def test_notify_claims_the_week_before_fetching(self):
        seen = []
        rel.notify(self.repo, self.home, now=1e9, out=quiet,
                   fetch=lambda _r: seen.append(rel.load_state(self.home).get("last_check")))
        self.assertEqual(seen, [1e9])

    def test_notify_ignores_an_unusable_last_check(self):
        for stored in (1e9 + 60, float("nan"), "yesterday", None):
            with self.subTest(stored=stored):
                rel.save_state({"last_check": stored, "rules_version": "v1.0.0"}, self.home)
                lines = []
                rel.notify(self.repo, self.home, now=1e9, out=lines.append)
                self.assertEqual(len(lines), 1)
                self.assertEqual(rel.load_state(self.home), {"last_check": 1e9, "rules_version": "v1.0.0"})

    def test_notify_for_check_looks_every_time_and_keeps_the_hooks_week(self):
        calls, lines = [], []
        rel.notify(self.repo, self.home, now=1e9, out=quiet)
        for _ in range(2):
            rel.notify(self.repo, self.home, now=1e9 + 60, out=lines.append, weekly=False,
                       fetch=lambda r: calls.append(r) or True)
        self.assertEqual((len(calls), len(lines)), (2, 2))
        self.assertEqual(rel.load_state(self.home)["last_check"], 1e9)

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
                          install_rules=lambda: ran.append("rules"), show_status=lambda: ran.append("status"))
        self.assertEqual(code, 0)
        self.assertEqual(rel.local_version(self.repo), (1, 1, 0))
        self.assertTrue(any("* one" in l for l in lines))
        self.assertEqual(ran, ["rules", "status"])
        self.assertEqual(self.offers, [False])

    def test_update_yes_lists_offers_instead_of_asking(self):
        rel.update(self.repo, yes=True, to="v1.1.0", commit=self.sha("v1.1.0"), out=quiet,
                   install_rules=lambda: 0, show_status=lambda: 0)
        self.assertEqual(self.offers, [True])

    def test_offer_runs_new_code_with_list_flag(self):
        calls = []

        class Done:
            returncode = 0

        def fake_run(cmd, cwd=None):
            calls.append(cmd[2:])
            return Done()
        self._run_new_offers(self.repo, quiet, fake_run, list_only=True)
        self.assertEqual(calls, [["update", "--offer", "--list"]])

    def test_update_yes_does_not_ask_and_dry_runs_the_rules(self):
        asked, calls, lines = [], [], []

        class Done:
            returncode = 0

        def fake_run(cmd, cwd=None):
            calls.append(cmd[2:])
            return Done()

        code = rel.update(self.repo, yes=True, to="v1.1.0", commit=self.sha("v1.1.0"), inp=lambda q: asked.append(q) or "n", out=lines.append,
                          install_rules=lambda: rel.run_new_rules_step(self.repo, quiet, fake_run, dry_run=True),
                          show_status=lambda: rel.run_new_status(self.repo, quiet, fake_run))
        self.assertEqual(code, 0)
        self.assertEqual(asked, [])
        self.assertEqual(rel.local_version(self.repo), (1, 1, 0))
        self.assertEqual(calls, [["rules", "--dry-run"], ["update", "--status"]])
        self.assertTrue(any("rules --yes" in l for l in lines))

    def test_update_yes_needs_the_approved_version(self):
        lines = []
        code = rel.update(self.repo, yes=True, out=lines.append, install_rules=quiet, show_status=quiet)
        self.assertEqual(code, 1)
        self.assertEqual(rel.local_version(self.repo), (1, 0, 0))
        self.assertTrue(any("--to" in l for l in lines))

    def test_update_to_installs_the_approved_release_not_a_newer_one(self):
        self.commit(self.origin, "1.2.0", CHANGELOG)
        git(self.origin, "tag", "v1.2.0")
        code = rel.update(self.repo, yes=True, to="v1.1.0", commit=self.sha("v1.1.0"), out=quiet,
                          install_rules=quiet, show_status=quiet)
        self.assertEqual(code, 0)
        self.assertEqual(rel.local_version(self.repo), (1, 1, 0))

    def test_update_to_unknown_release_changes_nothing(self):
        code = rel.update(self.repo, yes=True, to="v9.9.9", commit="abc", out=quiet,
                          install_rules=quiet, show_status=quiet)
        self.assertEqual(code, 1)
        self.assertEqual(rel.local_version(self.repo), (1, 0, 0))

    def test_dry_run_prints_the_pinned_command(self):
        lines = []
        rel.update(self.repo, dry_run=True, out=lines.append)
        self.assertTrue(any(f"update --yes --to v1.1.0 --commit {self.sha('v1.1.0')}" in l for l in lines))

    def sha(self, tag):
        git(self.repo, "fetch", "-q", "--tags", "origin")
        return rel.git(self.repo, "rev-parse", f"{tag}^{{commit}}").stdout.strip()

    def test_update_yes_refuses_a_moved_tag(self):
        approved = self.sha("v1.1.0")
        (self.origin / "late.txt").write_text("x")
        git(self.origin, "add", "-A")
        git(self.origin, "commit", "-q", "-m", "late")
        git(self.origin, "tag", "-f", "v1.1.0")
        git(self.repo, "fetch", "-q", "--tags", "--force", "origin")
        code = rel.update(self.repo, yes=True, to="v1.1.0", commit=approved, out=quiet,
                          install_rules=quiet, show_status=quiet)
        self.assertEqual(code, 1)
        self.assertEqual(rel.local_version(self.repo), (1, 0, 0))

    def test_rules_preview_failure_is_not_offered_for_approval(self):
        lines = []
        code = rel.update(self.repo, yes=True, to="v1.1.0", commit=self.sha("v1.1.0"), out=lines.append,
                          install_rules=lambda: 1, show_status=lambda: 0)
        self.assertEqual(code, 1)
        self.assertFalse(any("rules --yes" in l for l in lines))
        self.assertTrue(any("rules --dry-run" in l for l in lines))

    def test_status_failure_makes_update_fail(self):
        code = rel.update(self.repo, inp=lambda _q: "y", out=quiet, install_rules=lambda: 0, show_status=lambda: 1)
        self.assertEqual(code, 1)

    def test_utf16_version_file_does_not_break_notify(self):
        (self.repo / "version.txt").write_text("1.0.0", encoding="utf-16")
        self.assertIsNone(rel.local_version(self.repo))
        self.assertEqual(rel.notify(self.repo, self.home, now=1e9, out=quiet), 0)

    def test_update_refuses_to_overwrite_ignored_files(self):
        (self.origin / "extra.md").write_text("from the release")
        self.commit(self.origin, "1.2.0", CHANGELOG)
        git(self.origin, "tag", "v1.2.0")
        (self.repo / ".git" / "info" / "exclude").write_text("extra.md\n")
        (self.repo / "extra.md").write_text("mine")
        lines = []
        code = rel.update(self.repo, inp=lambda _q: "y", out=lines.append, install_rules=quiet, show_status=quiet)
        self.assertEqual(code, 1)
        self.assertEqual((self.repo / "extra.md").read_text(), "mine")
        self.assertTrue(any("extra.md" in l for l in lines))

    def test_update_refuses_to_overwrite_an_ignored_file_where_a_folder_goes(self):
        (self.origin / "local").mkdir()
        (self.origin / "local" / "entry").write_text("from the release")
        self.commit(self.origin, "1.2.0", CHANGELOG)
        git(self.origin, "tag", "v1.2.0")
        (self.repo / ".git" / "info" / "exclude").write_text("local\n")
        (self.repo / "local").write_text("mine")
        code = rel.update(self.repo, inp=lambda _q: "y", out=quiet, install_rules=quiet, show_status=quiet)
        self.assertEqual(code, 1)
        self.assertEqual((self.repo / "local").read_text(), "mine")

    def test_update_on_latest_still_lists_what_is_behind(self):
        git(self.repo, "pull", "-q", "--ff-only")
        ran = []
        code = rel.update(self.repo, inp=lambda _q: "y", out=quiet, show_status=lambda: ran.append(True) or 0)
        self.assertEqual(code, 0)
        self.assertEqual(ran, [True])
        self.assertEqual(self.offers, [False])

    def test_notify_names_what_is_behind_when_current(self):
        git(self.repo, "pull", "-q", "--ff-only")
        lines = []
        rel.notify(self.repo, self.home, now=1e9, out=lines.append,
                   status=lambda _h: [rel.machine_status.Todo("rules", "w", "c", False)])
        self.assertEqual(len(lines), 1)
        self.assertIn("(rules)", lines[0])

    def test_notify_release_line_wins_over_status(self):
        lines = []
        rel.notify(self.repo, self.home, now=1e9, out=lines.append,
                   status=lambda _h: [rel.machine_status.Todo("rules", "w", "c", False)])
        self.assertEqual(len(lines), 1)
        self.assertIn("v1.1.0", lines[0])

    def test_notify_never_fails_on_status_error(self):
        git(self.repo, "pull", "-q", "--ff-only")
        def boom(_h):
            raise RuntimeError("x")
        self.assertEqual(rel.notify(self.repo, self.home, now=1e9, out=quiet, status=boom), 0)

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
        rel.run_new_rules_step(self.repo, out=quiet, run=fake_run, dry_run=True)
        self.assertEqual(calls[1][0][2:], ["rules", "--dry-run"])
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
