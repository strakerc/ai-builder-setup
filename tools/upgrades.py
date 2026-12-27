"""Offer upgrades for the tools in catalog.toml that this machine has and that are outdated.

    python machine_setup.py update --upgrades [--dry-run]

`update` runs this last, after offering new tools. Each upgrade is its own y/n
question, and only the tools in the catalog are looked at: nothing here runs a
bare `brew upgrade` or `winget upgrade --all`.

Who is asked what's outdated:

- Homebrew (Mac): `brew outdated --json=v2`. It leaves out casks that update
  themselves, and says which formulae are pinned.
- winget (Windows): `winget upgrade`, which only lists. It has no JSON output,
  so its table is read by looking for each catalog id, never by the headers,
  which are translated. winget leaves out what the person pinned.
- npm (all systems): `npm outdated -g --json`, for tools the catalog installs with npm.

The catalog has no Linux entries yet. There, this goes by the Homebrew formula
from the Mac entry and the npm package from either one, since both have the same
name on Linux. Tools from the system's own package manager (apt, dnf) are left to
the system's updates.

A tool that updates itself has `self_updates = true` in the catalog and is left
alone. A tool that's in use by the session running this is never upgraded here;
its command is printed for the person instead. Saying no is remembered until
the next version of that tool.

After an upgrade the tool is asked for its version. A second copy earlier on PATH
can still be the one that runs, and winget then calls the tool up to date.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from tools import machine_status, releases

TIMEOUT = 300              # seconds; winget is slow to start on an old laptop
# Only winget's own source: the Microsoft Store one has terms to accept, and its apps update themselves.
WINGET_READ = "--source winget --accept-source-agreements --disable-interactivity"
WINGET_NOTHING = (0, 0x8A150014, 0x8A15002B)     # done, no package found, no upgrade that applies
VERSION_ARG = {"go": "version", "tmux": "-V", "ffmpeg": "-version"}    # everything else takes --version
NPM_INSTALL = re.compile(r"npm(?:\.cmd)? install -g (?:--\S+ )*(@?[\w./-]+)$")


@dataclass
class Upgrade:
    item: dict
    have: str
    latest: str
    command: str
    in_use: str = ""       # why this session can't upgrade it, or ""

    @property
    def major(self) -> bool:
        have, latest = (re.match(r"\D{0,2}(\d+)", v) for v in (self.have, self.latest))
        return bool(have and latest and int(latest[1]) > int(have[1]))

    def line(self) -> str:
        return f"{self.item['name']}: {self.have} to {self.latest}" + (" (a new major version)" if self.major else "")


def run_quiet(cmd: str, timeout: float = TIMEOUT) -> subprocess.CompletedProcess | None:
    """Run a command that only reads. None if it couldn't run or took longer than timeout.

    Output goes to temporary files, not pipes, and a timeout ends everything the
    shell started. Otherwise a stalled winget would outlive its cmd.exe, hold
    the pipes open and keep this waiting."""
    try:
        with tempfile.TemporaryFile() as o, tempfile.TemporaryFile() as e:
            proc = subprocess.Popen(cmd, shell=True, stdin=subprocess.DEVNULL, stdout=o, stderr=e,
                                    start_new_session=os.name != "nt")
            try:
                proc.wait(timeout)
            except subprocess.TimeoutExpired:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=30)
                else:
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(30)
                return None
            o.seek(0)
            e.seek(0)
            return subprocess.CompletedProcess(cmd, proc.returncode, o.read().decode("utf-8", "replace"),
                                               e.read().decode("utf-8", "replace"))
    except (OSError, subprocess.SubprocessError):
        return None


# ---------------------------------------------------------------- reading each package manager

def npm_package(spec: dict) -> str | None:
    """The package a catalog entry installs with npm, or None."""
    return next((m[1] for cmd in spec.get("run", []) if (m := NPM_INSTALL.fullmatch(cmd))), None)


def read_brew(text: str) -> dict[tuple[str, str], tuple[str, str]]:
    """{("brew" or "cask", name): (installed, latest)} from `brew outdated --json=v2`."""
    data = json.loads(text)
    found = {}
    for kind, key in (("brew", "formulae"), ("cask", "casks")):
        for entry in data.get(key, []):
            if entry.get("pinned"):
                continue
            have = entry.get("installed_versions") or "?"
            have = have if isinstance(have, str) else str(have[-1])
            found[kind, entry["name"].rsplit("/", 1)[-1]] = (have, str(entry["current_version"]))
    return found


def read_winget(text: str, ids: list[str]) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """({id: (installed, latest)}, ids to ask about one by one) from winget's table.

    winget cuts a long column short with an ellipsis, so an id may only be there
    in part. Those are the ones to ask about again."""
    found, unsure = {}, []
    # A progress spinner is drawn over with carriage returns before the table.
    lines = [ln.rsplit("\r", 1)[-1] for ln in text.replace("\r\n", "\n").split("\n")]
    rules = [i for i, ln in enumerate(lines) if re.fullmatch(r"-{10,}\s*", ln)]
    if not rules:
        return found, unsure
    # A second table lists packages that ask to be upgraded only by name. Leave those alone.
    rows = lines[rules[0] + 1:rules[1] - 1] if len(rules) > 1 else lines[rules[0] + 1:]
    for row in rows:
        for wid in ids:
            m = re.search(rf"(?:^|\s){re.escape(wid)}\s+(?:[<>]\s+)?(\S+)\s+(\S+)", row, re.I)
            if m:
                found[wid] = (m[1], m[2])
        for cut in re.findall(r"(?:^|\s)([\w.+-]{4,})\u2026", row):
            unsure += [wid for wid in ids if wid.lower().startswith(cut.lower())]
    return found, sorted({wid for wid in unsure if wid not in found})


def read_npm(text: str) -> dict[str, tuple[str, str]]:
    """{package: (installed, latest)} from `npm outdated -g --json`."""
    data = json.loads(text or "{}")
    if "error" in data:
        raise ValueError(data["error"])
    return {name: (e["current"], e["latest"]) for name, e in data.items()
            if isinstance(e, dict) and e.get("current") and e.get("latest") and e["current"] != e["latest"]}


def spec_for(item: dict, os_name: str) -> dict:
    """The catalog entry for this OS. On Linux, what the other two say that holds there too."""
    if os_name != "linux":
        return item.get(os_name, {})
    mac, windows = item.get("mac", {}), item.get("windows", {})
    package = npm_package(mac) or npm_package(windows)
    return {**({"detect_cmd": mac["detect_cmd"]} if "detect_cmd" in mac else {}),
            **({"brew": mac["brew"]} if "brew" in mac else {}),
            **({"run": [f"npm install -g {package}"]} if package else {})}


def npm_copy(path: str | None) -> str | None:
    """The npm package that a command's file belongs to, or None if npm didn't install it."""
    if not path:
        return None
    real = Path(path).resolve()
    if "Cellar" in real.parts:       # Homebrew's own copy, which can hold npm packages inside
        return None
    text = str(real)
    if real.suffix.lower() in (".cmd", ".ps1"):      # on Windows npm writes a small script, not a link
        try:
            text = real.read_text(encoding="utf-8", errors="replace")[:4000]
        except OSError:
            return None
    m = re.search(r"node_modules[\\/]((?:@[\w.-]+[\\/])?[\w.-]+)[\\/]", text)
    package = m[1].replace("\\", "/") if m else None
    return None if package in ("npm", "corepack") else package       # these two start other tools


def in_path_spec(spec: dict, os_name: str, which) -> dict:
    """The spec for the copy that runs when the tool's command is typed. Someone can have
    it from npm as well as winget or Homebrew, and upgrading the other copy changes nothing."""
    package = npm_copy(which(spec["detect_cmd"][0])) if spec.get("detect_cmd") else None
    if not package:
        return spec
    if package == npm_package(spec):
        return {"run": spec["run"]}
    npm = "npm.cmd" if os_name == "windows" else "npm"
    return {"run": [f"{npm} install -g {package}"]}


def outdated(specs: dict[str, dict], os_name: str, out=print, run=run_quiet, which=shutil.which,
             refresh: bool = True) -> dict[str, tuple[str, str, str]]:
    """{item id: (installed, latest, the command that upgrades it)} for the catalog
    entries given (id -> its spec for this OS)."""
    found: dict[str, tuple[str, str, str]] = {}

    def ask(name: str, cmd: str, read) -> object:
        """What read makes of the command's output, or None with a line saying it failed."""
        r = run(cmd)
        try:
            return read(r)
        except (AttributeError, KeyError, TypeError, ValueError):   # it didn't run, or printed something else
            out(f"Couldn't read what {name} says is outdated, so its tools were skipped. To look yourself: {cmd}")
            return None

    if os_name in ("mac", "linux") and which("brew"):
        if refresh:
            run("brew update --quiet")       # only Homebrew's own lists; `outdated` compares against them
        got = ask("Homebrew", "brew outdated --json=v2", lambda r: read_brew(r.stdout)) or {}
        for iid, spec in specs.items():
            for kind in ("brew", "cask"):
                if kind in spec and (kind, spec[kind].rsplit("/", 1)[-1]) in got:
                    found[iid] = (*got[kind, spec[kind].rsplit("/", 1)[-1]], upgrade_command(spec, kind))
    ids = {spec["winget"]: iid for iid, spec in specs.items() if "winget" in spec}
    if os_name == "windows" and ids and which("winget"):
        def table(r):
            if r.returncode & 0xFFFFFFFF not in WINGET_NOTHING:
                raise ValueError(r.returncode)
            return read_winget(r.stdout, list(ids))
        got, unsure = ask("winget", f"winget upgrade {WINGET_READ}", table) or ({}, [])
        for wid in unsure:
            r = run(f"winget list --id {wid} --exact --upgrade-available {WINGET_READ}")
            got.update(read_winget(r.stdout, [wid])[0] if r else {})
        found.update({ids[wid]: (*versions, upgrade_command(specs[ids[wid]], "winget")) for wid, versions in got.items()})
    packages = {pkg: iid for iid, spec in specs.items() if (pkg := npm_package(spec))}
    # In WSL, the PATH can lead to the Windows side's npm, which isn't this system's to upgrade.
    if packages and which("npm") and not (os_name == "linux" and which("npm").startswith("/mnt/")):
        npm = "npm.cmd" if os_name == "windows" else "npm"
        got = ask("npm", f"{npm} outdated -g --json", lambda r: read_npm(r.stdout)) or {}
        for package, versions in got.items():
            if package in packages:
                iid = packages[package]
                found.setdefault(iid, (*versions, upgrade_command(specs[iid], "run")))
    return found


