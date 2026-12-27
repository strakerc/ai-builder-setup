import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import machine_setup
from tests.home_case import HomeCase
from tools import agent_folders as af
from tools import claude_permissions, install_rules, leftovers, machine_status, releases, session_hook


class FolderTests(HomeCase):
    # ------------------------------------------------------------ which folder

    def test_defaults(self):
        self.assertEqual(af.claude_dir(), self.home / ".claude")
        self.assertEqual(af.codex_dir(), self.home / ".codex")

    def test_variables_are_followed(self):
        (self.root / "codex").mkdir()
        self.set(CLAUDE_CONFIG_DIR=self.root / "not there yet", CODEX_HOME=self.root / "codex")
        self.assertEqual(af.claude_dir(), self.root / "not there yet")
        self.assertEqual(af.codex_dir(), self.root / "codex")

    def test_a_home_passed_in_ignores_the_variables(self):
        self.set(CLAUDE_CONFIG_DIR="", CODEX_HOME="relative")
        self.assertEqual(af.claude_dir(self.home), self.home / ".claude")
        self.assertEqual(af.codex_dir(self.home), self.home / ".codex")

    def test_empty_means_the_default_only_to_codex(self):
        self.set(CLAUDE_CONFIG_DIR="", CODEX_HOME="")
        self.assertEqual(af.codex_dir(), self.home / ".codex")
        with self.assertRaisesRegex(af.FolderError, "CLAUDE_CONFIG_DIR"):
            af.claude_dir()

    def test_relative_paths_are_refused(self):
        for value in ("settings", "./settings", "~/settings", "~"):
            self.set(CLAUDE_CONFIG_DIR=value, CODEX_HOME=value)
            with self.subTest(value):
                with self.assertRaisesRegex(af.FolderError, "CLAUDE_CONFIG_DIR"):
                    af.claude_dir()
                with self.assertRaisesRegex(af.FolderError, "CODEX_HOME"):
                    af.codex_dir()

    def test_codex_folder_must_exist(self):
        (self.root / "file").write_text("x", encoding="utf-8")
        for name in ("missing", "file"):
            self.set(CODEX_HOME=self.root / name)
            with self.subTest(name), self.assertRaisesRegex(af.FolderError, "CODEX_HOME"):
                af.codex_dir()

    def test_claude_folder_cannot_be_a_file(self):
        (self.root / "file").write_text("x", encoding="utf-8")
        self.set(CLAUDE_CONFIG_DIR=self.root / "file")
        with self.assertRaisesRegex(af.FolderError, "CLAUDE_CONFIG_DIR"):
            af.claude_dir()

    # ------------------------------------------------------------ the steps

    def both(self):
        claude, codex = self.root / "claude", self.root / "codex"
        codex.mkdir()
        self.set(CLAUDE_CONFIG_DIR=claude, CODEX_HOME=codex)
        return claude, codex

    def test_rules_go_where_the_variables_say(self):
        claude, codex = self.both()
        code, text = self.main("rules")
        self.assertEqual(code, 0)
        self.assertNotIn("reached through a link", text)
        self.assertTrue((claude / "CLAUDE.md").is_file())
        self.assertTrue((codex / "AGENTS.md").is_file())
        self.assertTrue((claude / "skills" / "ship-pr" / "SKILL.md").is_file())
        self.assertTrue((self.home / ".agents" / "skills" / "ship-pr" / "SKILL.md").is_file())
        self.assertFalse((self.home / ".claude").exists())
        self.assertFalse((self.home / ".codex").exists())
        self.assertEqual(machine_status.todos(), [])
        self.assertTrue(machine_setup.Probe("mac").skill("ship-pr"))

    def test_settings_steps_go_where_the_variables_say(self):
        claude, codex = self.both()
        for step in ("permissions", "hook", "merge-hook"):
            self.assertEqual(self.main(step)[0], 0)
        self.assertEqual(claude_permissions.default_path(), claude / "settings.json")
        self.assertEqual(session_hook.codex_path(), codex / "hooks.json")
        self.assertTrue((claude / "settings.json").is_file())
        self.assertTrue((codex / "hooks.json").is_file())
        self.assertFalse((self.home / ".claude").exists())
        self.assertFalse((self.home / ".codex").exists())

    def test_leftovers_are_looked_for_where_the_variables_say(self):
        _claude, codex = self.both()
        (codex / "AGENTS.md").write_text(install_rules.build_block("# Working rules", "\n", (1, 0, 0)), encoding="utf-8")
        (codex / "AGENTS.override.md").write_text("mine", encoding="utf-8")
        self.assertIn(str(codex / "AGENTS.override.md"), leftovers.find()[0])

    BAD = (("CLAUDE_CONFIG_DIR", ""), ("CLAUDE_CONFIG_DIR", "~/x"), ("CODEX_HOME", "x"),
           ("CODEX_HOME", str(Path(tempfile.gettempdir()).resolve() / "no such codex folder")))

    def test_nothing_is_written_when_a_folder_cannot_be_known(self):
        for name, value in self.BAD:
            for step in (["rules"], ["rules", "--yes"], ["rules", "--dry-run"], ["permissions"], ["hook"], ["merge-hook"]):
                if name == "CODEX_HOME" and step[0] in ("permissions", "merge-hook"):
                    continue                    # these write only Claude Code's settings
                with self.subTest(f"{name}={value} {step}"), mock.patch.dict(os.environ, {name: value}):
                    code, text = self.main(*step)
                    self.assertEqual(code, 1)
                    self.assertEqual(len(text.splitlines()), 1, text)
                    self.assertIn(name, text)
                    self.assertEqual(self.files(), [])

    def test_reports_do_not_crash(self):
        for name, value in self.BAD:
            with self.subTest(f"{name}={value}"), mock.patch.dict(os.environ, {name: value}):
                code, text = self.main("update", "--status")
                self.assertEqual(code, 1)
                self.assertIn(name, text)
                self.assertEqual(self.main("--dry-run", "update", "--notify")[0], 0)
                self.assertIsInstance(leftovers.find(), list)
                self.assertFalse(machine_setup.Probe("mac").skill("ship-pr"))
                with mock.patch.object(machine_setup, "current_os", lambda: "mac"), \
                        mock.patch.object(machine_setup, "report"), mock.patch.object(releases, "fetch_tags"):
                    code, text = self.main("check")
                self.assertEqual(code, 0)
                self.assertIn(name, text)

    # ------------------------------------------------------------ links

    def link(self, link, target):
        try:
            os.symlink(target, link, target_is_directory=True)
        except OSError as e:                    # Windows without the right to make links
            self.skipTest(f"can't make a link here: {e}")

    def test_link_note_when_the_claude_folder_is_elsewhere(self):
        claude, _codex = self.both()
        (claude / "skills").mkdir(parents=True)
        (self.root / "shared").mkdir()
        self.link(claude / "skills" / "ship-pr", self.root / "shared")
        _code, text = self.main("rules", "--dry-run")
        notes = [ln for ln in text.splitlines() if "reached through a link" in ln]
        self.assertEqual(len(notes), 1)
        self.assertIn(str((self.root / "shared").resolve() / "SKILL.md"), notes[0])

    def test_link_note_when_the_claude_folder_is_a_link(self):
        (self.root / "real").mkdir()
        self.link(self.root / "claude", self.root / "real")
        self.set(CLAUDE_CONFIG_DIR=self.root / "claude")
        _code, text = self.main("rules", "--dry-run")
        self.assertIn(f"lands in {(self.root / 'real').resolve()}", text)


if __name__ == "__main__":
    unittest.main()
