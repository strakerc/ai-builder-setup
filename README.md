# AI builder setup (Windows and Mac)

**Straker's setup for building with Claude Code**, on Windows or on a Mac:
the terminal, Claude Code and Codex, Git, Vim, the shortcuts, and the traps
that cost time the first time round. There's one guide per operating system,
and a few files both of them use:

| Folder | What's in it |
|---|---|
| [`windows/`](windows/README.md) | The Windows guide (PowerShell 7, winget, Windows Terminal), plus two old script names kept as shims for the runner |
| [`mac/`](mac/README.md) | The Mac guide (zsh, Oh My Zsh, Homebrew). **Untested on a Mac so far.** |
| [`linux/`](linux/README.md) | What works on Linux, and how to update there. No tool installs yet |
| [`machine_setup.py`](machine_setup.py) | The cross-OS setup runner (Python 3.12+, standard library only) |
| [`catalog.toml`](catalog.toml) | Everything the runner checks and installs, with how to detect and install it on each OS |
| [`os_catalog.toml`](os_catalog.toml) | The separate, optional list of apps for the computer itself (see [Optional: apps for your computer](#optional-apps-for-your-computer)) |
| [`shared/`](shared/) | Files both guides use: [`rules.md`](shared/rules.md) (working rules for Claude and Codex), [`skills/`](shared/skills/) (skills installed with the rules), [`my_configs.vim`](shared/my_configs.vim) (Vim settings) and [`shortcuts.md`](shared/shortcuts.md) (the `u` to `uuuuu` shortcuts) |
| [`LESSONS.md`](LESSONS.md) | Things that cost time once |
| [`CHANGELOG.md`](CHANGELOG.md) | What changed in each release (see [Staying up to date](#staying-up-to-date)) |
| [`tests/`](tests/) | Unit tests: `python -m unittest discover -s tests -t .` |
| [`cli_tests/`](cli_tests/) | Checks that the real Claude Code and Codex pick up what's installed, with no sign-in or usage: `python -m unittest discover -s cli_tests -t .` |
| [`evals/`](evals/ship_pr/README.md) | Behavior tests that run Claude or Codex on sample requests; each run costs usage |

## Already set up? Update

If this machine already has the setup, you don't need the steps below. From
the folder you cloned it into, run:

```powershell
python machine_setup.py update      # Windows (PowerShell)
```

```bash
python3 machine_setup.py update     # Mac or Linux
```

It shows what changed since your version and asks before updating. Then it
shows any change to the working rules and asks again, lists anything else
on this machine that the new release changed, such as a hook, with the exact
command for each, and offers tools you don't have yet and haven't said no to. Some of those you run yourself in your own
terminal, because Claude doesn't change its own settings; the list says which.
See [Staying up to date](#staying-up-to-date) for more.

## What runs on each system

| | Windows | Mac | Linux |
|---|---|---|---|
| Guide | [Windows](windows/README.md) | [Mac](mac/README.md) | [Linux](linux/README.md) |
| Type the commands in | PowerShell 7 | Terminal | Any terminal |
| Python command | `python` | `python3` | `python3` |
| `check` and `fix`: find and install tools | Yes | Yes | No |
| `os`: optional apps for the computer | Yes | Yes | No |
| `rules`, `permissions`, `hook`, `merge-hook`, `names-hook` | Yes | Yes | Yes |
| `update` | Yes | Yes | Yes, without offers of new tools |
| Upgrade offers in `update` | winget and npm | Homebrew and npm | Homebrew and npm |

The unit tests run on all three for every PR.

## New machine

Get the repo first, then run every command from its root folder unless a
step says otherwise:

```bash
git clone https://github.com/strakerc/ai-builder-setup
cd ai-builder-setup
```

## Step 0: Detect the OS

Work out which machine you're on before anything else, then follow only that
guide.

The quick way, from the repo's root folder:

```powershell
pwsh -NoProfile -File .\setup.ps1      # Windows (PowerShell)
```

```bash
sh ./setup.sh                          # Mac or Linux
```

Each one prints which guide to follow, and says so if you ran the wrong one
for this OS.

Or check by hand:

| Where you are | Run | Windows | Mac | Linux |
|---|---|---|---|---|
| PowerShell 7 | `$IsWindows` | `True` | `False` | `False` |
| Windows PowerShell 5.1 | `$env:OS` | `Windows_NT` | (Windows only) | (Windows only) |
| zsh, bash or Git Bash | `uname -s` | `MINGW64_NT-...` | `Darwin` | `Linux` |

Then go to [the Windows guide](windows/README.md),
[the Mac guide](mac/README.md) or [the Linux guide](linux/README.md). Each one
gets you to Python 3.12+ first.

## Step 1: Run the setup runner

From the repo's root folder (on a Mac or Linux, type `python3` instead of
`python`; on Linux, start at the third step):

1. **See what's missing.** This changes nothing:

   ```powershell
   python machine_setup.py check
   ```

2. **Install it.** `fix` walks through each choice in turn: y/n for each
   missing core tool, then pick-lists for coding tools (Claude, Codex,
   OpenCode, Zed, Orca), optional extras (Docker, which asks y/n once more
   after you pick it, and tear, a bug-finding skill), and paid tools (Cursor,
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
   those files. It also installs the skills in
   [`shared/skills/`](shared/skills/) for both agents, such as `ship-pr`,
   which holds the step-by-step merge, CI and deploy procedures the rules
   point to. The skills go in first; if you decline one, the rules are left
   as they were, since they rely on it. It shows the change to each file
   and asks y/n before writing it, because every repo on the machine reads
   these files:

   ```powershell
   python machine_setup.py rules
   ```

4. **Add Claude Code's permission rules. The person runs this, not Claude.**
   It lets Claude push and install without being refused in auto mode,
   keeps force pushes and destructive git (`reset --hard`, `clean`,
   `restore`, `checkout -- <path>`, `branch -D` or `--delete --force`,
   dropping stashes, `gh repo delete`) behind a prompt you can still approve, and backs up `~/.claude/settings.json` first. Then start
   a new Claude session.

   These rules match the command as Claude writes it, so an unusual
   spelling (`git -C . reset --hard`) gets past them, and they don't apply
   in Codex. For a stricter block, Matt Pocock's `git-guardrails-claude-code`
   skill adds a hook, but it blocks every `git push` too, which stops the
   PR flow in these rules. Leave Claude Code's built-in git instructions on
   (`includeGitInstructions`): turning them off also drops their git safety
   advice.

   ```powershell
   python machine_setup.py permissions
   ```

5. **Optional: hear about new releases when a Claude or Codex session starts.**
   Ask first; skip it if the person doesn't want it. **The person runs
   this, not Claude**, because it writes `~/.claude/settings.json` and, if
   Codex is set up, `~/.codex/hooks.json`. It adds a session-start hook that
   checks GitHub at most once a week, prints one line when a newer release is
   out, and prints nothing otherwise. The step first has Claude Code run a
   harmless test hook, to check that it can start hooks without a shell. If
   it can't, the hook is added as a shell command instead:

   ```powershell
   python machine_setup.py hook
   ```

   Codex skips a new hook until you trust it: run `codex` in a terminal
   (the Codex CLI; the ChatGPT and Codex desktop apps don't have this),
   type `/hooks` and trust the update check.

6. **Optional: check each PR merge before it runs.** Ask first; skip it if
   the person doesn't want it. **The person runs this, not Claude**, because
   it writes `~/.claude/settings.json`. It adds a hook that runs before each
   command Claude types. When the command merges a PR (`gh pr merge`, or
   `gh api` on a PR's merge endpoint), the hook blocks a merge that isn't
   pinned to a commit, is behind its base, or uses `--admin` or
   `--delete-branch`. On a base with a merge queue, being behind is fine and
   only a conflict is blocked. It asks the person about any check that failed,
   is pending or was cancelled, about a PR with no checks when the repo
   requires some or the branch was just pushed, and when it can't reach GitHub
   or can't tell which repository the merge is for. Other commands pass
   straight through:

   ```powershell
   python machine_setup.py merge-hook
   ```

   It backs up the merge rules in `ship-pr`; it doesn't replace them. It sees only the
   command Claude types, so a script that merges by itself gets past it, and
   it does nothing in Codex. If Python moves (after an upgrade, say) or you move
   this repo's folder, the hook can't start, and Claude Code 2.1.295 or newer
   then blocks `gh` commands until you run this step again. To turn the hook off, delete its entries
   under `PreToolUse` in `~/.claude/settings.json`; each one ends in
   `--from-ai-builder-setup`.

7. **Optional: remind agents to use names, not codes.** Ask first; skip it if
   the person doesn't want it. **The person runs this, not Claude**, because it
   writes `~/.claude/settings.json` and, if Codex is set up,
   `~/.codex/hooks.json`. The rules already say to name things in words, but
   one line in a long file is easily missed. This hook repeats it with each
   message, so an agent says what a PR or an option is, not only its number. It
   costs that one line of context each time:

   ```powershell
   python machine_setup.py names-hook
   ```

   Codex needs you to trust it, as in step 5. To turn it off, delete its entry
   under `UserPromptSubmit` in each file; it ends in
   `--from-ai-builder-setup-names`.

Every step takes `--dry-run`, and every step is safe to run again.

### Optional: apps for your computer

The steps above set up the computer for building with AI. This one is for the
computer itself, and it's separate: run it with or without the rest. It lists
the apps for your system and installs only the numbers you type:

```powershell
python machine_setup.py os
```

| System | Apps |
|---|---|
| Windows | XMeters (CPU, memory, disk and network in the taskbar; may not show on the normal Windows 11 taskbar), ShareX (scrolling screenshots, free) |
| Mac | iStat Menus (system monitor, paid), BetterTouchTool (keyboard shortcuts, paid), Thaw (hides extra menu bar icons, free), Shottr (scrolling screenshots, free) |

`check`, `fix` and `update` never list, offer or upgrade these. The list is
[`os_catalog.toml`](os_catalog.toml).

### What works in each tool

Some of this only exists in one agent. A "No" means that tool doesn't get it.

<!-- tool-table:start -->
| What | Claude Code | Codex |
|---|---|---|
| Working rules (`rules`) | Yes | Yes |
| Skills that go with the rules (`rules`) | Yes | Yes |
| Permission rules (`permissions`) | Yes | No |
| Weekly update notice (`hook`) | Yes | Yes, once you trust it with `/hooks` in the CLI |
| Check before each PR merge (`merge-hook`) | Yes | No |
| Reminder to use names, not codes (`names-hook`) | Yes | Yes, once you trust it with `/hooks` in the CLI |
| find-skills (shared agent skill) | Yes | Yes |
| Matt Pocock's skills (Claude Code plugin) | Yes | No |
| Impeccable (Claude Code plugin) | Yes | No |
| tear (shared agent skill) | Yes | Yes |
<!-- tool-table:end -->

## Staying up to date

This setup is released with version numbers. Each release has a section in
[`CHANGELOG.md`](CHANGELOG.md), and [the releases page](https://github.com/strakerc/ai-builder-setup/releases)
lists them. You'll hear about a new one three ways: `check` ends with a line
about it, the session-start hook (step 5) tells Claude or Codex at most once a
week (the first session to start that week gets the line), or you can look
yourself:

```powershell
python machine_setup.py update
```

`update` does the whole upgrade, in this order:

1. Shows what changed since your version and asks before it moves this
   checkout to the new release. `update --dry-run` shows the notes and
   changes nothing but the list of release tags git keeps. If you moved the
   checkout yourself with `git pull`, the next `update` still shows the notes
   you haven't seen.
2. Runs the rules step, which shows any change to the working rules and
   skills and asks again. If `CLAUDE_CONFIG_DIR` or `CODEX_HOME` is set, every
   step uses that folder.
3. Lists anything else on this machine that's now older than the checkout:
   the permission rules, the session-start hook (in Claude Code or Codex) and
   the merge hook. It only lists the ones this machine already has, each with
   its command and who runs it. `update --status` shows just this list, and
   `check` ends with it too. Below it come leftovers from earlier versions,
   such as a skill that loads twice or a hook whose file is gone, each with how
   to fix it. The setup never moves or deletes those itself.
4. Offers the tools this machine doesn't have, the same way `fix` does:
   new ones a release added, and ones you never answered. It goes by what's
   on the machine now, so something you installed by hand counts. It skips
   anything you said no to before, in `fix` or here, and names what it
   skipped. A skipped tool comes back only if its description in the catalog
   changes. `update --offer` runs just this step, and `update --offer
   --dry-run` lists the offers without asking.
5. Offers an upgrade for each catalog tool that Homebrew, winget or npm says is
   outdated, one question at a time. If you have a tool twice, say from npm and
   winget, it goes by the copy that runs. A new major version is marked. Pinned
   tools, and apps that update themselves, are left alone. A tool this session
   is using is listed with its command for you to run later. After an upgrade it
   checks which version runs, and says so if another copy still comes first. A
   no holds until that tool's next version. `update --upgrades` runs just this step, and also
   asks again about the versions you said no to.

**Changed your mind about a tool you said no to?** Run `fix` (or
`fix --step NAME`): it offers everything that's missing, whatever you said
before, and a yes there clears the no. A no is remembered only on the
machine where you said it, in `~/.ai-builder-setup/state.json`.

The line after the working rules' start marker records the release they
came from and a hash of them, such as
`<!-- machine-setup:rules:version v1.4.0 sha256:... -->`.
The rules step uses it to tell older rules (offers the new ones; the same
rules from an earlier release count as up to date), rules
edited by hand (says so, shows the difference and asks) and newer rules from
a newer clone (leaves them alone). A block with no version line counts as
older, unless the rules already match, in which case the next rules step
only offers to add the version line.

**Coming from 1.4.0 or older?** Those releases' `update` stops after step 2,
so once it has updated, run `python machine_setup.py update` again: on the
latest release it goes straight to steps 3 to 5. From then on
the session-start hook's weekly line also says when anything here is older than the
checkout, such as rules that releases before 1.3.1 didn't refresh.

Releases are made by [release-please](https://github.com/googleapis/release-please):
each merge to `main` with a Conventional Commit message (`feat: ...`,
`fix: ...`, `docs: ...`) updates a release PR, and merging that PR tags the
release. `chore:`, `ci:`, `test:` and `refactor:` merges don't make a release
on their own.

What `update` shows comes from the "Release note" section of each PR's
description: one plain sentence per change, saying what's different for the
person reading it. release-please uses those sentences in place of the PR's
title, so squash-merge every PR. An empty section falls back to the title. A
note release-please can't read would drop the change from the release without
an error, so the `release-note` check fails the PR first. To fix a note after
the merge but before the release, edit the merged PR's description and rerun
the `release-please` workflow.
A `Release-As: 2.0.0` line goes in that section too, since the merge commit's
message isn't read when the section has a note.

The rules, skills and PR template change how agents work, so a change to
them is a release even when no code changes. Use `feat:` when it adds or
changes behavior (a new rule, a different PR format), `fix:` when it corrects
one, and `docs:` for wording that changes nothing an agent does. Never use
`chore:` for them: it would leave every machine on the old rules.

## If Claude is running this setup

These apply on every system. Each guide adds its own details.

- **Install on the user's machine, never in Claude's cloud sandbox.** Every
  install and sign-in (`winget` or `brew`, `npm`, `gh auth login`,
  `git config`, the Claude Code installer, and so on) runs on the user's own
  computer, in their own terminal. A Claude session started from
  claude.ai, the phone app or the web runs in a Linux container in the cloud.
  Anything installed there vanishes with the container and changes nothing on
  the user's machine.
- **Check where you are before the first install.** In a shell, `uname -s`
  must print `Darwin` (Mac) or `MINGW64_NT-...` (Windows, Git Bash). In
  PowerShell, `[Environment]::OSVersion.VersionString` must start with
  `Microsoft Windows`. If it says `Linux`, treat it as the sandbox unless the
  user has said this is their own Linux machine. `CLAUDE_CODE_REMOTE` set to
  `true`, or a home folder like `/root` or `/home/user`, means the sandbox
  whatever they said. Stop there and don't install anything. Reach
  the machine instead: start a Remote Control session on it, or use a session
  opened in the desktop app on it. If neither is possible, give the user the
  commands to paste into their own terminal.
- **Run the commands yourself, including logins.** Start `gh auth login` and
  the like with the flags the guide gives, and hand the user only the browser
  step (a code to paste, an Authorize button). Do the GitHub login and the Git
  identity step during onboarding, not later when a push fails.
- **Updating.** When the session-start hook says a new release is out, run
  `python machine_setup.py update --dry-run`, show the user the notes, and
  run the `update --yes --to vX.Y.Z` line it prints only after they say yes,
  so a release published in between isn't installed unseen. If `update --yes` is
  refused, the checkout is 1.4.0 or older: ask the user to run plain
  `update` in their own terminal. `--yes` updates the checkout,
  shows the rules change as a dry run (after a second yes, run the
  `rules --yes --plan ...` line it ends with; no line means no change),
  lists anything else to redo, and lists tools to offer and upgrades: ask the
  user about those in chat, and run an upgrade's line only after a yes to that
  tool. Never run a bare `brew upgrade` or `winget upgrade --all`. Give the user the commands marked as
  theirs; don't run them.
- **Leave y/n prompts and permissions to the user.** Ask in chat which missing
  apps to install (the same goes for `os`) rather than answering a script's prompts yourself. For the
  rules step, run `python machine_setup.py rules --dry-run`, show the user
  the change, and only after they say yes run the `rules --yes --plan ...`
  line it ends with. If a file changed in between, that line writes nothing:
  show the new preview and ask again. Claude
  doesn't change its own Claude Code settings, even when asked:
  `python machine_setup.py permissions`, `hook`, `merge-hook` and `names-hook`
  are the user's steps (Steps 4 to 7 above), and the runner refuses to write them
  from inside Claude Code.
