import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import machine_setup as ms
from tools import releases, upgrades as up

BREW = json.dumps({
    "formulae": [{"name": "gh", "installed_versions": ["2.98.0", "2.99.0"], "current_version": "3.0.1", "pinned": False},
                 {"name": "jq", "installed_versions": ["1.7"], "current_version": "1.8", "pinned": True},
                 {"name": "infisical/get-cli/infisical", "installed_versions": ["0.42.0"], "current_version": "0.43.1"},
                 {"name": "wget", "installed_versions": ["1.0"], "current_version": "1.1"}],
    "casks": [{"name": "claude-code", "installed_versions": ["2.1.1"], "current_version": "2.1.9"}]})
WINGET = ("   - \r   \\ \r                    \r"
          "Navn                 ID                 Version      Tilg\u00e6ngelig Kilde\r\n"
          "------------------------------------------------------------------------\r\n"
          "GitHub CLI           GitHub.cli         2.98.0       3.0.1      winget\r\n"
          "Go Programming Lang\u2026 GoLang.Go          < 1.25.0     1.25.4     winget\r\n"
          "Something else       Some.Thing         1.0          2.0        winget\r\n"
          "OpenCode             Anomaly.OpenCode.\u2026 1.0          1.1        winget\r\n"
          "4 upgrades available.\r\n\r\n"
          "The following packages have an upgrade available, but require explicit targeting for upgrade:\r\n"
          "Name  Id       Version Available Source\r\n"
          "---------------------------------------\r\n"
          "jq    jqlang.jq 1.7    1.8       winget\r\n")


def item(id_, **os_spec):
    return {"id": id_, "name": id_, "tier": "core", "mac": os_spec, "windows": os_spec}


class ReadTests(unittest.TestCase):
    def test_brew(self):
        found = up.read_brew(BREW)
        self.assertEqual(found["brew", "gh"], ("2.99.0", "3.0.1"))
        self.assertEqual(found["brew", "infisical"], ("0.42.0", "0.43.1"))
        self.assertEqual(found["cask", "claude-code"], ("2.1.1", "2.1.9"))
        self.assertNotIn(("brew", "jq"), found)                  # pinned

    def test_winget_table_in_any_language(self):
        ids = ["GitHub.cli", "GoLang.Go", "jqlang.jq", "Anomaly.OpenCode", "Anomaly.OpenCode.Desktop"]
        found, unsure = up.read_winget(WINGET, ids)
        self.assertEqual(found, {"GitHub.cli": ("2.98.0", "3.0.1"), "GoLang.Go": ("1.25.0", "1.25.4")})
        self.assertEqual(unsure, ["Anomaly.OpenCode.Desktop"])   # cut short, so it's asked about by itself

    def test_winget_with_nothing_to_upgrade(self):
        self.assertEqual(up.read_winget("No installed package found matching input criteria.\r\n", ["GitHub.cli"]), ({}, []))

    def test_npm(self):
        text = '{"@openai/codex": {"current": "0.172.0", "wanted": "0.180.0", "latest": "0.180.0"}, "x": {"latest": "1"}}'
        self.assertEqual(up.read_npm(text), {"@openai/codex": ("0.172.0", "0.180.0")})
        self.assertEqual(up.read_npm(""), {})

    def test_npm_package(self):
        for cmd, want in (("npm.cmd install -g @openai/codex", "@openai/codex"),
                          ("npm.cmd install -g --allow-scripts=puppeteer @mermaid-js/mermaid-cli", "@mermaid-js/mermaid-cli"),
                          ("npx skills add https://x.invalid -g -y", None)):
            self.assertEqual(up.npm_package({"run": [cmd]}), want)


class RunTests(unittest.TestCase):
    def test_output_and_code(self):
        r = up.run_quiet(f'"{sys.executable}" -c "print(5); raise SystemExit(3)"')
        self.assertEqual((r.stdout.strip(), r.returncode), ("5", 3))

    def test_a_stalled_command_is_given_up_on(self):
        start = time.monotonic()
        self.assertIsNone(up.run_quiet(f'"{sys.executable}" -c "import time; time.sleep(60)"', timeout=1))
        self.assertLess(time.monotonic() - start, 30)


class StepTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.asked, self.did, self.reads = [], [], []
        self.fail = False

    def step(self, items, os_name="mac", answers=(), env=None, outputs=None, **kw):
        outputs = outputs or {"brew outdated": BREW, "winget upgrade": WINGET, "npm": "{}"}
        answers, lines = iter(answers), []

        def inp(question):
            self.asked.append(question)
            try:
                return next(answers)
            except StopIteration:
                raise EOFError from None

        def run(cmd, timeout=None):
            self.reads.append(cmd)
            return subprocess.CompletedProcess(cmd, self.exit_code, next((v for k, v in outputs.items() if cmd.startswith(k)), ""), "")
        code = up.step(items, os_name, lambda cmd: self.did.append(cmd) or int(self.fail), inp=inp, out=lines.append,
                       home=self.home, run=run, which=lambda name: name, env=env or {}, **kw)
        return code, "\n".join(lines)

    exit_code = 0

    ITEMS = [item("gh", brew="gh"), item("infisical", brew="infisical/get-cli/infisical"), item("jq", brew="jq")]

    def test_each_is_asked_on_its_own_and_only_a_yes_runs(self):
        code, _ = self.step(self.ITEMS, answers=["y", "n"])
        self.assertEqual(code, 0)
        self.assertEqual(self.did, ["brew upgrade gh"])
        self.assertEqual(len(self.asked), 2)
        self.assertIn("new major version", self.asked[0])
        self.assertNotIn("new major version", self.asked[1])

    def test_a_no_holds_until_the_next_version(self):
        self.step(self.ITEMS, answers=["y", "n"])
        _, text = self.step(self.ITEMS[1:])
        self.assertIn("you said no to that version: infisical", text)
        self.assertEqual(len(self.asked), 2)
        self.step(self.ITEMS[1:], answers=["n"], outputs={"brew outdated": BREW.replace("0.43.1", "0.44.0")})
        self.assertEqual(len(self.asked), 3)
        self.step(self.ITEMS[1:], answers=["y"], everything=True)
        self.assertEqual(releases.load_state(self.home), {"declined_upgrades": {}})

    def test_input_running_out_is_not_a_no(self):
        self.step(self.ITEMS)
        self.assertEqual(self.did, [])
        self.assertEqual(releases.load_state(self.home), {})

    def test_dry_run_and_list_change_nothing(self):
        for kw in ({"dry_run": True}, {"list_only": True}):
            _, text = self.step(self.ITEMS, **kw)
            self.assertIn("brew upgrade gh", text)
            self.assertEqual("Claude:" in text, "list_only" in kw)
        self.assertEqual((self.asked, self.did), ([], []))
        self.assertEqual(self.reads.count("brew update --quiet"), 1)        # not in the dry run

    def test_the_tool_this_session_runs_in_is_handed_over(self):
        items = [item("claude-code", cask="claude-code")]
        _, text = self.step(items, env={"CLAUDECODE": "1"}, answers=["y"])
        self.assertIn("brew upgrade --cask claude-code", text)
        self.assertEqual((self.asked, self.did), ([], []))
        self.step(items, answers=["y"])
        self.assertEqual(self.did, ["brew upgrade --cask claude-code"])
        self.assertTrue(up.in_use({"id": "codex-cli"}, {"CODEX_THREAD_ID": "x"}))
        self.assertFalse(up.in_use({"id": "codex-cli"}, {"CODEX_HOME": "x"}))
        self.assertTrue(up.in_use({"id": "git"}, {"MSYSTEM": "MINGW64"}))

    def test_windows(self):
        items = [item("gh", winget="GitHub.cli"), item("opencode-desktop", winget="Anomaly.OpenCode.Desktop"),
                 item("codex-cli", run=["npm.cmd install -g @openai/codex"])]
        one = ("Name     Id                       Version Available Source\r\n"
               "---------------------------------------------------------\r\n"
               "OpenCode Anomaly.OpenCode.Desktop 1.0     1.1       winget\r\n")
        npm = '{"@openai/codex": {"current": "0.172.0", "latest": "0.180.0"}}'
        self.step(items, "windows", answers="yyy", outputs={"winget upgrade": WINGET, "winget list": one, "npm.cmd": npm})
        self.assertEqual([c.split(" --exact")[0] for c in self.did],
                         ["winget upgrade --id GitHub.cli", "winget upgrade --id Anomaly.OpenCode.Desktop",
                          "npm.cmd install -g @openai/codex"])
        self.assertEqual([c for c in self.reads if c.startswith("winget upgrade") and "--id" in c], [])

    def test_linux_uses_homebrew_and_npm(self):
        both = {"id": "mermaid-cli", "name": "mermaid-cli", "mac": {"brew": "mermaid-cli"},
                "windows": {"run": ["npm.cmd install -g --allow-scripts=puppeteer @mermaid-js/mermaid-cli"]}}
        items = [{**item("gh", brew="gh"), "windows": {"winget": "GitHub.cli"}}, both,
                 {"id": "tmux", "name": "tmux", "mac": {"status": "n/a"}, "windows": {"status": "n/a"}}]
        npm = '{"@mermaid-js/mermaid-cli": {"current": "11.0.0", "latest": "11.2.0"}}'
        self.step(items, "linux", answers="yy", outputs={"brew outdated": BREW, "npm": npm})
        self.assertEqual(self.did, ["brew upgrade gh", "npm install -g @mermaid-js/mermaid-cli"])

    def test_windows_npm_seen_from_wsl_is_left_alone(self):
        found = up.outdated({"codex-cli": {"run": ["npm install -g @openai/codex"]}}, "linux",
                            run=lambda cmd: self.fail(cmd), which=lambda n: "/mnt/c/npm" if n == "npm" else None)
        self.assertEqual(found, {})

    def test_the_copy_that_runs_is_the_one_upgraded(self):
        """Claude Code from both npm and winget: only the one first on PATH matters."""
        with tempfile.TemporaryDirectory() as tmp:
            shim = Path(tmp, "claude.cmd")
            shim.write_text('"%dp0%\\node_modules\\@anthropic-ai\\claude-code\\bin\\claude.exe" %*\n')
            link = Path(tmp, "lib", "node_modules", "@openai", "codex", "bin", "codex.js")
            corepack = Path(tmp, "lib", "node_modules", "corepack", "dist", "pnpm.js")
            brew = Path(tmp, "Cellar", "mermaid-cli", "1", "lib", "node_modules", "@mermaid-js", "mermaid-cli", "cli.js")
            exe = Path(tmp, "claude.exe")
            for path, want in ((shim, "@anthropic-ai/claude-code"), (link, "@openai/codex"), (corepack, None),
                               (brew, None), (exe, None)):
                self.assertEqual(up.npm_copy(str(path)), want)
            both = {"winget": "Anthropic.ClaudeCode", "detect_cmd": ["claude"]}
            for first, want in ((shim, {"run": ["npm.cmd install -g @anthropic-ai/claude-code"]}), (exe, both)):
                self.assertEqual(up.in_path_spec(both, "windows", lambda n, first=first: str(first)), want)

    def test_a_second_copy_that_still_runs_is_reported(self):
        gh = item("gh", winget="GitHub.cli", detect_cmd=["gh"])
        for says, warned in (("gh version 2.98.0 (2026-11-01)", True), ("gh version 3.0.1 (2026-12-01)", False), ("", False)):
            code, text = self.step([gh], "windows", answers=["y"], outputs={"winget upgrade": WINGET, '"gh" --version': says})
            self.assertEqual(code, 0)
            self.assertEqual("still runs 2.98.0, from gh" in text, warned)

    def test_versions_are_compared_by_the_parts_both_have(self):
        for says, latest, old in (("psql (PostgreSQL) 17.12", "17.12-4", False), ("git version 2.56.1.windows.2", "2.56.1.2", False),
                                  ("1.4.5", "1.5.0", True), ("2.9.0", "2.10.0", True), ("no number", "1.2", False)):
            got = up.still_old(item("x", detect_cmd=["x"]), "mac", latest, which=lambda n: n,
                               run=lambda cmd, timeout, says=says: subprocess.CompletedProcess(cmd, 0, says, ""))
            self.assertEqual(bool(got), old, says)

    def test_apps_that_update_themselves_are_left_alone(self):
        _, text = self.step([{**self.ITEMS[0], "self_updates": True}])
        self.assertIn("No upgrades to offer", text)

    def test_unreadable_output_is_said_and_skipped(self):
        code, text = self.step(self.ITEMS, outputs={"brew outdated": "Error: nope"})
        self.assertEqual(code, 0)
        self.assertIn("Couldn't read what Homebrew says", text)

    def test_a_failed_look_is_not_taken_for_nothing_to_upgrade(self):
        gh, codex = item("gh", winget="GitHub.cli"), item("codex-cli", run=["npm.cmd install -g @openai/codex"])
        self.exit_code = 0x8A15000F
        _, text = self.step([gh], "windows", outputs={"winget": "Failed when opening source(s)"})
        self.assertIn("Couldn't read what winget says", text)
        self.exit_code = 0x8A150014 - 2 ** 32            # nothing found, as a signed number
        _, text = self.step([gh], "windows", outputs={"winget": "No installed package found."})
        self.assertNotIn("Couldn't read", text)
        self.exit_code = 1                               # npm's code when something is outdated, and when it fails
        _, text = self.step([codex], "windows", outputs={"npm": '{"error": {"code": "ENOTFOUND"}}'})
        self.assertIn("Couldn't read what npm says", text)

    def test_a_failed_upgrade_is_reported(self):
        self.fail = True
        code, text = self.step(self.ITEMS[:1], answers=["y"])
        self.assertEqual(code, 1)
        self.assertIn("gh wasn't upgraded", text)


