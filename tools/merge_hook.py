"""An optional Claude Code hook that checks a PR merge before it runs.

It backs up the Merging rules in shared/rules.md. Before Claude runs
`gh pr merge`, or merges through `gh api repos/<owner>/<repo>/pulls/<n>/merge`,
it:

- blocks a merge that isn't pinned to a commit (`--match-head-commit <sha>`,
  or `-f sha=<sha>` for `gh api`), so a commit pushed after CI ran can't land;
- blocks a merge with `--admin`, which skips branch protection;
- blocks a merge whose pinned commit is no longer the PR's head, or whose head
  is behind its base;
- asks the person when any check on the head failed, is still pending or was
  cancelled, required or not, and names each one;
- asks the person when it can't read the PR (no network, `gh` not signed in).

Anything else gets no answer from the hook, so Claude Code's usual
permissions decide. It sees only the command Claude types: a script that runs
`gh pr merge` itself gets past it, and it does nothing in Codex.

Claude Code runs it as a PreToolUse hook:  python tools/merge_hook.py
It is off by default. Turn it on with:   python machine_setup.py merge-hook
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote, urlparse

REPO = Path(__file__).resolve().parent.parent
SCRIPT_MARK = "merge_hook.py"          # how merge() finds an older copy of this hook
MATCHER = "Bash|PowerShell"
GH_TIMEOUT = 20                         # seconds for each gh call
BUDGET = 45                             # seconds for every gh call together, under the hook's 60

# gh pr merge options that take a value, so their value isn't read as the PR.
PR_MERGE_VALUE_OPTS = {"-R", "--repo", "-b", "--body", "-F", "--body-file", "-t", "--subject",
                       "-A", "--author-email", "--match-head-commit"}
# gh api options that take a value.
API_VALUE_OPTS = {"-X", "--method", "-f", "--raw-field", "-F", "--field", "-H", "--header",
                  "-q", "--jq", "-t", "--template", "--input", "--hostname", "--cache",
                  "-p", "--preview"}
MERGE_ENDPOINT = re.compile(r"^/?repos/([^/]+)/([^/]+)/pulls/(\d+)/merge/?$")

OK_CONCLUSIONS = {"SUCCESS", "NEUTRAL", "SKIPPED"}
OK_STATES = {"SUCCESS"}


# ---------------------------------------------------------------- finding merges

def segments(command: str) -> list[list[str]]:
    """Split a shell command into simple commands, each a list of words."""
    text = command.replace("\r", "").replace("\n", " ; ")
    lexer = shlex.shlex(text, posix=True, punctuation_chars=";&|")
    lexer.whitespace_split = True
    out, cur = [], []
    for tok in lexer:
        if set(tok) <= set(";&|"):
            if cur:
                out.append(cur)
            cur = []
        else:
            cur.append(tok)
    if cur:
        out.append(cur)
    return out


def _is_gh(word: str) -> bool:
    return Path(word.replace("\\", "/")).name.lower() in ("gh", "gh.exe")


def _value(args: list[str], i: int, names: set[str]) -> tuple[str | None, str | None, int]:
    """If args[i] is an option, return (name, value, next index)."""
    a = args[i]
    if "=" in a and a.startswith("--") and a.split("=", 1)[0] in names:
        name, val = a.split("=", 1)
        return name, val, i + 1
    if a in names:
        return a, (args[i + 1] if i + 1 < len(args) else ""), i + 2
    return None, None, i + 1


def parse_pr_merge(args: list[str]) -> dict:
    found = {"kind": "pr", "selector": None, "repo": None, "pin": None, "admin": False,
             "disable_auto": False}
    i = 0
    while i < len(args):
        a = args[i]
        name, val, nxt = _value(args, i, PR_MERGE_VALUE_OPTS)
        if name in ("-R", "--repo"):
            found["repo"] = val
        elif name == "--match-head-commit":
            found["pin"] = val
        elif name is None and a == "--admin":
            found["admin"] = True
        elif name is None and a == "--disable-auto":
            found["disable_auto"] = True
        elif name is None and not a.startswith("-") and found["selector"] is None:
            found["selector"] = a
        i = nxt
    return found


def parse_api(args: list[str]) -> dict | None:
    endpoint, method, pin, hostname, has_input = None, None, None, None, False
    i = 0
    while i < len(args):
        a = args[i]
        name, val, nxt = _value(args, i, API_VALUE_OPTS)
        if name in ("-X", "--method"):
            method = (val or "").upper()
        elif name in ("-f", "--raw-field", "-F", "--field") and val and val.startswith("sha="):
            pin = val[4:]
        elif name == "--input":
            has_input = True
        elif name == "--hostname":
            hostname = val
        elif name is None and a.startswith("-X") and len(a) > 2:     # -XPUT
            method = a[2:].upper()
        elif name is None and not a.startswith("-") and endpoint is None:
            endpoint = a
        i = nxt
    m = MERGE_ENDPOINT.match(endpoint or "")
    if not m or method != "PUT":
        return None
    owner, repo, number = m.groups()
    if owner.startswith("{") or repo.startswith("{"):
        repo_arg = None             # gh's {owner}/{repo} placeholders: let gh read them from cwd
    else:
        repo_arg = f"{hostname}/{owner}/{repo}" if hostname else f"{owner}/{repo}"
    return {"kind": "api", "selector": number, "repo": repo_arg, "pin": pin, "admin": False,
            "input": has_input}


def find_merges(command: str, powershell: bool = False) -> list[dict]:
    """Every PR merge in a command, parsed. Raises ValueError on a command shlex can't read."""
    if powershell:
        # PowerShell doesn't escape with backslashes, so keep them as path separators.
        command = command.replace("\\", "/")
    merges = []
    for seg in segments(command):
        for i, word in enumerate(seg):
            if not _is_gh(word):
                continue
            rest = seg[i + 1:]
            if rest[:2] == ["pr", "merge"]:
                found = parse_pr_merge(rest[2:])
                if not found["disable_auto"]:          # turning auto-merge off merges nothing
                    merges.append(found)
            elif rest[:1] == ["api"]:
                found = parse_api(rest[1:])
                if found:
                    merges.append(found)
            break
    return merges


