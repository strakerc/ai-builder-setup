#!/usr/bin/env python3
"""machine_setup.py: check and set up a Windows PC or Mac for building with AI.

Everything it knows about lives in catalog.toml, and in os_catalog.toml for the
`os` command. Standard library only; needs Python 3.12+.

  python machine_setup.py                 same as `check`
  python machine_setup.py check           report what's installed (changes nothing)
  python machine_setup.py fix             walk through each choice: core tools (y/n each),
                                          coding tools, optional extras, paid tools, secrets manager,
                                          default shell (Windows), shell history
  python machine_setup.py fix --step tools   only one step: core, tools, extras, paid, secrets, shell or history
  python machine_setup.py os              pick apps for the computer itself, such as a system monitor
                                          (optional and separate: nothing above lists or needs them)
  python machine_setup.py rules           write shared/rules.md into ~/.claude/CLAUDE.md and ~/.codex/AGENTS.md,
                                          and shared/skills/ into ~/.claude/skills and ~/.agents/skills
                                          (--dry-run ends with the --yes line Claude runs after your yes)
  python machine_setup.py permissions     add Claude Code allow/ask/deny rules (run it yourself)
  python machine_setup.py update          show what's new since this version, ask, then update
  python machine_setup.py hook            add a Claude Code + Codex session-start check for new releases
                                          (run it yourself)
  python machine_setup.py merge-hook      add a Claude Code hook that checks each PR merge first
                                          (optional; run it yourself)
  python machine_setup.py names-hook      remind agents, with each message, to use names instead of codes
                                          (optional; run it yourself)

--dry-run (before or after the subcommand) prints what would happen and
changes nothing. On a Mac or Linux use python3. If CLAUDE_CONFIG_DIR or CODEX_HOME is set,
that folder is used instead of ~/.claude or ~/.codex.
"""

from __future__ import annotations

import sys

if sys.version_info < (3, 12):
    sys.exit(f"machine_setup.py needs Python 3.12 or newer; this is {sys.version.split()[0]}. "
             "Install Python first (see the guide for your OS).")

import argparse
import glob
import json
import os
import platform
import re
import shutil
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO))

from tools import (agent_folders, claude_permissions, declines, install_rules, machine_status,  # noqa: E402
                   merge_hook, names_hook, releases, session_hook, terminal_default, upgrades)

CATALOG = REPO / "catalog.toml"
OS_CATALOG = REPO / "os_catalog.toml"   # the `os` command's own list
TIERS = ("check", "core", "coding-tool", "optional", "optional-paid", "secrets", "default-shell",
         "shell-history")
STEPS = {"core": "core", "tools": "coding-tool", "extras": "optional", "paid": "optional-paid",
         "secrets": "secrets", "shell": "default-shell", "history": "shell-history"}
OS_TIERS = ("os-app",)   # os_catalog.toml's tiers: never part of `check`, `fix` or `update`
PICK_ONE = ("secrets", "default-shell", "shell-history")   # tiers where `fix` asks for one option (or none)
WINGET_FLAGS = "--exact --accept-package-agreements --accept-source-agreements"
# What a catalog `requires` entry needs, and what to tell the person when it's missing.
# An item whose requirement is missing is reported as blocked and never offered,
# so its installer can't start and fail (Docker Desktop opens a "WSL not installed"
# dialog when it starts without WSL).
PREREQS = {
    "wsl": ("the WSL 2 package", "In an admin PowerShell run `wsl --install` (or `wsl --update` if you "
            "already have a Linux distro), restart, and it will be offered again."),
}


# ---------------------------------------------------------------- catalog

def current_os() -> str:
    s = platform.system()
    if s == "Darwin":
        return "mac"
    if s == "Windows":
        return "windows"
    return "other"


def load_catalog(path: Path = CATALOG) -> list[dict]:
    with open(path, "rb") as f:
        return tomllib.load(f)["item"]


def load_choices(path: Path = CATALOG) -> dict[str, dict]:
    with open(path, "rb") as f:
        return tomllib.load(f).get("choice", {})


def validate_catalog(items: list[dict], tiers: tuple[str, ...] = TIERS) -> list[str]:
    """Return a list of problems (empty when the catalog is fine)."""
    problems = []
    ids = set()
    for it in items:
        iid = it.get("id", "?")
        if iid in ids:
            problems.append(f"{iid}: duplicate id")
        ids.add(iid)
        for key in ("id", "name", "tier"):
            if key not in it:
                problems.append(f"{iid}: missing {key}")
        if not isinstance(it.get("self_updates", False), bool):
            problems.append(f"{iid}: self_updates must be true or false")
        if it.get("tier") not in tiers:
            problems.append(f"{iid}: unknown tier {it.get('tier')!r}")
        for os_name in ("mac", "windows"):
            spec = it.get(os_name)
            if spec is None:
                problems.append(f"{iid}: no [{os_name}] table (use status = \"n/a\" if there's no equivalent)")
                continue
            if spec.get("status") == "n/a":
                continue
            if not any(k.startswith("detect_") for k in spec):
                problems.append(f"{iid} [{os_name}]: no detect_* rule")
            if it.get("tier") != "check" and not install_commands(spec, os_name) and "manual" not in spec:
                problems.append(f"{iid} [{os_name}]: no install (brew, cask, winget, run) or manual step")
            if os_name == "mac" and "winget" in spec:
                problems.append(f"{iid} [mac]: winget id on the Mac side")
            if os_name == "windows" and ("brew" in spec or "cask" in spec):
                problems.append(f"{iid} [windows]: Homebrew name on the Windows side")
            for req in spec.get("requires", []):
                if req not in PREREQS:
                    problems.append(f"{iid} [{os_name}]: unknown requirement {req!r}")
        if it.get("tier") not in ("check",) + PICK_ONE and not it.get("blurb"):
            problems.append(f"{iid}: no blurb (one line shown when fix asks about it)")
        if it.get("tier") in PICK_ONE and not it.get("choice"):
            problems.append(f"{iid}: {it['tier']} item without choice = <option id>")
    return problems


