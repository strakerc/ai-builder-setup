import json
import re
import unittest

import machine_setup as ms


class FakeProbe(ms.Probe):
    """A machine with nothing installed, or just the named Windows apps."""

    def __init__(self, os_name, installed=()):
        super().__init__(os_name)
        self.installed = set(installed)

    def uninstall_names(self):
        return self.installed

    def appx(self, _name):
        return False


class OsSetupTests(unittest.TestCase):
    def setUp(self):
        self.items = ms.load_catalog(ms.OS_CATALOG)
        self.ran = []
        self._run_command = ms.run_command
        ms.run_command = lambda cmd, _os: self.ran.append(cmd) or 0   # never start a real shell

    def tearDown(self):
        ms.run_command = self._run_command

    def run_os(self, os_name, answer, dry_run=False, installed=()):
        lines = []
        ms.os_step(os_name, dry_run, inp=lambda _q: answer, out=lines.append, probe=FakeProbe(os_name, installed))
        return "\n".join(lines)

    def test_catalog_is_valid(self):
        self.assertEqual(ms.validate_catalog(self.items, ms.OS_TIERS), [])
        self.assertEqual(ms.validate_choices(ms.load_choices(ms.OS_CATALOG), self.items, ms.OS_TIERS), [])

    def test_the_two_lists_stay_apart(self):
        self.assertFalse({it["id"] for it in self.items} & {it["id"] for it in ms.load_catalog()})
        self.assertFalse(set(ms.OS_TIERS) & (set(ms.TIERS) | set(ms.STEPS.values())))

    def test_shared_settings_file_has_nothing_personal(self):
        text = (ms.REPO / "mac" / "bettertouchtool.bttpreset").read_text(encoding="utf-8")
        self.assertTrue(json.loads(text)["BTTPresetContent"][0]["BTTTriggers"])
        self.assertEqual(set(re.findall(r"/Users/([^/]+)/", text)), {"YOUR_NAME"})
        self.assertNotRegex(text, r"(?i)licen[sc]e|password|token|[\w.]+@[\w.]+|BTTNumberOfStarts")

    def test_shared_taskbar_settings_have_nothing_from_one_pc(self):
        raw = (ms.REPO / "windows" / "trafficmonitor.ini").read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf[general]\r\n"))   # as TrafficMonitor writes it
        text = raw.decode("utf-8-sig")
        self.assertIn("show_task_bar_wnd = true", text)
        self.assertIn("font_name = Cascadia Mono\r\n", text)
        self.assertNotRegex(text, r"(?i)connection_name|position_[xy]|space_win11|\\Users\\|[\w.]+@[\w.]+")

    def test_lists_only_this_systems_apps(self):
        windows, mac = self.run_os("windows", "none"), self.run_os("mac", "none")
        self.assertIn("TrafficMonitor", windows)
        self.assertNotIn("iStat Menus", windows)
        self.assertIn("iStat Menus", mac)
        self.assertNotIn("TrafficMonitor", mac)
        self.assertEqual(self.ran, [])

    def test_installs_only_what_was_picked(self):
        self.run_os("windows", "1")
        self.assertEqual(len(self.ran), 1)
        self.assertIn("zhongyang219.TrafficMonitor.Lite", self.ran[0])

    def test_each_system_has_a_screenshot_app(self):
        self.assertIn("ShareX", self.run_os("windows", "none"))
        self.assertIn("Shottr", self.run_os("mac", "none"))
        self.run_os("windows", "2")
        self.assertIn("ShareX.ShareX", self.ran[0])

    def test_says_how_to_get_trafficmonitor_into_the_taskbar(self):
        output = self.run_os("windows", "1")
        self.assertIn("Show Taskbar Window", output)
        self.assertIn("Display Settings", output)   # CPU and memory are off until added there

    def test_dry_run_runs_nothing(self):
        self.assertIn("Would run", self.run_os("windows", "1", dry_run=True))
        self.assertEqual(self.ran, [])

    def test_installed_app_is_not_installed_again(self):
        self.assertIn("already installed", self.run_os("windows", "1", installed=["TrafficMonitor (Lite)"]))
        self.assertEqual(self.ran, [])


if __name__ == "__main__":
    unittest.main()
