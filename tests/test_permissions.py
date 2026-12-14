import json
import tempfile
import unittest
from pathlib import Path

from tools import claude_permissions as cp


def quiet(*_a, **_k):
    pass


class MergeTests(unittest.TestCase):
    def test_keeps_other_settings(self):
        settings = {"model": "x", "permissions": {"allow": ["Bash(ls *)"], "deny": ["Bash(rm *)"]}}
        new, _ = cp.merge(settings)
        self.assertEqual(new["model"], "x")
        self.assertIn("Bash(ls *)", new["permissions"]["allow"])
        self.assertIn("Bash(rm *)", new["permissions"]["deny"])
        self.assertEqual(settings["permissions"]["allow"], ["Bash(ls *)"], "input must not be modified")

    def test_no_duplicates(self):
        settings = {"permissions": {"allow": ["Bash(git push *)"]}}
        new, added = cp.merge(settings)
        self.assertEqual(new["permissions"]["allow"].count("Bash(git push *)"), 1)
        self.assertNotIn("Bash(git push *)", added.get("allow", []))
        again, added2 = cp.merge(new)
        self.assertEqual(again, new)
        self.assertEqual(added2, {})

    def test_ask_rules_for_force_push_both_tools(self):
        new, _ = cp.merge({})
        ask = new["permissions"]["ask"]
        for tool in ("Bash", "PowerShell"):
            for pattern in ("git push --force*", "git push -f*", "git push --force-with-lease*",
                            "git push * --force*"):
                self.assertIn(f"{tool}({pattern})", ask)

    def test_ask_rules_for_destructive_git_both_tools(self):
        new, _ = cp.merge({})
        ask = new["permissions"]["ask"]
        for tool in ("Bash", "PowerShell"):
            for pattern in ("git reset --hard*", "git clean *", "git branch -D*", "git stash drop*",
                            "git stash clear*", "git checkout .", "git checkout -- *", "git restore *",
                            "gh repo delete*", "git branch * --force*", "git branch * -f *",
                            "git checkout * -- *"):
                self.assertIn(f"{tool}({pattern})", ask)
        # Asked, never denied: the person can still say yes.
        self.assertFalse(any("reset --hard" in r for r in new["permissions"]["deny"]))

    def test_runner_rules_and_self_permission_deny(self):
        new, _ = cp.merge({})
        allow, deny = new["permissions"]["allow"], new["permissions"]["deny"]
        for tool in ("Bash", "PowerShell"):
            self.assertIn(f"{tool}(python machine_setup.py *)", allow)
            self.assertIn(f"{tool}(python3 machine_setup.py *)", allow)
            self.assertIn(f"{tool}(python machine_setup.py permissions*)", deny)

    def test_bad_shapes_raise(self):
        with self.assertRaises(ValueError):
            cp.merge({"permissions": []})
        with self.assertRaises(ValueError):
            cp.merge({"permissions": {"allow": "x"}})


class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / ".claude" / "settings.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_creates_file_then_noop(self):
        cp.apply(self.path, out=quiet)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertIn("ask", data["permissions"])
        self.assertEqual(cp.apply(self.path, out=quiet), {})
        self.assertEqual(list(self.path.parent.glob("settings.json.bak-*")), [])

    def test_backup_and_dry_run(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text('{"agentPushNotifEnabled": true}', encoding="utf-8")
        cp.apply(self.path, dry_run=True, out=quiet)
        self.assertEqual(self.path.read_text(encoding="utf-8"), '{"agentPushNotifEnabled": true}')
        cp.apply(self.path, out=quiet)
        self.assertEqual(len(list(self.path.parent.glob("settings.json.bak-*"))), 1)
        self.assertTrue(json.loads(self.path.read_text(encoding="utf-8"))["agentPushNotifEnabled"])

    def test_invalid_json_left_alone(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(ValueError):
            cp.apply(self.path, out=quiet)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{not json")


class GuardTests(unittest.TestCase):
    """The runner must not write permissions when started from inside Claude Code."""

    def test_refuses_inside_claude_code(self):
        import os
        from unittest import mock
        import machine_setup as ms
        with mock.patch.dict(os.environ, {"CLAUDECODE": "1"}), \
                mock.patch.object(ms.claude_permissions, "apply") as fake_apply, \
                mock.patch("builtins.print"):
            self.assertEqual(ms.main(["permissions"]), 2)
            fake_apply.assert_not_called()
            self.assertEqual(ms.main(["--dry-run", "permissions"]), 0)
            fake_apply.assert_called_once_with(dry_run=True)


if __name__ == "__main__":
    unittest.main()