def validate_choices(choices: dict[str, dict], items: list[dict],
                     tiers: tuple[str, ...] = TIERS[1:]) -> list[str]:
    problems = []
    for tier in tiers:
        ch = choices.get(tier)
        if not ch:
            problems.append(f"choice.{tier}: missing")
            continue
        for key in ("title", "kind", "why"):
            if key not in ch:
                problems.append(f"choice.{tier}: missing {key}")
        if ch.get("kind") == "one":
            if not ch.get("none"):
                problems.append(f"choice.{tier}: missing none (the line for picking nothing)")
            opts = {o["id"] for o in ch.get("option", [])}
            empty = {o["id"] for o in ch.get("option", []) if o.get("installs_nothing")}
            used = {it.get("choice") for it in items if it["tier"] == tier}
            for u in sorted(used - opts):
                problems.append(f"choice.{tier}: items use option {u!r} that isn't listed")
            for o in sorted(opts - used - empty):
                problems.append(f"choice.{tier}: option {o!r} has no items")
            for o in sorted(empty & used):
                problems.append(f"choice.{tier}: option {o!r} says installs_nothing but has items")
            for o in ch.get("option", []):
                if o.get("installs_nothing") and not (o.get("tips_mac") and o.get("tips_windows")):
                    problems.append(f"choice.{tier}: option {o['id']!r} installs nothing, so needs tips_mac and tips_windows")
            if ch.get("default") and ch["default"] not in opts:
                problems.append(f"choice.{tier}: default {ch['default']!r} isn't an option")
    return problems


def install_commands(spec: dict, os_name: str) -> list[str]:
    cmds = []
    if "brew" in spec:
        cmds.append(f"brew install {spec['brew']}")
    if "cask" in spec:
        cmds.append(f"brew install --cask {spec['cask']}")
    if "winget" in spec:
        cmds.append(f"winget install --id {spec['winget']} {WINGET_FLAGS}")
    cmds.extend(spec.get("run", []))
    return cmds


# ---------------------------------------------------------------- detection

def expand(p: str) -> str:
    p = os.path.expanduser(p)
    p = re.sub(r"%([^%]+)%", lambda m: os.environ.get(m.group(1), m.group(0)), p)
    return os.path.expandvars(p)


def run_quiet(cmd: str, timeout: int = 120) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True,
                              timeout=timeout, encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return None


def parse_version(text: str) -> tuple[int, ...] | None:
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text or "")
    if not m:
        return None
    return tuple(int(x) for x in m.groups() if x is not None)


def version_ok(found: tuple[int, ...] | None, minimum: str) -> bool:
    if found is None:
        return False
    want = tuple(int(x) for x in minimum.split("."))
    return found[:len(want)] >= want


