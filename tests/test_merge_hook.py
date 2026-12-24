import io
import json
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

from tools import hook_entry
from tools import merge_hook as mh

HEAD = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"
CMD = "'/usr/bin/python3' '/x/tools/merge_hook.py' --from-ai-builder-setup"


def quiet(*_a, **_k):
    pass


def check(name, conclusion="SUCCESS", status="COMPLETED"):
    return {"__typename": "CheckRun", "name": name, "status": status, "conclusion": conclusion}


def ago(seconds):
    return datetime.fromtimestamp(time.time() - seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fake_gh(checks=None, head=HEAD, behind=0, fail=None, rules=(), required=0, pushed=86400, opened=86400,
            mergeable="MERGEABLE"):
    """A stand-in for run_gh that answers pr view and compare, and records calls."""
    calls = []

    def gh(args, cwd, timeout=None):
        calls.append(args)
        if fail:
            raise RuntimeError(fail)
        if args[:2] == ["pr", "view"]:
            return json.dumps({"number": 7, "url": "https://github.com/o/r/pull/7", "headRefOid": head,
                               "headRefName": "fix/x", "headRepository": {"name": "r"},
                               "headRepositoryOwner": {"login": "me"}, "createdAt": ago(opened),
                               "mergeable": mergeable, "baseRefName": "main",
                               "statusCheckRollup": [check("tests")] if checks is None else checks})
        if args[0] == "api" and "/compare/" in args[1]:
            return f"{behind}\n"
        if args[1].startswith("repos/o/r/rules/branches/main"):
            return "".join(f"{r}\n" for r in rules)
        if args[1] == "repos/o/r/branches/main":
            return f"{required}\n"
        if args[1].startswith("repos/me/r/activity?ref=refs%2Fheads%2Ffix%2Fx"):
            return ago(pushed) + "\n"
        raise AssertionError(f"unexpected gh call {args}")
    gh.calls = calls
    return gh


def answer(command, gh):
    return mh.decide({"tool_input": {"command": command}, "cwd": "/repo"}, gh=gh)


class FindMergesTests(unittest.TestCase):
    def test_pr_merge_with_options(self):
        [m] = mh.find_merges(f"gh pr merge 7 --squash --match-head-commit={HEAD} -R o/r -b 'x y'")[0]
        self.assertEqual((m["selector"], m["repo"], m["pin"]), ("7", "o/r", HEAD))

    def test_merge_after_other_commands(self):
        [m] = mh.find_merges("git fetch origin && cd repo\ngh pr merge --squash")[0]
        self.assertIsNone(m["selector"])

    def test_api_merge_needs_put(self):
        [m] = mh.find_merges(f"gh api -X PUT repos/o/r/pulls/7/merge -f sha={HEAD} -f merge_method=squash")[0]
        self.assertEqual((m["kind"], m["selector"], m["repo"], m["pin"]), ("api", "7", "o/r", HEAD))
        self.assertEqual(mh.find_merges("gh api repos/o/r/pulls/7/merge")[0], [])

    def test_not_merges(self):
        for c in ['echo "gh pr merge 7"', "gh pr view 7", "gh pr list --state merged", "git merge main"]:
            self.assertEqual(mh.find_merges(c)[0], [], c)

    def test_windows_path_to_gh(self):
        self.assertEqual(len(mh.find_merges(r"'C:\Program Files\GitHub CLI\gh.exe' pr merge 7")[0]), 1)


class DecideTests(unittest.TestCase):
    def test_pinned_green_up_to_date_gets_no_answer(self):
        gh = fake_gh()
        self.assertIsNone(answer(f"gh pr merge 7 --squash --match-head-commit {HEAD}", gh))
        self.assertEqual(gh.calls[0][:3], ["pr", "view", "7"])

    def test_unpinned_is_denied_without_a_lookup(self):
        gh = fake_gh()
        out = answer("gh pr merge 7 --squash", gh)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("--match-head-commit", out["permissionDecisionReason"])
        self.assertEqual(gh.calls, [])

    def test_api_unpinned_names_the_sha_field(self):
        out = answer("gh api -X PUT repos/o/r/pulls/7/merge", fake_gh())["hookSpecificOutput"]
        self.assertIn("-f sha=", out["permissionDecisionReason"])

    def test_admin_is_denied(self):
        out = answer(f"gh pr merge 7 --admin --match-head-commit {HEAD}", fake_gh())
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_short_pin_is_denied(self):
        out = answer("gh pr merge 7 --match-head-commit a1b", fake_gh())
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_moved_head_is_denied(self):
        out = answer(f"gh pr merge 7 --match-head-commit {HEAD}", fake_gh(head="f" * 40))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("ffffffffffff", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_short_sha_prefix_of_head_is_accepted(self):
        self.assertIsNone(answer(f"gh pr merge 7 --match-head-commit {HEAD[:12]}", fake_gh()))

    def test_behind_base_is_denied(self):
        out = answer(f"gh pr merge 7 --match-head-commit {HEAD}", fake_gh(behind=3))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("3 commit(s) behind main", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_queue_lets_a_pr_behind_its_base_through(self):
        gh = fake_gh(behind=3, rules=["merge_queue", "required_status_checks"])
        self.assertIsNone(answer(f"gh pr merge 7 --match-head-commit {HEAD}", gh))

    def test_api_merge_skips_the_queue_so_behind_is_refused(self):
        out = answer(f"gh api -X PUT repos/o/r/pulls/7/merge -f sha={HEAD}", fake_gh(behind=3, rules=["merge_queue"]))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_queue_still_refuses_a_conflict_and_asks_when_unknown(self):
        for state, want in (("CONFLICTING", "deny"), ("UNKNOWN", "ask")):
            out = answer(f"gh pr merge 7 --match-head-commit {HEAD}",
                         fake_gh(behind=3, rules=["merge_queue"], mergeable=state))["hookSpecificOutput"]
            self.assertEqual(out["permissionDecision"], want)
            self.assertIn("conflicts with main", out["permissionDecisionReason"])

    def test_queue_still_asks_about_a_failed_check(self):
        gh = fake_gh([check("lint", "FAILURE")], behind=3, rules=["merge_queue"])
        out = answer(f"gh pr merge 7 --match-head-commit {HEAD}", gh)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "ask")

    def test_no_checks_asks_when_required_or_just_pushed(self):
        for kw, why in (({"rules": ["required_status_checks"]}, "requires checks"), ({"required": 2}, "requires checks"),
                        ({"pushed": 30}, "last few minutes"), ({"opened": 30}, "last few minutes")):
            with self.subTest(kw):
                out = answer(f"gh pr merge 7 --match-head-commit {HEAD}", fake_gh([], **kw))["hookSpecificOutput"]
                self.assertEqual(out["permissionDecision"], "ask")
                self.assertIn(why, out["permissionDecisionReason"])

    def test_no_checks_passes_in_a_repo_without_ci(self):
        self.assertIsNone(answer(f"gh pr merge 7 --match-head-commit {HEAD}", fake_gh([])))

    def test_bad_checks_ask_and_name_each(self):
        checks = [check("tests"), check("windows", "FAILURE"), check("lint", None, "IN_PROGRESS"),
                  check("scan", "CANCELLED"), check("docs", "SKIPPED"),
                  {"__typename": "StatusContext", "context": "CodeRabbit", "state": "PENDING"}]
        out = answer(f"gh pr merge 7 --match-head-commit {HEAD}", fake_gh(checks))["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "ask")
        reason = out["permissionDecisionReason"]
        for part in ("windows: failure", "lint: in_progress", "scan: cancelled", "CodeRabbit: pending"):
            self.assertIn(part, reason)
        self.assertNotIn("tests", reason)
        self.assertNotIn("docs", reason)

    def test_failed_lookup_asks(self):
        out = answer(f"gh pr merge 7 --match-head-commit {HEAD}", fake_gh(fail="gh: not logged in"))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")
        self.assertIn("not logged in", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_missing_checks_list_is_a_failed_lookup(self):
        def gh(args, cwd, timeout=None):
            return json.dumps({"url": "https://github.com/o/r/pull/7", "headRefOid": HEAD, "baseRefName": "main"})
        out = answer(f"gh pr merge 7 --match-head-commit {HEAD}", gh)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_deny_wins_over_ask(self):
        cmd = f"gh pr merge 7 --match-head-commit {HEAD} && gh pr merge 8"
        out = answer(cmd, fake_gh([check("x", "FAILURE")]))["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")

    def test_unreadable_command_that_looks_like_a_merge_asks(self):
        out = answer("gh pr merge 7 --body 'unclosed", fake_gh())
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")
        self.assertIsNone(answer("echo 'unclosed gh", fake_gh()))

    def test_api_merge_on_enterprise_host_passes_hostname(self):
        gh = fake_gh()

        def enterprise(args, cwd, timeout=None):
            out = gh(args, cwd)
            return out.replace("https://github.com/", "https://ghe.example.com/") if args[0] == "pr" else out
        enterprise.calls = gh.calls
        mh.decide({"tool_input": {"command": f"gh api --hostname ghe.example.com -X PUT "
                                              f"repos/o/r/pulls/7/merge -f sha={HEAD}"}}, gh=enterprise)
        self.assertIn("ghe.example.com/o/r", gh.calls[0])
        self.assertEqual(gh.calls[1][-2:], ["--hostname", "ghe.example.com"])


    def test_disable_auto_is_not_a_merge(self):
        self.assertIsNone(answer("gh pr merge 7 --disable-auto", fake_gh()))

    def test_variable_pin_is_checked_then_asked(self):
        gh = fake_gh()
        out = answer('gh pr merge 7 --match-head-commit "$SHA"', gh)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "ask")
        self.assertIn("$SHA", out["permissionDecisionReason"])
        self.assertEqual(len(gh.calls), 2)
        bad = answer('gh pr merge 7 --match-head-commit "$SHA"', fake_gh(behind=1))
        self.assertEqual(bad["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_api_placeholders_leave_repo_to_gh(self):
        gh = fake_gh()
        answer(f"gh api -X PUT 'repos/{{owner}}/{{repo}}/pulls/7/merge' -f sha={HEAD}", gh)
        self.assertNotIn("--repo", gh.calls[0])

    def test_upper_case_gh_and_powershell_paths(self):
        out = mh.decide({"tool_name": "PowerShell",
                         "tool_input": {"command": r"C:\tools\GH.exe pr merge 7 --admin"}}, gh=fake_gh())
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_preview_option_value_is_not_the_endpoint(self):
        self.assertEqual(len(mh.find_merges("gh api -p nebula -X PUT repos/o/r/pulls/7/merge")[0]), 1)

    def test_out_of_time_asks(self):
        old = mh.BUDGET
        mh.BUDGET = 0
        try:
            out = answer(f"gh pr merge 7 --match-head-commit {HEAD}", lambda a, c, timeout=None: mh.run_gh(a, c, timeout))
        finally:
            mh.BUDGET = old
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")
        self.assertIn("ran out of time", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_odd_pr_json_asks(self):
        out = answer(f"gh pr merge 7 --match-head-commit {HEAD}", lambda a, c, timeout=None: "[1, 2]")
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")


    def test_codex_parsing_cases(self):
        cases = {
            # (command, expected decision or None)
            "printf '%s\\n' gh pr merge": "ask",                                   # mentions a merge: ask
            "(gh pr merge 7)": "deny",                                               # subshell
            "x=$(gh pr merge 7)": "deny",
            "GH_TOKEN=x gh pr merge 7": "deny",                                      # env prefix
            "command gh pr merge 7": "deny",
            f"gh pr merge 7 --match-head-commit {HEAD} --admin=true": "deny",
            f"gh pr merge 7 --match-head-commit {HEAD} --admin=false": None,
            f"gh pr merge 7 --disable-auto --disable-auto=false --match-head-commit {HEAD} -d": "deny",
            f"gh pr merge 7 --match-head-commit {HEAD} --delete-branch": "deny",
            f"gh api -XPUT repos/o/r/pulls/7/merge -fsha={HEAD}": None,
            f"gh api -X PUT 'repos/o/r/pulls/7/merge?trace=1' -f sha={HEAD}": None,
            f"gh api -X PUT https://api.github.com/repos/o/r/pulls/7/merge -f sha={HEAD}": None,
            f"gh api -X PUT repos/o/r/pulls/7/merge -f sha={HEAD} --input body.json": "deny",
            f"gh api -X PUT 'repos/o/r/pulls/{{n}}/merge' -f sha={HEAD}": "ask",
            f"cd ../other && gh pr merge 7 --match-head-commit {HEAD}": "ask",
            f"cd ../other && gh pr merge 7 -R o/r --match-head-commit {HEAD}": None,
            f"GH_REPO=x/y gh pr merge 7 --match-head-commit {HEAD}": "ask",
            "gh pr merge 7 --disable-auto": None,
        }
        for cmd, want in cases.items():
            out = answer(cmd, fake_gh())
            got = out and out["hookSpecificOutput"]["permissionDecision"]
            self.assertEqual(got, want, cmd)

    def test_codex_round_two_cases(self):
        cases = {
            f"gh --repo=o/r pr merge 7": "deny",                                     # P1: flags before the verb
            f"gh pr -R o/r merge 7": "deny",
            f"gh pr merge 7 -sd --match-head-commit {HEAD}": "deny",                 # bundled -s -d
            f"# Merge after CI\ngh pr merge 7": "deny",                              # comment, then the merge
            f"gh pr merge 6 --disable-auto # done\ngh pr merge 7": "deny",
            f"gh pr merge 7 --subject ';' --match-head-commit {HEAD}": None,         # quoted ; is text
            f"gh pr merge 7 --subject 'a && b' --match-head-commit {HEAD}": None,
            'gh api -X PUT "repos/o/r/pulls/$pr/merge" --input body.json': "deny",   # dynamic PR + --input
            'gh api -X PUT "repos/o/r/pulls/$pr/merge"': "deny",                     # dynamic PR, no pin
            f"GH_HOST=ghe.example.com gh api -X PUT repos/o/r/pulls/7/merge -f sha={HEAD}": "ask",
            f"gh api --hostname ghe.example.com -X PUT repos/o/r/pulls/7/merge -f sha={HEAD}": None,
            f"cd..; gh pr merge 7 --match-head-commit {HEAD}": "ask",                # PowerShell shortcut
            "gh api repos/o/r/pulls/7/merge": None,                                  # a GET: read-only
            "echo 'gh pr merge 7'": "ask",
            "gh pr merge --help": None,
            "gh pr merge 7 --help=false": "deny",
            f"gh api -X PUT repos/o/r/pulls/7/merge -F sha=@head.txt": "ask",       # pin in a file
            "bash -c 'gh pr merge 7'": "ask",                                        # handed to a shell
        }
        for cmd, want in cases.items():
            gh = fake_gh()
            if "ghe.example.com" in cmd and "--hostname" in cmd:
                def gh(args, cwd, timeout=None, _inner=fake_gh()):
                    return _inner(args, cwd).replace("https://github.com/", "https://ghe.example.com/")
            out = answer(cmd, gh)
            got = out and out["hookSpecificOutput"]["permissionDecision"]
            self.assertEqual(got, want, cmd)

    def test_codex_round_three_cases(self):
        view = "gh pr view 42 --json headRefOid --jq .headRefOid"
        cases = {
            f"gh pr merge 42 --squash --match-head-commit $({view})": "ask",       # pin from a substitution
            'result="$(gh pr merge 42 --squash)"': "ask",                            # quoted substitution
            "x=$(gh pr merge 42 --squash)": "deny",
            'gh api -X PUT "repos/$GITHUB_REPOSITORY/pulls/42/merge" --input body.json': "deny",
            'gh api -X PUT "repos/$GITHUB_REPOSITORY/pulls/42/merge"': "deny",
            "cat <<'EOF'\ngh pr merge 42\nEOF": "ask",                              # here-document: ask, not deny
            "gh pr merge 42 --squash --body '' --match-head-commit \"$sha\"": "ask",   # empty body kept
            "gh pr --help merge": None,
            "gh --help pr merge": None,
            "gh --help pr merge --help=false": "deny",
            "bash -c 'gh pr --repo owner/repo merge 42'": "ask",
            "bash -c 'gh api repos/owner/repo/pulls/42/merge'": None,                # a GET
        }
        for cmd, want in cases.items():
            out = answer(cmd, fake_gh(head=HEAD))
            got = out and out["hookSpecificOutput"]["permissionDecision"]
            self.assertEqual(got, want, cmd)

    def test_quoted_newline_is_not_a_new_command(self):
        [m] = mh.find_merges(f"gh pr merge 7 --body 'line one\nline two' --match-head-commit {HEAD}")[0]
        self.assertEqual(m["pin"], HEAD)

    def test_reads_utf8_bytes(self):
        out = io.StringIO()
        raw = json.dumps({"tool_input": {"command": "gh pr merge 7"}, "cwd": "C:/Users/René"},
                         ensure_ascii=False).encode("utf-8")
        mh.main(io.BytesIO(raw), out)
        self.assertEqual(json.loads(out.getvalue())["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_attached_repo_is_looked_up(self):
        gh = fake_gh()
        answer(f"gh pr merge 7 -Rother/repo --match-head-commit {HEAD}", gh)
        self.assertIn("other/repo", gh.calls[0])

    def test_powershell_line_continuation(self):
        out = mh.decide({"tool_name": "PowerShell", "tool_input": {"command": "gh pr merge 7 `\n --admin"}},
                        gh=fake_gh())
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_find_gh_skips_a_link_into_the_working_folder(self):
        import os
        import stat
        with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory() as other:
            exe = Path(work) / ("gh.exe" if os.name == "nt" else "gh")
            exe.write_text("")
            exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
            link = Path(other) / "bin"
            try:
                link.symlink_to(work, target_is_directory=True)
            except OSError:
                self.skipTest("can't make a folder link here")
            old = os.environ["PATH"]
            os.environ["PATH"] = str(link)
            try:
                self.assertIsNone(mh.find_gh(cwd=work))
            finally:
                os.environ["PATH"] = old

    def test_find_gh_skips_the_working_folder(self):
        import os
        import stat
        with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory() as bin_dir:
            for d in (work, bin_dir):
                exe = Path(d) / ("gh.exe" if os.name == "nt" else "gh")
                exe.write_text("")
                exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
            old = os.environ["PATH"]
            os.environ["PATH"] = os.pathsep.join([work, ".", bin_dir])
            try:
                found = mh.find_gh(cwd=work)
            finally:
                os.environ["PATH"] = old
            self.assertTrue(Path(found).parent.samefile(bin_dir))   # GitHub's Windows runners use short names (RUNNER~1)


class MainTests(unittest.TestCase):
    def test_crash_on_a_merge_asks(self):
        out = io.StringIO()
        orig = mh.decide
        mh.decide = lambda _p: 1 / 0
        try:
            mh.main(io.StringIO(json.dumps({"tool_input": {"command": "gh pr merge 7"}})), out)
            self.assertEqual(json.loads(out.getvalue())["hookSpecificOutput"]["permissionDecision"], "ask")
            out2 = io.StringIO()
            mh.main(io.StringIO(json.dumps({"tool_input": {"command": "ls"}})), out2)
            self.assertEqual(out2.getvalue(), "")
        finally:
            mh.decide = orig

    def test_other_commands_print_nothing(self):
        out = io.StringIO()
        mh.main(io.StringIO(json.dumps({"tool_input": {"command": "ls -la"}})), out)
        self.assertEqual(out.getvalue(), "")

    def test_bad_input_prints_nothing(self):
        out = io.StringIO()
        self.assertEqual(mh.main(io.StringIO("not json"), out), 0)
        self.assertEqual(out.getvalue(), "")

    def test_denial_is_json(self):
        out = io.StringIO()
        mh.main(io.StringIO(json.dumps({"tool_input": {"command": "gh pr merge 7"}})), out)
        self.assertEqual(json.loads(out.getvalue())["hookSpecificOutput"]["hookEventName"], "PreToolUse")


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / ".claude" / "settings.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_merge_adds_and_keeps_others(self):
        settings = {"hooks": {"PreToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "x"}]}],
                              "SessionStart": [{"hooks": []}]}}
        new, changed = mh.merge(settings, CMD)
        self.assertTrue(changed)
        groups = new["hooks"]["PreToolUse"]
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[1], {"matcher": "Bash|PowerShell",
                                     "hooks": [{"type": "command", "command": CMD, "timeout": 60}]})
        self.assertIn("SessionStart", new["hooks"])

    def test_merge_is_idempotent_and_replaces_old_path(self):
        once, _ = mh.merge({}, CMD)
        self.assertEqual(mh.merge(once, CMD), (once, False))
        moved, changed = mh.merge(once, CMD.replace("/x/", "/y/"))
        self.assertTrue(changed)
        self.assertEqual(len(moved["hooks"]["PreToolUse"]), 1)

    def test_reinstall_leaves_neighbours_alone(self):
        theirs = {"type": "command", "command": "lint"}
        old = {"type": "command", "command": "python /old/tools/merge_hook.py --from-ai-builder-setup"}
        settings = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [theirs, old]}]}}
        new, changed = mh.merge(settings, CMD)
        self.assertTrue(changed)
        self.assertEqual(new["hooks"]["PreToolUse"][0], {"matcher": "Bash", "hooks": [theirs]})
        self.assertEqual(new["hooks"]["PreToolUse"][1]["matcher"], "Bash|PowerShell")

    def test_another_projects_merge_hook_is_kept(self):
        other = {"matcher": "Bash", "hooks": [{"type": "command", "command": "python /other/merge_hook.py"}]}
        new, _ = mh.merge({"hooks": {"PreToolUse": [other]}}, CMD)
        self.assertEqual(new["hooks"]["PreToolUse"][0], other)
        self.assertEqual(len(new["hooks"]["PreToolUse"]), 2)

    def test_stale_copy_beside_current_one_is_removed(self):
        once, _ = mh.merge({}, CMD)
        stale = {"matcher": "Bash", "hooks": [{"type": "command", "command": "py /y/merge_hook.py --from-ai-builder-setup"}]}
        once["hooks"]["PreToolUse"].insert(0, stale)
        new, changed = mh.merge(once, CMD)
        self.assertTrue(changed)
        self.assertEqual(len(new["hooks"]["PreToolUse"]), 1)

    def test_settings_changed_while_asking_writes_nothing(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{}")

        def answer_after_edit(_q):
            self.path.write_text('{"model": "changed elsewhere"}')
            return "y"
        self.assertFalse(mh.apply(self.path, inp=answer_after_edit, out=quiet, command=CMD))
        self.assertEqual(json.loads(self.path.read_text()), {"model": "changed elsewhere"})

    def test_command_uses_forward_slashes(self):
        cmd = mh.hook_command("C:\\Python313\\python.exe", repo=Path("C:/Users/me/Code/setup"), windows=True)
        self.assertNotIn("\\", cmd)
        self.assertTrue(cmd.endswith("tools/merge_hook.py --from-ai-builder-setup"))

    def test_apply_asks_and_no_writes_nothing(self):
        mh.apply(self.path, inp=lambda _q: "n", out=quiet, command=CMD)
        self.assertFalse(self.path.exists())

    def test_apply_yes_writes(self):
        mh.apply(self.path, inp=lambda _q: "y", out=quiet, command=CMD)
        data = json.loads(self.path.read_text())
        self.assertEqual(data["hooks"]["PreToolUse"][0]["hooks"][0]["command"], CMD)

    def test_without_a_shell_adds_the_check_and_a_start_check_for_gh(self):
        hooks = mh.claude_hooks("/py dir/python3", repo=Path("/x"))
        old, _ = mh.merge({}, CMD)
        new, changed = mh.merge(old, hooks)
        self.assertTrue(changed)
        self.assertEqual(new["hooks"]["PreToolUse"], [{"matcher": mh.MATCHER, "hooks": hooks}])
        self.assertEqual(hooks[0]["command"], "/py dir/python3")
        self.assertEqual(hooks[0]["args"], ["-I", "-c", hook_entry.IF_THERE, str(Path("/x/tools/merge_hook.py")), mh.OWNER_MARK])
        self.assertNotIn("onFailure", hooks[0])          # or a moved Python would block every command
        self.assertEqual([(h["if"], h["onFailure"]) for h in hooks[1:]],
                         [("Bash(gh *)", "block"), ("PowerShell(gh *)", "block")])
        self.assertEqual(mh.merge(new, hooks), (new, False))

    def test_installed_entries_run(self):
        """Start each entry as Claude Code does: no shell, the payload on stdin."""
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "gh pr merge 7"}}).encode()
        outs = []
        for h in mh.claude_hooks():
            r = subprocess.run([h["command"], *h["args"]], input=payload, capture_output=True, timeout=30)
            self.assertEqual((r.returncode, r.stderr), (0, b""))
            outs.append(r.stdout)
        self.assertEqual(json.loads(outs[0])["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual(outs[1:], [b"", b""])

    def test_when_the_file_is_gone_only_the_gh_entries_block(self):
        codes = [subprocess.run([h["command"], *h["args"]], input=b"{}", capture_output=True, timeout=30).returncode
                 for h in mh.claude_hooks(repo=Path(self.path.parent) / "moved away")]
        self.assertEqual(codes, [0, 2, 2])               # Claude Code reads 2 as "block"

    def test_apply_dry_run_writes_nothing(self):
        mh.apply(self.path, dry_run=True, out=quiet, command=CMD)
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
