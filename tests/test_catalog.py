import unittest

import machine_setup as ms


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = ms.load_catalog()

    def test_no_problems(self):
        self.assertEqual(ms.validate_catalog(self.items), [])

    def test_every_os_has_detect_and_install_or_na(self):
        for it in self.items:
            for os_name in ("mac", "windows"):
                spec = it[os_name]
                with self.subTest(item=it["id"], os=os_name):
                    if spec.get("status") == "n/a":
                        continue
                    self.assertTrue(any(k.startswith("detect_") for k in spec))
                    if it["tier"] != "check":
                        self.assertTrue(ms.install_commands(spec, os_name) or spec.get("manual"))

    def test_validator_catches_gaps(self):
        bad = [{"id": "x", "name": "X", "tier": "core", "mac": {"brew": "x"}, "windows": {"winget": "X.X"}}]
        problems = ms.validate_catalog(bad)
        self.assertTrue(any("no detect_" in p for p in problems))
        bad2 = [{"id": "y", "name": "Y", "tier": "core", "mac": {"status": "n/a"}}]
        self.assertTrue(any("no [windows]" in p for p in ms.validate_catalog(bad2)))

    def test_required_items_present(self):
        ids = {it["id"] for it in self.items}
        for want in ("git", "gh", "gh-stack", "jq", "mise", "direnv", "go", "ffmpeg", "mermaid-cli",
                     "dbmate", "postgres-client", "tmux", "node", "bun", "python", "firefox", "docker",
                     "vscode", "zed", "terminal", "find-skills", "mattpocock-skills", "impeccable",
                     "claude-desktop", "claude-code", "codex-desktop", "codex-cli", "opencode-cli",
                     "opencode-desktop", "orca", "cursor", "coderabbit", "1password", "1password-cli"):
            self.assertIn(want, ids)

    def test_orca_brings_its_skills(self):
        orca = next(it for it in self.items if it["id"] == "orca")
        for os_name in ("mac", "windows"):
            self.assertEqual(orca[os_name]["sub_skills"], ["computer-use", "orchestration"])
            self.assertEqual(len(orca[os_name]["after"]), 2)
        self.assertEqual(orca["mac"]["cask"], "stablyai/orca/orca")

    def test_version_compare(self):
        self.assertTrue(ms.version_ok((2, 56, 1), "2.38"))
        self.assertFalse(ms.version_ok((2, 37, 9), "2.38"))
        self.assertTrue(ms.version_ok((3, 12), "3.12"))
        self.assertFalse(ms.version_ok(None, "3.12"))
        self.assertEqual(ms.parse_version("git version 2.56.1.windows.1"), (2, 56, 1))


class PickListTests(unittest.TestCase):
    def test_pick_by_number_with_retry(self):
        tools = [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}, {"id": "c", "name": "C"}]
        answers = iter(["nope", "9", "1, 3"])
        picked = ms.pick_tools(tools, {}, inp=lambda _p: next(answers), out=lambda *_: None)
        self.assertEqual([t["id"] for t in picked], ["a", "c"])

    def test_yes_no_retries(self):
        answers = iter(["maybe", "Y"])
        self.assertTrue(ms.ask_yes_no("?", inp=lambda _p: next(answers), out=lambda *_: None))


if __name__ == "__main__":
    unittest.main()
