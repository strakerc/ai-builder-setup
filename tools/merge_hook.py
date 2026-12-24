"""An optional Claude Code hook that checks a PR merge before it runs.

It backs up the merge rules in shared/skills/ship-pr/SKILL.md. Before Claude runs
`gh pr merge`, or merges through `gh api repos/<owner>/<repo>/pulls/<n>/merge`,
it:

- blocks a merge that isn't pinned to a commit (`--match-head-commit <sha>`,
  or `-f sha=<sha>` for `gh api`), so a commit pushed after CI ran can't land;
- blocks a merge with `--admin`, which skips branch protection, or with
  `--delete-branch`, which deletes the branch before stacked PRs move;
- blocks a `gh api` merge sent with `--input`, whose body it can't read;
- blocks a merge whose pinned commit is no longer the PR's head, or whose head
  is behind its base. On a base with a merge queue, being behind is normal (the
  queue tests each PR on the latest base itself), so there it blocks only a
  conflict. It finds queues set up in rulesets, not in classic branch protection;
- asks the person when any check on the head failed, is still pending or was
  cancelled, required or not, and names each one;
- asks the person when the head has no checks at all, if the base requires some
  or the head was pushed in the last few minutes, since checks take a minute or
  two to start;
- asks the person when it can't read the PR (no network, `gh` not signed in),
  can't tell which repository the merge is for (after a `cd`, or with GH_REPO
  or GH_HOST set), can't read the command's quoting, or sees a merge handed
  to another shell (`bash -c`, `pwsh -c`).

It reads options the way gh does (`--flag=false`, `-Rowner/repo`, `-sd`,
flags before `pr` or `merge`, the last one wins), keeps quoted text and
comments apart from commands, and runs the gh it finds on PATH, never one
in the working folder or linked to it.

Anything else gets no answer from the hook, so Claude Code's usual
permissions decide. It sees only the command Claude types: a script that runs
`gh pr merge` itself gets past it, and it does nothing in Codex.

Claude Code runs it as a PreToolUse hook:  python -I tools/merge_hook.py --from-ai-builder-setup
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
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlparse

REPO = Path(__file__).resolve().parent.parent
OWNER_MARK = "--from-ai-builder-setup"  # the last argument, so reinstalls find only our entries
CAN_START = "--can-start"               # the start check: exit 0 and say nothing
MATCHER = "Bash|PowerShell"
GH_TIMEOUT = 20                         # seconds for each gh call
BUDGET = 45                             # seconds for every gh call together, under the hook's 60
JUST_PUSHED = 5 * 60                    # seconds in which a head with no checks may still be starting them

# gh pr merge options: canonical names. Value options take an argument.
PR_MERGE_VALUES = {"-R": "repo", "--repo": "repo", "--match-head-commit": "pin",
                   "-b": "body", "--body": "body", "-F": "body-file", "--body-file": "body-file",
                   "-t": "subject", "--subject": "subject", "-A": "author", "--author-email": "author"}
PR_MERGE_BOOLS = {"--admin": "admin", "--disable-auto": "disable_auto", "-d": "delete_branch",
                  "--delete-branch": "delete_branch", "--auto": "auto", "-m": "merge", "--merge": "merge",
                  "-r": "rebase", "--rebase": "rebase", "-s": "squash", "--squash": "squash",
                  "-h": "help", "--help": "help"}
# gh api options.
API_VALUES = {"-X": "method", "--method": "method", "-f": "raw_field", "--raw-field": "raw_field",
              "-F": "field", "--field": "field", "-H": "header", "--header": "header",
              "-q": "jq", "--jq": "jq", "-t": "template", "--template": "template",
              "--input": "input", "--hostname": "hostname", "--cache": "cache",
              "-p": "preview", "--preview": "preview"}
API_BOOLS = {"-i": "include", "--include": "include", "--paginate": "paginate",
             "--silent": "silent", "--slurp": "slurp", "--verbose": "verbose",
             "-h": "help", "--help": "help"}
# Flags gh takes between `gh`, `pr` and `merge`.
VERB_VALUES = {"-R": "repo", "--repo": "repo"}
VERB_BOOLS = {"-h": "help", "--help": "help"}
MERGE_PATH = re.compile(r"^/?repos/([^/]+)/([^/]+)/pulls/(\d+)/merge/?$")
LOOSE_MERGE_PATH = re.compile(r"^/?repos/.+/pulls/[^/]+/merge/?$")   # also repos/$GITHUB_REPOSITORY/...

# Words that can come before the program in a simple command.
PREFIX_WORDS = {"command", "builtin", "exec", "env", "sudo", "time", "nohup", "nice", "!", "{", "}",
                "if", "then", "elif", "else", "do", "while", "until", "."}
# A change of folder, including PowerShell's cd.. and cd\ shortcuts.
CD_WORD = re.compile(r"^(cd|chdir|pushd|popd|sl|set-location|push-location|pop-location)([./\\~].*)?$",
                     re.I)
# Programs that run a command given as text, which the hook can't see into.
LAUNCHERS = {"bash", "sh", "zsh", "dash", "fish", "pwsh", "powershell", "cmd", "eval", "xargs",
             "iex", "invoke-expression", "start-process", "bash.exe", "pwsh.exe", "powershell.exe",
             "cmd.exe"}
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
FALSE_WORDS = {"false", "f", "0"}
OPERATORS = ";&|()"
# Stand-ins for operator characters inside quotes, so the lexer keeps them as text.
MASK = {c: chr(0xE000 + i) for i, c in enumerate(OPERATORS + "\n")}
UNMASK = {v: k for k, v in MASK.items()}

OK_CONCLUSIONS = {"SUCCESS", "NEUTRAL", "SKIPPED"}
OK_STATES = {"SUCCESS"}


# ---------------------------------------------------------------- finding merges

def _mask_quoted(text: str, powershell: bool) -> str:
    """Hide operator characters and newlines inside quotes, and drop comments.

    Raises ValueError on an unclosed quote.
    """
    out, quote, i, escape = [], None, 0, "`" if powershell else "\\"
    while i < len(text):
        c = text[i]
        if quote:
            if c == escape and quote == '"' and i + 1 < len(text):
                out += [c, MASK.get(text[i + 1], text[i + 1])]
                i += 2
                continue
            if c == quote:
                quote = None
            out.append(MASK.get(c, c) if quote else c)
        elif c == escape and i + 1 < len(text):
            nxt = text[i + 1]
            if nxt == "\n":                          # line continuation
                out.append(" ")
            elif powershell:                         # `x is a literal x
                out.append(MASK.get(nxt, nxt))
            else:
                out += [c, MASK.get(nxt, nxt)]
            i += 2
            continue
        elif c in "'\"":
            quote = c
            out.append(c)
        elif c == "#" and (not out or out[-1] in " \t\n" + OPERATORS):
            while i < len(text) and text[i] != "\n":   # a comment runs to the end of its line
                i += 1
            continue
        else:
            out.append(c)
        i += 1
    if quote:
        raise ValueError("unclosed quote")
    return "".join(out)


def segments(command: str, powershell: bool = False) -> list[list[str]]:
    """Split a shell command into simple commands, each a list of words.

    Raises ValueError when the quoting can't be read.
    """
    text = _mask_quoted(command.replace("\r", ""), powershell)
    if powershell:
        text = text.replace("\\", "/")               # PowerShell paths, not escapes
    text = text.replace("\n", " ; ")
    lexer = shlex.shlex(text, posix=True, punctuation_chars=OPERATORS)
    lexer.whitespace_split = True
    lexer.commenters = ""
    if powershell:
        lexer.escape = ""
    out, cur, stack = [], [], []
    for tok in lexer:
        if tok and set(tok) <= set(OPERATORS):
            for ch in tok:
                if ch == "(":
                    # $( ... ) stands in the outer command as one word the hook
                    # can't resolve; its body is a command of its own.
                    if cur and cur[-1].endswith("$"):
                        cur[-1] = cur[-1][:-1] + "$(...)"
                    elif cur:
                        out.append(cur)
                        cur = []
                    stack.append(cur)
                    cur = []
                elif ch == ")":
                    if cur:
                        out.append(cur)
                    cur = stack.pop() if stack else []
                else:
                    if cur:
                        out.append(cur)
                    cur = []
                    stack = [[] for _ in stack]      # a separator ends the outer words too
            continue
        cur.append("".join(UNMASK.get(ch, ch) for ch in tok.strip("`")))   # '' stays a word
    for c in [cur, *stack]:
        if c:
            out.append(c)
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
    # gh reads true/false and friends; anything else is an error there, so
    # count it as set, the cautious reading.
    return text.lower() not in FALSE_WORDS


def parse_options(args: list[str], values: dict, bools: dict,
                  stop_at: int | None = None) -> tuple[dict, list[str], int]:
    """Read args the way gh does: --name value, --name=value, -Xvalue, -X=value,
    bundled short flags (-sd), --flag=false, and the last one wins.

    Returns (options, positional words, index reached). With stop_at, stops
    after that many positional words.
    """
    opts: dict = {"fields": []}
    positional: list[str] = []
    i = 0
    while i < len(args):
        if stop_at is not None and len(positional) >= stop_at:
            break
        a = args[i]
        i += 1
        if a == "--":
            positional += args[i:]
            i = len(args)
            break
        if a.startswith("--"):
            name, eq, val = a.partition("=")
            if name in values:
                if not eq:
                    val = args[i] if i < len(args) else ""
                    i += 1
                _set(opts, values[name], val)
            elif name in bools:
                opts[bools[name]] = _bool(val) if eq else True
            continue
        if a.startswith("-") and len(a) > 1:
            j = 1
            while j < len(a):                        # -sd, -Rowner/repo, -d=false
                name, rest = "-" + a[j], a[j + 1:]
                if name in values:
                    val = rest[1:] if rest.startswith("=") else rest
                    if not rest:
                        val = args[i] if i < len(args) else ""
                        i += 1
                    _set(opts, values[name], val)
                    break
                if name in bools:
                    if rest.startswith("="):
                        opts[bools[name]] = _bool(rest[1:])
                        break
                    opts[bools[name]] = True
                    j += 1
                    continue
                break                                # an option we don't know
            continue
        positional.append(a)
    return opts, positional, i


def _set(opts: dict, key: str, val: str) -> None:
    if key in ("field", "raw_field"):
        opts["fields"].append((key, val))
    else:
        opts[key] = val


def parse_pr_merge(args: list[str], repo: str | None = None) -> dict:
    opts, positional, _ = parse_options(args, PR_MERGE_VALUES, PR_MERGE_BOOLS)
    return {"kind": "pr", "selector": positional[0] if positional else None,
            "repo": opts.get("repo", repo), "pin": opts.get("pin"), "admin": opts.get("admin", False),
            "disable_auto": opts.get("disable_auto", False), "help": opts.get("help"),
            "delete_branch": opts.get("delete_branch", False)}


def parse_api(args: list[str]) -> dict | None:
    """A merge made through gh api, or None. A PUT to a merge endpoint this can't
    read fully (a variable for the PR number) comes back with "unclear" set."""
    opts, positional, _ = parse_options(args, API_VALUES, API_BOOLS)
    if opts.get("help"):
        return None
    endpoint = positional[0] if positional else ""
    path = urlparse(endpoint).path if "://" in endpoint else endpoint.split("?", 1)[0].split("#", 1)[0]
    if not LOOSE_MERGE_PATH.match(path):
        return None
    has_input = "input" in opts
    method = (opts.get("method") or ("POST" if opts["fields"] or has_input else "GET")).upper()
    if method != "PUT":
        return None                     # only PUT merges; GET reads whether it's merged
    pin = None
    for kind, f in opts["fields"]:
        if f.startswith("sha="):
            pin = f[4:]
            if kind == "field" and pin.startswith("@"):
                pin = "@file"           # -F sha=@file: read from a file the hook won't open
    base = {"kind": "api", "pin": pin, "admin": False, "disable_auto": False, "help": False,
            "delete_branch": False, "input": has_input}
    m = MERGE_PATH.match(path)
    if not m:
        return {**base, "selector": None, "repo": None, "unclear": True}
    owner, repo, number = m.groups()
    host = opts.get("hostname") or (urlparse(endpoint).hostname if "://" in endpoint else None)
    if host == "api.github.com":
        host = None
    if owner.startswith("{") or repo.startswith("{"):
        repo_arg = None                 # gh's {owner}/{repo} placeholders: gh reads them from cwd
    else:
        repo_arg = f"{host}/{owner}/{repo}" if host else f"{owner}/{repo}"
    return {**base, "selector": number, "repo": repo_arg, "host": host}


def find_merges(command: str, powershell: bool = False) -> tuple[list[dict], bool]:
    """Every PR merge in a command, parsed, and whether it hands text to another
    shell. Raises ValueError on quoting it can't read.

    A merge after a change of folder or with GH_REPO set is marked "moved", and
    one with GH_HOST set "host_moved": the hook can't be sure which repository
    or host it would look at.
    """
    merges, launches = [], False
    moved = bool(re.search(r"\bGH_REPO\b", command))
    host_moved = bool(re.search(r"\bGH_HOST\b", command))
    for seg in segments(command, powershell):
        _assigns, words = program(seg)
        if not words:
            continue
        first = words[0].lower()
        if CD_WORD.match(first):
            moved = True
            continue
        if Path(first.replace("\\", "/")).name in LAUNCHERS:
            launches = True
            continue
        if not _is_gh(words[0]):
            continue
        # gh [--repo X] pr [--repo X] merge ...
        opts, verbs, used = parse_options(words[1:], VERB_VALUES, VERB_BOOLS, stop_at=1)
        rest = words[1 + used:]
        found = None
        if verbs == ["pr"]:
            opts2, verbs2, used2 = parse_options(rest, VERB_VALUES, VERB_BOOLS, stop_at=1)
            if verbs2 == ["merge"]:
                found = parse_pr_merge(rest[used2:], repo=opts2.get("repo", opts.get("repo")))
                if found["help"] is None and (opts.get("help") or opts2.get("help")):
                    found["help"] = True        # gh --help pr merge, gh pr --help merge
        elif verbs == ["api"]:
            found = parse_api(rest)
        if found:
            found["moved"], found["host_moved"] = moved, host_moved
            merges.append(found)
    return merges, launches


def looks_like_merge(command: str) -> bool:
    """A rough text check: does the command mention a PR merge anywhere?"""
    if re.search(r"\bgh(\.exe)?\b[^\n;|&]*\bpr\b[^\n;|&]*\bmerge\b", command, re.I):
        return True
    return bool(re.search(r"\bgh(\.exe)?\b[^\n;|&]*\bapi\b[^\n;|&]*pulls/\S+/merge", command, re.I)
                and re.search(r"(-X\s*|--method[=\s]\s*)['\"]?put\b", command, re.I))


# ---------------------------------------------------------------- reading the PR

def _inside(path: str, folder: str) -> bool:
    try:
        return os.path.commonpath([path, folder]) == folder
    except ValueError:                  # different drives
        return False


def find_gh(cwd: str | None = None) -> str | None:
    """The installed gh, searched on PATH only. Unlike a bare "gh", this never
    picks up a gh.exe from the folder Claude is working in, even through a link."""
    work = [os.path.normcase(os.path.realpath(p)) for p in (os.getcwd(), cwd) if p]
    names = ["gh.exe"] if os.name == "nt" else ["gh"]
    for d in os.environ.get("PATH", "").split(os.pathsep):
        if not d or not os.path.isabs(d):
            continue
        for n in names:
            p = os.path.join(d, n)
            if not (os.path.isfile(p) and os.access(p, os.X_OK)):
                continue
            real = os.path.normcase(os.path.realpath(p))
            if any(_inside(real, w) for w in work):
                continue
            return real
    return None


def run_gh(args: list[str], cwd: str | None, timeout: float = GH_TIMEOUT) -> str:
    """Run gh and return its stdout. Raises RuntimeError on any failure."""
    if timeout <= 0:
        raise RuntimeError("ran out of time to ask GitHub")
    exe = find_gh(cwd)
    if not exe:
        raise RuntimeError("couldn't find gh on PATH outside the working folder")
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
    args += ["--json", "number,url,headRefOid,headRefName,headRepository,headRepositoryOwner,"
             "baseRefName,createdAt,mergeable,statusCheckRollup"]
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


def ask_api(pr: dict, path: str, jq: str, cwd: str | None, gh=run_gh, repo: str | None = None) -> str:
    """gh api on the PR's repository (or another on the same host)."""
    u = urlparse(pr["url"])
    parts = u.path.strip("/").split("/")
    if len(parts) < 2:
        raise RuntimeError(f"can't tell the repo from {pr['url']}")
    args = ["api", f"repos/{repo or '/'.join(parts[:2])}/{path}", "--jq", jq]
    if u.hostname and u.hostname != "github.com":
        args += ["--hostname", u.hostname]
    return gh(args, cwd).strip()


