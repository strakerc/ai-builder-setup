---
name: ship-pr
description: "How to land a pull request safely. Use when merging a PR, landing a stack of PRs, handling a failed, pending or flaky CI check, approving a waiting workflow run, deploying a merge, or cleaning up branches after a merge."
---

# Ship a pull request

The step-by-step procedures behind the "Merging, CI and deploys" lines in
the working rules. The repo's own process wins where it differs.

## Merging

The rules for opening a PR are standards: follow them, and follow the repo
where it differs. The checks before a merge are the ones never to skip.

- Before merging, recheck the base, the CI checks, open review threads and
  approvals. Then pin the merge to the head that CI tested:
  `gh pr merge --match-head-commit <sha>`.
- Any check on that head that failed, is still pending or was cancelled,
  required or not, goes to the person first. Name each one and its state, and
  merge only on their yes. Branch protection still blocks a failing required
  check whatever they answer, so there the way on is a fix or a wait. When the
  only pending check is a review bot such as CodeRabbit, say it may be
  rate-limited rather than failing.
- An open review thread, a request for changes or a missing required approval
  goes to the person first too, even when GitHub would let the merge through.
- No checks at all isn't the same as all green. Checks take a minute or two to
  start after a push, so read them again. Merge with none only when the base
  requires none and the repo has no CI for PRs.
- On a base with a merge queue (a `merge_queue` rule in
  `gh api repos/<owner>/<repo>/rules/branches/<base>`), a PR that's behind its
  base is fine: the queue tests it on the latest base. Fix a conflict first.
  `gh pr merge` there adds the PR to the queue, so say it's queued, not merged,
  and leave the cleanup until the queue has landed it.
- If the repo uses CodeRabbit, read its summary comment yourself. It edits
  that one comment in place after each review instead of posting a new one,
  so a tool that watches for new comments misses the change. A rating or
  check result in it counts only when it names the PR's current head commit.
- Squash by default, and merge without `--delete-branch`: the branch is cleaned
  up after the merge, as below.
- After a merge, retarget any PRs stacked on this one before deleting the
  branch. Follow the merge until CI and any deploy finish (see "CI and
  deploys"). Then remove the worktree and the local branch, after checking
  that nothing unpushed would be lost.
- Delete your branch on the remote too, unless the person asked to keep it.
  Do it only while it still points at the merged head, no open PR is based on
  it or uses it as its head (`gh pr list --base <branch> --state open` and
  `gh pr list --head <branch> --state open` both list nothing), and it isn't
  in a fork. Show
  `git push --force-with-lease='refs/heads/<branch>:<merged head>' origin --delete '<branch>'`
  and run it after a yes. Read both PR lists again just before running it,
  since the delete closes a PR opened in the meantime. If the lease refuses,
  someone pushed after the merge: leave the branch and tell the person what
  it now holds.
- Don't turn on GitHub's setting to delete head branches automatically. It
  deletes the branch at the merge, before stacked PRs move to the new base,
  which can close them
  ([cli/cli#14223](https://github.com/cli/cli/issues/14223)).

## CI and deploys

These hold whatever runs a repo's CI and deploys. Read the repo to find out
what that is; never assume a layout.

Stacks:

- Merge a stack from the bottom up, one PR at a time, each pinned to the head
  CI tested (`gh pr merge <pr> --squash --match-head-commit <sha>`). Don't use
  `gh stack merge` for this: it can't pin heads, so it could merge a commit
  pushed after the checks.
- After a lower PR merges, run `gh stack sync` (or, without gh-stack,
  retarget the next PR to the default branch and bring it up to date). That
  makes new head commits, so wait for CI on the next PR again before merging
  it.
- Each PR merges into the default branch on its own. Never merge an upper
  branch into a lower one to land them together.

Checks:

- A green check counts only for the head commit you're about to merge.
- When a check fails, read the failing job's log first. If the log shows a
  flake (the runner, the network, a timeout) in a job that only checks
  (build, tests, lint), rerun the failed jobs once
  (`gh run rerun <run-id> --failed`) without asking, and say you did. This
  is the one write that needs no yes first. A job that deploys, publishes,
  releases or migrates can repeat its side effects when rerun, so ask before
  rerunning it. If a rerun fails again, stop and report. Never rerun the same
  failure twice without a change.
- Never skip, disable or loosen a test, a required check or a local hook
  (`--no-verify`) to get green, and never merge with an admin bypass.
- Wait for pending checks with `gh pr checks --watch` or
  `gh run watch <run-id>`, not a sleep loop. The watch lasts as long as any
  check is pending, so stop it after about 15 minutes, read `gh pr checks`
  once, and bring what's still pending to the person.

Approvals:

- Some runs wait for a person: a workflow from a fork or a first-time
  contributor ("Approve and run"), or a job aimed at a protected environment
  ("Review deployments"). Approve one only with the person's explicit
  permission for that gate. An earlier "deploy" or "merge" never covers a
  later gate in the pipeline. At each gate, tell the person which run is
  waiting, why, and the link, and ask again.
- For a fork PR, say what the workflow would run and whether it can reach the
  repo's secrets.

Following a deploy:

- Before merging, find out what the merge starts. Read the workflows that run
  on a push to the default branch, a tag or a release, and the repo's README
  or CLAUDE.md. If nothing deploys on merge, say so: the merge is not a
  deploy.
- When the person asks to deploy a PR, first find out how this repo deploys
  it. If merging to the default branch is how it deploys, say that's how you
  read the ask and merge. If the repo deploys PRs another way (a preview, a
  staging deploy, a manual release), use that, and ask before merging. A
  deploy by hand, or a later environment the merge doesn't start, is a
  separate ask.
- After the merge, find every run for the merge commit
  (`gh run list --commit <sha>`) and follow each one to the end. If the repo
  uses GitHub deployments, check that commit's deployment status too.
- A deploy succeeded only when the deployed thing shows the new version: the
  URL, health check, release, package version or app the repo names. If the
  repo names nothing to check, report that the workflow passed and that you
  couldn't verify past it.
- If a deploy fails, or the check still shows the old version, stop and
  report with links. Don't roll back or redeploy without a yes.

Versions:

- A release that completes something significant can take a new major version
  even when nothing breaks, if the person agrees. With release-please, put
  `Release-As: 2.0.0` in the merge commit's message. Don't use `feat!:` or
  `BREAKING CHANGE` for it, since nothing breaks.
