# Lessons

Things that cost time once, written down so they don't again.

## Claude Code plugins

- **`claude plugin update` only compares version strings.** If a plugin's
  version number didn't change, it reports nothing to update, even when the
  files did. Bump the version whenever you ship a plugin change.
- **The desktop app's Code tab never updates plugins on its own.** Run
  `claude plugin update <name>` (or reinstall) and start a new session.
- **Cowork doesn't see plugins installed from the CLI.** Add them in the
  Claude app as well if you want them there.

## Skills

- **Vendor a skill only when there's no plugin for it.** A copied skill
  stops getting fixes. When you do copy one, add a `SOURCE.md` next to it
  that names the upstream repo and commit, so it can be updated later.
- **Quote a skill's description.** In YAML without quotes, ` #` starts a
  comment, so the rest of the description is dropped, and `: ` can make a
  strict parser refuse the file. Wrap it in double quotes, and escape any `"`
  or `\` inside. `tests/test_skills.py` checks the skills here.

## Claude Code hooks

- **A PreToolUse hook sees only the command Claude types.** A wrapper script
  or tool that runs `gh pr merge` itself does it out of the hook's sight, so a
  hook on `gh pr merge` has to match the wrapper's command too.
- **A failed lookup isn't an empty one.** When a hook can't read a PR's
  checks, it should ask, not treat that as "no checks".
- **A hook that can't start may let the command through, or block them all.** If
  its Python has moved, Claude Code reports a failed hook and carries on. If only
  its script is gone, Python exits with 2, which Claude Code reads as "block",
  so check that the file is there first. Setting
  `"onFailure": "block"` (Claude Code 2.1.295 or newer) stops the command
  instead, so narrow such a hook with `if`, or it stops every command.

## GitHub

- **Branch protection only blocks required checks.** A failing check the repo
  doesn't require, such as an extra OS leg or a scanner, merges without a word
  unless someone looks at every check on the head.
- **Auto-deleting a merged branch can close the PRs stacked on it.** GitHub
  says deleting the branch moves those PRs to its base, but it has been seen
  to close them instead
  ([cli/cli#14223](https://github.com/cli/cli/issues/14223)). A closed PR's
  base can't be changed, and once its own branch moves it can't be reopened.
  Retarget stacked PRs yourself, then delete the branch.
- **Merged branches pile up on the remote.** Removing a worktree and its
  local branch leaves the remote branch behind, so delete that as part of the
  same cleanup.
- **Agents can upload PR images with `gh --attach`.** `gh pr create` and
  `gh pr edit` take `--attach <file>` (gh 2.99+) and rewrite the body's image
  references to the uploads, so nobody has to drag files into the PR. Where
  that isn't available, a separate branch for the images works too, as long as
  it's kept. An earlier rule here banned that, and agents stopped to ask for an
  exception on every PR. See "Screenshots and video" in `shared/rules.md`.

## Deploys

- **Warnings hide in the middle of the output.** A Wrangler deploy once
  printed a drift warning that a trimmed view of the output (`tail`, `head`,
  `grep`) hid. For deploys, migrations and releases, write the output to a
  file and read all of it before calling the step done.

## Windows

- **Replacing a file can fail while another program has it open.** An antivirus
  scan, the search indexer or another installer holds a file for a moment, and
  Python's `os.replace` then raises `PermissionError`. Retry only that error,
  only on Windows, for about a second, and check before each retry that nobody
  else changed the file. `tools/file_writes.py` does this. A lock file that
  another program holds on purpose needs a longer wait, up to 30 seconds.

## Screenshots

- **Headless Chrome can catch the wrong frame of a paused animation.** It runs
  `transform` and `opacity` animations on a separate thread, which hears about
  a pause or a seek late, so the same shot differs from run to run. Pausing
  earlier doesn't help. Start Chrome with `--disable-threaded-animation` when
  frames must match.

## Auto mode

- **Auto mode refuses some commands outright**, with no prompt to approve:
  chained destructive git commands (`git reset --hard && git push --force`),
  and some writes to config files. Run one plain command per call. When a
  command is refused, hand it to the person to run rather than looking for a
  way around it.
- **In a worktree session, auto mode refuses writes to `/tmp`** and arguments
  built with `$(cat file)`. Write scratch files in a folder under your home
  directory, such as `~/.cache/<task>/` (it works on a Mac and in Git Bash on
  Windows), and pass them with a file option such as `--body-file`.

## zsh

- **`$var:refs` is read as a modifier.** zsh treats `:r`, `:e`, `:h` and
  friends after a variable as history-style modifiers, so `$branch:refs/...`
  silently mangles the value. Write `${var}`, braces always.
- **Pipeline exit codes are `$pipestatus`**, lowercase, and 1-indexed. Bash's
  `$PIPESTATUS` is empty in zsh.
- **`!` in double quotes triggers history expansion** in an interactive zsh.
  Use single quotes, or escape it. `tests/` checks every shell block in these
  guides for this.
- **An unquoted `$var` doesn't split on spaces.** Unlike bash, zsh passes
  `$ids` as one word, so `for id in $ids` runs once with the whole string.
  Use an array, or list the values literally.

## CodeRabbit

- **`@coderabbitai ignore` anywhere in a PR description stops its reviews.**
  Don't quote the phrase in a description when you only mean to talk about it.
- **It misreports whether threads are resolved.** Check the threads on GitHub
  rather than trusting its summary.
- **Its summary comment changes in place.** CodeRabbit edits one summary
  comment after each review rather than posting a new one, so anything that
  only reports new comments misses it. Check that the summary names the
  current head commit before trusting what it says.
- **The CLI can be signed in and still unable to review.** `coderabbit review`
  can fail with "access could not be authenticated" while `coderabbit auth
  status` looks fine. Upgrade the CLI, log out, log in again, and pick the
  right organization when it asks.

## Codex

- **`codex review` won't take `--base` together with custom instructions.**
  For a review with its own instructions, name the range in the instructions
  instead: `codex review 'Review only git diff origin/main...HEAD for ...'`.

## Security reviews

- **URL redaction keeps producing new cases.** Every round finds another URL
  shape (query strings, fragments, userinfo, encoded characters) that a
  block-list misses. Switch to an allow-list of what may be shown early.
