# AI builder setup (Windows and Mac)

**Straker's setup for building with Claude Code**, on Windows or on a Mac:
the terminal, Claude Code and Codex, Git, Vim, the shortcuts, and the traps
that cost time the first time round. There's one guide per operating system,
and a few files both of them use:

| Folder | What's in it |
|---|---|
| [`windows/`](windows/README.md) | The Windows guide (PowerShell 7, winget, Windows Terminal), plus two old script names kept as shims for the runner |
| [`mac/`](mac/README.md) | The Mac guide (zsh, Oh My Zsh, Homebrew). **Untested on a Mac so far.** |
| [`machine_setup.py`](machine_setup.py) | The cross-OS setup runner (Python 3.12+, standard library only) |
| [`catalog.toml`](catalog.toml) | Everything the runner checks and installs, with how to detect and install it on each OS |
| [`shared/`](shared/) | Files both guides use: [`rules.md`](shared/rules.md) (working rules for Claude and Codex), [`my_configs.vim`](shared/my_configs.vim) (Vim settings) and [`shortcuts.md`](shared/shortcuts.md) (the `u` to `uuuuu` shortcuts) |
| [`LESSONS.md`](LESSONS.md) | Things that cost time once |
| [`tests/`](tests/) | Unit tests: `python -m unittest discover -s tests -t .` |

Run every command from the repo's root folder unless a step says otherwise.

## Step 0: Detect the OS

Work out which machine you're on before anything else, then follow only that
guide.

The quick way, from the repo's root folder:

```powershell
pwsh -NoProfile -File .\setup.ps1      # Windows (PowerShell)
```

```bash
sh ./setup.sh                          # Mac (Terminal), or Git Bash
```

Each one prints which guide to follow, and says so if you ran the wrong one
for this OS.

Or check by hand:

| Where you are | Run | Windows | Mac |
|---|---|---|---|
| PowerShell 7 | `$IsWindows` | `True` | `False` |
| Windows PowerShell 5.1 | `$env:OS` | `Windows_NT` | (5.1 only exists on Windows) |
| zsh, bash or Git Bash | `uname -s` | `MINGW64_NT-...` | `Darwin` |

Then go to [the Windows guide](windows/README.md) or
[the Mac guide](mac/README.md). Each one gets you to Python 3.12+ first.

## Step 1: Run the setup runner

From the repo's root folder (on a Mac, type `python3` instead of `python`):

1. **See what's missing.** This changes nothing:

   ```powershell
   python machine_setup.py check
   ```

2. **Install it.** `fix` walks through each choice in turn: y/n for each
   missing core tool, then pick-lists for coding tools (Claude, Codex,
   OpenCode, Zed, Orca), optional extras (Docker), and paid tools (Cursor,
   CodeRabbit), then a secrets manager (Bitwarden by default, 1Password,
   Infisical, or none), then, on Windows, which shell Windows Terminal opens
   (PowerShell 7 by default, or leave it), then shell history (the built-in Ctrl+R by default,
   Atuin, or none). Each step explains what it's deciding and every one
   can be skipped. `--step NAME` runs just one; `--dry-run` shows the
   commands without running them.

   ```powershell
   python machine_setup.py fix
   ```

3. **Install the working rules** for Claude Code and Codex
   ([`shared/rules.md`](shared/rules.md)) into `~/.claude/CLAUDE.md` and
   `~/.codex/AGENTS.md`, between marker lines, keeping anything else in
   those files:

   ```powershell
   python machine_setup.py rules
   ```

4. **Add Claude Code's permission rules. The person runs this, not Claude.**
   It lets Claude push and install without being refused in auto mode,
   keeps force pushes behind a prompt, and backs up `~/.claude/settings.json`
   first. Then start a new Claude session.

   ```powershell
   python machine_setup.py permissions
   ```

Every step takes `--dry-run`, and every step is safe to run again.

## If Claude is running this setup

These apply on both operating systems. Each guide adds its own details.

- **Install on the user's machine, never in Claude's cloud sandbox.** Every
  install and sign-in (`winget` or `brew`, `npm`, `gh auth login`,
  `git config`, the Claude Code installer, and so on) runs on the user's own
  Windows PC or Mac, in their own terminal. A Claude session started from
  claude.ai, the phone app or the web runs in a Linux container in the cloud.
  Anything installed there vanishes with the container and changes nothing on
  the user's machine.
- **Check where you are before the first install.** In a shell, `uname -s`
  must print `Darwin` (Mac) or `MINGW64_NT-...` (Windows, Git Bash). In
  PowerShell, `[Environment]::OSVersion.VersionString` must start with
  `Microsoft Windows`. `Linux`, or a home folder like `/root` or `/home/user`,
  means you're in the sandbox. Stop and don't install anything there. Reach
  the machine instead: start a Remote Control session on it, or use a session
  opened in the desktop app on it. If neither is possible, give the user the
  commands to paste into their own terminal.
- **Run the commands yourself, including logins.** Start `gh auth login` and
  the like with the flags the guide gives, and hand the user only the browser
  step (a code to paste, an Authorize button). Do the GitHub login and the Git
  identity step during onboarding, not later when a push fails.
- **Leave y/n prompts and permissions to the user.** Ask in chat which missing
  apps to install rather than answering a script's prompts yourself. Claude
  doesn't change its own Claude Code permissions, even when asked:
  `python machine_setup.py permissions` is the user's step (Step 4 above),
  and the runner refuses to write it from inside Claude Code.