class WiringTests(unittest.TestCase):
    def test_offer_also_offers_upgrades(self):
        for flag, offers, everything in (("--offer", 1, False), ("--upgrades", 0, True)):
            with mock.patch.object(ms, "current_os", lambda: "mac"), \
                    mock.patch.object(ms, "offer_step", return_value=0) as offer, \
                    mock.patch.object(ms.upgrades, "step", return_value=0) as step, mock.patch("builtins.print"):
                self.assertEqual(ms.main(["update", flag, "--list"]), 0)
            self.assertEqual(offer.call_count, offers)
            self.assertEqual(step.call_args.kwargs["everything"], everything)
            self.assertTrue(step.call_args.kwargs["list_only"])

    def test_linux_gets_upgrades_but_no_new_tools(self):
        with mock.patch.object(ms.platform, "system", lambda: "Linux"), mock.patch.object(ms, "offer_step") as offer, \
                mock.patch.object(ms.upgrades, "step", return_value=0) as step, mock.patch("builtins.print"):
            self.assertEqual(ms.main(["update", "--offer"]), 0)
        offer.assert_not_called()
        self.assertEqual(step.call_args.args[1], "linux")

    def test_every_catalog_command_names_one_tool(self):
        for it in ms.load_catalog():
            for os_name in ("mac", "windows"):
                spec = it[os_name]
                for source in ({"brew", "cask", "winget"} & spec.keys()) | ({"run"} if up.npm_package(spec) else set()):
                    self.assertRegex(up.upgrade_command(spec, source), r"^(brew upgrade (--cask )?\S+|winget upgrade --id \S+ .*"
                                                               r"|npm(\.cmd)? install -g .*\S)$")


if __name__ == "__main__":
    unittest.main()