def base_rules(pr: dict, cwd: str | None, gh=run_gh) -> set[str]:
    """The types of the ruleset rules on the PR's base, such as merge_queue."""
    return set(ask_api(pr, f"rules/branches/{quote(pr['baseRefName'], safe='')}?per_page=100", ".[].type",
                       cwd, gh).split())


def requires_checks(pr: dict, cwd: str | None, gh=run_gh) -> bool:
    """Whether the base requires any check, by a ruleset or by classic branch protection."""
    if base_rules(pr, cwd, gh) & {"required_status_checks", "workflows"}:
        return True
    n = ask_api(pr, f"branches/{quote(pr['baseRefName'], safe='')}",
                ".protection.required_status_checks | ((.contexts // []) + (.checks // [])) | length", cwd, gh)
    return n != "0"


def _age(stamp: object, now: float) -> float:
    """Seconds since a GitHub timestamp."""
    try:
        return now - datetime.fromisoformat(str(stamp)).timestamp()
    except ValueError as e:
        raise RuntimeError(f"couldn't read the time {stamp!r}") from e


def just_pushed(pr: dict, cwd: str | None, gh=run_gh, now: float | None = None) -> bool:
    """Whether the PR was opened, or its branch last pushed, in the last few minutes.
    Goes by the push, not the commit's date: an old commit can be pushed just now."""
    now = time.time() if now is None else now
    if _age(pr.get("createdAt"), now) < JUST_PUSHED:
        return True
    try:
        head = f"{pr['headRepositoryOwner']['login']}/{pr['headRepository']['name']}"
        ref = quote(f"refs/heads/{pr['headRefName']}", safe="")
    except (KeyError, TypeError) as e:
        raise RuntimeError("couldn't tell which branch the PR comes from") from e
    pushed = ask_api(pr, f"activity?ref={ref}&per_page=1", '.[0].timestamp // ""', cwd, gh, repo=head)
    if not pushed:
        raise RuntimeError("couldn't tell when the PR's branch was last pushed")
    return _age(pushed, now) < JUST_PUSHED


