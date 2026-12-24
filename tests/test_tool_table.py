import tomllib
import unittest

from tools import tool_table as tt

CATALOG = tomllib.loads((tt.REPO / "catalog.toml").read_text(encoding="utf-8"))


class ToolTableTests(unittest.TestCase):
    def test_readme_table_is_current(self):
        readme = (tt.REPO / "README.md").read_text(encoding="utf-8")
        self.assertEqual(readme, tt.updated(readme, CATALOG), "run: python tools/tool_table.py")

    def test_every_step_is_a_real_command(self):
        runner = (tt.REPO / "machine_setup.py").read_text(encoding="utf-8")
        for step in CATALOG["step"]:
            self.assertIn(f'sub.add_parser("{step["command"]}"', runner)

    def test_plugins_are_claude_only(self):
        rows = {name: (claude, codex) for name, claude, codex in tt.rows(CATALOG)}
        self.assertEqual(rows["Impeccable (Claude Code plugin)"], ("Yes", "No"))
        self.assertEqual(rows["find-skills (shared agent skill)"], ("Yes", "Yes"))


if __name__ == "__main__":
    unittest.main()