class Probe:
    """Caches the slow lookups (plugins, gh extensions, Store packages)."""

    def __init__(self, os_name: str):
        self.os = os_name
        self._plugins = None
        self._gh_ext = None
        self._appx = {}
        self._uninstall = None
        self._wsl = None

    def has(self, req: str) -> bool:
        """Whether a PREREQS requirement is met on this machine."""
        if req == "wsl":
            return self.wsl()
        return False

    def wsl(self) -> bool:
        """WSL 2 as a package (what `wsl --install` puts in place, and what Docker
        Desktop looks for). Only files and the Store package list are checked:
        running wsl.exe on a machine without WSL can stop and offer to install it."""
        if self._wsl is None:
            found = False
            if self.os == "windows":
                pf = os.environ.get("ProgramFiles", r"C:\Program Files")
                found = (Path(pf) / "WSL" / "wsl.exe").is_file() or \
                    self.appx("MicrosoftCorporationII.WindowsSubsystemForLinux")
            self._wsl = found
        return self._wsl

    def plugins(self) -> list[dict]:
        if self._plugins is None:
            self._plugins = []
            if shutil.which("claude"):
                r = run_quiet("claude plugin list --json")
                try:
                    data = json.loads(r.stdout) if r and r.stdout.strip() else []
                    if isinstance(data, dict):
                        data = data.get("installed", [])
                    self._plugins = [p for p in data if isinstance(p, dict)]
                except ValueError:
                    pass
        return self._plugins

    def plugin_enabled(self, names: list[str]) -> bool:
        for p in self.plugins():
            name = str(p.get("id", "")).split("@")[0]
            if name in names and p.get("enabled", True) is not False:
                return True
        return False

    def gh_extensions(self) -> str:
        if self._gh_ext is None:
            r = run_quiet("gh extension list") if shutil.which("gh") else None
            self._gh_ext = (r.stdout if r else "") or ""
        return self._gh_ext

    def appx(self, name: str) -> bool:
        if self.os != "windows":
            return False
        if name not in self._appx:
            # Store apps also leave a folder named after their family here.
            alias_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WindowsApps"
            hit = any(alias_dir.glob(f"{name}_*")) if alias_dir.is_dir() else False
            if not hit:
                r = run_quiet(f'powershell -NoProfile -Command "if (Get-AppxPackage -Name {name}) {{ \'yes\' }}"')
                hit = bool(r and "yes" in r.stdout)
            self._appx[name] = hit
        return self._appx[name]

    def uninstall_names(self) -> set[str]:
        if self._uninstall is None:
            self._uninstall = set()
            if self.os == "windows":
                import winreg
                roots = [
                    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
                    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
                    (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
                ]
                for hive, key in roots:
                    try:
                        with winreg.OpenKey(hive, key) as k:
                            for i in range(winreg.QueryInfoKey(k)[0]):
                                try:
                                    with winreg.OpenKey(k, winreg.EnumKey(k, i)) as sub:
                                        self._uninstall.add(winreg.QueryValueEx(sub, "DisplayName")[0])
                                except OSError:
                                    continue
                    except OSError:
                        continue
        return self._uninstall

    def skill(self, name: str) -> bool:
        roots = [Path.home() / ".agents"]
        try:
            roots.append(agent_folders.claude_dir())
        except agent_folders.FolderError:
            pass                             # machine_status reports it
        return any((d / "skills" / name).is_dir() for d in roots)


@dataclass
class Result:
    status: str          # ok | missing | old | n/a | manual
    detail: str = ""


def uninstall_match(name: str, installed: set[str]) -> bool:
    """An exact DisplayName, or one with a version after it ("OpenCode 2.5.1")."""
    return any(d == name or (d.startswith(name + " ") and d[len(name) + 1:][:1].isdigit())
               for d in installed)


def detect(spec: dict, probe: Probe) -> Result:
    if spec.get("status") == "n/a":
        return Result("n/a")
    found = False
    for c in spec.get("detect_cmd", []):
        if shutil.which(c):
            found = True
    for p in spec.get("detect_path", []):
        if glob.glob(expand(p)):
            found = True
    if not found and any(probe.appx(n) for n in spec.get("detect_appx", [])):
        found = True
    if not found and spec.get("detect_uninstall"):
        found = any(uninstall_match(n, probe.uninstall_names()) for n in spec["detect_uninstall"])
    if not found and spec.get("detect_plugin"):
        found = probe.plugin_enabled(spec["detect_plugin"])
    if not found and spec.get("detect_skill"):
        found = any(probe.skill(s) for s in spec["detect_skill"])
    if not found and spec.get("detect_wt_default") and probe.os == "windows":
        found = terminal_default.is_default()
    if not found and spec.get("detect_gh_ext"):
        found = any(e in probe.gh_extensions() for e in spec["detect_gh_ext"])
    if not found:
        unmet = [r for r in spec.get("requires", []) if not probe.has(r)]
        if unmet:
            name, how = PREREQS[unmet[0]]
            return Result("blocked", f"needs {name}, which isn't installed. {how}")
        return Result("missing")
    if "version_cmd" in spec:
        r = run_quiet(spec["version_cmd"])
        v = parse_version((r.stdout + r.stderr) if r else "")
        shown = ".".join(map(str, v)) if v else "unknown"
        if not version_ok(v, spec["min_version"]):
            return Result("old", f"found {shown}, need {spec['min_version']}+")
        return Result("ok", shown)
    if "auth_cmd" in spec:
        r = run_quiet(spec["auth_cmd"])
        if not r or r.returncode != 0:
            return Result("missing", "installed but not signed in")
        return Result("ok", "signed in")
    return Result("ok")


# ---------------------------------------------------------------- output

LABELS = {"ok": "[ok]     ", "missing": "[missing]", "old": "[old]    ", "n/a": "[n/a]    ", "manual": "[manual] ",
          "blocked": "[blocked]"}


def line(it: dict, spec: dict, res: Result) -> str:
    extra = res.detail or ""
    note = (spec.get("note") or it.get("note") or "") if res.status != "ok" else ""
    if spec.get("verified") is False:
        extra = (extra + "; " if extra else "") + "unverified"
    parts = [f"{LABELS[res.status]} {it['name']}"]
    if extra:
        parts.append(f"({extra})")
    out = " ".join(parts)
    if note:
        out += f"\n            {note}"
    return out


def items_for(items: list[dict], tiers: tuple[str, ...]) -> list[dict]:
    return [it for it in items if it["tier"] in tiers]


def report(items: list[dict], os_name: str, probe: Probe, out=print) -> dict[str, Result]:
    results = {}
    headings = {"check": "Checks", "core": "Core", "coding-tool": "Coding tools (fix lets you pick)",
                "optional": "Optional extras (fix lets you pick)",
                "optional-paid": "Optional, paid (fix lets you pick, or check --optional to list)",
                "secrets": "Secrets manager (fix asks which one, if any)",
                "default-shell": "Default shell (fix asks, Windows only)",
                "shell-history": "Shell history (fix asks which, if any)"}
    for tier in TIERS:
        group = items_for(items, (tier,))
        if not group:
            continue
        out("")
        out(headings[tier])
        for it in group:
            spec = it[os_name]
            res = detect(spec, probe)
            if tier == "check" and res.status == "ok" and spec.get("manual"):
                res = Result("manual", spec["manual"])
            results[it["id"]] = res
            out("  " + line(it, spec, res))
            for s in spec.get("sub_skills", []):
                mark = "[ok]     " if probe.skill(s) else "[missing]"
                out(f"      {mark} skill: {s}")
    return results


# ---------------------------------------------------------------- fix

def ask_yes_no(question: str, inp=input, out=print) -> bool:
    while True:
        try:
            answer = inp(f"{question} [y/n] ").strip().lower()
        except EOFError:
            out("")
            return False
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no", "s", "skip"):
            return False
        out("  Please answer y or n (n skips it).")


def explain(choice: dict, out=print) -> None:
    """Print what's being decided and why, before a step asks anything."""
    title = choice.get("title", "")
    out("")
    out(title)
    out("-" * len(title))
    for ln in choice.get("why", "").strip().splitlines():
        out(ln)


def status_word(st: str) -> str:
    return "installed" if st == "ok" else st


def pick_tools(tools: list[dict], statuses: dict[str, Result], inp=input, out=print,
               choice: dict | None = None) -> list[dict]:
    """Multi-select: numbers separated by commas, or 'none' (Enter = none).

    There's no 'all': every install is a number the person typed. A blocked
    tool (a requirement is missing) is listed with the reason but can't be
    picked. A tool with a confirm question asks it once more after it's picked."""
    if choice:
        explain(choice, out)
    blocked = [it for it in tools if statuses.get(it["id"], Result("missing")).status == "blocked"]
    tools = [it for it in tools if it not in blocked]
    out("")
    for it in blocked:
        out(f"  [blocked] {it['name']}: {statuses[it['id']].detail}")
    if not tools:
        out("Nothing to pick here right now.")
        return []
    for n, it in enumerate(tools, 1):
        st = statuses.get(it["id"], Result("missing")).status
        out(f"  {n:>2}. {it['name']}  [{status_word(st)}]")
        if it.get("blurb"):
            out(f"      {it['blurb']}")
    out("")
    out("Type the numbers you want (e.g. 1,3,5), or 'none' to skip.")
    while True:
        try:
            raw = inp("Your picks: ").strip().lower()
        except EOFError:
            return []
        if raw in ("", "none", "n", "skip", "s"):
            return []
        if raw == "all":
            out(f"  Type each number you want (1 to {len(tools)}), so nothing is installed by accident.")
            continue
        try:
            nums = sorted({int(x) for x in re.split(r"[,\s]+", raw) if x})
        except ValueError:
            out("  Numbers separated by commas, or 'none'.")
            continue
        if all(1 <= n <= len(tools) for n in nums):
            return [tools[n - 1] for n in nums]
        out(f"  Pick numbers from 1 to {len(tools)}, or 'none'.")


def pick_one(choice: dict, items: list[dict], statuses: dict[str, Result], inp=input,
             out=print) -> str | None:
    """Single-select among choice['option']; returns an option id, or None for none."""
    explain(choice, out)
    options = choice.get("option", [])
    default = choice.get("default")
    out("")
    for n, opt in enumerate(options, 1):
        parts = [it for it in items if it.get("choice") == opt["id"]]
        have = [it["name"] for it in parts if statuses.get(it["id"], Result("missing")).status == "ok"]
        mark = f"  [installed: {', '.join(have)}]" if have else ""
        out(f"  {n:>2}. {opt['name']}{mark}")
        out(f"      {opt['blurb']}")
        out(f"      {opt.get('verb', 'Installs')}: {', '.join(it['name'] for it in parts) or 'nothing'}")
    out(f"  {len(options) + 1:>2}. {choice.get('none', 'None')}")
    dn = next((n for n, o in enumerate(options, 1) if o["id"] == default), None)
    hint = f" (Enter = {dn})" if dn else ""
    out("")
    while True:
        try:
            raw = inp(f"Pick one number, or 'none'{hint}: ").strip().lower()
        except EOFError:
            return None
        if raw == "" and dn:
            return default
        if raw in ("none", "n", "skip", "s", str(len(options) + 1)):
            return None
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return options[int(raw) - 1]["id"]
        ids = {o["id"]: o["id"] for o in options}
        if raw in ids:
            return raw
        out(f"  One number from 1 to {len(options) + 1}.")


def run_command(cmd: str, os_name: str) -> int:
    if os_name == "windows":
        argv = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd]
    else:
        argv = ["/bin/sh", "-c", cmd]
    return subprocess.run(argv).returncode


