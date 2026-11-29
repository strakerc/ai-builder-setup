import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools import sync_worker_secrets as sws

SECRET = "s3cr3t-value-never-shown"


def fake_run(calls):
    def run(argv, **kw):
        calls.append((argv, kw))
        if argv[1:3] == ["get", "item"]:
            if argv[3] == "absent":
                return subprocess.CompletedProcess(argv, 1, "", "Not found.")
            return subprocess.CompletedProcess(argv, 0, json.dumps({"login": {"password": SECRET + "\r\n"}}), "")
        return subprocess.CompletedProcess(argv, 0, "Finished processing secrets file", "")
    return run


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        (d / "workers" / "tradebot").mkdir(parents=True)
        self.map = d / "map.toml"
        self.map.write_text('workers_root = "workers"\n[[secret]]\nworker = "tradebot"\n'
                            'name = "ANTHROPIC_API_KEY"\nitem = "dow tradebot key"\n', encoding="utf-8")
        self.env = mock.patch.dict(os.environ, {"BW_SESSION": "x"})
        self.env.start()
        self.which = mock.patch.object(sws, "find_bw", return_value="bw")
        self.which.start()

    def tearDown(self):
        self.env.stop()
        self.which.stop()
        self.tmp.cleanup()

    def go(self, *argv):
        calls, lines = [], []
        code = sws.main([str(self.map), *argv], run=fake_run(calls), out=lines.append)
        return code, calls, "\n".join(lines)

    def test_check_only_uploads_nothing(self):
        code, calls, text = self.go()
        self.assertEqual(code, 0)
        self.assertFalse(any("wrangler" in c[0] for c in calls))
        self.assertNotIn(SECRET, text)

    def test_apply_pipes_json_on_stdin(self):
        code, calls, text = self.go("--apply")
        self.assertEqual(code, 0)
        argv, kw = next(c for c in calls if "wrangler" in c[0])
        self.assertEqual(argv[1:], ["wrangler", "secret", "bulk"])
        self.assertEqual(json.loads(kw["input"]), {"ANTHROPIC_API_KEY": SECRET})  # line ending stripped
        self.assertTrue(str(kw["cwd"]).endswith("tradebot"))
        self.assertNotIn(SECRET, " ".join(argv))
        self.assertNotIn(SECRET, text)

    def test_missing_item_stops_everything(self):
        self.map.write_text(self.map.read_text() + '[[secret]]\nworker = "tradebot"\nname = "X"\nitem = "absent"\n')
        code, calls, text = self.go("--apply")
        self.assertEqual(code, 1)
        self.assertFalse(any("wrangler" in c[0] for c in calls))

    def test_locked_vault(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            code, _, text = self.go()
        self.assertEqual(code, 1)
        self.assertIn("bw unlock", text)


if __name__ == "__main__":
    unittest.main()