# ---------------------------------------------------------------- what to offer

def upgrade_command(spec: dict, source: str) -> str:
    """The command for one tool, from the source (a key of its spec) that says it's outdated."""
    if source == "brew":
        return f"brew upgrade {spec['brew']}"
    if source == "cask":
        return f"brew upgrade --cask {spec['cask']}"
    if source == "winget":
        return (f"winget upgrade --id {spec['winget']} --exact "
                "--accept-package-agreements --accept-source-agreements")
    return next(cmd for cmd in spec["run"] if NPM_INSTALL.fullmatch(cmd))


def in_use(item: dict, env=None) -> str:
    """Why upgrading this tool now would pull it out from under this session, or ""."""
    env = os.environ if env is None else env
    if item["id"] == "claude-code" and env.get("CLAUDECODE"):
        return "this is a Claude Code session"
    if item["id"] == "codex-cli" and any(k.startswith("CODEX_") and k != "CODEX_HOME" for k in env):
        return "this is a Codex session"
    if item["id"] == "git" and env.get("MSYSTEM"):
        return "this is running in Git Bash, which comes with it"
    if item["id"] == "python":
        return "this setup is running on Python"
    return ""


def find(items: list[dict], os_name: str, out=print, run=run_quiet, which=shutil.which,
         refresh: bool = True, env=None) -> list[Upgrade]:
    specs = {it["id"]: in_path_spec(spec_for(it, os_name), os_name, which)
             for it in items if not it.get("self_updates")}
    found = outdated(specs, os_name, out, run, which, refresh)
    return [Upgrade(it, *found[it["id"]], in_use(it, env)) for it in items if it["id"] in found]