def fill(cmd: str) -> str:
    """Put this repo's folder and this Python into a catalog command ({repo}, {python})."""
    return cmd.replace("{repo}", str(REPO)).replace("{python}", sys.executable)


def install_item(it: dict, os_name: str, dry_run: bool, out=print) -> None:
    spec = it[os_name]
    cmds = [fill(c) for c in install_commands(spec, os_name) + spec.get("after", [])]
    for cmd in cmds:
        if dry_run:
            out(f"  Would run: {cmd}")
            continue
        out(f"  Running: {cmd}")
        code = run_command(cmd, os_name)
        if code != 0:
            out(f"  That failed (exit {code}). Skipping the rest of {it['name']}.")
            return
    if spec.get("manual"):
        out(f"  By hand: {spec['manual']}")


def asks_again(it: dict, statuses: dict[str, Result]) -> bool:
    """A picked tool that install_picked asks about once more before installing."""
    return bool(it.get("confirm")) and statuses[it["id"]].status != "ok"


def install_picked(it: dict, os_name: str, statuses: dict[str, Result], probe: Probe,
                   dry_run: bool, out=print, inp=input) -> bool:
    """Install (or finish setting up) a picked tool. False when the person
    said no to its confirm question, or a requirement is missing."""
    out("")
    if statuses[it["id"]].status == "blocked":   # never install past a missing requirement
        out(f"Skipped {it['name']}: {statuses[it['id']].detail}")
        return False
    if statuses[it["id"]].status == "ok":
        missing_subs = [s for s in it[os_name].get("sub_skills", []) if not probe.skill(s)]
        rerun = it[os_name].get("rerun_after") and it[os_name].get("after")
        if not missing_subs and not rerun:
            out(f"{it['name']} is already installed.")
            return
        out(f"{it['name']} is installed; " + ("adding its skills." if missing_subs
                                              else "running its setup again (safe to repeat)."))
        spec = dict(it[os_name])
        for key in ("brew", "cask", "winget", "run"):
            spec.pop(key, None)
        install_item({**it, os_name: spec}, os_name, dry_run, out)
        return True
    if it.get("confirm"):
        question = it["confirm"] if isinstance(it["confirm"], str) else f"Install {it['name']} now?"
        if not ask_yes_no(question, inp, out):
            out(f"  Skipped {it['name']}.")
            return False
    out(f"Installing {it['name']} (you picked it).")
    install_item(it, os_name, dry_run, out)
    return True


