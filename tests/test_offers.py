import argparse
import tempfile
import unittest
from pathlib import Path

import machine_setup as ms
from tools import declines, releases


def quiet(*_a, **_k):
    pass


class OfferTests(unittest.TestCase):
    """update's offers and fix's declines, on a small made-up catalog (Mac specs)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home = root / "home"
        self.installed = root / "installed"
        self.installed.mkdir()

        def item(id_, tier, **extra):
            return {"id": id_, "name": id_.title(), "tier": tier, "blurb": f"What {id_} does.",
                    "mac": {"detect_path": [str(self.installed / id_)], "run": ["true"]}, **extra}

        self.items = [item("jq", "core"), item("docker", "optional"), item("zed", "coding-tool"),
                      item("bitwarden", "secrets", choice="bitwarden")]
        self.choices = {
            "core": {"title": "Core tools", "kind": "each", "why": "core"},
            "optional": {"title": "Optional extras", "kind": "many", "why": "extras"},
            "coding-tool": {"title": "Coding tools", "kind": "many", "why": "tools"},
            "secrets": {"title": "Secrets manager", "kind": "one", "why": "secrets", "default": "bitwarden",
                        "option": [{"id": "bitwarden", "name": "Bitwarden", "blurb": "Free."}]},
        }

        self.ran = []
        self._run_command = ms.run_command
        ms.run_command = lambda cmd, os_name: self.ran.append(cmd) or 0   # never start a real shell

    def tearDown(self):
        ms.run_command = self._run_command
        self.tmp.cleanup()

    def offered(self):
        offered, skipped = ms.offers(self.items, "mac", self.choices, ms.Probe("mac"), declines.load(self.home))
        return [it["id"] if "id" in it else t for t, g in offered for it in g], skipped

    def run_fix(self, answers, step=None):
        answers = iter(answers)
        args = argparse.Namespace(dry_run=False, step=step)
        ms.fix(self.items, "mac", args, inp=lambda _q: next(answers, "none"), out=quiet, choices=self.choices,
               home=self.home)

    # ------------------------------------------------------------ remembering a no

    def test_everything_missing_is_offered_at_first(self):
        ids, skipped = self.offered()
        self.assertEqual(sorted(ids), ["bitwarden", "docker", "jq", "zed"])
        self.assertEqual(skipped, [])

    def test_no_in_fix_is_not_offered_by_update(self):
        self.run_fix(["n", "none", "none", "none", "none"])
        ids, skipped = self.offered()
        self.assertEqual(ids, [])
        self.assertEqual(sorted(skipped), ["Docker", "Jq", "Secrets manager", "Zed"])

    def test_fix_still_offers_a_declined_item_and_yes_clears_it(self):
        self.run_fix(["n", "none", "none", "none", "none"])
        asked = []
        args = argparse.Namespace(dry_run=False, step="core")
        ms.fix(self.items, "mac", args, inp=lambda q: asked.append(q) or "y", out=quiet,
               choices=self.choices, home=self.home)
        self.assertTrue(any("Jq" in q for q in asked))
        self.assertNotIn("jq", declines.load(self.home))

    def test_changed_blurb_brings_it_back(self):
        self.run_fix(["n", "none", "none", "none", "none"])
        self.items[1]["blurb"] = "Docker, now with something new."
        ids, _ = self.offered()
        self.assertEqual(ids, ["docker"])

    def test_new_release_alone_does_not_bring_it_back(self):
        self.run_fix(["n", "none", "none", "none", "none"])
        state = releases.load_state(self.home)
        state["rules_version"] = "v99.0.0"
        releases.save_state(state, self.home)
        self.assertEqual(self.offered()[0], [])

    def test_dry_run_fix_records_nothing(self):
        answers = iter(["n"])
        ms.fix(self.items, "mac", argparse.Namespace(dry_run=True, step=None), inp=lambda _q: next(answers, "none"),
               out=quiet, choices=self.choices, home=self.home)
        self.assertEqual(declines.load(self.home), {})

    def test_picking_an_option_that_installs_nothing_settles_the_choice(self):
        self.choices["secrets"]["option"].append(
            {"id": "builtin", "name": "Built-in", "blurb": "Nothing to install.", "installs_nothing": True})
        self.run_fix(["y", "none", "none", "none", "2"])
        ids, _ = self.offered()
        self.assertNotIn("secrets", ids)
        self.assertNotIn("bitwarden", ids)

    def test_input_running_out_is_not_saved_as_a_no(self):
        answers = iter(["n"])

        def inp(_q):
            try:
                return next(answers)
            except StopIteration:
                raise EOFError
        ms.offer_step(self.items, "mac", self.choices, inp=inp, out=quiet, home=self.home, probe=ms.Probe("mac"))
        self.assertEqual(sorted(declines.load(self.home)), ["jq"])

    def test_too_old_is_offered_despite_a_no(self):
        self.run_fix(["n"])
        (self.installed / "jq").write_text("")
        self.items[0]["mac"].update(version_cmd="echo 1.0", min_version="2.0")
        ids, _ = self.offered()
        self.assertIn("jq", ids)

    def test_half_installed_option_is_offered_to_finish(self):
        self.items.append({"id": "bw-cli", "name": "Bw-Cli", "tier": "secrets", "choice": "bitwarden",
                           "blurb": "CLI.", "mac": {"detect_path": [str(self.installed / "bw-cli")], "run": ["true"]}})
        (self.installed / "bitwarden").write_text("")
        ids, _ = self.offered()
        self.assertIn("bw-cli", ids)
        (self.installed / "bw-cli").write_text("")
        self.assertNotIn("bw-cli", self.offered()[0])

    # ------------------------------------------------------------ judging the machine

    def test_item_installed_by_hand_is_not_offered(self):
        (self.installed / "docker").write_text("")
        (self.installed / "bitwarden").write_text("")
        ids, _ = self.offered()
        self.assertEqual(sorted(ids), ["jq", "zed"])

    # ------------------------------------------------------------ the offer step

    def test_offer_step_asks_and_remembers_each_no(self):
        answers = iter(["n", "none", "none", "none"])
        lines = []
        ms.offer_step(self.items, "mac", self.choices, inp=lambda _q: next(answers), out=lines.append,
                      home=self.home, probe=ms.Probe("mac"))
        self.assertEqual(sorted(declines.load(self.home)), ["docker", "jq", "secrets", "zed"])
        lines = []
        ms.offer_step(self.items, "mac", self.choices, inp=lambda _q: self.fail("asked again"),
                      out=lines.append, home=self.home, probe=ms.Probe("mac"))
        self.assertTrue(any("No new tools" in l for l in lines))
        self.assertTrue(any("you said no before" in l and "`fix`" in l for l in lines))

    def test_offer_dry_run_lists_and_writes_nothing(self):
        lines = []
        ms.offer_step(self.items, "mac", self.choices, dry_run=True, inp=lambda _q: self.fail("asked"),
                      out=lines.append, home=self.home, probe=ms.Probe("mac"))
        text = "\n".join(lines)
        self.assertIn("Jq", text)
        self.assertIn("fix --step core", text)
        self.assertFalse(releases.state_path(self.home).exists())

    def test_offer_list_tells_claude_to_ask_in_chat(self):
        lines = []
        ms.offer_step(self.items, "mac", self.choices, list_only=True, inp=lambda _q: self.fail("asked"),
                      out=lines.append, home=self.home, probe=ms.Probe("mac"))
        self.assertTrue(any("Claude: ask the person" in l for l in lines))
        self.assertEqual(declines.load(self.home), {})


if __name__ == "__main__":
    unittest.main()