def behind_by(pr: dict, cwd: str | None, gh=run_gh) -> int:
    out = ask_api(pr, f"compare/{quote(pr['baseRefName'], safe='')}...{pr['headRefOid']}", ".behind_by", cwd, gh)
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
    if merge.get("disable_auto") or merge.get("help"):
        return None                     # turning auto-merge off, or help, merges nothing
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
    if merge.get("unclear"):
        return "ask", ("This is a PR merge through gh api whose PR number the merge hook can't read. "
                       "Check that PR's head, base and every check before saying yes.")
    pin = merge["pin"]
    # A variable or a file the hook can't expand.
    unresolved = pin == "@file" or any(ch in pin for ch in "$%`(")
    if not unresolved and len(pin) < 7:
        return "deny", f"The pinned commit {pin!r} is too short to be sure. Use the full head sha."
    explicit = bool(merge["repo"]) or str(merge["selector"] or "").startswith(("http://", "https://"))
    by_url = str(merge["selector"] or "").startswith(("http://", "https://"))
    if (merge.get("moved") and not explicit) or (merge.get("host_moved") and not by_url
                                                 and not merge.get("host")):
        return "ask", (f"Merging {what} after a change of folder, or with GH_REPO or GH_HOST set, so the "
                       "merge hook can't be sure which repository it would check. Name the repository "
                       "with --repo or a PR link, or check the head, the base and every check before "
                       "saying yes.")
    try:
        pr = read_pr(merge, cwd, gh)
        what = f"PR #{pr.get('number', merge['selector'])}"
        head = pr["headRefOid"]
        if not unresolved and not head.lower().startswith(pin.lower()):
            return "deny", (f"{what}'s head is now {head[:12]}, not the pinned {pin[:12]}. "
                            "Someone pushed after the checks you read. Recheck that head before merging.")
        behind = behind_by(pr, cwd, gh)
        # Only `gh pr merge` goes through the queue; a merge by gh api skips it.
        queue = behind > 0 and merge["kind"] == "pr" and "merge_queue" in base_rules(pr, cwd, gh)
        bad = bad_checks(pr["statusCheckRollup"])
        none_yet = ""
        if not pr["statusCheckRollup"]:
            if requires_checks(pr, cwd, gh):
                none_yet = f"{pr['baseRefName']} requires checks"
            elif just_pushed(pr, cwd, gh):
                none_yet = "it was pushed in the last few minutes"
    except RuntimeError as e:
        return "ask", (f"The merge hook couldn't check {what} ({e}). A failed lookup isn't an empty one: "
                       "check its head, base and every check yourself before saying yes.")
    if queue:
        mergeable = str(pr.get("mergeable", "")).upper()
        if mergeable == "CONFLICTING":
            return "deny", (f"{what} conflicts with {pr['baseRefName']}, which its merge queue can't fix. "
                            "Bring it up to date, wait for CI on the new head, then merge pinned to that head.")
        if mergeable != "MERGEABLE":
            return "ask", (f"GitHub hasn't worked out yet whether {what} conflicts with {pr['baseRefName']}. "
                           "Try again in a minute, or add it to the merge queue anyway?")
    elif behind > 0:
        return "deny", (f"{what} is {behind} commit(s) behind {pr['baseRefName']}. Bring it up to date, "
                        "wait for CI on the new head, then merge pinned to that head.")
    if bad:
        return "ask", (f"{what} has checks on {head[:12]} that aren't green: " + "; ".join(bad)
                       + ". Merge anyway?")
    if none_yet:
        return "ask", (f"{what} shows no checks on {head[:12]}, and {none_yet}. Checks can take a minute or two "
                       "to start, so read them again shortly. Merge without them?")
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
        merges, launches = find_merges(command, powershell=payload.get("tool_name") == "PowerShell")
    except ValueError:
        if not looks_like_merge(command):
            return None
        verdicts = [("ask", "The merge hook couldn't read this command, which looks like a PR merge. "
                            "Check the head, the base and every check before saying yes.")]
    else:
        verdicts = [v for v in (judge(m, payload.get("cwd"), gh_in_budget) for m in merges) if v]
        # When in doubt, ask: a merge the parser didn't find, one handed to
        # another shell, or text in a here-document that may only be data.
        if looks_like_merge(command) and (not merges or launches):
            verdicts.append(("ask", "This command mentions a PR merge the merge hook can't fully read "
                                    "(inside quotes, a here-document or another shell). If it merges, "
                                    "check the head, the base and every check before saying yes."))
        if "<<" in command:
            verdicts = [("ask", r) for _, r in verdicts]
    if not verdicts:
        return None
    decision = "deny" if any(d == "deny" for d, _ in verdicts) else "ask"
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": " ".join(r for _, r in verdicts),
    }}