def fix(items: list[dict], os_name: str, args, inp=input, out=print,
        choices: dict[str, dict] | None = None, home: Path | None = None) -> None:
    """Offer everything missing, declined before or not, and remember the
    answers: a no is a decline `update` respects, a yes clears one."""
    choices = choices or {}
    decided: dict[str, dict | None] = {}
    inp, answered = answers_only(inp, decided)
    probe = Probe(os_name)
    statuses = report(items, os_name, probe, out)
    if args.dry_run:
        out("")
        out("Dry run: nothing will be installed.")

    for it in items_for(items, ("check",)):
        res = statuses[it["id"]]
        if res.status in ("missing", "old"):
            out(f"\n[{res.status}] {it['name']}: {res.detail or ''} {it.get('note', '')}".rstrip())

    step = getattr(args, "step", None)
    tiers = [STEPS[step]] if step else list(TIERS[1:])
    out("")
    out("Each step below says what it's deciding. Every step can be skipped.")

    for tier in tiers:
        choice = choices.get(tier, {"title": tier, "why": ""})
        group = items_for(items, (tier,))
        if tier == "core":
            queue = [it for it in group if statuses[it["id"]].status in ("missing", "old")]
            explain(choice, out)
            if not queue:
                out("All core tools are already installed.")
                continue
            for it in queue:
                out("")
                if it.get("blurb"):
                    out(f"{it['name']}: {it['blurb']}")
                if ask_yes_no(f"Install {it['name']}?", inp, out):
                    decided[it["id"]] = None
                    install_item(it, os_name, args.dry_run, out)
                else:
                    decided[it["id"]] = it
                    out(f"  Skipped {it['name']}.")
        elif tier in PICK_ONE:
            if group and all(it[os_name].get("status") == "n/a" for it in group):
                explain(choice, out)
                out("Nothing to decide on this OS: " + (group[0][os_name].get("note") or "it doesn't apply here."))
                continue
            picked_id = pick_one(choice, group, statuses, inp, out)
            step_name = next(k for k, v in STEPS.items() if v == tier)
            if picked_id is None:
                decided[tier] = choice
                out(f"  Nothing picked. Run `fix --step {step_name}` any time to come back to this.")
                continue
            opt = next(o for o in choice.get("option", []) if o["id"] == picked_id)
            # An option that installs nothing settles the choice like a no would:
            # there's nothing for `update` to find on the machine later.
            decided[tier] = choice if opt.get("installs_nothing") else None
            tips = opt.get(f"tips_{os_name}", "")
            if tips:
                out("")
                for ln in tips.strip().splitlines():
                    out(f"  {ln}")
            for it in [i for i in group if i.get("choice") == picked_id]:
                install_picked(it, os_name, statuses, probe, args.dry_run, out, inp)
        else:
            picked = pick_tools(group, statuses, inp, out, choice=choice)
            for it in group:
                if it in picked:
                    if not asks_again(it, statuses):
                        decided[it["id"]] = None
                elif statuses[it["id"]].status in ("missing", "old"):
                    decided[it["id"]] = it
            for it in picked:
                yes = install_picked(it, os_name, statuses, probe, args.dry_run, out, inp)
                # Recorded after its second question, so a no counts only if input didn't run out first.
                if yes or statuses[it["id"]].status in ("missing", "old"):
                    decided[it["id"]] = None if yes else it

    if not args.dry_run:
        declines.record(answered(), home)
    out("")
    out("Dry run finished. Nothing was installed." if args.dry_run
        else "Done. Open a new terminal before using anything that was just installed.")


