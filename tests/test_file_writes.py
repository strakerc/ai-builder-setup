import builtins
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools import file_writes
from tools.file_writes import WAITS, retry_locked


class RetryTests(unittest.TestCase):
    def run_with(self, failures, error=PermissionError, unchanged=lambda: True, windows=True):
        self.tries, self.slept = 0, []

        def write():
            self.tries += 1
            if self.tries <= failures:
                raise error("in use")
        return retry_locked(write, unchanged, windows=windows, sleep=self.slept.append)

    def test_retries_a_locked_file(self):
        self.assertTrue(self.run_with(2))
        self.assertEqual((self.tries, self.slept), (3, list(WAITS[:2])))

    def test_gives_up_after_the_last_wait(self):
        with self.assertRaises(PermissionError):
            self.run_with(99)
        self.assertEqual(self.tries, len(WAITS) + 1)

    def test_only_that_error_and_only_on_windows(self):
        with self.assertRaises(PermissionError):
            self.run_with(1, windows=False)
        with self.assertRaises(FileNotFoundError):
            self.run_with(1, error=FileNotFoundError)
        self.assertEqual(self.tries, 1)

    def test_someone_elses_write_wins(self):
        self.assertFalse(self.run_with(1, unchanged=lambda: False))
        self.assertEqual(self.tries, 1)

    def test_still_locked_for_reading_keeps_trying(self):
        def locked():
            raise PermissionError
        self.assertTrue(self.run_with(1, unchanged=locked))


class WriteTextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "f.txt"
        self.path.write_bytes(b"old")

    def tearDown(self):
        self.tmp.cleanup()

    def locked_once(self, meanwhile=lambda: None):
        """Pretend to be on Windows, with the file locked for the first write."""
        real, state = builtins.open, {"locked": True}

        def fake_open(file, mode="r", *a, **k):
            if "w" in mode and state["locked"]:
                state["locked"] = False
                meanwhile()
                raise PermissionError("in use")
            return real(file, mode, *a, **k)
        retry = file_writes.retry_locked
        with mock.patch("builtins.open", fake_open), mock.patch.object(
                file_writes, "retry_locked", lambda w, u: retry(w, u, windows=True, sleep=lambda _s: None)):
            return file_writes.write_text(self.path, "new\r\n")

    def test_writes_once_the_lock_clears(self):
        self.assertTrue(self.locked_once())
        self.assertEqual(self.path.read_bytes(), b"new\r\n")

    def test_keeps_what_someone_else_saved_meanwhile(self):
        self.assertFalse(self.locked_once(lambda: self.path.write_bytes(b"theirs")))
        self.assertEqual(self.path.read_bytes(), b"theirs")

    def test_error_while_writing_is_raised_not_taken_for_a_change(self):
        with self.assertRaises(UnicodeEncodeError):
            file_writes.write_text(self.path, "\ud800")


if __name__ == "__main__":
    unittest.main()
