# Mac Terminal + Claude Code Setup

This is the Mac guide. On Windows, use the [Windows guide](../windows/README.md)
instead; the [repo README](../README.md) explains how to tell which one you
need.

> **Untested on a Mac yet.** This guide is written up from Straker's blog post
> [So, you want to be an AI builder? Part 1: Get your computer setup](https://strakercarryer.com/posts/so-you-want-to-be-a-builder-part-1/),
> not yet run end to end from this repo. If a step doesn't match what you see,
> trust the Mac and fix the guide.

**Straker's Mac setup.** Mac and Linux are still the most comfortable places
to build. If you're coming from Windows, most of the early steps are about
making a Mac stop feeling foreign.

### Scope and assumptions

- **A recent macOS on Apple silicon.** Homebrew paths below are the Apple
  silicon ones (`/opt/homebrew`). On an Intel Mac they're under `/usr/local`.
- **zsh is the shell.** It's the macOS default; Oh My Zsh sits on top of it.
- Commands that use files from this repo assume you're in the repo's root
  folder.
- **If Claude is running this setup**, read
  [If Claude is running this setup](../README.md#if-claude-is-running-this-setup)
  in the repo README first. Steps 1 to 3 are clicks in System Settings and
  third-party apps: Claude should walk the user through them rather than
  attempt them.

`cmd + space` opens Spotlight search, the Mac's version of pressing the
Windows key. Most steps below start there.

---

## 1. Keyboard

Open Spotlight, search **Keyboard**, and open the Keyboard settings.

- **Key repeat rate: all the way to Fast**, and **Delay until repeat: short**.
  The default makes holding Delete crawl, which hurts in Terminal and Vim.
  Even the maximum feels slow.
- **Modifier keys** (Keyboard Shortcuts, then Modifier Keys): if you use an
  external keyboard laid out for Windows, remap so the keys under your thumbs
  do what your fingers expect. Pick the keyboard from the menu at the top of
  that panel first. Don't remap Control away: `ctrl + c` is how you stop a
  command in Terminal and interrupt Claude.

## 2. Windows-style hotkeys

macOS has window snapping but no good keyboard shortcuts for it.
**[BetterTouchTool](https://folivora.ai/)** fills the gap (it's paid; the
lifetime licence really is lifetime). `python3 machine_setup.py os`, from the
repo's root folder, can install it once sections 5 and 6 are done. Set up these
shortcuts:

| Shortcut | Does | Windows equivalent |
|---|---|---|
| Option + Left / Right | Snap the window to the left / right half | Windows + Left / Right |
| Option + Up | Make the window fill the screen | Windows + Up |
| Option + Down | Put the window back to its old size | Windows + Down |
| Option + L | Lock the screen | Windows + L |
| Cmd + E | Open the emoji picker | Windows + . |
| Option + S | Screenshot of a selected area | Windows + Shift + S |

Or import them all at once. [`bettertouchtool.bttpreset`](bettertouchtool.bttpreset)
has these shortcuts and the rest of Straker's BetterTouchTool settings, such as
window snapping and trackpad options. **Importing it can change settings you
already have**, so if you've used BetterTouchTool before, export your own preset
first.

1. From the repo's root folder, make a copy with your username in it, for the
   folder screenshots are saved to:

   ```zsh
   sed "s/YOUR_NAME/$USER/g" mac/bettertouchtool.bttpreset > ~/Downloads/bettertouchtool.bttpreset
   mkdir -p ~/Desktop/Screenshots ~/Pictures/Screenshots
   ```

2. In BetterTouchTool, open the presets menu, choose Import, and pick the
   copy in Downloads.

Notes:

- The emoji shortcut deliberately isn't the system one: Claude and Wispr
  Flow use that combination, so give BetterTouchTool its own.
- If screenshots don't save where you expect, set the location in the macOS
  screenshot toolbar (`cmd + shift + 5`, then Options). It overrides the
  BetterTouchTool setting.
- **[Shottr](https://shottr.cc/)** (free) adds scrolling screenshots, for
  when you need to give Claude a whole page of context. `python3
  machine_setup.py os` offers it too.

**Stop windows triggering Mission Control when you drag them to the top of
the screen.** In System Settings, Desktop & Dock, turn off **Drag windows to
top of screen to enter Mission Control**. If you still want Mission Control
on a gesture, put it on a Hot Corner (same panel, Hot Corners).

## 3. Menu bar icons hiding behind the notch

On a MacBook with a notch, menu bar icons that don't fit don't move left:
they disappear behind the notch. Fix it with a menu bar manager (for example
[Thaw](https://github.com/thaw-app/Thaw) or
[Ice](https://github.com/jordanbaird/Ice), both free, or Bartender, paid) that
tucks the extras away. Pick one. `python3 machine_setup.py os` offers
Thaw, which needs macOS 26 or newer, and iStat Menus, which shows CPU, memory
and network in the menu bar.

## 4. Terminal, Oh My Zsh and `~/.zshrc`

Pin Terminal to the Dock: you'll live in it. Then install
[Oh My Zsh](https://ohmyz.sh/) to make it readable:

```zsh
sh -c "$(curl -fsSL https://raw.githubusercontent.com/ohmyzsh/ohmyzsh/master/tools/install.sh)"
```

That gives you a `~/.zshrc` to edit. Open it (`vim ~/.zshrc`, or
`open -e ~/.zshrc` for TextEdit) and add these at the end.

**nvm**, if you use it to manage Node versions. These are the loader lines
nvm's own installer tells you to add:

```zsh
export NVM_DIR="$HOME/.nvm"
[ -s "$NVM_DIR/nvm.sh" ] && \. "$NVM_DIR/nvm.sh"  # This loads nvm
[ -s "$NVM_DIR/bash_completion" ] && \. "$NVM_DIR/bash_completion"  # This loads nvm bash_completion
```

**Straker's ridiculous shortcuts**: `u` goes up a folder, `uu` two, up to
`uuuuu`. The same shortcuts exist for Windows; both versions are in
[`shared/shortcuts.md`](../shared/shortcuts.md).

```zsh
# Straker's ridiculous shortcuts: go up 1-5 folders
alias u="cd ../"
alias uu="cd ../.."
alias uuu="cd ../../.."
alias uuuu="cd ../../../.."
alias uuuuu="cd ../../../../.."
```

Reload without opening a new tab:

```zsh
source ~/.zshrc
```

## 5. Homebrew

[Homebrew](https://brew.sh/) is the Mac package manager; most installs below
are one `brew install` line. Install it:

```zsh
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

**Then run the commands it prints at the end.** They add Homebrew to your
PATH in `~/.zprofile` (on Apple silicon, a line that evals
`/opt/homebrew/bin/brew shellenv`). Skip them and `brew` isn't found in a
new tab. Check with:

```zsh
brew --version
```

## 6. Python and the setup runner

The repo's cross-OS runner, `machine_setup.py`, installs most of what's
left: Git and the GitHub CLI (with gh-stack), jq, mise, direnv, Go, FFmpeg,
Node.js, Mermaid CLI, dbmate, libpq, tmux, Bun, Firefox, VS Code, Ghostty,
the find-skills skill, and the Matt Pocock and Impeccable Claude Code
plugins. It then offers, as explained pick-lists you can skip, the coding
tools (Claude, Codex, OpenCode, Zed, Orca), optional extras (Docker
Desktop, which asks y/n once more after you pick it, and tear, a skill that
finds timing bugs),
paid tools (Cursor, CodeRabbit), a secrets manager
(Bitwarden by default, 1Password, Infisical, or none), and shell history.
The full list, with the Homebrew name for each, is [`catalog.toml`](../catalog.toml).

The shell history step offers zsh's built-in Ctrl+R (the default, installs
nothing; `fix` prints the `HISTSIZE`, `SAVEHIST` and `setopt` lines worth
adding to `~/.zshrc` if you don't use Oh My Zsh), or
[Atuin](https://atuin.sh/) (`brew install atuin`), a full-screen search over
every command from every terminal. For Atuin, `fix` runs
`atuin setup --only --shell-history --shells zsh --sync off`, which adds
`eval "$(atuin init zsh)"` to `~/.zshrc` and leaves sync off: nothing leaves
the Mac until you run `atuin setup --sync cloud` yourself. Atuin also takes
the up arrow; `atuin setup --no-up-arrow` gives it back.

It needs Python 3.12 or newer. The `python3` that comes with macOS is older,
so install one first:

```zsh
brew install python@3.13
python3 --version
```

Then, from the repo's root folder:

```zsh
python3 machine_setup.py check            # report only, changes nothing
python3 machine_setup.py fix              # walks through every choice, each with an explanation
python3 machine_setup.py fix --step tools # just one step: core, tools, extras, paid, secrets, shell or history
python3 machine_setup.py rules            # working rules into ~/.claude/CLAUDE.md and ~/.codex/AGENTS.md (asks first)
python3 machine_setup.py permissions      # Claude Code permission rules: run this one yourself
python3 machine_setup.py hook             # optional: a session-start note when a new release is out (yourself)
python3 machine_setup.py update           # later: see what's new and update
```

Add `--dry-run` to any of them to see the commands without running them.
The repo README's [Step 1](../README.md#step-1-run-the-setup-runner) says
what each step does.

The coding tools pick-list has the Claude desktop app, Claude Code, the
Codex desktop app (the `chatgpt` cask; not yet confirmed on a Mac), the Codex
CLI, OpenCode (CLI and desktop app) and [Orca](https://orca.dev/). Picking
Orca also installs its computer-use and orchestration skills. Orca sets up
its own Claude Code, Codex and OpenCode hooks and status (Settings > Agents).
Two things are by hand: computer-use (beta) needs Accessibility and Screen
Recording for Orca in System Settings > Privacy & Security, and orchestration
has to be turned on in Orca Settings > Experimental.

## 7. Claude Code (and an editor)

The runner installs Claude Code if you pick it. By hand, it's:

```zsh
brew install --cask claude-code
claude --version
```

For an editor, VS Code and Cursor both work (Cursor is a paid fork of VS
Code). Set a colour scheme you can read before anything else; Straker uses
Solarized Dark. Claude Code also has its own desktop app, and OpenCode is
another option.

## 8. Git and your private email

```zsh
brew install git
```

Then set your identity. On GitHub with a personal account, keep your real
address out of commits: in GitHub, Settings, Emails, turn on **Keep my email
addresses private** and **Block command line pushes that expose my email**,
then use the `...@users.noreply.github.com` address GitHub shows you there.

```zsh
git config --global user.name "Your Name"
git config --global user.email "12345678+you@users.noreply.github.com"
```

To push over SSH you'll also need a key: see GitHub's
[SSH instructions](https://docs.github.com/en/authentication/connecting-to-github-with-ssh)
(or your Git host's equivalent).

## 9. Vim

Don't hand-roll a vimrc: use [amix/vimrc](https://github.com/amix/vimrc).

```zsh
git clone --depth=1 https://github.com/amix/vimrc.git ~/.vim_runtime
sh ~/.vim_runtime/install_awesome_vimrc.sh
```

Then your own config on top. It's the same file the Windows guide uses,
[`shared/my_configs.vim`](../shared/my_configs.vim) (three NERDTree
settings: open NERDTree on the left at startup with the cursor in your file,
and quit when it's the last window left). From the repo's root folder:

```zsh
cp shared/my_configs.vim ~/.vim_runtime/my_configs.vim
```

## 10. Optional: move Claude Cowork sessions from an old Mac

The desktop app keeps Cowork sessions locally and there's no official
migration. To carry them over:

1. Quit Claude Desktop on the new Mac.
2. Copy `~/Library/Application Support/Claude/local-agent-mode-sessions`
   from the old Mac (a cloud drive works).
3. Merge its contents into the same folder on the new Mac. Don't overwrite
   sessions that are already there.
4. Relaunch Claude Desktop. The sessions should appear in Cowork.

Projects don't come across: recreate them from the context files in their
folders. Your connectors follow your account. (Using Cowork through claude.ai
and the mobile app avoids all this, since sessions are saved in the cloud.)

## 11. Optional: Mermaid CLI for diagrams

If Claude draws Mermaid diagrams for you, the CLI lets it render and check
its own output instead of you screenshotting each attempt:

```zsh
brew install mermaid-cli
```

If rendering fails because Chrome headless shell is missing, install it from
the mermaid-cli package folder (the version number in the path will differ):

```zsh
cd /opt/homebrew/Cellar/mermaid-cli/<version>/libexec/lib/node_modules/@mermaid-js/mermaid-cli
node node_modules/puppeteer/install.mjs
```

Then, in your project folder:

```zsh
mmdc -i diagram.mermaid -o diagram.png -w 1600 -b white
```

---

## Sanity checklist

Open a new Terminal tab and run:

```zsh
brew --version
claude --version
git --version
git config --global user.email      # the noreply address, not a real one
vim --version | head -1
cd ~/Documents && u && pwd          # your home folder: the shortcuts loaded
```n
Then, once, from the repo's root folder:

```zsh
python3 machine_setup.py check                    # everything [ok], [n/a] or [manual]
python3 machine_setup.py permissions --dry-run    # ends "Nothing to change."
python3 machine_setup.py rules --dry-run          # "rules already up to date" for both files
```
