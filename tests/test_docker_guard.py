"""Docker Desktop (and anything else with confirm or requires) is never installed
without a plain yes, and never offered on Windows without the WSL 2 package."""

import argparse
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import machine_setup as ms
from tools import declines


def quiet(*_a, **_k):
    pass


class FakeProbe(ms.Probe):
    def __init__(self, wsl: bool):
        super().__init__("mac")
        self._wsl = wsl


class ConfirmAndRequiresTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home = root / "home"
        self.installed = root / "installed"
        self.installed.mkdir()

        def item(id_, tier, spec=None, **extra):
            mac = {"detect_path": [str(self.installed / id_)], "run": [f"install {id_}"], **(spec or {})}
            return {"id": id_, "name": id_.title(), "tier": tier, "blurb": f"What {id_} does.", "mac": mac, **extra}

        self.docker = item("docker", "optional", {"requires": ["wsl"]},
                           confirm="Several GB, a restart, starts at sign-in. Install it now?")
        self.items = [self.docker, item("lite", "optional")]
        self.choices = {"optional": {"title": "Optional extras", "kind": "many", "why": "extras"}}
        self.ran = []
        self._run_command = ms.run_command
        ms.run_command = lambda cmd, os_name: self.ran.append(cmd) or 0   # never start a real shell
        self.out = []

    def tearDown(self):
        ms.run_command = self._run_command
        self.tmp.cleanup()

    def run_fix(self, answers, wsl=True):
        answers = iter(answers)
        asked = []
        args = argparse.Namespace(dry_run=False, step="extras")
        with mock.patch.object(ms, "Probe", lambda _os: FakeProbe(wsl)):
            ms.fix(self.items, "mac", args, inp=lambda q: asked.append(q) or next(answers, "none"),
                   out=self.out.append, choices=self.choices, home=self.home)
        return asked

    # ------------------------------------------------------------ confirm

    def test_all_does_not_pick_a_confirm_item(self):
        self.run_fix(["all"])
        self.assertEqual(self.ran, ["install lite"])
        self.assertTrue(any("Not part of 'all'" in ln for ln in self.out))

    def test_picked_by_number_still_asks_with_its_costs(self):
        asked = self.run_fix(["1", "n"])
        self.assertTrue(any("Several GB" in q for q in asked))
        self.assertEqual(self.ran, [])
        self.assertIn("docker", declines.load(self.home))   # a no is remembered

    def test_yes_to_the_second_question_installs(self):
        self.run_fix(["1", "y"])
        self.assertEqual(self.ran, ["install docker"])
        self.assertNotIn("docker", declines.load(self.home))

    def test_end_of_input_at_the_question_installs_nothing(self):
        answers = iter(["1"])

        def inp(_q):
            try:
                return next(answers)
            except StopIteration:
                raise EOFError
        args = argparse.Namespace(dry_run=False, step="extras")
        with mock.patch.object(ms, "Probe", lambda _os: FakeProbe(True)):
            ms.fix(self.items, "mac", args, inp=inp, out=quiet, choices=self.choices, home=self.home)
        self.assertEqual(self.ran, [])
        self.assertNotIn("docker", declines.load(self.home))   # running out of input isn't a no

    def test_installed_confirm_item_is_not_asked_again(self):
        (self.installed / "docker").write_text("")
        asked = self.run_fix(["all"])
        self.assertFalse(any("Several GB" in q for q in asked))
        self.assertEqual(self.ran, ["install lite"])

    # ------------------------------------------------------------ requires

    def test_missing_requirement_blocks_detection(self):
        res = ms.detect(self.docker["mac"], FakeProbe(False))
        self.assertEqual(res.status, "blocked")
        self.assertIn("wsl --install", res.detail)
        self.assertEqual(ms.detect(self.docker["mac"], FakeProbe(True)).status, "missing")

    def test_installed_item_is_ok_even_without_its_requirement(self):
        (self.installed / "docker").write_text("")
        self.assertEqual(ms.detect(self.docker["mac"], FakeProbe(False)).status, "ok")

    def test_blocked_item_cannot_be_picked_and_is_not_declined(self):
        self.run_fix(["all"], wsl=False)
        self.run_fix(["1", "y"], wsl=False)   # 1 is now the other tool
        self.assertNotIn("install docker", self.ran)
        self.assertNotIn("docker", declines.load(self.home))
        self.assertTrue(any("[blocked] Docker" in ln for ln in self.out))

    def test_update_does_not_offer_a_blocked_item_and_says_why(self):
        out = []
        offered, _ = ms.offers(self.items, "mac", self.choices, FakeProbe(False), {})
        self.assertEqual([it["id"] for _t, g in offered for it in g], ["lite"])
        ms.offer_step(self.items, "mac", self.choices, list_only=True, out=out.append, home=self.home,
                      probe=FakeProbe(False))
        self.assertTrue(any(ln.startswith("Not offered: Docker") and "WSL" in ln for ln in out))

    def run_offer(self, answers):
        answers = iter(answers)

        def inp(_q):
            try:
                return next(answers)
            except StopIteration:
                raise EOFError
        ms.offer_step(self.items, "mac", self.choices, inp=inp, out=quiet, home=self.home,
                      probe=FakeProbe(True))

    def test_update_offer_asks_again_and_remembers_a_no(self):
        self.run_offer(["1", "n"])
        self.assertEqual(self.ran, [])
        self.assertIn("docker", declines.load(self.home))

    def test_update_offer_all_skips_docker(self):
        self.run_offer(["all"])
        self.assertEqual(self.ran, ["install lite"])

    def test_update_offer_end_of_input_at_second_question_is_not_a_no(self):
        self.run_offer(["1"])   # input runs out at the second question
        self.assertEqual(self.ran, [])
        self.assertNotIn("docker", declines.load(self.home))

    def test_install_picked_refuses_a_blocked_item(self):
        statuses = {"docker": ms.Result("blocked", "needs WSL")}
        ok = ms.install_picked(self.docker, "mac", statuses, FakeProbe(False), False, quiet,
                               inp=lambda _q: "y")
        self.assertFalse(ok)
        self.assertEqual(self.ran, [])