def looks_like_merge(command: str) -> bool:
    """A rough check for a command shlex couldn't split."""
    return bool(re.search(r"\bgh(\.exe)?\b.*\bpr\b.*\bmerge\b", command, re.I)
                or re.search(r"\bgh(\.exe)?\b.*\bapi\b.*pulls/\d+/merge", command, re.I))


# ---------------------------------------------------------------- reading the PR

def run_gh(args: list[str], cwd: str | None, timeout: float = GH_TIMEOUT) -> str:
    """Run gh and return its stdout. Raises RuntimeError on any failure."""
    if timeout <= 0:
        raise RuntimeError("ran out of time to ask GitHub")
    try:
        r = subprocess.run(["gh", *args], cwd=cwd or None, capture_output=True, text=True,
                           timeout=timeout, encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        raise RuntimeError(f"`gh {args[0]}` didn't run: {e}") from e
    if r.returncode != 0:
        msg = (r.stderr or r.stdout).strip().splitlines()
        raise RuntimeError(f"`gh {' '.join(args[:2])}` failed: {msg[-1] if msg else 'no output'}")
    return r.stdout


def read_pr(merge: dict, cwd: str | None, gh=run_gh) -> dict:
    args = ["pr", "view"]
    if merge["selector"]:
        args.append(merge["selector"])
    if merge["repo"]:
        args += ["--repo", merge["repo"]]
    args += ["--json", "number,url,headRefOid,baseRefName,statusCheckRollup"]
    try:
        pr = json.loads(gh(args, cwd))
    except json.JSONDecodeError as e:
        raise RuntimeError(f"couldn't read `gh pr view` output: {e}") from e
    if not isinstance(pr, dict):
        raise RuntimeError("`gh pr view` didn't give a JSON object")
    for key in ("url", "headRefOid", "baseRefName"):
        if not pr.get(key):
            raise RuntimeError(f"`gh pr view` gave no {key}")
    rollup = pr.get("statusCheckRollup")
    if not isinstance(rollup, list) or not all(isinstance(c, dict) for c in rollup):
        raise RuntimeError("`gh pr view` gave no list of checks")
    return pr


def behind_by(pr: dict, cwd: str | None, gh=run_gh) -> int:
    u = urlparse(pr["url"])
    parts = u.path.strip("/").split("/")
    if len(parts) < 2:
        raise RuntimeError(f"can't tell the repo from {pr['url']}")
    owner, repo = parts[0], parts[1]
    args = ["api", f"repos/{owner}/{repo}/compare/{quote(pr['baseRefName'], safe='')}...{pr['headRefOid']}",
            "--jq", ".behind_by"]
    if u.hostname and u.hostname != "github.com":
        args += ["--hostname", u.hostname]
    out = gh(args, cwd).strip()
    try:
        return int(out)
    except ValueError as e:
        raise RuntimeError(f"couldn't read how far behind its base the PR is: {out!r}") from e


def bad_checks(rollup: list[dict]) -> list[str]:
    """Each check that failed, is pending or was cancelled, as 'name: state'."""
    bad = []
    for c in rollup:
        if c.get("__typename") == "StatusContext" or "context" in c:
            state = (c.get("state") or "").upper()
            if state not in OK_STATES:
                bad.append(f"{c.get('context') or 'unnamed status'}: {state.lower() or 'unknown'}")
            continue
        name = c.get("name") or "unnamed check"
        if c.get("workflowName"):
            name = f"{c['workflowName']} / {name}"
        status = (c.get("status") or "").upper()
        conclusion = (c.get("conclusion") or "").upper()
        if status != "COMPLETED":
            bad.append(f"{name}: {status.lower() or 'pending'}")
        elif conclusion not in OK_CONCLUSIONS:
            bad.append(f"{name}: {conclusion.lower() or 'no result'}")
    return bad


# ---------------------------------------------------------------- deciding

def judge(merge: dict, cwd: str | None, gh=run_gh) -> tuple[str, str] | None:
    """Return ("deny" | "ask", reason) for one merge, or None to let it through."""
    what = f"PR {merge['selector']}" if merge["selector"] else "the PR for this branch"
    if merge["admin"]:
        return "deny", f"Merging {what} with --admin skips branch protection, which the rules never allow."
    if not merge["pin"]:
        how = "-f sha=<head sha>" if merge["kind"] == "api" else "--match-head-commit <head sha>"
        if merge.get("input"):
            how += " on the command line (the hook can't see a sha inside --input)"
        return "deny", (f"Merging {what} isn't pinned to the commit CI tested. Add {how}, "
                        "using the head commit whose checks you read.")
    pin = merge["pin"]
    unresolved = any(ch in pin for ch in "$%`(")      # a variable the hook can't expand
    if not unresolved and len(pin) < 7:
        return "deny", f"The pinned commit {pin!r} is too short to be sure. Use the full head sha."
    try:
        pr = read_pr(merge, cwd, gh)
        what = f"PR #{pr.get('number', merge['selector'])}"
        head = pr["headRefOid"]
        if not unresolved and not head.lower().startswith(pin.lower()):
            return "deny", (f"{what}'s head is now {head[:12]}, not the pinned {pin[:12]}. "
                            "Someone pushed after the checks you read. Recheck that head before merging.")
        behind = behind_by(pr, cwd, gh)
        bad = bad_checks(pr["statusCheckRollup"])
    except RuntimeError as e:
        return "ask", (f"The merge hook couldn't check {what} ({e}). A failed lookup isn't an empty one: "
                       "check its head, base and every check yourself before saying yes.")
    if behind > 0:
        return "deny", (f"{what} is {behind} commit(s) behind {pr['baseRefName']}. Bring it up to date, "
                        "wait for CI on the new head, then merge pinned to that head.")
    if bad:
        return "ask", (f"{what} has checks on {head[:12]} that aren't green: " + "; ".join(bad)
                       + ". Merge anyway?")
    if unresolved:
        return "ask", (f"{what} is pinned to {pin}, which the merge hook can't expand. Its head "
                       f"{head[:12]} is green and up to date; check the pin is that commit.")
    return None


def decide(payload: dict, gh=run_gh) -> dict | None:
    """The hook's JSON answer for one PreToolUse payload, or None for no answer."""
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str) or "gh" not in command.lower():
        return None
    deadline = time.monotonic() + BUDGET

    def gh_in_budget(args, cwd):
        return gh(args, cwd, timeout=min(GH_TIMEOUT, deadline - time.monotonic()))

    try:
        merges = find_merges(command, powershell=payload.get("tool_name") == "PowerShell")
    except ValueError:
        if not looks_like_merge(command):
            return None
        verdicts = [("ask", "The merge hook couldn't read this command, which looks like a PR merge. "
                            "Check the head, the base and every check before saying yes.")]
    else:
        verdicts = [v for v in (judge(m, payload.get("cwd"), gh_in_budget) for m in merges) if v]
    if not verdicts:
        return None
    decision = "deny" if any(d == "deny" for d, _ in verdicts) else "ask"
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": " ".join(r for _, r in verdicts),
    }}


