import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools import hook_entry as he
from tools import merge_hook as mh
from tools import releases
from tools import session_hook as sh


def quiet(*_a, **_k):
    pass


def claude_that(starts_args):
    """A stand-in for running claude: starts the settings' hook, with or without its args."""
    def run(cmd, **_k):
        settings = json.loads(Path(cmd[cmd.index("--settings") + 1]).read_text(encoding="utf-8"))
        hook = settings["hooks"]["SessionStart"][0]["hooks"][0]
        subprocess.run([hook["command"], *(hook["args"] if starts_args else [])], input=b"{}",
                       capture_output=True, timeout=30)
    return run


class WorksTests(unittest.TestCase):
    def test_true_when_the_hook_ran(self):
        self.assertEqual(he.works(claude="claude", run=claude_that(True)), (True, ""))

    def test_false_when_args_are_dropped(self):
        ok, why = he.works(claude="claude", run=claude_that(False))
        self.assertFalse(ok)
        self.assertIn("didn't run", why)

    def test_false_without_claude_or_when_it_hangs(self):
        with mock.patch("tools.hook_entry.shutil.which", return_value=None):
            self.assertFalse(he.works()[0])

        def hang(*_a, **_k):
            raise subprocess.TimeoutExpired("claude", 60)
        self.assertFalse(he.works(claude="claude", run=hang)[0])


class ChooseTests(unittest.TestCase):
    def test_falls_back_to_the_shell_command_and_says_why(self):
        said = []
        self.assertEqual(he.choose({"a": 1}, "cmd", said.append, check=lambda: (False, "it broke")), "cmd")
        self.assertIn("it broke", said[0])
        self.assertEqual(he.choose({"a": 1}, "cmd", quiet, check=lambda: (True, "")), {"a": 1})

    def test_apply_writes_the_form_that_works_and_remembers(self):
        for ok in (True, False):
            with self.subTest(ok), tempfile.TemporaryDirectory() as tmp, \
                    mock.patch("tools.hook_entry.works", return_value=(ok, "" if ok else "no")), \
                    mock.patch("pathlib.Path.home", return_value=Path(tmp)):
                path = Path(tmp) / "settings.json"
                self.assertTrue(sh.apply(path, yes=True, out=quiet))
                hook = json.loads(path.read_text())["hooks"]["SessionStart"][0]["hooks"][0]
                self.assertEqual("args" in hook, ok)
                state = Path(tmp) / ".ai-builder-setup" / "state.json"
                self.assertEqual(state.exists() and json.loads(state.read_text())["shell_hooks"], not ok)


    def test_shell_hook_from_before_is_remembered_when_it_has_to_stay(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch("tools.hook_entry.works", return_value=(False, "no")), \
                mock.patch("pathlib.Path.home", return_value=Path(tmp)):
            for step in (sh, mh):
                path = Path(tmp) / f"{step.__name__}.json"
                path.write_text(json.dumps(step.merge({}, step.hook_command())[0]), encoding="utf-8")
                releases.save_state({})
                self.assertFalse(step.apply(path, yes=True, out=quiet))
                self.assertTrue(releases.load_state()["shell_hooks"])


class RunsTests(unittest.TestCase):
    def test_same_script_and_args(self):
        script = Path("/x/machine_setup.py")
        hook = he.exec_entry(script, ["update"], 30, "/other/python3.13")
        self.assertTrue(he.runs(hook, script, ["update"]))
        self.assertFalse(he.runs(hook, Path("/y/machine_setup.py"), ["update"]))
        self.assertFalse(he.runs(hook, script, []))
        self.assertFalse(he.runs({**hook, "command": "echo"}, script, ["update"]))


if __name__ == "__main__":
    unittest.main()