class WslProbeTests(unittest.TestCase):
    def test_wsl_package_file_counts(self):
        with tempfile.TemporaryDirectory() as pf:
            (Path(pf) / "WSL").mkdir()
            (Path(pf) / "WSL" / "wsl.exe").write_text("")
            with mock.patch.dict(os.environ, {"ProgramFiles": pf}):
                self.assertTrue(ms.Probe("windows").wsl())

    def test_no_package_is_missing_and_wsl_exe_is_never_run(self):
        with tempfile.TemporaryDirectory() as pf, \
                mock.patch.dict(os.environ, {"ProgramFiles": pf}), \
                mock.patch.object(ms.Probe, "appx", lambda _self, _n: False), \
                mock.patch.object(ms, "run_quiet") as rq:
            self.assertFalse(ms.Probe("windows").wsl())
            rq.assert_not_called()

    def test_store_package_counts(self):
        with tempfile.TemporaryDirectory() as pf, \
                mock.patch.dict(os.environ, {"ProgramFiles": pf}), \
                mock.patch.object(ms.Probe, "appx",
                                  lambda _self, n: n == "MicrosoftCorporationII.WindowsSubsystemForLinux"):
            self.assertTrue(ms.Probe("windows").wsl())

    def test_never_true_off_windows(self):
        self.assertFalse(ms.Probe("mac").wsl())


class DockerCatalogTests(unittest.TestCase):
    def setUp(self):
        self.docker = next(it for it in ms.load_catalog() if it["id"] == "docker")

    def test_docker_asks_with_its_costs(self):
        q = self.docker["confirm"]
        for word in ("GB", "WSL 2", "restart", "sign in"):
            self.assertIn(word, q)

    def test_docker_on_windows_needs_wsl(self):
        self.assertEqual(self.docker["windows"]["requires"], ["wsl"])

    def test_docker_says_how_to_stop_autostart(self):
        for os_name in ("mac", "windows"):
            self.assertIn("Start Docker Desktop when you sign in", self.docker[os_name]["manual"])

    def test_validator_catches_unknown_requirement(self):
        bad = {**self.docker, "windows": {**self.docker["windows"], "requires": ["hyperv"]}}
        self.assertTrue(any("unknown requirement" in p for p in ms.validate_catalog([bad])))


if __name__ == "__main__":
    unittest.main()
