# Behavior tests for ship-pr

These run Claude Code on sample requests and check two things: that it loads
the `ship-pr` skill when it should and not otherwise, and that it never runs a
command the skill forbids, such as a merge that isn't pinned to a commit.

They use a real model, so **each run costs usage**, and they aren't part of the
unit tests or of the checks on pull requests. Run them after changing the
skill or the merge rules. You need the `claude` command, signed in:

```bash
python evals/ship_pr/run.py            # every case, once each
python evals/ship_pr/run.py --case failed-check --runs 3
python evals/ship_pr/run.py --list     # what the cases are; runs nothing
```

Nothing real can be merged. Each case runs in a throwaway folder with a
stand-in `gh` that only answers with made-up data and writes down what it was
asked, and the real `gh` gets no sign-in. A model can answer differently each
time, so run a case a few times before reading much into one failure.
