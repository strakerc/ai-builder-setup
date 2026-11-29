# AI builder setup (Windows and Mac)

**Straker's setup for building with Claude Code**, on Windows or on a Mac:
the terminal, Claude Code and Codex, Git, Vim, the shortcuts, and the traps
that cost time the first time round. There's one guide per operating system,
and a few files both of them use:

| Folder | What's in it |
|---|---|
| [`windows/`](windows/README.md) | The Windows guide (PowerShell 7, winget, Windows Terminal) and its scripts: `install-core-apps.ps1`, `configure-claude-permissions.ps1` |
| [`mac/`](mac/README.md) | The Mac guide (zsh, Oh My Zsh, Homebrew). No scripts yet. **Untested on a Mac so far.** |
| [`shared/`](shared/) | Files both guides use: [`my_configs.vim`](shared/my_configs.vim) (Vim settings) and [`shortcuts.md`](shared/shortcuts.md) (the `u` to `uuuuu` shortcuts) |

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
[the Mac guide](mac/README.md).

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
  doesn't change its own Claude Code permissions, even when asked: on Windows,
  `windows\configure-claude-permissions.ps1` is the user's step (see the end
  of Part 1 in the Windows guide).
