import tempfile
import unittest
from pathlib import Path

from tools import install_rules as ir

RULES = "# Rules\n\n- one\n- two\n"


def quiet(*_a, **_k):
    pass


class MergeTests(unittest.TestCase):
    def test_new_file_gets_markers(self):
        text = ir.merge(None, RULES)
        self.assertTrue(text.startswith(ir.START))
        self.assertIn("- two", text)
        self.assertTrue(text.rstrip("\n").endswith(ir.END))

    def test_keeps_text_outside_markers(self):
        existing = "my own notes\n\nmore\n"
        text = ir.merge(existing, RULES)
        self.assertTrue(text.startswith("my own notes\n\nmore\n"))
        self.assertIn(ir.START, text)

    def test_replaces_only_between_markers(self):
        existing = f"before\n{ir.START}\nold rules\n{ir.END}\nafter\n"
        text = ir.merge(existing, RULES)
        self.assertNotIn("old rules", text)
        self.assertTrue(text.startswith("before\n"))
        self.assertTrue(text.endswith("\nafter\n"))

    def test_idempotent(self):
        once = ir.merge("notes\n", RULES)
        self.assertEqual(once, ir.merge(once, RULES))

    def test_crlf_preserved(self):
        existing = "line one\r\nline two\r\n"
        text = ir.merge(existing, RULES)
        self.assertNotIn("\n", text.replace("\r\n", ""))
        self.assertEqual(text, ir.merge(text, RULES))

    def test_lf_preserved(self):
        text = ir.merge("line one\nline two\n", "a\r\nb\r\n")
        self.assertNotIn("\r", text)

    def test_one_marker_only_is_an_error(self):
        with self.assertRaises(ValueError):
            ir.merge(f"{ir.START}\nno end\n", RULES)


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.targets = ir.default_targets(self.home)

    def tearDown(self):
        self.tmp.cleanup()

    def test_creates_missing_files(self):
        ir.install(self.targets, RULES, yes=True, out=quiet)
        for t in self.targets:
            self.assertIn("- one", t.read_text(encoding="utf-8"))

    def test_backup_before_change_and_idempotent(self):
        claude = self.targets[0]
        claude.parent.mkdir(parents=True)
        claude.write_bytes(b"keep me\r\n")
        changed = ir.install(self.targets, RULES, yes=True, out=quiet)
        self.assertIn(claude, changed)
        backups = list(claude.parent.glob("CLAUDE.md.bak-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), b"keep me\r\n")
        data = claude.read_bytes()
        self.assertTrue(data.startswith(b"keep me\r\n"))
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))
        self.assertEqual(ir.install(self.targets, RULES, yes=True, out=quiet), [])
        self.assertEqual(len(list(claude.parent.glob("CLAUDE.md.bak-*"))), 1)

    def test_dry_run_writes_nothing(self):
        lines = []
        changed = ir.install(self.targets, RULES, dry_run=True, out=lines.append)
        self.assertEqual(len(changed), 2)
        for t in self.targets:
            self.assertFalse(t.exists())
        self.assertTrue(any(l.startswith("  +") for l in lines))

    def test_asks_before_writing_and_no_leaves_file(self):
        answers = iter(["n", "y"])
        lines = []
        changed = ir.install(self.targets, RULES, inp=lambda _q: next(answers), out=lines.append)
        self.assertFalse(self.targets[0].exists())
        self.assertTrue(self.targets[1].exists())
        self.assertEqual(changed, [self.targets[1]])
        self.assertTrue(any(l.startswith("  +") for l in lines))  # the diff came first

    def test_no_input_means_no(self):
        def eof(_q):
            raise EOFError
        self.assertEqual(ir.install(self.targets, RULES, inp=eof, out=quiet), [])
        for t in self.targets:
            self.assertFalse(t.exists())

    def test_all_current_only_after_every_file_written(self):
        self.assertFalse(ir.all_current(self.targets, RULES))
        answers = iter(["y", "n"])
        ir.install(self.targets, RULES, inp=lambda _q: next(answers), out=quiet)
        self.assertFalse(ir.all_current(self.targets, RULES))
        ir.install(self.targets, RULES, yes=True, out=quiet)
        self.assertTrue(ir.all_current(self.targets, RULES))

    def test_repo_rules_file_exists(self):
        self.assertIn("Working rules", ir.RULES_FILE.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
