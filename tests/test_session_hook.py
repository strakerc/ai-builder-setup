import json
import shutil
import tempfile
import unittest
from pathlib import Path

from tools import session_hook as sh

CMD = '"/usr/bin/python3" "/x/machine_setup.py" update --notify'


def quiet(*_a, **_k):
    pass


class MergeTests(unittest.TestCase):
    def test_adds_startup_hook_and_keeps_others(self):
        settings = {"model": "x", "hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "echo hi"}]}]}}
        new, changed = sh.merge(settings, CMD)
        self.assertTrue(changed)
        groups = new["hooks"]["SessionStart"]
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[1]["matcher"], "startup")
        self.assertEqual(groups[1]["hooks"][0]["command"], CMD)
        self.assertEqual(new["model"], "x")

    def test_idempotent_and_replaces_old_path(self):
        once, _ = sh.merge({}, CMD)
        self.assertEqual(sh.merge(once, CMD), (once, False))
        other = CMD.replace("/x/", "/y/")
        moved, changed = sh.merge(once, other)
        self.assertTrue(changed)
        self.assertEqual(len(moved["hooks"]["SessionStart"]), 1)
        self.assertEqual(moved["hooks"]["SessionStart"][0]["hooks"][0]["command"], other)

    def test_entry_without_a_shell_replaces_the_shell_one(self):
        old, _ = sh.merge({}, CMD)
        entry = sh.claude_entry("/py dir/python3", repo=Path("/x"))
        new, changed = sh.merge(old, entry)
        self.assertTrue(changed)
        self.assertEqual(new["hooks"]["SessionStart"], [{"matcher": "startup", "hooks": [entry]}])
        self.assertEqual(entry["args"], ["-I", str(Path("/x/machine_setup.py")), "update", "--notify"])
        self.assertEqual(sh.merge(new, entry), (new, False))

    def test_second_copy_is_removed_and_neighbours_kept(self):
        other = {"type": "command", "command": "echo hi"}
        ours = {"type": "command", "command": CMD.replace("/x/", "/old/"), "timeout": 30}
        settings = {"hooks": {"SessionStart": [{"hooks": [other, ours]}, {"matcher": "startup", "hooks": [ours]}]}}
        new, changed = sh.merge(settings, CMD)
        self.assertTrue(changed)
        self.assertEqual(new["hooks"]["SessionStart"],
                         [{"hooks": [other, {"type": "command", "command": CMD, "timeout": 30}]}])
        self.assertEqual(sh.merge(new, CMD), (new, False))

    def test_command_uses_forward_slashes(self):
        cmd = sh.hook_command("C:\\Python313\\python.exe", repo=Path("C:/Users/me/Code/setup"), windows=True)
        self.assertNotIn("\\", cmd)
        self.assertTrue(cmd.endswith("update --notify"))

    def test_command_keeps_shell_characters_literal(self):
        import shlex
        import subprocess
        odd = Path("/tmp/$(echo EXPANDED) `x` dir")
        cmd = sh.hook_command("/opt/py $HOME/python3", repo=odd, windows=False)
        self.assertEqual(shlex.split(cmd)[:2], ["/opt/py $HOME/python3", (odd / "machine_setup.py").as_posix()])
        # Run it through a real POSIX shell: sh on PATH, or Git for Windows' own.
        sh_exe = shutil.which("sh") or next((p for p in (r"C:\Program Files\Git\bin\sh.exe",)
                                             if Path(p).is_file()), None)
        if sh_exe is None:
            return                      # no POSIX shell here; shlex.split above covers the quoting
        out = subprocess.run([sh_exe, "-c", "printf '%s\\n' " + cmd.rsplit(" update", 1)[0]],
                             capture_output=True, text=True).stdout
        self.assertNotIn("EXPANDED\n", out.replace("$(echo EXPANDED)", ""))
        self.assertIn("$(echo EXPANDED)", out)


class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / ".claude" / "settings.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_asks_and_no_writes_nothing(self):
        sh.apply(self.path, inp=lambda _q: "n", out=quiet, command=CMD)
        self.assertFalse(self.path.exists())

    def test_yes_writes(self):
        sh.apply(self.path, inp=lambda _q: "y", out=quiet, command=CMD)
        data = json.loads(self.path.read_text())
        self.assertEqual(data["hooks"]["SessionStart"][0]["hooks"][0]["command"], CMD)

    def test_dry_run_writes_nothing(self):
        sh.apply(self.path, dry_run=True, out=quiet, command=CMD)
        self.assertFalse(self.path.exists())


class CodexTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.path = self.home / ".codex" / "hooks.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_skips_without_codex(self):
        self.assertFalse(sh.apply_codex(self.path, yes=True, out=quiet, command=CMD))
        self.assertFalse(self.path.exists())

    def test_yes_writes_hook_with_windows_command(self):
        self.path.parent.mkdir()
        msgs = []
        self.assertTrue(sh.apply_codex(self.path, yes=True, out=msgs.append, command=CMD, command_windows="& 'p' 's'"))
        entry = json.loads(self.path.read_text())["hooks"]["SessionStart"][0]
        self.assertEqual(entry["matcher"], "startup")
        self.assertEqual(entry["hooks"][0]["command"], CMD)
        self.assertEqual(entry["hooks"][0]["commandWindows"], "& 'p' 's'")
        self.assertTrue(any("/hooks" in m for m in msgs))
        # Running again changes nothing.
        self.assertFalse(sh.apply_codex(self.path, yes=True, out=quiet, command=CMD, command_windows="& 'p' 's'"))

    def test_keeps_other_codex_hooks(self):
        self.path.parent.mkdir()
        self.path.write_text(json.dumps({"description": "mine", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "x"}]}]}}))
        sh.apply_codex(self.path, yes=True, out=quiet, command=CMD)
        data = json.loads(self.path.read_text())
        self.assertEqual(data["description"], "mine")
        self.assertIn("Stop", data["hooks"])
        self.assertIn("SessionStart", data["hooks"])

    def test_dry_run_and_no_write_nothing(self):
        self.path.parent.mkdir()
        sh.apply_codex(self.path, dry_run=True, out=quiet, command=CMD)
        sh.apply_codex(self.path, inp=lambda _q: "n", out=quiet, command=CMD)
        self.assertFalse(self.path.exists())

    def test_windows_command_uses_call_operator_and_literal_quotes(self):
        cmd = sh.codex_windows_command("C:\\Py\\python.exe", repo=Path("C:/Users/o'neil/$x setup"))
        self.assertTrue(cmd.startswith("& 'C:/Py/python.exe' "))
        self.assertIn("'C:/Users/o''neil/$x setup/machine_setup.py'", cmd)
        self.assertTrue(cmd.endswith(" update --notify"))

    def test_codex_home_env_wins(self):
        import os
        from unittest import mock
        (self.home / "ch").mkdir()
        with mock.patch.dict(os.environ, {"CODEX_HOME": str(self.home / "ch")}):
            self.assertEqual(sh.codex_path(), self.home / "ch" / "hooks.json")


if __name__ == "__main__":
    unittest.main()
