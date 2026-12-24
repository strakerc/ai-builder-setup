import json
import tempfile
import unittest
from pathlib import Path

from tools import install_rules as ir
from tools import leftovers, releases


class LeftoverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, path, data):
        path = self.home / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path

    def plugin(self, enabled=True, listed=None):
        root = self.home / "cache" / "p"
        self.write("cache/p/skills/tdd/SKILL.md", "x")
        self.write("cache/p/skills/deep/old/SKILL.md", "x")
        self.write("cache/p/.claude-plugin/plugin.json", {"skills": listed or []})
        self.write(".claude/plugins/installed_plugins.json", {"plugins": {"p@m": [{"installPath": str(root)}]}})
        self.write(".claude/settings.json", {"enabledPlugins": {"p@m": enabled}})

    def test_nothing_on_a_fresh_machine_or_after_the_rules_step(self):
        self.assertEqual(leftovers.find(self.home), [])
        ir.install_skills(home=self.home, yes=True, out=lambda *_a: None)
        ir.install(ir.default_targets(self.home), yes=True, out=lambda *_a: None)
        self.assertEqual(leftovers.find(self.home), [])

    def test_skill_the_plugin_also_has(self):
        self.plugin()
        self.write(".claude/skills/tdd/SKILL.md", "x")
        self.write(".claude/skills/old/SKILL.md", "x")     # in the plugin's repo, but not one of its skills
        self.write(".claude/skills/mine/SKILL.md", "x")
        found = leftovers.find(self.home)
        self.assertEqual(len(found), 1)
        self.assertIn("the tdd skill twice", found[0])

    def test_skill_the_plugin_lists_by_path(self):
        self.plugin(listed=["./skills/deep/old"])
        self.write(".claude/skills/old/SKILL.md", "x")
        self.assertIn("the old skill twice", leftovers.find(self.home)[0])

    def test_disabled_plugin_does_not_count(self):
        self.plugin(enabled=False)
        self.write(".claude/skills/tdd/SKILL.md", "x")
        self.assertEqual(leftovers.find(self.home), [])

    def test_second_copy_of_the_rules(self):
        block = ir.build_block("# Working rules\n\nBe nice.", "\n", (1, 0, 0))
        self.write(".claude/CLAUDE.md", f"# Mine\n\n{block}\n")
        self.assertEqual(leftovers.find(self.home), [])
        self.write(".claude/CLAUDE.md", f"# Working rules\n\nOld.\n\n{block}\n")
        self.assertIn("second copy", leftovers.find(self.home)[0])

    def test_codex_override_hides_the_rules(self):
        self.write(".codex/AGENTS.md", ir.build_block("# Working rules", "\n", (1, 0, 0)))
        self.write(".codex/AGENTS.override.md", "")
        self.assertEqual(leftovers.find(self.home), [])
        self.write(".codex/AGENTS.override.md", "mine")
        self.assertIn("AGENTS.override.md", leftovers.find(self.home)[0])

    def test_hook_that_runs_a_missing_file(self):
        here = self.write("Code/ai-builder-setup/tools/here.py", "").as_posix()
        gone = (self.home / "Code/windows-ai-builder-setup/setup.py").as_posix()
        hooks = [{"type": "command", "command": f"python '{gone}' --notify"},
                 {"type": "command", "command": "python", "args": [gone]},
                 {"type": "command", "command": f"python '{here}'"},
                 {"type": "command", "command": f"python {here} --unquoted"},
                 {"type": "command", "command": "python $HOME/ai-builder-setup/x.py"},
                 {"type": "command", "command": "python /elsewhere/gone.py"},
                 {"type": "command", "command": f"bash -c 'python {here}'"},
                 {"type": "command", "command": f"python '{gone.replace('setup.py', 'machine_setup.py')}' update --notify"}]
        self.write(".claude/settings.json", {"hooks": {"SessionStart": [{"hooks": hooks}]}})
        found = leftovers.find(self.home)
        self.assertEqual(len(found), 2)
        self.assertIn(gone, found[0])

    def test_windows_paths_with_backslashes_count(self):
        gone = "C:\\Users\\me\\ai-builder-setup\\tools\\x.py"
        self.write(".claude/settings.json",
                   {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "py", "args": [gone]}]}]}})
        self.assertIn(gone, leftovers.find(self.home)[0])

    def test_damaged_files_are_skipped(self):
        self.write(".claude/settings.json", "{")
        self.write(".claude/plugins/installed_plugins.json", "[]")
        self.write(".codex/hooks.json", {"hooks": {"Stop": ["x", {"hooks": "y"}]}})
        self.assertEqual(leftovers.find(self.home), [])

    def test_status_lists_them(self):
        self.write(".codex/AGENTS.md", ir.build_block("# Working rules", "\n", (1, 0, 0)))
        self.write(".codex/AGENTS.override.md", "mine")
        lines = []
        releases.status(home=self.home, out=lines.append)
        self.assertIn("Left behind by an earlier setup (nothing was changed):", lines)


if __name__ == "__main__":
    unittest.main()
