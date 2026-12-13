"""An optional Claude Code hook that checks a PR merge before it runs.

It backs up the Merging rules in shared/rules.md. Before Claude runs
`gh pr merge`, or merges through `gh api repos/<owner>/<repo>/pulls/<n>/merge`,
it:

- blocks a merge that isn't pinned to a commit (`--match-head-commit <sha>`,
  or `-f sha=<sha>` for `gh api`), so a commit pushed after CI ran can't land;
- blocks a merge with `--admin`, which skips branch protection, or with
  `--delete-branch`, which deletes the branch before stacked PRs move;
- blocks a `gh api` merge sent with `--input`, whose body it can't read;
- blocks a merge whose pinned commit is no longer the PR's head, or whose head
  is behind its base;
- asks the person when any check on the head failed, is still pending or was
  cancelled, required or not, and names each one;
- asks the person when it can't read the PR (no network, `gh` not signed in),
  can't tell which repository the merge is for (after a `cd`, or with GH_REPO
  or GH_HOST set), or can't parse a command that mentions a merge.

It reads options the way gh does (`--flag=false`, `-Rowner/repo`, the last
one wins), and runs the gh it finds on PATH, never one in the working folder.

Anything else gets no answer from the hook, so Claude Code's usual
permissions decide. It sees only the command Claude types: a script that runs
`gh pr merge` itself gets past it, and it does nothing in Codex.

Claude Code runs it as a PreToolUse hook:  python tools/merge_hook.py --from-ai-builder-setup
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
OWNER_MARK = "--from-ai-builder-setup"  # on the hook's command line, so reinstalls find only our entry
MATCHER = "Bash|PowerShell"
GH_TIMEOUT = 20                         # seconds for each gh call
BUDGET = 45                             # seconds for every gh call together, under the hook's 60

# gh pr merge options: canonical names. Value options take an argument.
PR_MERGE_VALUES = {"-R": "repo", "--repo": "repo", "--match-head-commit": "pin",
                   "-b": "body", "--body": "body", "-F": "body-file", "--body-file": "body-file",
                   "-t": "subject", "--subject": "subject", "-A": "author", "--author-email": "author"}
PR_MERGE_BOOLS = {"--admin": "admin", "--disable-auto": "disable_auto", "-d": "delete_branch",
                  "--delete-branch": "delete_branch", "--auto": "auto", "-m": "merge", "--merge": "merge",
                  "-r": "rebase", "--rebase": "rebase", "-s": "squash", "--squash": "squash"}
# gh api options.
API_VALUES = {"-X": "method", "--method": "method", "-f": "field", "--raw-field": "field",
              "-F": "field", "--field": "field", "-H": "header", "--header": "header",
              "-q": "jq", "--jq": "jq", "-t": "template", "--template": "template",
              "--input": "input", "--hostname": "hostname", "--cache": "cache",
              "-p": "preview", "--preview": "preview"}
API_BOOLS = {"-i": "include", "--include": "include", "--paginate": "paginate",
             "--silent": "silent", "--slurp": "slurp", "--verbose": "verbose"}
MERGE_PATH = re.compile(r"^/?repos/([^/]+)/([^/]+)/pulls/(\d+)/merge/?$")

# Words that can come before the program in a simple command.
PREFIX_WORDS = {"command", "builtin", "exec", "env", "sudo", "time", "nohup", "nice", "!", "{", "}",
                "if", "then", "elif", "else", "do", "while", "until", "."}
CD_WORDS = {"cd", "pushd", "popd", "chdir", "set-location", "sl", "push-location", "pop-location"}
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
TRUE_WORDS, FALSE_WORDS = {"", "true", "t", "1"}, {"false", "f", "0"}

OK_CONCLUSIONS = {"SUCCESS", "NEUTRAL", "SKIPPED"}
OK_STATES = {"SUCCESS"}


# ---------------------------------------------------------------- finding merges

def segments(command: str, powershell: bool = False) -> list[list[str]]:
    """Split a shell command into simple commands, each a list of words.

    Raises ValueError when the quoting can't be read.
    """
    text = command.replace("\r", "")
    if powershell:
        # PowerShell continues a line with a backtick and doesn't escape with
        # backslashes, so keep those as path separators.
        text = text.replace("`\n", " ").replace("\\", "/")
    else:
        text = text.replace("\\\n", " ")
    text = text.replace("\n", " ; ")
    lexer = shlex.shlex(text, posix=True, punctuation_chars=";&|()")
    lexer.whitespace_split = True
    out, cur = [], []
    for tok in lexer:
        if set(tok) <= set(";&|()"):
            if cur:
                out.append(cur)
            cur = []
        else:
            word = tok.strip("`")                    # `gh pr merge` in bash backticks
            if word.startswith("$") and word in ("$", "@"):
                continue                             # the $ of $( ... )
            if word:
                cur.append(word)
    if cur:
        out.append(cur)
    return out


def program(seg: list[str]) -> tuple[list[str], list[str]]:
    """Split a simple command into (variable assignments, program and its arguments)."""
    assigns, i = [], 0
    while i < len(seg):
        w = seg[i]
        if ASSIGNMENT.match(w):
            assigns.append(w)
        elif w.lower() in PREFIX_WORDS:
            if w.lower() == "env":                   # env's own options
                while i + 1 < len(seg) and seg[i + 1].startswith("-"):
                    i += 1
        else:
            break
        i += 1
    return assigns, seg[i:]


def _is_gh(word: str) -> bool:
    return Path(word.replace("\\", "/")).name.lower() in ("gh", "gh.exe")


def _bool(text: str) -> bool:
    # gh (pflag) reads true/false and friends; anything else is an error there,
    # so count it as set, the cautious reading.
    return text.lower() not in FALSE_WORDS


def parse_options(args: list[str], values: dict, bools: dict) -> tuple[dict, list[str]]:
    """Read args the way gh does: --name value, --name=value, -Xvalue, -X=value,
    --flag=false, and the last one wins. Returns (options, positional words)."""
    opts: dict = {}
    fields: list[str] = []
    positional: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        i += 1
        if a == "--":
            positional += args[i:]
            break
        if a.startswith("--"):
            name, eq, val = a.partition("=")
        elif a.startswith("-") and len(a) > 1:
            name, val = a[:2], a[2:]
            eq = "=" if val else ""
            if val.startswith("="):
                val = val[1:]
        else:
            positional.append(a)
            continue
        if name in values:
            if not eq:
                val = args[i] if i < len(args) else ""
                i += 1
            key = values[name]
            if key == "field":
                fields.append(val)
            else:
                opts[key] = val
        elif name in bools:
            opts[bools[name]] = _bool(val) if eq else True
        # an option we don't know: skip it
    opts["fields"] = fields
    return opts, positional


def parse_pr_merge(args: list[str]) -> dict:
    opts, positional = parse_options(args, PR_MERGE_VALUES, PR_MERGE_BOOLS)
    return {"kind": "pr", "selector": positional[0] if positional else None,
            "repo": opts.get("repo"), "pin": opts.get("pin"), "admin": opts.get("admin", False),
            "disable_auto": opts.get("disable_auto", False),
            "delete_branch": opts.get("delete_branch", False)}


def parse_api(args: list[str]) -> dict | None:
    """A merge made through gh api, or None. An endpoint that names a PR merge
    in a form this can't read comes back with "unclear" set."""
    opts, positional = parse_options(args, API_VALUES, API_BOOLS)
    endpoint = positional[0] if positional else ""
    path = urlparse(endpoint).path if "://" in endpoint else endpoint.split("?", 1)[0].split("#", 1)[0]
    m = MERGE_PATH.match(path)
    if not m:
        if re.search(r"pulls/[^/]+/merge", endpoint, re.I):
            return {"kind": "api", "unclear": True, "selector": None}
        return None
    method = (opts.get("method") or ("POST" if opts["fields"] or opts.get("input") else "GET")).upper()
    if method != "PUT":
        return None                     # only PUT merges; GET reads whether it's merged
    owner, repo, number = m.groups()
    host = opts.get("hostname") or (urlparse(endpoint).hostname if "://" in endpoint else None)
    if host == "api.github.com":
        host = None
    if owner.startswith("{") or repo.startswith("{"):
        repo_arg = None                 # gh's {owner}/{repo} placeholders: gh reads them from cwd
    else:
        repo_arg = f"{host}/{owner}/{repo}" if host else f"{owner}/{repo}"
    pin = None
    for f in opts["fields"]:
        if f.startswith("sha="):
            pin = f[4:]
    return {"kind": "api", "selector": number, "repo": repo_arg, "pin": pin, "admin": False,
            "disable_auto": False, "delete_branch": False, "input": "input" in opts}