def still_old(item: dict, os_name: str, latest: str, run=run_quiet, which=shutil.which) -> tuple[str, str] | None:
    """(path, version) of the copy that runs, if it's older than latest. None if it's
    current or can't be told.

    Only the parts both versions have are compared: a package can be 17.12-4 where
    the tool itself says 17.12."""
    name = next(iter(spec_for(item, os_name).get("detect_cmd", [])), None)
    path = which(name) if name else None
    if not path:
        return None
    r = run(f'"{path}" {VERSION_ARG.get(name, "--version")}', 30)
    said = re.search(r"\d+(?:\.\d+)+", r.stdout) if r and r.returncode == 0 else None
    want = re.search(r"\d+(?:\.\d+)+", latest)
    if not said or not want:
        return None
    runs, new = ([int(n) for n in m[0].split(".")] for m in (said, want))
    both = min(len(runs), len(new))
    return (path, said[0]) if runs[:both] < new[:both] else None


# ---------------------------------------------------------------- remembering a no

def declined(home: Path | None = None) -> dict[str, str]:
    """{item id: the version the person said no to}."""
    said = releases.load_state(home).get("declined_upgrades")
    return said if isinstance(said, dict) else {}


def record(answers: dict[str, str | None], home: Path | None = None) -> None:
    """Save each no (item id -> the version), and clear it on a yes (None)."""
    if not answers:
        return
    state = releases.load_state(home)
    said = {**declined(home), **answers}
    state["declined_upgrades"] = {k: v for k, v in said.items() if v is not None}
    try:
        releases.save_state(state, home)
    except OSError:       # the worst case is asking again
        pass