def main(stdin=sys.stdin, stdout=sys.stdout) -> int:
    try:
        payload = json.load(stdin)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return 0                       # not a payload we understand: no answer
    if not isinstance(payload, dict):
        return 0
    try:
        answer = decide(payload)
    except Exception as e:             # never let a crash wave a merge through
        command = str((payload.get("tool_input") or {}).get("command", "")) \
            if isinstance(payload.get("tool_input"), dict) else ""
        if not looks_like_merge(command):
            return 0
        answer = {"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "ask",
            "permissionDecisionReason": f"The merge hook hit an error ({e!r}) on what looks like a PR "
                                        "merge. Check the head, the base and every check before saying yes."}}
    if answer:
        stdout.write(json.dumps(answer) + "\n")
    return 0


# ---------------------------------------------------------------- installing

def hook_command(python: str | None = None, repo: Path = REPO, windows: bool | None = None) -> str:
    # Same quoting as the session-start hook: forward slashes on Windows so
    # Git Bash reads them, and each path single-quoted.
    windows = (os.name == "nt") if windows is None else windows
    py, script = str(python or sys.executable), str(repo / "tools" / SCRIPT_MARK)
    if windows:
        py, script = py.replace("\\", "/"), script.replace("\\", "/")
    return f"{shlex.quote(py)} {shlex.quote(script)}"


