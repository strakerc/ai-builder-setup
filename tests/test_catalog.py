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
                     "bitwarden", "bitwarden-cli", "infisical-cli", "atuin"):
            self.assertIn(want, ids)

    def test_orca_brings_its_skills(self):
        orca = next(it for it in self.items if it["id"] == "orca")
        for os_name in ("mac", "windows"):
            self.assertEqual(orca[os_name]["sub_skills"], ["orca-computer-use", "orchestration"])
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



class ShellHistoryTests(unittest.TestCase):
    def setUp(self):
        self.items = ms.load_catalog()
        self.choices = ms.load_choices()
        self.group = [it for it in self.items if it["tier"] == "shell-history"]

    def pick(self, *answers):
        it = iter(answers)
        return ms.pick_one(self.choices["shell-history"], self.group, {},
                           inp=lambda _p: next(it), out=lambda *_: None)

    def test_step_and_menu(self):
        self.assertEqual(ms.STEPS["history"], "shell-history")
        ch = self.choices["shell-history"]
        self.assertEqual([o["id"] for o in ch["option"]], ["builtin", "atuin"])
        self.assertEqual(ch["default"], "builtin")
        self.assertTrue(ch["none"].startswith("None"))

    def test_pick_one_default_none_and_retry(self):
        self.assertEqual(self.pick(""), "builtin")
        self.assertEqual(self.pick("2"), "atuin")
        self.assertIsNone(self.pick("3"))
        self.assertIsNone(self.pick("none"))
        self.assertEqual(self.pick("7", "atuin"), "atuin")

    def test_menu_lines(self):
        lines = []
        it = iter([""])
        ms.pick_one(self.choices["shell-history"], self.group, {}, inp=lambda _p: next(it),
                    out=lines.append)
        text = "\n".join(lines)
        self.assertIn("Shell history", text)
        self.assertIn("Installs: nothing", text)
        self.assertIn("Installs: Atuin", text)
        self.assertIn("3. None: leave shell history as it is", text)

    def test_atuin_hooks_shells_with_sync_off(self):
        atuin = next(it for it in self.items if it["id"] == "atuin")
        self.assertEqual(atuin["mac"]["brew"], "atuin")
        self.assertEqual(atuin["windows"]["winget"], "Atuinsh.Atuin")
        for os_name, shell in (("mac", "zsh"), ("windows", "powershell")):
            spec = atuin[os_name]
            self.assertTrue(spec["rerun_after"])
            self.assertEqual(len(spec["after"]), 2)
            self.assertIn(f"atuin setup --only --shell-history --shells {shell} --sync off", spec["after"][0])
            # Then guard the init line atuin wrote, so the profile is quiet without atuin.
            self.assertIn("tools/guard_shell_inits.py", spec["after"][1])
        self.assertIn("GetEnvironmentVariable('Path','User')", atuin["windows"]["after"][0])

    def test_atuin_windows_keeps_daemon_off(self):
        # With the daemon on, every PowerShell command stalls until Ctrl+C on Windows.
        atuin = next(it for it in self.items if it["id"] == "atuin")
        self.assertIn("--no-daemon", atuin["windows"]["after"][0])

    def test_builtin_tips_cover_psreadline_and_zsh(self):
        opt = next(o for o in self.choices["shell-history"]["option"] if o["id"] == "builtin")
        self.assertIn("PSReadLine", opt["tips_windows"])
        self.assertIn("SAVEHIST", opt["tips_mac"])

    def test_validator_catches_bad_installs_nothing(self):
        bad = {k: dict(v) for k, v in self.choices.items()}
        sh = dict(bad["shell-history"])
        sh["option"] = [dict(o) for o in sh["option"]]
        sh["option"][1]["installs_nothing"] = True
        sh.pop("none")
        bad["shell-history"] = sh
        problems = ms.validate_choices(bad, self.items)
        self.assertTrue(any("missing none" in p for p in problems))
        self.assertTrue(any("'atuin' says installs_nothing but has items" in p for p in problems))

    def run_fix(self, answer: str) -> list[str]:
        lines = []
        args = type("A", (), {"dry_run": True, "step": "history"})()
        ms.fix(self.group, "windows", args, inp=lambda _p: answer, out=lines.append,
               choices=self.choices)
        return lines

    def test_fix_builtin_prints_tips_installs_nothing(self):
        text = "\n".join(self.run_fix("1"))
        self.assertIn("PSReadLine", text)
        self.assertNotIn("Would run", text)

    def test_fix_atuin_dry_run(self):
        text = "\n".join(self.run_fix("2"))
        self.assertIn("Would run", text)
        self.assertIn("--shells powershell --sync off", text)

    def test_fix_none(self):
        text = "\n".join(self.run_fix("none"))
        self.assertIn("fix --step history", text)
        self.assertNotIn("Would run", text)


class UninstallMatchTests(unittest.TestCase):
    def test_exact_or_versioned_name(self):
        import machine_setup as ms
        self.assertTrue(ms.uninstall_match("OpenCode", {"OpenCode 2.5.1"}))
        self.assertTrue(ms.uninstall_match("Zed", {"Zed"}))
        self.assertFalse(ms.uninstall_match("OpenCode", {"OpenCode Helper"}))
        self.assertFalse(ms.uninstall_match("Claude", {"Claude Code CLI"}))


if __name__ == "__main__":
    unittest.main()