def main(stdin=None, stdout=sys.stdout) -> int:
    # Claude Code sends UTF-8; read bytes so a Windows code page can't garble paths.
    stdin = stdin or sys.stdin.buffer
    try:
        raw = stdin.read()
        payload = json.loads(raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw)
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


def claude_hooks(python: str | None = None, repo: Path = REPO) -> list[dict]:
    """The hook's entries for Claude Code, started without a shell (see hook_entry).

    The first is the merge check. If Python has moved it can't start, and Claude
    Code then runs the command anyway; if this file is gone it does nothing.
    Blocking there would block every command on the machine, so two more
    entries do that for `gh` commands only: they check that the hook can start.
    """
    from tools.hook_entry import exec_entry
    script = repo / "tools" / "merge_hook.py"
    guards = [exec_entry(script, [CAN_START, OWNER_MARK], 30, python, onFailure="block", **{"if": f"{tool}(gh *)"})
              for tool in MATCHER.split("|")]
    return [exec_entry(script, [OWNER_MARK], 60, python, if_there=True), *guards]


def is_ours(hook: object) -> bool:
    if not isinstance(hook, dict):
        return False
    args = hook.get("args")
    last = args[-1] if isinstance(args, list) and args else str(hook.get("command", "")).rstrip()
    return str(last).endswith(OWNER_MARK)


