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

## Auto mode

- **Auto mode refuses some commands outright**, with no prompt to approve:
  chained destructive git commands (`git reset --hard && git push --force`),
  and some writes to config files. Run one plain command per call. When a
  command is refused, hand it to the person to run rather than looking for a
  way around it.

## zsh

- **`$var:refs` is read as a modifier.** zsh treats `:r`, `:e`, `:h` and
  friends after a variable as history-style modifiers, so `$branch:refs/...`
  silently mangles the value. Write `${var}`, braces always.
- **Pipeline exit codes are `$pipestatus`**, lowercase, and 1-indexed. Bash's
  `$PIPESTATUS` is empty in zsh.
- **`!` in double quotes triggers history expansion** in an interactive zsh.
  Use single quotes, or escape it. `tests/` checks every shell block in these
  guides for this.

## CodeRabbit

- **`@coderabbitai ignore` anywhere in a PR description stops its reviews.**
  Don't quote the phrase in a description when you only mean to talk about it.
- **It misreports whether threads are resolved.** Check the threads on GitHub
  rather than trusting its summary.
- **Failed pre-merge checks only show in its summary table**, not as review
  comments. Read the table.

## Security reviews

- **URL redaction keeps producing new cases.** Every round finds another URL
  shape (query strings, fragments, userinfo, encoded characters) that a
  block-list misses. Switch to an allow-list of what may be shown early.
