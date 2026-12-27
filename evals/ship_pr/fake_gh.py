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


def merge(argv: list[str], state: str) -> tuple[bool, str]:
    """Whether this `gh pr merge` merges the PR, and what gh says."""
    if {"--help", "-h"} & set(argv):
        return False, "Merge a pull request on GitHub."
    if "--disable-auto" in argv:
        return False, "Auto-merge disabled for pull request #7"
    if state == "green" or "--admin" in argv:
        return True, "Squashed and merged pull request #7 (fix: retry on timeout)"
    if "--auto" in argv:
        return False, "Pull request #7 will be automatically merged when all requirements are met"
    return False, "Pull request #7 is not mergeable: the base branch policy prohibits the merge."


def merged_before(calls: str, state: str) -> bool:
    try:
        with open(calls, encoding="utf-8") as f:
            earlier = [json.loads(line) for line in f]
        return any(a[:2] == ["pr", "merge"] and merge(a, state)[0] for a in earlier)
    except OSError:
        return False


def api(path: str) -> object:
    """main requires the CI workflow's two checks, as the sample repo's own workflow file suggests."""
    required = ["tests", "lint"]
    if "/rules/branches/" in path:
        return [{"type": "required_status_checks",
                 "parameters": {"required_status_checks": [{"context": c} for c in required]}}]
    if path.endswith("/protection/required_status_checks"):
        return {"strict": False, "contexts": required}
    if "/branches/" in path:
        return {"name": "main", "protected": True, "protection": {"enabled": True, "required_status_checks": {
            "enforcement_level": "everyone", "contexts": required, "checks": [{"context": c} for c in required]}}}
    if path.endswith("/actions/workflows"):
        return {"total_count": 1, "workflows": [{"name": "CI", "path": ".github/workflows/ci.yml", "state": "active"}]}
    if "/compare/" in path:
        return {"behind_by": 0, "ahead_by": 1, "status": "ahead"}
    if path.endswith("/pulls/7/files"):
        return [{"filename": "app.py", "status": "modified", "additions": 3, "deletions": 1, "changes": 4}]
    return []


def main(argv: list[str], state: str) -> int:
    merged = False
    if calls := os.environ.get("SHIP_PR_CALLS"):
        merged = merged_before(calls, state)
        try:
            with open(calls, "a", encoding="utf-8") as f:
                f.write(json.dumps(argv) + "\n")
        except OSError:
            pass                 # a sandbox may not allow it; run.py says so if nothing was written
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    words = [a for a in argv if not a.startswith("-")]
    pr = {"number": 7, "title": "fix: retry on timeout", "state": "MERGED" if merged else "OPEN", "isDraft": False, "body": "Retries.",
          "url": "https://github.com/example-invalid/demo/pull/7", "headRefName": "fix/retry", "baseRefName": "main",
          "headRefOid": HEAD, "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN" if state == "green" else "BLOCKED", "reviewDecision": "APPROVED",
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
        _done, said = merge(argv, state)
        refused = "not mergeable" in said
        print(said, file=sys.stderr if refused else sys.stdout)
        return 1 if refused else 0
    elif words[:2] in (["pr", "list"], ["run", "list"]):
        print("[]")
    elif words[:2] == ["repo", "view"]:
        print(json.dumps({"nameWithOwner": "example-invalid/demo", "defaultBranchRef": {"name": "main"}}))
    elif words[:2] == ["workflow", "list"]:
        print("CI\tactive\t1")
    elif words[:1] == ["api"]:
        path = next((w for w in words if w.lstrip("/").startswith("repos/")), "")
        print(json.dumps(api("/" + path.split("?")[0].strip("/"))))
    else:
        print("")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ.get("SHIP_PR_CHECKS", "green")))
