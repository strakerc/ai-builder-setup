import json
import tempfile
import unittest
from pathlib import Path

from tools import claude_permissions as cp
from tools import install_rules as ir
from tools import machine_status as ms
from tools import merge_hook as mh
from tools import session_hook as sh

PY = "/opt/py/bin/python3"


def quiet(*_a, **_k):
    pass


class StatusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.settings_path = cp.default_path(self.home)

    def tearDown(self):
        self.tmp.cleanup()

    def write_json(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def install_rules(self, rules=None):
        targets = ir.default_targets(self.home)
        ir.install_skills(home=self.home, yes=True, out=quiet)
        ir.install(targets, rules=rules, yes=True, out=quiet)

    def names(self):
        return [t.name for t in ms.todos(self.home)]

    # ------------------------------------------------------------ nothing set up

    def test_fresh_machine_has_nothing_to_do(self):
        self.assertEqual(ms.todos(self.home), [])

    # ------------------------------------------------------------ rules

    def test_current_rules_are_fine(self):
        self.install_rules()
        self.assertEqual(self.names(), [])

    def test_old_rules_are_listed_for_claude_to_run(self):
        self.install_rules(rules="# Old rules\n")
        todos = ms.todos(self.home)
        self.assertEqual([t.name for t in todos], ["rules"])
        self.assertFalse(todos[0].person)
        self.assertIn("machine_setup.py rules", todos[0].command)

    def test_old_skill_is_listed(self):
        self.install_rules()
        skill = next(self.home.glob(".claude/skills/*/SKILL.md"))
        skill.write_text("old\n", encoding="utf-8")
        self.assertEqual(self.names(), ["rules"])

    # ------------------------------------------------------------ session-start hook

    def claude_hook(self, python=PY):
        settings, _ = sh.merge({}, sh.hook_command(python=python))
        self.write_json(self.settings_path, settings)

    def test_claude_hook_current_without_codex(self):
        self.claude_hook()
        self.assertEqual(self.names(), [])

    def test_claude_hook_from_another_python_is_not_out_of_date(self):
        self.claude_hook(python="/elsewhere/python3")
        self.assertEqual(self.names(), [])

    def test_codex_missing_its_hook_is_listed_with_trust_step(self):
        self.claude_hook()
        (self.home / ".codex").mkdir()
        todos = ms.todos(self.home)
        self.assertEqual([t.name for t in todos], ["hook"])
        self.assertTrue(todos[0].person)
        self.assertIn("Codex", todos[0].what)
        self.assertIn("/hooks", todos[0].after)
        self.assertIn("Codex CLI", todos[0].after)

    def test_codex_hook_current(self):
        self.claude_hook()
        codex, _ = sh.merge({}, sh.hook_command(python=PY),
                            {"commandWindows": sh.codex_windows_command(python=PY)})
        self.write_json(self.home / ".codex" / "hooks.json", codex)
        self.assertEqual(self.names(), [])

    def test_claude_hook_from_old_checkout_is_listed(self):
        settings, _ = sh.merge({}, f"'{PY}' '/old/place/machine_setup.py' update --notify")
        self.write_json(self.settings_path, settings)
        todos = ms.todos(self.home)
        self.assertEqual([t.name for t in todos], ["hook"])
        self.assertEqual(todos[0].after, "")

    def test_hook_with_backslashes_or_other_case_is_current(self):
        script = (ms.REPO / "machine_setup.py").as_posix()
        command = f'"C:\\Python313\\python.exe" "{script.replace("/", chr(92))}" update --notify'
        self.assertTrue(ms._runs(command, ms.REPO / "machine_setup.py"))
        self.assertFalse(ms._runs(command.replace("machine_setup", "other"), ms.REPO / "machine_setup.py"))

    def test_codex_hook_alone_is_checked(self):
        codex, _ = sh.merge({}, f"'{PY}' '/old/machine_setup.py' update --notify",
                            {"commandWindows": "& 'py' '/old/machine_setup.py' update --notify"})
        self.write_json(self.home / ".codex" / "hooks.json", codex)
        todos = ms.todos(self.home)
        self.assertEqual([t.name for t in todos], ["hook"])
        self.assertIn("Codex", todos[0].what)
        self.assertNotIn("Claude Code", todos[0].what)

    def test_codex_hook_missing_windows_command_is_listed(self):
        self.claude_hook()
        codex, _ = sh.merge({}, sh.hook_command(python=PY))
        self.write_json(self.home / ".codex" / "hooks.json", codex)
        self.assertEqual(self.names(), ["hook"])

    # ------------------------------------------------------------ merge hook

    def test_merge_hook_current(self):
        settings, _ = mh.merge({}, mh.hook_command(python=PY))
        self.write_json(self.settings_path, settings)
        self.assertEqual(self.names(), [])

    def test_merge_hook_with_other_hooks_after_it_is_current(self):
        settings, _ = mh.merge({}, mh.hook_command(python=PY))
        settings["hooks"]["PreToolUse"].append({"matcher": "Edit", "hooks": [{"type": "command", "command": "x"}]})
        self.write_json(self.settings_path, settings)
        self.assertEqual(self.names(), [])

    def test_old_merge_hook_is_listed(self):
        settings, _ = mh.merge({}, f"'{PY}' '/old/tools/merge_hook.py' {mh.OWNER_MARK}")
        self.write_json(self.settings_path, settings)
        self.assertEqual(self.names(), ["merge-hook"])

    # ------------------------------------------------------------ permissions

    def test_permissions_never_added_are_not_listed(self):
        self.write_json(self.settings_path, {"permissions": {"allow": ["Bash(ls)"]}})
        self.assertEqual(self.names(), [])

    def test_all_permissions_are_fine(self):
        settings, _ = cp.merge({})
        self.write_json(self.settings_path, settings)
        self.assertEqual(self.names(), [])

    def test_missing_new_permissions_are_listed(self):
        settings, _ = cp.merge({})
        settings["permissions"]["allow"].pop()
        self.write_json(self.settings_path, settings)
        todos = ms.todos(self.home)
        self.assertEqual([t.name for t in todos], ["permissions"])
        self.assertTrue(todos[0].person)

    def test_one_hand_added_permission_is_not_the_bundle(self):
        self.write_json(self.settings_path, {"permissions": {"allow": [cp.wanted_rules()["allow"][0]]}})
        self.assertEqual(self.names(), [])

    def test_damaged_rules_file_does_not_hide_other_findings(self):
        path = ir.default_targets(self.home)[1]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{ir.START}\nno end marker\n", encoding="utf-8")
        settings, _ = mh.merge({}, f"'{PY}' '/old/tools/merge_hook.py' {mh.OWNER_MARK}")
        self.write_json(self.settings_path, settings)
        self.assertIn("merge-hook", self.names())

    def test_installed_skills_alone_count_as_set_up(self):
        ir.install_skills(home=self.home, yes=True, out=quiet)
        skill = next(self.home.glob(".claude/skills/*/SKILL.md"))
        skill.write_text("old\n", encoding="utf-8")
        self.assertEqual(self.names(), ["rules"])

    def test_broken_settings_file_is_skipped(self):
        self.settings_path.parent.mkdir(parents=True)
        self.settings_path.write_text("{not json", encoding="utf-8")
        self.assertEqual(ms.todos(self.home), [])

    # ------------------------------------------------------------ output

    def test_report_says_who_runs_each_step(self):
        self.claude_hook()
        (self.home / ".codex").mkdir()
        self.install_rules(rules="# Old rules\n")
        lines = []
        ms.report(ms.todos(self.home), Path("/repo"), lines.append)
        text = "\n".join(lines)
        self.assertIn("Claude can run this after your yes", text)
        self.assertIn("you run this in your own terminal", text)
        self.assertIn("--dry-run", text)

    def test_report_when_nothing_to_do(self):
        lines = []
        ms.report([], Path("/repo"), lines.append)
        self.assertEqual(len(lines), 1)
        self.assertIn("[ok]", lines[0])

    def test_one_line_names_each_step(self):
        line = ms.one_line([ms.Todo("rules", "w", "c", False), ms.Todo("hook", "w", "c", True)], Path("/repo"))
        self.assertIn("rules, hook", line)
        self.assertIn("machine_setup.py update --status", line)
        self.assertNotIn("\n", line)


if __name__ == "__main__":
    unittest.main()
