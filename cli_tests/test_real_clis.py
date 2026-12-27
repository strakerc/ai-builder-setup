"""Runs the real Claude Code and Codex against what this setup installs.

The unit tests check what the steps write. These check that the tools read it:
the steps run as a person would run them, into a throwaway home folder, then
each tool starts there and a stand-in model (stand_in_model.py) records what it
was told. So there's no sign-in and no usage, and nothing here judges how a real
model behaves; evals/ does that.

Needs the `claude` and `codex` commands on PATH, and fails without them:
    python -m unittest discover -s cli_tests -t .
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cli_tests.stand_in_model import StandInModel, texts, tool_results
from tools import merge_hook, names_hook

REPO = Path(__file__).resolve().parent.parent
RULES = (REPO / "shared" / "rules.md").read_text(encoding="utf-8").strip()
SKILL = (REPO / "shared" / "skills" / "ship-pr" / "SKILL.md").read_text(encoding="utf-8")
SKILL_DESCRIPTION = re.search(r"^description: (.+)$", SKILL, re.M)[1].strip("\"'")
SKILL_BODY = SKILL.split("\n---\n", 1)[1].strip()
NOTICE = "this machine is behind its checkout (permissions)"
TIMEOUT = 300
# On Windows, Codex asks Windows for the home folder, so it can't be given another
# one. GitHub's runners are thrown away after the job, so there the real one is used.
REAL_HOME = os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true"
# The only variables passed on, so a sign-in or a setting of the person's own can't take part.
KEEP = {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PROGRAMFILES", "PROGRAMFILES(X86)",
        "PROGRAMDATA", "PROGRAMW6432", "PSMODULEPATH", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "OS",
        "SHELL", "LANG", "LC_ALL", "TMPDIR", "TEMP", "TMP"}


def run(cmd: list[str], cwd: Path, env: dict) -> str:
    """What the command printed. Fails with its output if it fails or takes too long."""
    # Files, not pipes: on Windows a child that outlives a timeout would hold pipes open and hang this.
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            code = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                  timeout=TIMEOUT).returncode
        except subprocess.TimeoutExpired:
            code = f"no answer after {TIMEOUT} seconds"
        printed = []
        for f in (out, err):
            f.seek(0)
            printed.append(f.read().decode("utf-8", "replace").replace("\r\n", "\n"))
    if code != 0:
        raise AssertionError(f"{' '.join(cmd)} failed ({code}):\n{printed[0][-3000:]}\n{printed[1][-3000:]}")
    return printed[0]


class RealCLIs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.claude, cls.codex = shutil.which("claude"), shutil.which("codex")
        if not (cls.claude and cls.codex):
            raise AssertionError("These tests need the claude and codex commands on PATH.")
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(tmp.cleanup)
        # Spaces, because a person's home folder often has one.
        root = Path(tmp.name).resolve() / "a person"
        cls.checkout, cls.project = root / "ai builder setup", root / "project"
        cls.home = Path.home() if REAL_HOME else root / "home"
        for d in (cls.home / ".codex", cls.project):
            d.mkdir(parents=True, exist_ok=True)
        # A copy with no .git, so the update check has no release to look for and says the same every time.
        shutil.copytree(REPO, cls.checkout, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        cls.env = {k: v for k, v in os.environ.items() if k.upper() in KEEP}
        cls.env |= {"HOME": str(cls.home), "USERPROFILE": str(cls.home),
                    "APPDATA": str(cls.home / "AppData" / "Roaming"), "LOCALAPPDATA": str(cls.home / "AppData" / "Local"),
                    "GH_CONFIG_DIR": str(root / "no-gh-sign-in"), "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}
        # With this environment, because a git hook sets GIT_DIR, which would point this at the real repo.
        subprocess.run(["git", "init", "-q"], cwd=cls.project, env=cls.env, check=True)

        preview = cls.setup("rules", "--dry-run")
        cls.setup("rules", "--yes", "--plan", re.search(r"--plan (\w+)", preview)[1])
        cls.setup("permissions")
        cls.setup("hook", "--yes")
        cls.setup("merge-hook", "--yes")
        cls.setup("names-hook", "--yes")
        # Take one permission rule out, so the update check has something to say.
        cls.settings_file = cls.home / ".claude" / "settings.json"
        cls.settings = json.loads(cls.settings_file.read_text(encoding="utf-8"))
        changed = json.loads(json.dumps(cls.settings))
        changed["permissions"]["allow"].remove("Bash(winget install *)")
        cls.settings_file.write_text(json.dumps(changed), encoding="utf-8")

    @classmethod
    def setup(cls, *args: str) -> str:
        return run([sys.executable, str(cls.checkout / "machine_setup.py"), *args], cls.checkout, cls.env)

    def setUp(self):
        # The update check speaks once a week; forget that it has.
        (self.home / ".ai-builder-setup" / "state.json").unlink(missing_ok=True)

    def run_tool(self, cmd: list[str], env: dict | None = None) -> str:
        return run(cmd, self.project, {**self.env, **(env or {})})

    def run_claude(self, *calls: tuple[str, dict]) -> list[dict]:
        """The requests Claude Code made while the stand-in model made these tool calls."""
        with StandInModel(calls) as model:
            out = self.run_tool(
                [self.claude, "-p", "Hello.", "--allowedTools", "Bash,Skill", "--output-format", "json"],
                {"ANTHROPIC_BASE_URL": model.url, "ANTHROPIC_API_KEY": "not-a-key",
                 "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"})
        self.assertEqual(model.calls, [], f"Claude Code stopped before making every call:\n{out[-3000:]}")
        return model.requests

    def run_codex(self) -> str:
        """Everything Codex told the stand-in model."""
        with StandInModel() as model:
            (self.home / ".codex" / "config.toml").write_text(
                'model = "stand-in"\nmodel_provider = "stand_in"\n\n[model_providers.stand_in]\nname = "Stand-in"\n'
                f'base_url = "{model.url}/v1"\nwire_api = "responses"\n', encoding="utf-8")
            # A person trusts the hook once with /hooks, which has no command-line form.
            out = self.run_tool([self.codex, "exec", "--dangerously-bypass-hook-trust", "-s", "read-only", "Hello."])
        self.assertTrue(model.requests, f"Codex never asked the model anything:\n{out[-3000:]}")
        return texts(model.requests)

    def test_claude_code_reads_the_rules_skill_and_hook_messages(self):
        told = texts(self.run_claude())
        self.assertIn(RULES, told)
        self.assertIn(SKILL_DESCRIPTION, told)
        self.assertIn(NOTICE, told)
        self.assertIn(names_hook.REMINDER, told)

    def test_claude_code_loads_the_whole_skill(self):
        self.assertIn(SKILL_BODY, texts(self.run_claude(("Skill", {"skill": "ship-pr"}))))

    @unittest.skipIf(os.name == "nt" and not REAL_HOME, "on Windows, Codex would use your real home folder")
    def test_codex_reads_the_rules_skill_and_hook_messages(self):
        told = self.run_codex()
        self.assertIn(RULES, told)
        # Codex lists a skill's name and file. Whether it adds the description is its own
        # setting (omit_skill_descriptions, on since at least 0.180), so that isn't checked.
        self.assertRegex(told, r"(?m)^- ship-pr: .*ship-pr[/\\]SKILL\.md")
        self.assertIn(NOTICE, told)
        self.assertIn(names_hook.REMINDER, told)

    def test_claude_code_starts_hooks_without_a_shell(self):
        """The steps test that form with the real Claude Code and fall back to a shell command."""
        for event in ("SessionStart", "PreToolUse", "UserPromptSubmit"):
            for group in self.settings["hooks"][event]:
                for hook in group["hooks"]:
                    self.assertIn("args", hook)

    def test_merge_hook_and_permission_rules_stop_commands(self):
        """Bash is allowed here, so only the hook or an ask rule can stop these."""
        requests = self.run_claude(("Bash", {"command": "gh pr merge 7 --squash", "description": "Merge"}),
                                   ("Bash", {"command": "git reset --hard", "description": "Reset"}),
                                   ("Bash", {"command": "echo still-works", "description": "Echo"}))
        merge, reset, echo = tool_results(requests).values()
        self.assertTrue(merge.get("is_error"))
        self.assertIn(self.unpinned_reason(), texts(merge))
        self.assertTrue(reset.get("is_error"))
        self.assertFalse(echo.get("is_error"))
        self.assertIn("still-works", texts(echo))

    @staticmethod
    def unpinned_reason() -> str:
        answer = merge_hook.decide({"tool_name": "Bash", "tool_input": {"command": "gh pr merge 7 --squash"}})
        return answer["hookSpecificOutput"]["permissionDecisionReason"]


if __name__ == "__main__":
    unittest.main()
