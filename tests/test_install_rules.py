import tempfile
import unittest
from pathlib import Path

from tools import install_rules as ir

RULES = "# Rules\n\n- one\n- two\n"
OLD_START = "<!-- machine-setup:rules:start -->"   # the marker before releases had versions
V = (1, 4, 0)


class MarkerTests(unittest.TestCase):
    def test_marker_round_trips_version_and_hash(self):
        text = ir.merge(None, RULES, V)
        block = ir.find_block(text)
        self.assertEqual(block.version, V)
        self.assertEqual(block.hash, ir.body_hash(RULES))
        self.assertEqual(text.splitlines()[0], ir.START)
        self.assertIn("v1.4.0 sha256:", text.splitlines()[1])
        self.assertEqual(ir.block_state(text, RULES, V), "current")

    def test_old_block_without_version_line(self):
        text = f"{OLD_START}\n{RULES}{ir.END}\n"
        self.assertIsNone(ir.find_block(text).version)
        self.assertEqual(ir.block_state(text, RULES, V), "unversioned")
        self.assertEqual(ir.block_state(f"{OLD_START}\n# old\n{ir.END}\n", RULES, V), "older")
        self.assertEqual(ir.block_state(ir.merge(text, RULES, V), RULES, V), "current")

    def test_old_installer_still_finds_the_new_block(self):
        # Before the version line, install looked for this exact start marker.
        text = ir.merge("notes\n", RULES, V)
        self.assertIn(OLD_START + "\n", text)

    def test_marker_quoted_mid_line_is_not_a_block(self):
        notes = f"Use `{OLD_START}` to mark it.\nmy notes\n"
        text = ir.merge(notes, RULES, V)
        self.assertTrue(text.startswith(notes))
        self.assertEqual(ir.find_block(text).body, ir.body_of(RULES))

    def test_two_blocks_are_refused(self):
        once = ir.merge(None, RULES, V)
        with self.assertRaises(ValueError):
            ir.find_block(once + once)

    def test_older_clone_leaves_newer_edited_rules_alone(self):
        text = ir.merge(None, RULES, (2, 0, 0)).replace("- two", "- two, mine")
        self.assertEqual(ir.block_state(text, RULES, V), "newer")

    def test_edit_at_an_older_release_still_gets_new_rules(self):
        text = ir.merge(None, "# old\n", (1, 3, 0)).replace("# old", "# old, mine")
        self.assertEqual(ir.block_state(text, RULES, V), "older")

    def test_older_version_reads_as_older(self):
        self.assertEqual(ir.block_state(ir.merge(None, "# old\n", (1, 3, 0)), RULES, V), "older")

    def test_same_rules_from_an_older_release_are_current(self):
        self.assertEqual(ir.block_state(ir.merge(None, RULES, (1, 3, 0)), RULES, V), "current")

    def test_newer_marker_is_left_alone(self):
        newer = ir.merge(None, "# newer rules\n", (2, 0, 0))
        self.assertEqual(ir.block_state(newer, RULES, V), "newer")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "CLAUDE.md"
            path.write_text(newer, encoding="utf-8")
            self.assertEqual(ir.install([path], rules=RULES, yes=True, out=quiet, version=V), [])
            self.assertEqual(path.read_text(encoding="utf-8"), newer)
            self.assertTrue(ir.all_current([path], RULES, V))

    def test_hand_edit_is_detected_and_asked_about(self):
        text = ir.merge(None, RULES, V).replace("- two", "- two, my way")
        self.assertEqual(ir.block_state(text, RULES, V), "edited")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "CLAUDE.md"
            path.write_text(text, encoding="utf-8")
            lines = []
            ir.install([path], rules=RULES, inp=lambda _q: "n", out=lines.append, version=V)
            self.assertTrue(any("edited by hand" in l for l in lines))
            self.assertTrue(any("my way" in l for l in lines))
            self.assertEqual(path.read_text(encoding="utf-8"), text)

    def test_crlf_block_hash_still_matches(self):
        text = ir.merge("notes\r\n", RULES, V)
        self.assertIn("\r\n", text)
        self.assertEqual(ir.block_state(text, RULES, V), "current")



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
        existing = f"before\n{OLD_START}\nold rules\n{ir.END}\nafter\n"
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



class SkillTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home = root / "home"
        self.skills = root / "skills"
        (self.skills / "demo").mkdir(parents=True)
        (self.skills / "demo" / "SKILL.md").write_text("---\nname: demo\ndescription: x\n---\nbody\n",
                                                       encoding="utf-8")
        self.claude = self.home / ".claude" / "skills" / "demo" / "SKILL.md"
        self.codex = self.home / ".agents" / "skills" / "demo" / "SKILL.md"

    def tearDown(self):
        self.tmp.cleanup()

    def install(self, **kw):
        return ir.install_skills(self.home, self.skills, out=quiet, **kw)

    def test_installs_for_claude_and_codex(self):
        self.assertEqual(set(self.install(yes=True)), {self.claude, self.codex})
        for dest in (self.claude, self.codex):
            self.assertIn("name: demo", dest.read_text(encoding="utf-8"))
        self.assertTrue(ir.skills_current(self.home, self.skills))
        self.assertEqual(self.install(yes=True), [])

    def test_dry_run_and_no_write_nothing(self):
        self.assertEqual(len(self.install(dry_run=True)), 2)
        self.assertEqual(self.install(inp=lambda _q: "n"), [])
        self.assertFalse(self.claude.exists())
        self.assertFalse(ir.skills_current(self.home, self.skills))

    def test_backs_up_a_changed_skill(self):
        self.claude.parent.mkdir(parents=True)
        self.claude.write_text("old\n", encoding="utf-8")
        self.install(yes=True)
        backups = list(self.claude.parent.glob("SKILL.md.bak-*"))
        self.assertEqual([b.read_text(encoding="utf-8") for b in backups], ["old\n"])

    def test_keeps_crlf_of_an_installed_skill(self):
        self.claude.parent.mkdir(parents=True)
        crlf = "---\r\nname: demo\r\ndescription: x\r\n---\r\nbody\r\n"
        with open(self.claude, "w", encoding="utf-8", newline="") as f:
            f.write(crlf)
        self.install(yes=True)
        self.assertEqual(list(self.claude.parent.glob("SKILL.md.bak-*")), [])
        self.assertEqual(ir.read_text(self.claude), crlf)

    def test_no_skills_in_checkout_is_not_current(self):
        empty = Path(self.tmp.name) / "none"
        self.assertFalse(ir.skills_current(self.home, empty))
        self.assertEqual(ir.install_skills(self.home, empty, yes=True, out=quiet), [])

    def test_leaves_a_skill_that_changed_while_asking(self):
        self.claude.parent.mkdir(parents=True)
        self.claude.write_text("old\n", encoding="utf-8")

        def answer(_q):
            self.claude.write_text("edited meanwhile\n", encoding="utf-8")
            return "y"
        self.install(inp=answer)
        self.assertEqual(self.claude.read_text(encoding="utf-8"), "edited meanwhile\n")

    def test_repo_skills_have_name_and_description(self):
        sources = [src for src, _ in ir.skill_targets(self.home)]
        self.assertTrue(sources)
        for src in sources:
            head = src.read_text(encoding="utf-8").split("---")[1]
            self.assertIn(f"name: {src.parent.name}\n", head)
            self.assertIn("description: ", head)

    def test_rules_point_at_each_skill(self):
        rules = ir.RULES_FILE.read_text(encoding="utf-8")
        for src in sorted(ir.SKILLS_DIR.glob("*/SKILL.md")):
            self.assertIn(f"`{src.parent.name}`", rules)


class RulesStepTests(unittest.TestCase):
    def test_rules_wait_for_the_skills(self):
        from unittest import mock
        import machine_setup as ms
        calls = []
        with mock.patch.object(ms.install_rules, "plan_id", lambda: None), \
                mock.patch.object(ms.install_rules, "install_skills", lambda **_k: calls.append("skills")), \
                mock.patch.object(ms.install_rules, "skills_current", lambda: False), \
                mock.patch.object(ms.install_rules, "install", lambda **_k: calls.append("rules")), \
                mock.patch.object(ms.releases, "record_rules_installed", lambda: calls.append("record")), \
                mock.patch("builtins.print"):
            ms.rules_step()
        self.assertEqual(calls, ["skills"])


if __name__ == "__main__":
    unittest.main()
