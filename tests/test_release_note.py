import unittest
from pathlib import Path

from tools.release_note import BEGIN, END, problems

TEMPLATE = Path(__file__).resolve().parent.parent / ".github" / "pull_request_template.md"


def body(note):
    return f"## Release note\n\n{BEGIN}\n{note}\n{END}\n\n## Additional information\n"


class ReleaseNoteTests(unittest.TestCase):
    def test_fine(self):
        for note in ("", "feat(setup): Setup now lists leftovers.", "docs: Clearer steps.",
                     "feat(setup): One.\n\nfix(hooks): Two. (#35)", "feat: One.\r\n\r\nfix: Two.", "feat: One.\nfix: Two.",
                     "feat(setup): Big one.\n\nRelease-As: 2.0.0"):
            with self.subTest(note=note):
                self.assertEqual(problems(body(note)), [])

    def test_a_description_with_no_markers_is_fine(self):
        self.assertEqual(problems("Just text."), [])

    def test_what_release_please_would_drop(self):
        for note in ("<!-- one sentence -->", "Setup now lists leftovers.", "- feat(setup): A bullet.",
                     "feat(setup): Wraps\nover two lines.",
                     "ci: Nobody sees this.",
                     "BREAKING CHANGE: Old files are ignored.", "Release-As: 2.0.0", "Release-As: 2.0.0\nfeat: One."):
            with self.subTest(note=note):
                self.assertEqual(len(problems(body(note))), 1)

    def test_markers_named_twice_missing_or_reversed(self):
        good = body("feat: One.")
        for text in (f"Put it between {BEGIN} and {END}.\n{good}", good.replace(END, ""), f"{END}\nfeat: x\n{BEGIN}"):
            with self.subTest(text=text):
                self.assertEqual(len(problems(text)), 1)

    def test_the_template_passes_untouched_and_filled_in(self):
        text = TEMPLATE.read_text(encoding="utf-8")
        self.assertIn(BEGIN, text)
        self.assertEqual(problems(text), [])
        self.assertEqual(problems(text.replace(f"{BEGIN}\n", f"{BEGIN}\nfeat(setup): Now it does.\n")), [])


if __name__ == "__main__":
    unittest.main()
