"""What each system is told: the right Python command, and a guide that covers updating."""

import contextlib
import io
import os
import unittest
from pathlib import Path
from unittest import mock

import machine_setup
from tools import machine_status

REPO = Path(__file__).resolve().parent.parent


class SystemTests(unittest.TestCase):
    def test_printed_commands_use_a_python_that_exists(self):
        self.assertEqual(machine_status.PY, "python" if os.name == "nt" else "python3")

    def test_every_guide_says_how_to_update(self):
        for guide, py in (("windows", "python"), ("mac", "python3"), ("linux", "python3")):
            with self.subTest(guide):
                text = (REPO / guide / "README.md").read_text(encoding="utf-8")
                self.assertIn(f"\n{py} machine_setup.py update", text)

    def test_check_and_fix_point_linux_at_its_guide(self):
        for command in ("check", "fix"):
            out = io.StringIO()
            with self.subTest(command), contextlib.redirect_stdout(out), \
                    mock.patch.object(machine_setup.platform, "system", lambda: "Linux"):
                self.assertEqual(machine_setup.main([command]), 1)
                self.assertIn("linux/README.md", out.getvalue())


if __name__ == "__main__":
    unittest.main()