def find_merges(command: str, powershell: bool = False) -> list[dict]:
    """Every PR merge in a command, parsed. Raises ValueError on quoting it can't read.

    A merge after a change of folder, or with GH_REPO or GH_HOST set, is marked
    "moved": the hook can't be sure which repository it would look at.
    """
    merges, moved = [], bool(re.search(r"\bGH_(REPO|HOST)\b", command))
    for seg in segments(command, powershell):
        assigns, words = program(seg)
        if not words:
            continue
        if words[0].lower() in CD_WORDS:
            moved = True
            continue
        if not _is_gh(words[0]):
            continue
        rest = words[1:]
        found = None
        if rest[:2] == ["pr", "merge"]:
            found = parse_pr_merge(rest[2:])
        elif rest[:1] == ["api"]:
            found = parse_api(rest[1:])
        if found:
            found["moved"] = moved
            merges.append(found)
    return merges


def looks_like_merge(command: str) -> bool:
    """A rough text check, for commands the parser found no merge in."""
    return bool(re.search(r"\bgh(\.exe)?['\"]?\s+pr\s+merge\b", command, re.I)
                or re.search(r"\bgh(\.exe)?['\"]?\s+api\b.*pulls/\S+/merge", command, re.I))


# ---------------------------------------------------------------- reading the PR

