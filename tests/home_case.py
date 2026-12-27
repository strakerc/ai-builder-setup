"""A test case with a temp home folder, for running whole steps through machine_setup.main."""

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import machine_setup
from tools import hook_entry


class HomeCase(unittest.TestCase):
    """A temp home folder, with the variables a test sets and no others."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        env = {k: v for k, v in os.environ.items()
               if k not in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "CLAUDECODE")}
        patch = mock.patch.dict(os.environ, {**env, "HOME": str(self.home), "USERPROFILE": str(self.home)}, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def set(self, **variables):
        os.environ.update({k: str(v) for k, v in variables.items()})

    def main(self, *argv, answer="y"):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch("sys.stdin", io.StringIO(f"{answer}\n" * 20)), \
                mock.patch.object(hook_entry, "works", lambda: (True, "")):
            code = machine_setup.main(list(argv))
        return code, out.getvalue()

    def files(self):
        return sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file())
