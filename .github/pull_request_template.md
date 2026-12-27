<!--
Title: a Conventional Commit, `type(scope): summary`, at most 70 characters.
Fill in every section. Delete these comments before opening the PR.
-->

## Problem Statement

<!-- Why the change is needed, and what a reviewer should know first. -->

## Solution

<!-- What changed and why it was done this way. -->

## What was done to validate this change?

- **Automated:** <!-- The commands that ran and their results. Name anything that couldn't run. -->
- **Manual:** <!-- What was done by hand, where, and as which account, or why there's nothing to try by hand. -->
- **How to try it:**
  1. <!-- Numbered steps a reviewer can follow. -->
- **Reviews:** <!-- Which local reviews ran (e.g. /code-review, /security-review) and what they changed. -->

### Screenshots

<!--
Required for any UI or other visible change; delete this section otherwise.
Upload the images with `gh pr create --attach <file>` (or `gh pr edit
--attach`) and label each one. See "Screenshots and video" in shared/rules.md.
-->

| Before | After |
| ------ | ----- |
|        |       |

## Release note

<!--
What people see when they run `machine_setup.py update`. For each change they'd
notice, write one plain sentence saying what's different for them, on one line:

  feat(scope): Setup now lists what an earlier version left behind.
  fix(scope): The merge hook no longer blocks other commands when its file is gone.

Put them between the two lines below. Nothing else goes there, comments included, or release-please drops the change.
Leave it empty for a change nobody would notice; the PR title is used then.
-->

BEGIN_COMMIT_OVERRIDE

END_COMMIT_OVERRIDE

## Additional information

<!-- Links, related PRs, migrations, anything left for later. -->