def find_gh(cwd: str | None = None) -> str | None:
    """The installed gh, searched on PATH only. Unlike a bare "gh", this never
    picks up a gh.exe sitting in the folder Claude is working in."""
    here = {os.path.normcase(os.path.abspath(p)) for p in (os.getcwd(), cwd) if p}
    names = ["gh"]
    if os.name == "nt":
        names = ["gh" + ext.lower() for ext in os.environ.get("PATHEXT", ".EXE").split(";") if ext]
    for d in os.environ.get("PATH", "").split(os.pathsep):
        if not d or not os.path.isabs(d) or os.path.normcase(os.path.abspath(d)) in here:
            continue
        for n in names:
            p = os.path.join(d, n)
            if os.path.isfile(p) and os.access(p, os.X_OK):
                return p
    return None


def run_gh(args: list[str], cwd: str | None, timeout: float = GH_TIMEOUT) -> str:
    """Run gh and return its stdout. Raises RuntimeError on any failure."""
    if timeout <= 0:
        raise RuntimeError("ran out of time to ask GitHub")
    exe = find_gh(cwd)
    if not exe:
        raise RuntimeError("couldn't find gh on PATH")
    try:
        r = subprocess.run([exe, *args], cwd=cwd or None, capture_output=True, text=True,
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
    if merge.get("disable_auto"):
        return None                     # turning auto-merge off merges nothing
    if merge.get("unclear"):
        return "ask", ("This looks like a PR merge through gh api, in an endpoint form the merge hook "
                       "can't read. Check the head, the base and every check before saying yes.")
    what = f"PR {merge['selector']}" if merge["selector"] else "the PR for this branch"
    if merge["admin"]:
        return "deny", f"Merging {what} with --admin skips branch protection, which the rules never allow."
    if merge["delete_branch"]:
        return "deny", (f"Merging {what} with --delete-branch deletes the branch before any stacked PR "
                        "is retargeted. Merge without it, then clean up the branch as the rules say.")
    if merge.get("input"):
        return "deny", (f"Merging {what} with --input sends a body the merge hook can't read, and gh "
                        "then puts -f fields in the query string. Send the merge as fields instead: "
                        "-X PUT ... -f sha=<head sha> -f merge_method=squash.")
    if not merge["pin"]:
        how = "-f sha=<head sha>" if merge["kind"] == "api" else "--match-head-commit <head sha>"
        return "deny", (f"Merging {what} isn't pinned to the commit CI tested. Add {how}, "
                        "using the head commit whose checks you read.")
    pin = merge["pin"]
    unresolved = any(ch in pin for ch in "$%`(")      # a variable the hook can't expand
    if not unresolved and len(pin) < 7:
        return "deny", f"The pinned commit {pin!r} is too short to be sure. Use the full head sha."
    explicit = bool(merge["repo"]) or str(merge["selector"] or "").startswith(("http://", "https://"))
    if merge.get("moved") and not explicit:
        return "ask", (f"Merging {what} after a change of folder, or with GH_REPO or GH_HOST set, so the "
                       "merge hook can't be sure which repository it would check. Name the repository "
                       "with --repo, or check the head, the base and every check before saying yes.")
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
        if not merges and looks_like_merge(command):
            verdicts = [("ask", "This command mentions a PR merge in a form the merge hook can't read. "
                                "If it merges, check the head, the base and every check before saying yes.")]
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
    # The last word marks the entry as this setup's, so a reinstall replaces
    # only our own hook and never another project's file of the same name.
    windows = (os.name == "nt") if windows is None else windows
    py, script = str(python or sys.executable), (repo / "tools" / "merge_hook.py").as_posix()
    if windows:
        py = py.replace("\\", "/")
    return f"{shlex.quote(py)} {shlex.quote(script)} {OWNER_MARK}"


def merge(settings: dict, command: str) -> tuple[dict, bool]:
    """Return (new settings, changed). Leaves exactly one copy of this hook, replacing older
    copies of ours (marked with OWNER_MARK) and leaving every other hook alone."""
    new = json.loads(json.dumps(settings))
    hooks = new.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError('"hooks" in settings.json is not an object')
    groups = hooks.setdefault("PreToolUse", [])
    if not isinstance(groups, list):
        raise ValueError('"hooks.PreToolUse" in settings.json is not a list')
    entry = {"type": "command", "command": command, "timeout": 60}
    before = json.dumps(groups, sort_keys=True)
    emptied = []
    for g in groups:
        if isinstance(g, dict) and isinstance(g.get("hooks"), list):
            kept = [h for h in g["hooks"]
                    if not (isinstance(h, dict) and str(h.get("command", "")).endswith(OWNER_MARK))]
            if len(kept) < len(g["hooks"]):
                g["hooks"] = kept
                if not kept:
                    emptied.append(g)
    groups[:] = [g for g in groups if not any(g is e for e in emptied)]
    groups.append({"matcher": MATCHER, "hooks": [entry]})
    if json.dumps(groups, sort_keys=True) == before:
        return settings, False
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
    return claude_permissions.write(path, new, out, expected=settings)


if __name__ == "__main__":
    sys.exit(main())
