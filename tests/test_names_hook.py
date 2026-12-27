import json
import subprocess
import sys
import unittest
from pathlib import Path

from tests.home_case import HomeCase
from tools import hook_entry, leftovers, machine_status, names_hook


class NamesHookTests(HomeCase):
    def load(self, path):
        return json.loads((self.home / path).read_text(encoding="utf-8"))

    def hooks(self, path):
        return [h for g in self.load(path)["hooks"]["UserPromptSubmit"] for h in g["hooks"]]

    def test_added_for_both_agents_once(self):
        (self.home / ".codex").mkdir()
        code, text = self.main("names-hook")
        self.assertEqual(code, 0)
        self.assertIn(names_hook.REMINDER, text)
        self.assertIn(f"(on Windows: {names_hook.codex_windows_command()})", text)
        self.main("names-hook")
        claude, codex = self.hooks(".claude/settings.json"), self.hooks(".codex/hooks.json")
        self.assertEqual((len(claude), len(codex)), (1, 1))
        self.assertIn("commandWindows", codex[0])
        self.assertEqual(machine_status.todos(), [])
        self.assertEqual(leftovers.find(), [])

    def test_no_codex_no_codex_file(self):
        self.main("names-hook")
        self.assertFalse((self.home / ".codex").exists())

    def test_a_no_or_a_dry_run_writes_nothing(self):
        self.main("names-hook", answer="n")
        self.main("names-hook", "--dry-run")
        self.assertEqual(self.files(), [])

    def test_other_hooks_stay(self):
        path = self.home / ".claude" / "settings.json"
        path.parent.mkdir()
        path.write_text(json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "mine"}]}]}}),
                        encoding="utf-8")
        self.main("names-hook")
        self.assertEqual(self.hooks(".claude/settings.json")[0]["command"], "mine")
        self.assertEqual(len(self.hooks(".claude/settings.json")), 2)

    def test_a_hook_from_another_copy_is_listed_and_replaced(self):
        (self.home / ".codex").mkdir()
        other = Path("/another/copy")
        (self.home / ".codex" / "hooks.json").write_text(json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [
            {"type": "command", "command": names_hook.hook_command(repo=other),
             "commandWindows": names_hook.codex_windows_command(repo=other)}]}]}}), encoding="utf-8")
        self.assertEqual([t.name for t in machine_status.todos()], ["names-hook"])
        self.main("names-hook")
        self.assertEqual(machine_status.todos(), [])
        self.assertEqual(len(self.hooks(".codex/hooks.json")), 1)

    def test_claude_hook_prints_the_reminder_and_never_blocks(self):
        entry = names_hook.claude_entry()
        r = subprocess.run([entry["command"], *entry["args"]], capture_output=True, text=True, input="{}")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, names_hook.REMINDER))
        gone = names_hook.claude_entry(repo=self.root)          # the script isn't there: exit 2 would block the message
        r = subprocess.run([gone["command"], *gone["args"]], capture_output=True, text=True, input="{}")
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_shell_forms_print_the_reminder_and_never_block(self):
        if sys.platform == "win32":
            shell, make = ["powershell", "-NoProfile", "-Command"], names_hook.codex_windows_command
        else:
            shell, make = ["/bin/sh", "-c"], names_hook.hook_command
        for repo, want in ((names_hook.REPO, names_hook.REMINDER), (self.root / "it's gone", "")):
            r = subprocess.run([*shell, make(repo=repo)], capture_output=True, text=True, input="{}")
            self.assertEqual((r.returncode, r.stdout.strip()), (0, want))

    def test_refused_inside_claude_code(self):
        self.set(CLAUDECODE="1")
        self.assertEqual(self.main("names-hook", "--yes")[0], 2)
        self.assertEqual(self.files(), [])
        self.assertTrue(hook_entry.show(names_hook.claude_entry()))


if __name__ == "__main__":
    unittest.main()
