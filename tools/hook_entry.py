"""How this setup writes and reads its Claude Code hook entries.

Claude Code can start a hook without a shell: "command" is the program and
"args" its arguments, passed on exactly as written, so no path needs quoting
and Git Bash, PowerShell and zsh can't read it differently. A Claude Code
that ignores "args" would start Python with no script, and the hook would
quietly do nothing. So before writing that form, `works` has the installed
Claude Code run a harmless hook written the same way and checks that it ran.
When that fails, the step falls back to a one-line shell command.

Codex has its own hook format, so none of this applies to it.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PROBE_TIMEOUT = 180        # seconds; an old, busy laptop can take a while to start Claude Code

# Runs a script only if it's there. Python exits with 2 when it can't open a
# script, and Claude Code takes 2 from a hook as "block this command".
IF_THERE = ("import os, runpy, sys; sys.argv.pop(0); "
            "os.path.isfile(sys.argv[0]) and runpy.run_path(sys.argv[0], run_name='__main__')")


def exec_entry(script: Path, args: list[str], timeout: int, python: str | None = None,
               if_there: bool = False, **extra) -> dict:
    """A hook entry that starts Python directly. -I keeps PYTHON* variables and
    the user's site-packages from changing what the hook imports. With if_there, a script that's gone does
    nothing instead of blocking."""
    return {"type": "command", "command": str(python or sys.executable),
            "args": ["-I", *(["-c", IF_THERE] if if_there else []), str(script), *args], "timeout": timeout, **extra}


def text(hook: dict) -> str:
    """A hook's command and arguments as one string, for finding marks in it."""
    args = hook.get("args")
    return " ".join([str(hook.get("command", "")), *(map(str, args) if isinstance(args, list) else [])])


def show(hook: dict) -> str:
    """A hook as one line for the person to read."""
    if "args" not in hook:
        return str(hook["command"])
    args = ["(if the file is there)" if a == IF_THERE else a for a in hook["args"] if a != "-c"]
    return json.dumps([hook["command"], *args], ensure_ascii=False)


def works(repo: Path = REPO, python: str | None = None, claude: str | None = None,
          run=subprocess.run) -> tuple[bool, str]:
    """(True, "") when the installed Claude Code really runs a hook written with
    "args"; otherwise (False, why).

    `claude --init-only` runs the session-start hooks and exits without starting
    a conversation, so this uses no tokens. It loads only the settings given
    here, never the person's own hooks.
    """
    claude = claude or shutil.which("claude")
    if not claude:
        return False, "the claude command isn't on PATH, so this couldn't be tested"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        ran = Path(tmp) / "hook ran.txt"          # a space, so a shell in between would show
        # onFailure is here so that a Claude Code that rejects the field fails the test too.
        entry = exec_entry(repo / "tools" / "hook_probe.py", [str(ran)], 120, python, if_there=True, onFailure="block")
        settings = Path(tmp) / "settings.json"
        settings.write_text(json.dumps({"hooks": {"SessionStart": [{"matcher": "startup", "hooks": [entry]}]}}),
                            encoding="utf-8")
        try:
            # No pipes: on Windows a child that outlives a timeout would hold them open and hang this.
            run([claude, "--init-only", "--setting-sources", "", "--settings", str(settings)],
                cwd=tmp, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, timeout=PROBE_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired) as e:
            return False, f"the test run of claude didn't finish ({type(e).__name__})"
        try:
            if ran.read_text(encoding="utf-8") == "ran":
                return True, ""
        except OSError:
            pass
    return False, "this Claude Code didn't run a test hook written that way"


def choose(entry: dict, shell_command: str, out=print, check=None) -> dict | str:
    """entry when the installed Claude Code can run it, else the shell command."""
    ok, why = (check or works)()
    if not ok:
        out(f"Using a shell command for this hook, because {why}.")
    return entry if ok else shell_command


def remember(hook: dict | str) -> None:
    """Note when a hook had to stay a shell command, so `update --status` doesn't
    list it as out of date every time."""
    from tools import releases       # here, because releases imports the modules that import this one
    state = releases.load_state()
    if bool(state.get("shell_hooks")) != isinstance(hook, str):
        state["shell_hooks"] = isinstance(hook, str)
        try:
            releases.save_state(state)
        except OSError:
            pass


def is_python(exe: str) -> bool:
    name = exe.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return name.startswith("python") or name in ("py", "py.exe")


def norm(path: str) -> str:
    """A path as text, for comparing: forward slashes, and on Windows any case."""
    out = path.replace("\\", "/")
    return out.casefold() if os.name == "nt" else out


def same_args(hook: dict, wanted: dict) -> bool:
    """True when a hook starts Python, any copy of it, with the args wanted has."""
    have = hook.get("args")
    return isinstance(have, list) and is_python(str(hook.get("command", ""))) \
        and [norm(str(a)) for a in have] == [norm(a) for a in wanted["args"]]


def runs(hook: dict, script: Path, args: list[str]) -> bool:
    """True when a hook with "args" starts Python on this script with these args."""
    have = hook.get("args")
    if not isinstance(have, list) or not all(isinstance(a, str) for a in have) or len(have) < 2:
        return False
    return is_python(str(hook.get("command", ""))) and have[0] == "-I" \
        and norm(have[1]) == norm(str(script)) and have[2:] == args
