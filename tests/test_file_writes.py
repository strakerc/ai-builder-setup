import unittest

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


if __name__ == "__main__":
    unittest.main()