def os_step(os_name: str, dry_run: bool = False, inp=input, out=print, probe: Probe | None = None) -> None:
    """Offer the apps in os_catalog.toml that exist for this OS. A no isn't
    remembered: nothing but this command ever offers them."""
    probe = probe or Probe(os_name)
    group = [it for it in load_catalog(OS_CATALOG) if it[os_name].get("status") != "n/a"]
    statuses = {it["id"]: detect(it[os_name], probe) for it in group}
    if dry_run:
        out("Dry run: nothing will be installed.")
    picked = pick_tools(group, statuses, inp, out, choice=load_choices(OS_CATALOG)["os-app"])
    for it in picked:
        install_picked(it, os_name, statuses, probe, dry_run, out, inp)
    out("")
    if not picked:
        out("Nothing picked. Run `os` any time to come back to this.")
    else:
        out("Dry run finished. Nothing was installed." if dry_run else "Done.")


# ---------------------------------------------------------------- update's offers

def answers_only(inp, decided: dict):
    """Wrap a prompt so input running out (stdin closed, Ctrl+D) isn't saved as a no.

    The prompts treat end of input like a skip. Returns the wrapped prompt and
    a function giving the answers recorded before input ran out."""
    cut: list[int] = []

    def wrapped(question: str) -> str:
        try:
            return inp(question)
        except EOFError:
            if not cut:
                cut.append(len(decided))
            raise

    def answered() -> dict:
        items = list(decided.items())
        return dict(items[:cut[0]] if cut else items)
    return wrapped, answered


def offers(items: list[dict], os_name: str, choices: dict[str, dict], probe: Probe,
           declined: dict[str, str]) -> tuple[list[tuple[str, list[dict]]], list[str]]:
    """What `update` offers, judged from the machine as it is now: per tier,
    the items (or for a pick-one tier, the choice) that are missing and not
    declined. Also the names skipped for a decline."""
    offered, skipped = [], []
    for tier in TIERS[1:]:
        group = [it for it in items_for(items, (tier,)) if it[os_name].get("status") != "n/a"]
        if not group:
            continue
        if tier in PICK_ONE:
            choice = choices.get(tier, {"title": tier})
            by_option: dict[str, list[dict]] = {}
            for it in group:
                by_option.setdefault(it.get("choice", ""), []).append(it)
            if any(all(detect(it[os_name], probe).status == "ok" for it in parts) for parts in by_option.values()):
                continue   # one option is fully in place (half of one is offered, to finish it)
            if declines.is_declined(tier, choice, declined):
                skipped.append(choice.get("title", tier))
                continue
            offered.append((tier, group))
            continue
        missing = []
        for it in group:
            st = detect(it[os_name], probe).status
            if st not in ("missing", "old"):
                continue
            # A no was to installing it; one that's too old is offered whatever was said.
            if st == "missing" and declines.is_declined(it["id"], it, declined):
                skipped.append(it["name"])
            else:
                missing.append(it)
        if missing:
            offered.append((tier, missing))
    return offered, skipped


def offer_step(items: list[dict], os_name: str, choices: dict[str, dict], dry_run: bool = False,
               list_only: bool = False, inp=input, out=print, home: Path | None = None,
               probe: Probe | None = None) -> int:
    """Offer the missing, not-declined tools, ask about each as `fix` does,
    and remember each no. list_only (Claude, after `update --yes`) and
    dry_run list them and change nothing."""
    probe = probe or Probe(os_name)
    offered, skipped = offers(items, os_name, choices, probe, declines.load(home))
    if not offered:
        out("[ok] No new tools to offer.")
    elif list_only or dry_run:
        out("Tools this machine doesn't have yet:")
        for tier, group in offered:
            step = next(k for k, v in STEPS.items() if v == tier)
            title = choices.get(tier, {}).get("title", tier)
            names = ", ".join(it["name"] for it in group) if tier not in PICK_ONE else "pick one, or none"
            out(f"  - {title}: {names}   (fix --step {step})")
        if list_only and not dry_run:
            out("Claude: ask the person about these in chat. `fix --dry-run --step NAME` shows the")
            out("commands; the person runs `fix --step NAME` to answer the prompts, and a no there is remembered.")
    else:
        out("New tools you haven't said yes or no to. Each can be skipped, and a no is remembered.")
        statuses = {it["id"]: detect(it[os_name], probe) for _t, g in offered for it in g}
        decided: dict[str, dict | None] = {}
        inp, answered = answers_only(inp, decided)
        for tier, group in offered:
            choice = choices.get(tier, {"title": tier, "why": ""})
            if tier == "core":
                explain(choice, out)
                for it in group:
                    out("")
                    if it.get("blurb"):
                        out(f"{it['name']}: {it['blurb']}")
                    if ask_yes_no(f"Install {it['name']}?", inp, out):
                        decided[it["id"]] = None
                        install_item(it, os_name, False, out)
                    else:
                        decided[it["id"]] = it
            elif tier in PICK_ONE:
                picked_id = pick_one(choice, group, statuses, inp, out)
                if picked_id is None:
                    decided[tier] = choice
                    continue
                opt = next(o for o in choice.get("option", []) if o["id"] == picked_id)
                decided[tier] = choice if opt.get("installs_nothing") else None
                for ln in opt.get(f"tips_{os_name}", "").strip().splitlines():
                    out(f"  {ln}")
                for it in [i for i in group if i.get("choice") == picked_id]:
                    install_picked(it, os_name, statuses, probe, False, out, inp)
            else:
                picked = pick_tools(group, statuses, inp, out, choice=choice)
                for it in group:
                    if not (it in picked and asks_again(it, statuses)):
                        decided[it["id"]] = None if it in picked else it
                for it in picked:
                    yes = install_picked(it, os_name, statuses, probe, False, out, inp)
                    decided[it["id"]] = None if yes else it   # after its second question, as in fix
        declines.record(answered(), home)
    for it in items:
        spec = it.get(os_name, {})
        if spec.get("requires") and spec.get("status") != "n/a":
            res = detect(spec, probe)
            if res.status == "blocked":
                out(f"Not offered: {it['name']} {res.detail}")
    if skipped:
        out(f"Not offered, because you said no before: {', '.join(skipped)}. "
            f"`fix` offers them again.")
    return 0