def merge(settings: dict, command: str) -> tuple[dict, bool]:
    """Return (new settings, changed). Replaces an older copy of this hook."""
    new = json.loads(json.dumps(settings))
    hooks = new.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError('"hooks" in settings.json is not an object')
    groups = hooks.setdefault("PreToolUse", [])
    if not isinstance(groups, list):
        raise ValueError('"hooks.PreToolUse" in settings.json is not a list')
    entry = {"type": "command", "command": command, "timeout": 60}
    ours = {"matcher": MATCHER, "hooks": [entry]}
    if ours in groups:
        return new, False
    # Take out any older copy, leaving other hooks in its group as they were.
    emptied = []
    for g in groups:
        if isinstance(g, dict) and isinstance(g.get("hooks"), list):
            kept = [h for h in g["hooks"]
                    if not (isinstance(h, dict) and SCRIPT_MARK in str(h.get("command", "")))]
            if len(kept) < len(g["hooks"]):
                g["hooks"] = kept
                if not kept:
                    emptied.append(g)
    groups[:] = [g for g in groups if not any(g is e for e in emptied)]
    groups.append(ours)
    return new, True


def apply(path: Path | None = None, dry_run: bool = False, yes: bool = False,
          inp=input, out=print, command: str | None = None) -> bool:
    from tools import claude_permissions
    from tools.install_rules import ask_yes_no
    path = path or claude_permissions.default_path()
    command = command or hook_command()
    settings = claude_permissions.load(path)
    new, changed = merge(settings, command)
    if not changed:
        out(f"[ok] {path} already has the merge hook. Nothing to change.")
        return False
    out(f"Merge hook to add to {path} (runs before each Bash or PowerShell command):")
    out(f"  {command}")
    out("Before a PR merge it blocks an unpinned, out-of-date or --admin merge, and asks you")
    out("about any check that isn't green. Other commands pass straight through.")
    if dry_run:
        out("Dry run: nothing was written.")
        return True
    if not yes and not ask_yes_no("Add it?", inp, out):
        out("  Left settings.json as it was.")
        return False
    claude_permissions.write(path, new, out)
    return True


if __name__ == "__main__":
    sys.exit(main())
