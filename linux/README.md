# Linux setup

This setup works on Linux for the parts that shape how your agents work: the
working rules, the skills, the permission rules, the hooks and `update`. It
doesn't find or install tools there yet, so you install those yourself.

## What works

| Command | On Linux |
|---|---|
| `rules`, `permissions`, `hook`, `merge-hook`, `names-hook` | Works, as on Windows and a Mac |
| `update` | Works. It offers upgrades for tools you installed with Homebrew or npm, but not tools you're missing |
| `check` and `fix` | Don't run: the tool list has no Linux entries |

The unit tests run on Ubuntu for
every PR.

**WSL counts as Linux.** It has its own home folder, so Claude Code in WSL reads
different settings from Claude Code on Windows. If you use both, clone the repo
and run the steps in each. Follow [the Windows guide](../windows/README.md) for
the Windows side.

## First time

1. **Install Git and Python 3.12 or newer.** Debian 13 and Ubuntu 24.04 come with
   a new enough Python. On an older release, install a newer one first.

   ```bash
   sudo apt install git python3
   python3 --version
   ```

2. **Install the tools you use:**
   [Claude Code](https://code.claude.com/docs/en/setup),
   [the Codex CLI](https://github.com/openai/codex), and
   [the GitHub CLI](https://github.com/cli/cli/blob/trunk/docs/install_linux.md),
   which the PR rules and the merge hook need. Install Claude Code before the
   `hook` step, which tests its hook with it.

3. **Get the repo and run the steps.** Each one shows the change and asks before
   it writes. Run the last four yourself, not through Claude, which doesn't
   change its own settings.

   ```bash
   git clone https://github.com/strakerc/ai-builder-setup
   cd ai-builder-setup
   python3 machine_setup.py rules
   python3 machine_setup.py permissions
   python3 machine_setup.py hook          # optional: hear about new releases
   python3 machine_setup.py merge-hook    # optional: check each PR merge first
   python3 machine_setup.py names-hook    # optional: remind agents to use names, not codes
   ```

   Then start a new Claude session. The main README says
   [what each step does](../README.md#step-1-run-the-setup-runner).

## Updating

From the folder you cloned:

```bash
python3 machine_setup.py update
```

It shows what changed since your version and asks before it updates. Then it
shows any change to the rules and asks again, and lists any other step to run
again, with the command for each. Last, it offers upgrades for tools from the
catalog that you installed with Homebrew or npm. Your system's own updates (`apt`,
`dnf`) cover the rest.

- **To look without changing anything,** add `--dry-run`.
- **"This checkout has changes of its own":** you edited a file in the clone. Run
  `git stash`, then `update` again.
- **After you move to a new Python version,** run `hook`, `merge-hook` and
  `names-hook` again if you use them. Each hook starts the Python it was added with.
