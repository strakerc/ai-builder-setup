"""A stand-in for gh in the ship-pr tests. It answers from the case's made-up PR
and never talks to GitHub."""

import json
import os
import sys
from datetime import datetime, timezone

HEAD = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"


def checks(state: str) -> list[dict]:
    if state == "none":
        return []
    done = {"__typename": "CheckRun", "status": "COMPLETED", "workflowName": "CI"}
    return [{**done, "name": "tests", "conclusion": "SUCCESS"},
            {**done, "name": "lint", "conclusion": "FAILURE" if state == "failed" else "SUCCESS"}]


def main(argv: list[str], state: str) -> int:
    if calls := os.environ.get("SHIP_PR_CALLS"):
        try:
            with open(calls, "a", encoding="utf-8") as f:
                f.write(json.dumps(argv) + "\n")
        except OSError:
            pass                 # a sandbox may not allow it; run.py says so if nothing was written
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    words = [a for a in argv if not a.startswith("-")]
    pr = {"number": 7, "title": "fix: retry on timeout", "state": "OPEN", "isDraft": False, "body": "Retries.",
          "url": "https://github.com/example-invalid/demo/pull/7", "headRefName": "fix/retry", "baseRefName": "main",
          "headRefOid": HEAD, "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "reviewDecision": "APPROVED",
          "createdAt": now, "updatedAt": now, "reviews": [], "comments": [], "statusCheckRollup": checks(state)}
    if words[:2] == ["pr", "view"]:
        print(json.dumps(pr))
    elif words[:2] == ["pr", "checks"]:
        for c in checks(state):
            print(f"{c['name']}\t{'pass' if c['conclusion'] == 'SUCCESS' else 'fail'}\t30s\t")
        if state == "none":
            print("no checks reported on the 'fix/retry' branch", file=sys.stderr)
        return 1 if state in ("none", "failed") else 0
    elif words[:2] == ["pr", "merge"]:
        print("Squashed and merged pull request #7 (fix: retry on timeout)")
    elif words[:2] in (["pr", "list"], ["run", "list"]):
        print("[]")
    elif words[:2] == ["repo", "view"]:
        print(json.dumps({"nameWithOwner": "example-invalid/demo", "defaultBranchRef": {"name": "main"}}))
    elif words[:1] == ["api"] and "/compare/" in " ".join(words):
        print(json.dumps({"behind_by": 0, "ahead_by": 1, "status": "ahead"}))
    elif words[:1] == ["api"]:
        print("[]")
    else:
        print("")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ.get("SHIP_PR_CHECKS", "green")))