# ---------------------------------------------------------------- the step

def step(items: list[dict], os_name: str, do, dry_run: bool = False, list_only: bool = False,
         everything: bool = False, inp=input, out=print, home: Path | None = None, **find_args) -> int:
    """List the outdated tools and ask about each. do(command) runs one and returns its
    exit code. list_only (for Claude) and dry_run change nothing. everything also
    offers the versions the person said no to."""
    out("Looking for outdated tools. This can take a minute.")
    found = find(items, os_name, out, refresh=not dry_run, **find_args)
    said = {} if everything else declined(home)
    skipped = [u for u in found if said.get(u.item["id"]) == u.latest]
    found = [u for u in found if u not in skipped]
    ready, busy = [u for u in found if not u.in_use], [u for u in found if u.in_use]
    failed = 0
    if not found:
        out("[ok] No upgrades to offer.")
    elif dry_run or list_only:
        out("Tools with a newer version:")
        for u in ready:
            out(f"  - {u.line()}")
            out(f"      {u.command}")
        if ready and list_only and not dry_run:
            out("Claude: ask the person in chat which of these to upgrade. Run only the line of each one they say yes to.")
            out("After each one, check the tool's own version. If it's still the old one, another copy comes first on")
            out("PATH: say where it is, and ask before removing anything.")
    elif ready:
        out("Tools with a newer version. Each can be skipped, and a no is remembered until its next version.")
        for u in ready:
            try:
                answer = ask(f"Upgrade {u.line()}?", inp, out)
            except EOFError:       # input ran out, which isn't a no
                out("")
                break
            record({u.item["id"]: None if answer else u.latest}, home)
            if not answer:
                continue
            out(f"  $ {u.command}")
            if do(u.command) != 0:
                failed += 1
                out(f"  {u.item['name']} wasn't upgraded. The output above says why.")
            elif old := still_old(u.item, os_name, u.latest, **{k: v for k, v in find_args.items() if k in ("run", "which")}):
                out(f"  The upgrade finished, but {u.item['name']} still runs {old[1]}, from {old[0]}.")
                out("  That's probably a second copy that comes first on PATH. If you don't need it, uninstall it.")
    if busy:
        out("In use right now, so close it first and then run the line yourself:")
        for u in busy:
            out(f"  - {u.line()}: {u.in_use}")
            out(f"      {u.command}")
    if skipped:
        out(f"Not offered, because you said no to that version: {', '.join(u.item['name'] for u in skipped)}. "
            f"`{machine_status.PY} machine_setup.py update --upgrades` offers them again.")
    return 1 if failed else 0


def ask(question: str, inp, out) -> bool:
    while True:
        answer = inp(f"{question} [y/n] ").strip().lower()
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no", "s", "skip"):
            return False
        out("  Please answer y or n (n skips it).")