def merge(settings: dict, hook: list[dict] | str) -> tuple[dict, bool]:
    """Return (new settings, changed). Leaves exactly one copy of this hook, replacing older
    copies of ours (marked with OWNER_MARK) and leaving every other hook alone.
    hook is its entries, or the command of one that runs in a shell."""
    new = json.loads(json.dumps(settings))
    hooks = new.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError('"hooks" in settings.json is not an object')
    groups = hooks.setdefault("PreToolUse", [])
    if not isinstance(groups, list):
        raise ValueError('"hooks.PreToolUse" in settings.json is not a list')
    entries = [{"type": "command", "command": hook, "timeout": 60}] if isinstance(hook, str) else hook
    before = json.dumps(groups, sort_keys=True)
    emptied = []
    for g in groups:
        if isinstance(g, dict) and isinstance(g.get("hooks"), list):
            kept = [h for h in g["hooks"] if not is_ours(h)]
            if len(kept) < len(g["hooks"]):
                g["hooks"] = kept
                if not kept:
                    emptied.append(g)
    groups[:] = [g for g in groups if not any(g is e for e in emptied)]
    groups.append({"matcher": MATCHER, "hooks": entries})
    if json.dumps(groups, sort_keys=True) == before:
        return settings, False
    return new, True


def apply(path: Path | None = None, dry_run: bool = False, yes: bool = False,
          inp=input, out=print, command: str | None = None) -> bool:
    from tools import claude_permissions, hook_entry
    from tools.install_rules import ask_yes_no
    path = path or claude_permissions.default_path()
    hooks = claude_hooks()
    chosen = command or hook_entry.choose(hooks[0], hook_command(), out)
    settings = claude_permissions.load(path)
    new, changed = merge(settings, chosen if isinstance(chosen, str) else hooks)
    if not changed:
        out(f"[ok] {path} already has the merge hook. Nothing to change.")
        if not command and not dry_run:
            hook_entry.remember(chosen)
        return False
    out(f"Merge hook to add to {path} (runs before each Bash or PowerShell command):")
    if isinstance(chosen, str):
        out(f"  {chosen}")
    else:
        for h in hooks:
            out(f"  {hook_entry.show(h)}" + (f"   (only for {h['if']})" if "if" in h else ""))
        out("The last two stop a gh command when the merge check itself can't start.")
    out("Before a PR merge it blocks an unpinned, out-of-date or --admin merge, and asks you")
    out("about any check that isn't green. Other commands pass straight through.")
    if dry_run:
        out("Dry run: nothing was written.")
        return True
    if not yes and not ask_yes_no("Add it?", inp, out):
        out("  Left settings.json as it was.")
        return False
    if not claude_permissions.write(path, new, out, expected=settings):
        return False
    if not command:
        hook_entry.remember(chosen)
    return True


if __name__ == "__main__":
    if CAN_START in sys.argv[1:]:
        sys.stdin.buffer.read()        # take the payload, so Claude Code's write to it doesn't fail
        sys.exit(0)
    sys.exit(main())
