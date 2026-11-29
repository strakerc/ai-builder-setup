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
                     "opencode-desktop", "orca", "cursor", "coderabbit", "1password", "1password-cli",
                     "bitwarden", "bitwarden-cli", "infisical-cli"):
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


class ChoiceTests(unittest.TestCase):
    def setUp(self):
        self.items = ms.load_catalog()

    def test_docker_is_optional(self):
        docker = next(it for it in self.items if it["id"] == "docker")
        self.assertEqual(docker["tier"], "optional")

    def test_zed_is_a_coding_tool(self):
        zed = next(it for it in self.items if it["id"] == "zed")
        self.assertEqual(zed["tier"], "coding-tool")

    def test_choices_valid(self):
        self.assertEqual(ms.validate_choices(ms.load_choices(), self.items), [])
        self.assertEqual(ms.load_choices()["secrets"]["default"], "bitwarden")

    def test_pick_one_default_none_and_retry(self):
        choices = ms.load_choices()
        group = [it for it in self.items if it["tier"] == "secrets"]
        quiet = lambda *_: None
        def run(*answers):
            it = iter(answers)
            return ms.pick_one(choices["secrets"], group, {}, inp=lambda _p: next(it), out=quiet)
        self.assertEqual(run(""), "bitwarden")
        self.assertIsNone(run("none"))
        self.assertIsNone(run("4"))
        self.assertEqual(run("9", "2"), "1password")
        self.assertEqual(run("infisical"), "infisical")

    def test_every_choice_has_none(self):
        tools = [{"id": "a", "name": "A"}]
        self.assertEqual(ms.pick_tools(tools, {}, inp=lambda _p: "none", out=lambda *_: None), [])
        self.assertFalse(ms.ask_yes_no("?", inp=lambda _p: "skip", out=lambda *_: None))


if __name__ == "__main__":
    unittest.main()
