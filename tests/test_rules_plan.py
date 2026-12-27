"""`rules --yes` writes only the change a `rules --dry-run` showed."""

import re
import unittest
from unittest import mock

from tests.home_case import HomeCase
from tools import install_rules, machine_status


class PlanTests(HomeCase):
    def setUp(self):
        super().setUp()
        self.claude = self.home / ".claude" / "CLAUDE.md"
        self.codex = self.home / ".codex" / "AGENTS.md"
        self.skill = self.home / ".claude" / "skills" / "ship-pr" / "SKILL.md"

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)

    def preview(self):
        """The id a dry run shows, in the command it ends with."""
        code, text = self.main("rules", "--dry-run")
        self.assertEqual(code, 0)
        m = re.search(r"(\S+) machine_setup\.py rules --yes --plan ([0-9a-f]{12})$", text.splitlines()[-1])
        self.assertTrue(m, text.splitlines()[-1])
        self.assertEqual(m[1], machine_status.PY)
        return m[2]

    def assertRefused(self, *argv):
        before = {p: (self.root / p).read_bytes() for p in self.files()}
        code, text = self.main("rules", "--yes", *argv)
        self.assertEqual(code, 1)
        self.assertIn("rules --dry-run", text)
        self.assertIn("Nothing was", text)
        self.assertEqual({p: (self.root / p).read_bytes() for p in self.files()}, before)

    def old_block(self, body="# Old rules"):
        return install_rules.build_block(body, "\n", (1, 0, 0))

    def test_the_approved_change_is_written(self):
        plan = self.preview()
        self.assertEqual(self.files(), [])
        self.assertEqual(self.preview(), plan)          # the same change has the same id
        self.assertEqual(self.main("rules", "--yes", "--plan", plan)[0], 0)
        self.assertTrue(install_rules.all_current() and install_rules.skills_current())

    def test_a_missing_or_wrong_id_is_refused(self):
        self.write(self.claude, "mine\n")
        self.assertRefused()
        self.assertRefused("--plan", "0123456789ab")

    def test_an_edit_inside_the_block_is_refused(self):
        self.write(self.claude, f"mine\n\n{self.old_block()}\n")
        plan = self.preview()
        self.write(self.claude, f"mine\n\n{self.old_block().replace('# Old rules', '# Old rules, my edit')}\n")
        self.assertRefused("--plan", plan)
        self.assertIn("my edit", self.claude.read_text(encoding="utf-8"))

    def test_an_edit_outside_the_block_is_kept(self):
        self.write(self.claude, f"mine\n\n{self.old_block()}\n")
        plan = self.preview()
        # CRLF in the person's own text changes the file's line endings, but not the change they saw.
        self.write(self.claude, f"mine, edited\r\n\r\n{self.old_block()}\nand more\n")
        self.write(self.codex, "new file\n")
        self.assertEqual(self.main("rules", "--yes", "--plan", plan)[0], 0)
        text = self.claude.read_text(encoding="utf-8")
        self.assertIn("mine, edited", text)
        self.assertIn("and more", text)
        self.assertNotIn("# Old rules", text)
        self.assertTrue(self.codex.read_text(encoding="utf-8").startswith("new file\n"))

    def test_a_file_with_a_lone_marker_is_named_and_nothing_is_written(self):
        self.write(self.claude, f"mine\n{install_rules.START}\n")
        before = self.files()
        for argv in (("--dry-run",), ("--yes",), ()):
            code, text = self.main("rules", *argv)
            self.assertEqual(code, 1)
            self.assertIn(str(self.claude), text)
        self.assertEqual(self.files(), before)

    def test_a_block_added_since_is_refused(self):
        self.write(self.claude, "mine\n")
        plan = self.preview()
        self.write(self.claude, f"mine\n\n{self.old_block()}\n")
        self.assertRefused("--plan", plan)

    def test_a_changed_skill_is_refused(self):
        plan = self.preview()
        self.write(self.skill, "my own\n")
        self.assertRefused("--plan", plan)
        plan = self.preview()
        self.write(self.skill, "my own, edited\n")
        self.assertRefused("--plan", plan)

    def test_a_changed_checkout_is_refused(self):
        plan = self.preview()
        rules = self.root / "rules.md"
        rules.write_text("# Newer rules\n", encoding="utf-8")
        with mock.patch.object(install_rules, "RULES_FILE", rules):
            self.assertRefused("--plan", plan)

    def test_another_folder_is_refused(self):
        plan = self.preview()
        self.set(CLAUDE_CONFIG_DIR=self.root / "elsewhere")
        self.assertRefused("--plan", plan)

    def test_nothing_to_do_needs_no_id(self):
        self.main("rules")
        before = self.files()
        for argv in ((), ("--plan", "0123456789ab")):
            code, text = self.main("rules", "--yes", *argv)
            self.assertEqual(code, 0)
            self.assertIn("already up to date", text)
        self.assertNotIn("--plan", self.main("rules", "--dry-run")[1])
        self.assertEqual(self.files(), before)

    def test_asking_needs_no_id(self):
        self.assertEqual(self.main("rules", answer="n")[0], 0)
        self.assertEqual(self.files(), [])
        self.assertEqual(self.main("rules", answer="y")[0], 0)
        self.assertTrue(self.claude.is_file())

    def test_a_checkout_without_skills_offers_no_id(self):
        # The step leaves the rules alone then, so there's no change to approve.
        with mock.patch.object(install_rules, "skill_targets", lambda *_a: []):
            code, text = self.main("rules", "--dry-run")
            self.assertEqual(code, 0)
            self.assertNotIn("--plan", text)
            self.assertEqual(self.main("rules", "--yes")[0], 0)
        self.assertEqual(self.files(), [])

    def test_yes_says_when_the_approved_change_did_not_land(self):
        plan = self.preview()
        with mock.patch.object(install_rules, "write_text", lambda *_a: False):
            self.assertEqual(self.main("rules", "--yes", "--plan", plan)[0], 1)


if __name__ == "__main__":
    unittest.main()