# ---------------------------------------------------------------- main

def rules_step(dry_run: bool = False, yes: bool = False, plan: str | None = None) -> int:
    """Install the skills, then the rules (showing each change and asking first),
    and record the version. Returns an exit code.

    yes writes only the change a dry run showed, so it needs that run's id as plan.

    Skills go first: the rules hand their merge and deploy steps to ship-pr, so
    slimmed rules without the skill would drop those safeguards. If any skill
    is declined or can't be written, the rules are left as they were."""
    py = machine_status.PY
    wanted = install_rules.plan_id()   # first: a folder that can't be known stops it before any write
    if yes and not dry_run and wanted and plan != wanted:
        if plan:
            print("This isn't the change the person said yes to: a rules or skill file, or this checkout,")
            print("has changed since that preview. Nothing was written.")
        else:
            print("rules --yes needs the id of the change the person said yes to, as --plan ID.")
            print("Nothing was written.")
        print(f"Claude: run {py} machine_setup.py rules --dry-run again, show the person the new preview,")
        print("and only after they say yes run the line it ends with.")
        return 1
    install_rules.install_skills(dry_run=dry_run, yes=yes)
    if not dry_run and not install_rules.skills_current():
        print("The skills aren't all installed, so the rules were left as they were:")
        print(f"they point at the skills. Run `{py} machine_setup.py rules` again to finish.")
        return 1 if yes and wanted else 0
    install_rules.install(dry_run=dry_run, yes=yes)
    if dry_run:
        if wanted:
            print(f"Claude: only after the person says yes to exactly this change, run: "
                  f"{py} machine_setup.py rules --yes --plan {wanted}")
        return 0
    # Record the version only when every file now holds these rules and skills (none declined).
    if not (install_rules.all_current() and install_rules.skills_current()):
        return 1 if yes else 0
    try:
        releases.record_rules_installed()
    except OSError:
        pass
    return 0


