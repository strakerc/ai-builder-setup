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


if __name__ == "__main__":
    unittest.main()
