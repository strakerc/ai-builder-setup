#!/usr/bin/env python3
"""sync_worker_secrets.py: copy Cloudflare Worker secrets from Bitwarden into wrangler.

Values go from `bw` straight into `wrangler secret bulk` on stdin, as one JSON
object per Worker. Nothing is printed, written to disk, or put on a command
line, so no value lands on screen, in a file, or in shell history. (Piping a
value into `wrangler secret put` from PowerShell adds a line ending; bulk on
stdin doesn't.)

  1. Sign in once:   bw login
  2. Each session:   $env:BW_SESSION = bw unlock --raw          (PowerShell)
                     export BW_SESSION="$(bw unlock --raw)"     (Mac / Git Bash)
  3. Check the plan: python tools/sync_worker_secrets.py MAP.toml
  4. Upload:         python tools/sync_worker_secrets.py MAP.toml --apply

Without --apply it only checks that every Bitwarden item exists and has a
value, and says what it would upload where. --worker NAME limits it to one
Worker. See shared/worker-secrets.example.toml for the map format.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path


def load_map(path: Path) -> tuple[Path, list[dict]]:
    with open(path, "rb") as f:
        data = tomllib.load(f)
    raw = Path(os.path.expanduser(data.get("workers_root", ".")))
    root = (raw if raw.is_absolute() else path.parent / raw).resolve()
    secrets = data.get("secret", [])
    problems = []
    for n, s in enumerate(secrets, 1):
        for key in ("worker", "name", "item"):
            if not s.get(key):
                problems.append(f"secret #{n}: missing {key}")
    if problems:
        raise ValueError("\n".join(problems))
    return root, secrets


def bw_value(item: str, field: str, run=subprocess.run) -> str:
    """Read one value from Bitwarden. Raises LookupError with a message that never holds the value."""
    r = run([BW, "get", "item", item], capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        msg = (r.stderr or "").strip().splitlines()
        raise LookupError(msg[-1] if msg else f"bw exited {r.returncode}")
    try:
        data = json.loads(r.stdout)
    except ValueError:
        raise LookupError("bw returned something that isn't JSON") from None
    if field == "password":
        value = (data.get("login") or {}).get("password")
    elif field == "notes":
        value = data.get("notes")
    else:
        value = next((f.get("value") for f in data.get("fields") or [] if f.get("name") == field), None)
    if not value:
        raise LookupError(f"item has no {field!r} value")
    return value.rstrip("\r\n")


def find_bw() -> str | None:
    return shutil.which("bw")


def npx() -> str:
    return "npx.cmd" if os.name == "nt" else "npx"


BW = "bw"


def main(argv: list[str] | None = None, run=subprocess.run, out=print) -> int:
    global BW
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("map", type=Path, help="TOML file listing worker, name and Bitwarden item")
    p.add_argument("--apply", action="store_true", help="upload; without it, only check")
    p.add_argument("--worker", help="only this Worker")
    args = p.parse_args(argv)

    try:
        root, secrets = load_map(args.map)
    except (OSError, ValueError, tomllib.TOMLDecodeError) as e:
        out(f"Can't read {args.map}: {e}")
        return 1
    if args.worker:
        secrets = [s for s in secrets if s["worker"] == args.worker]
        if not secrets:
            out(f"No secrets listed for Worker {args.worker!r}.")
            return 1

    found = find_bw()
    if not found:
        out("bw (the Bitwarden CLI) isn't on PATH. Install it with: python machine_setup.py fix --step secrets")
        return 1
    BW = found
    if not os.environ.get("BW_SESSION"):
        out("Bitwarden is locked. Unlock it first:")
        out("  PowerShell: $env:BW_SESSION = bw unlock --raw")
        out('  Mac/bash:   export BW_SESSION="$(bw unlock --raw)"')
        return 1

    by_worker: dict[str, dict[str, str]] = {}
    failed = 0
    for s in secrets:
        try:
            value = bw_value(s["item"], s.get("field", "password"), run=run)
        except LookupError as e:
            out(f"  [missing] {s['worker']}: {s['name']} <- {s['item']!r}: {e}")
            failed += 1
            continue
        by_worker.setdefault(s["worker"], {})[s["name"]] = value
        out(f"  [ok]      {s['worker']}: {s['name']} <- {s['item']!r}")

    if failed:
        out(f"\n{failed} secret(s) couldn't be read from Bitwarden. Nothing was uploaded.")
        return 1
    if not args.apply:
        out("\nCheck only. Run again with --apply to upload these.")
        return 0

    code = 0
    for worker, values in by_worker.items():
        cwd = root / worker
        if not cwd.is_dir():
            out(f"\n{worker}: folder {cwd} not found; skipped.")
            code = 1
            continue
        out(f"\n{worker}: uploading {', '.join(sorted(values))}")
        # Run from inside the Worker's folder so wrangler reads its wrangler.toml (and account pin).
        r = run([npx(), "wrangler", "secret", "bulk"], input=json.dumps(values), text=True,
                encoding="utf-8", cwd=cwd, capture_output=True)
        # wrangler doesn't echo values, but keep its output short and to the point anyway.
        tail = [ln for ln in (r.stdout + r.stderr).splitlines() if ln.strip()][-3:]
        for ln in tail:
            out(f"  {ln}")
        if r.returncode != 0:
            out(f"  Failed (exit {r.returncode}).")
            code = 1
    return code


if __name__ == "__main__":
    sys.exit(main())