def main(argv: list[str] | None = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS,
                        help="print what would happen; change nothing")
    parser = argparse.ArgumentParser(prog="machine_setup.py", description=__doc__.split("\n")[0],
                                     parents=[common])
    sub = parser.add_subparsers(dest="command")
    c = sub.add_parser("check", parents=[common], help="report only (default)")
    c.add_argument("--optional", action="store_true", help="also report the paid tools")
    f = sub.add_parser("fix", parents=[common], help="walk through each install choice, with explanations")
    f.add_argument("--step", choices=list(STEPS), help="run only this step")
    f.add_argument("--tools", action="store_true", help=argparse.SUPPRESS)     # old flag: every step runs now
    f.add_argument("--optional", action="store_true", help=argparse.SUPPRESS)  # old flag: every step runs now
    sub.add_parser("os", parents=[common], help="pick optional apps for the computer itself")
    r = sub.add_parser("rules", parents=[common],
                       help="install shared/rules.md and shared/skills/ for Claude Code and Codex")
    r.add_argument("--yes", action="store_true", help="write without asking (after a --dry-run was approved; needs --plan)")
    r.add_argument("--plan", metavar="ID", help="with --yes: the id of the change the dry run showed")
    sub.add_parser("permissions", parents=[common], help="add Claude Code permission rules (run it yourself)")
    u = sub.add_parser("update", parents=[common], help="show what's new, ask, then update this checkout")
    u.add_argument("--notify", action="store_true", help="only print one line if a newer release is out")
    u.add_argument("--yes", action="store_true", help="update without asking (after a --dry-run was approved)")
    u.add_argument("--to", metavar="VERSION", help="update to this release (vX.Y.Z), not the newest")
    u.add_argument("--commit", metavar="SHA", help="with --yes: the release's commit the dry run showed")
    u.add_argument("--status", action="store_true",
                   help="only list what on this machine is older than this checkout")
    u.add_argument("--offer", action="store_true",
                   help="only offer the tools this machine doesn't have and you haven't said no to")
    u.add_argument("--upgrades", action="store_true", help="only offer upgrades for the catalog's outdated tools")
    u.add_argument("--list", action="store_true", help=argparse.SUPPRESS)   # with --offer or --upgrades: list, don't ask
    h = sub.add_parser("hook", parents=[common],
                       help="add a Claude Code and Codex session-start check for new releases (run it yourself)")
    h.add_argument("--yes", action="store_true", help="write without asking")
    mh = sub.add_parser("merge-hook", parents=[common],
                        help="add a Claude Code hook that checks each PR merge first (run it yourself)")
    mh.add_argument("--yes", action="store_true", help="write without asking")
    nh = sub.add_parser("names-hook", parents=[common],
                        help="add a reminder to use names, not codes, to each message (run it yourself)")
    nh.add_argument("--yes", action="store_true", help="write without asking")
    sub.add_parser("validate", parents=[common], help="check catalog.toml and os_catalog.toml for mistakes")
    args = parser.parse_args(argv)
    args.dry_run = getattr(args, "dry_run", False)
    command = args.command or "check"

    if command == "update" and getattr(args, "notify", False):
        return releases.notify(dry_run=args.dry_run)
    if command == "rules":
        try:
            return rules_step(dry_run=args.dry_run, yes=getattr(args, "yes", False), plan=getattr(args, "plan", None))
        except ValueError as e:              # a folder that can't be known, or a rules file to fix by hand
            print(e)
            return 1
    if command == "update" and getattr(args, "status", False):
        return releases.status()
    if command == "update" and (getattr(args, "offer", False) or getattr(args, "upgrades", False)):
        os_name = current_os()
        if os_name == "other" and platform.system() == "Linux":
            os_name = "linux"   # only here: check and fix have no Linux entries to work with
        if os_name == "other":
            print("Not on Windows, macOS or Linux, so no tools to offer here.")
            return 0
        items, list_only, code = load_catalog(), getattr(args, "list", False), 0
        # Upgrades come with the offers, not as a step of update's own, so the update
        # that first brings this version, run by the older code, shows them too.
        if getattr(args, "offer", False):
            if os_name == "linux":
                print("New tools aren't offered on Linux yet, only upgrades.")
            else:
                code = offer_step(items, os_name, load_choices(), dry_run=args.dry_run, list_only=list_only)
            print("")
        return upgrades.step(items, os_name, lambda cmd: run_command(cmd, os_name), dry_run=args.dry_run,
                             list_only=list_only, everything=not getattr(args, "offer", False)) or code
    if command == "update":
        return releases.update(dry_run=args.dry_run, yes=getattr(args, "yes", False),
                               to=getattr(args, "to", None), commit=getattr(args, "commit", None))
    if command in ("permissions", "hook", "merge-hook", "names-hook") and os.environ.get("CLAUDECODE") and not args.dry_run:
        print(f"Refusing to write the {command} step from inside Claude Code: Claude doesn't change its own")
        print("settings. Run this yourself in your own terminal (--dry-run is fine from Claude).")
        return 2
    if command in ("hook", "merge-hook"):
        step = session_hook if command == "hook" else merge_hook
        try:
            codex = session_hook.codex_path() if command == "hook" else None   # before Claude's is written
            step.apply(dry_run=args.dry_run, yes=getattr(args, "yes", False))
            if command == "hook":
                session_hook.apply_codex(codex, dry_run=args.dry_run, yes=getattr(args, "yes", False))
        except ValueError as e:
            print(e)
            return 1
        return 0
    if command == "names-hook":
        try:
            names_hook.apply(dry_run=args.dry_run, yes=getattr(args, "yes", False))
        except ValueError as e:
            print(e)
            return 1
        return 0
    if command == "permissions":
        try:
            claude_permissions.apply(dry_run=args.dry_run)
        except ValueError as e:
            print(e)
            return 1
        return 0

    items = load_catalog()
    if command == "validate":
        os_items = load_catalog(OS_CATALOG)
        problems = (validate_catalog(items) + validate_choices(load_choices(), items)
                    + validate_catalog(os_items, OS_TIERS)
                    + validate_choices(load_choices(OS_CATALOG), os_items, OS_TIERS))
        for p in problems:
            print(p)
        print(f"{len(items) + len(os_items)} items, {len(problems)} problems.")
        return 1 if problems else 0

    os_name = current_os()
    if os_name == "other":
        print(f"`{command}` works only on Windows and a Mac: the tool list has no entries for this system.")
        print("On your own Linux machine, the other steps and `update` do work. See linux/README.md.")
        print("If you are Claude in a cloud session, stop: nothing you install here reaches the person's machine.")
        return 1
    print(f"machine_setup.py on {'macOS' if os_name == 'mac' else 'Windows'}")
    if command == "check":
        shown = items if getattr(args, "optional", False) else [i for i in items if i["tier"] != "optional-paid"]
        report(shown, os_name, Probe(os_name))
        print("")
        print("Nothing was changed. Run `fix` to install what's missing.")
        print("")
        releases.status()
        releases.notify(dry_run=args.dry_run, status=lambda _h: [], weekly=False)
        return 0
    if command == "os":
        os_step(os_name, dry_run=args.dry_run)
        return 0
    fix(items, os_name, args, choices=load_choices())
    return 0


if __name__ == "__main__":
    sys.exit(main())
