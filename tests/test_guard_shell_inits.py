import unittest

from tools.guard_shell_inits import guard_line, guard_text


class GuardLineTests(unittest.TestCase):
    def test_powershell_atuin(self):
        self.assertEqual(
            guard_line("atuin init powershell | Out-String | Invoke-Expression"),
            "if (Get-Command atuin -ErrorAction SilentlyContinue) "
            "{ atuin init powershell | Out-String | Invoke-Expression }",
        )

    def test_powershell_oh_my_posh_and_iex(self):
        self.assertEqual(
            guard_line("oh-my-posh init pwsh | iex"),
            "if (Get-Command oh-my-posh -ErrorAction SilentlyContinue) { oh-my-posh init pwsh | iex }",
        )

    def test_zsh_atuin(self):
        self.assertEqual(
            guard_line('eval "$(atuin init zsh)"'),
            'command -v atuin >/dev/null 2>&1 && eval "$(atuin init zsh)"',
        )

    def test_already_guarded_lines_untouched(self):
        for line in (
            "if (Get-Command atuin -ErrorAction SilentlyContinue) "
            "{ atuin init powershell | Out-String | Invoke-Expression }",
            'command -v atuin >/dev/null 2>&1 && eval "$(atuin init zsh)"',
            "function u { Set-Location .. }",
        ):
            self.assertEqual(guard_line(line), line)

    def test_text_keeps_crlf_and_is_idempotent(self):
        text = "# hi\r\natuin init powershell | Out-String | Invoke-Expression\r\n"
        once = guard_text(text)
        self.assertIn("\r\n", once)
        self.assertNotIn("\n\n", once.replace("\r\n", "\n").rstrip("\n") + "x")
        self.assertEqual(guard_text(once), once)


if __name__ == "__main__":
    unittest.main()
