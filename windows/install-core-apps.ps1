# install-core-apps.ps1
#
# Checks for Firefox, Claude Code (CLI), Matt Pocock's skills (a Claude Code
# plugin), the Claude desktop app, the Codex CLI and the Codex desktop app.
# For each one that is missing, asks y/n before installing it. Nothing is
# installed without a "y".
#
# The CLIs and the desktop apps are checked separately: having the Claude or
# Codex desktop app does not give you the `claude` or `codex` command, and
# the reverse.
#
# Run from the repo's root folder in PowerShell 7 (works in 5.1 too):
#   pwsh -NoProfile -ExecutionPolicy Bypass -File .\windows\install-core-apps.ps1
#
# Add -DryRun to try the prompts without installing anything: every app is
# treated as missing, and a "y" only prints the command it would run.
#
# Kept ASCII-only on purpose: Windows PowerShell 5.1 misreads UTF-8 files
# that have no BOM.

param(
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

function Update-SessionPath {
    # Pick up PATH changes made by installers without opening a new terminal.
    $machine = [Environment]::GetEnvironmentVariable('PATH', 'Machine')
    $user    = [Environment]::GetEnvironmentVariable('PATH', 'User')
    $env:PATH = "$machine;$user"
}

function Read-YesNo([string]$Question) {
    while ($true) {
        $answer = (Read-Host "$Question [y/n]").Trim().ToLower()
        if ($answer -in @('y', 'yes')) { return $true }
        if ($answer -in @('n', 'no'))  { return $false }
        Write-Host '  Please answer y or n.'
    }
}

function Test-StorePackage([string[]]$Names) {
    # MSIX / Store packages. Get-AppxPackage can fail in some PowerShell 7
    # builds, so treat an error as "not found" and let the caller fall back.
    foreach ($n in $Names) {
        try {
            if (Get-AppxPackage -Name $n -ErrorAction Stop) { return $true }
        } catch { }
    }
    return $false
}

function Test-UninstallEntry([string]$DisplayName) {
    $keys = @(
        'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
    )
    $hit = Get-ItemProperty $keys -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -eq $DisplayName }
    return [bool]$hit
}

function Test-Firefox {
    $appPath = 'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\firefox.exe'
    if (Test-Path "HKLM:\$appPath") { return $true }
    if (Test-Path "HKCU:\$appPath") { return $true }
    $candidates = @(
        "$env:ProgramFiles\Mozilla Firefox\firefox.exe",
        "${env:ProgramFiles(x86)}\Mozilla Firefox\firefox.exe",
        "$env:LOCALAPPDATA\Mozilla Firefox\firefox.exe"
    )
    foreach ($c in $candidates) { if ($c -and (Test-Path $c)) { return $true } }
    return [bool](Get-Command firefox -ErrorAction SilentlyContinue)
}

function Test-ClaudeCode {
    if (Get-Command claude -ErrorAction SilentlyContinue) { return $true }
    # Installed but not on PATH yet (see Part 1, "Add it to PATH").
    return (Test-Path "$env:USERPROFILE\.local\bin\claude.exe")
}

function Test-ClaudeDesktop {
    # Current installer is an MSIX package; older ones were a per-user exe
    # under %LOCALAPPDATA%\AnthropicClaude with an uninstall entry "Claude".
    if (Test-StorePackage @('AnthropicPBC.Claude')) { return $true }
    if (Test-Path "$env:LOCALAPPDATA\Microsoft\WindowsApps\AnthropicPBC.Claude_fnn82j28hfe8t") { return $true }
    if (Test-Path "$env:LOCALAPPDATA\AnthropicClaude\claude.exe") { return $true }
    return (Test-UninstallEntry 'Claude')
}

function Test-Codex {
    if (Get-Command codex -ErrorAction SilentlyContinue) { return $true }
    return (Test-Path "$env:APPDATA\npm\codex.cmd")
}

function Test-CodexDesktop {
    # The Codex desktop app ships as the Store package OpenAI.Codex (winget
    # lists it as "ChatGPT", id OpenAI.ChatGPT). Its app alias is the
    # fallback when Get-AppxPackage is unavailable.
    if (Test-StorePackage @('OpenAI.Codex', 'OpenAI.CodexBeta')) { return $true }
    return (Test-Path "$env:LOCALAPPDATA\Microsoft\WindowsApps\OpenAI.Codex_2p2nqsd0c76g0")
}

$PocockIds = @('mattpocock-skills', 'skills-for-real-engineers')
$PocockInstallId = 'skills-for-real-engineers@anthropic-plugin-directory'

function Test-PocockSkills {
    # Matt Pocock's skills (https://github.com/mattpocock/skills). The plugin
    # directory lists them as skills-for-real-engineers; a copy synced from
    # your claude.ai account shows up as mattpocock-skills@synced. Either one
    # counts, as long as it is enabled.
    if (-not (Get-Command claude -ErrorAction SilentlyContinue)) { return $false }
    try {
        $raw = (& claude plugin list --json 2>$null) -join "`n"
        $list = $raw | ConvertFrom-Json
    } catch { return $false }
    $installed = if ($list.PSObject.Properties['installed']) { $list.installed } else { $list }
    foreach ($p in @($installed)) {
        $name = ($p.id -split '@')[0]
        if (($PocockIds -contains $name) -and ($p.enabled -ne $false)) { return $true }
    }
    return $false
}

function Install-PocockSkills {
    if (-not (Get-Command claude -ErrorAction SilentlyContinue)) {
        Write-Warning 'claude not found. Install Claude Code (the item above) first, then re-run this script.'
        return
    }
    claude plugin install $PocockInstallId
}

function Install-WingetPackage([string]$Id, [string]$Fallback) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Write-Warning "winget not found. $Fallback"
        return
    }
    winget install --id $Id --exact --accept-package-agreements --accept-source-agreements
}

function Install-ClaudeCode {
    Invoke-RestMethod https://claude.ai/install.ps1 | Invoke-Expression
    # Same PATH fix as Part 1: claude.exe lands in %USERPROFILE%\.local\bin.
    $bin  = "$env:USERPROFILE\.local\bin"
    $user = [Environment]::GetEnvironmentVariable('PATH', 'User')
    if (-not (($user -split ';') -contains $bin)) {
        [Environment]::SetEnvironmentVariable('PATH', "$user;$bin", 'User')
        Write-Host "  Added $bin to your user PATH."
    }
}

function Install-Codex {
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        Write-Warning 'npm not found. Install Node.js first (Prerequisites > Node.js), then re-run this script.'
        return
    }
    npm install -g @openai/codex
}

$apps = @(
    @{ Name = 'Firefox'
       Test = { Test-Firefox }
       Install = { Install-WingetPackage 'Mozilla.Firefox' 'Install Firefox from https://www.mozilla.org/firefox/ instead.' }
       Command = 'winget install --id Mozilla.Firefox --exact --accept-package-agreements --accept-source-agreements'
       Verify = 'Open Firefox from the Start menu' },
    @{ Name = 'Claude Code (CLI)'
       Test = { Test-ClaudeCode }
       Install = { Install-ClaudeCode }
       Command = 'Invoke-RestMethod https://claude.ai/install.ps1 | Invoke-Expression'
       Verify = 'claude --version' },
    @{ Name = "Matt Pocock's skills (Claude Code plugin)"
       Test = { Test-PocockSkills }
       Install = { Install-PocockSkills }
       Command = 'claude plugin install skills-for-real-engineers@anthropic-plugin-directory'
       Verify = 'claude plugin list' },
    @{ Name = 'Claude desktop app'
       Test = { Test-ClaudeDesktop }
       Install = { Install-WingetPackage 'Anthropic.Claude' 'Download it from https://claude.ai/download instead.' }
       Command = 'winget install --id Anthropic.Claude --exact --accept-package-agreements --accept-source-agreements'
       Verify = 'Open Claude from the Start menu' },
    @{ Name = 'Codex CLI'
       Test = { Test-Codex }
       Install = { Install-Codex }
       Command = 'npm install -g @openai/codex'
       Verify = 'codex --version' },
    @{ Name = 'Codex desktop app'
       Test = { Test-CodexDesktop }
       Install = { Install-WingetPackage 'OpenAI.ChatGPT' 'Install "ChatGPT" (the Codex app) from the Microsoft Store instead.' }
       Command = 'winget install --id OpenAI.ChatGPT --exact --accept-package-agreements --accept-source-agreements'
       Verify = 'Open Codex (listed as ChatGPT) from the Start menu' }
)

if ($DryRun) {
    Write-Host 'Dry run: every app is treated as missing and nothing will be installed.'
    Write-Host ''
}

foreach ($app in $apps) {
    $found = [bool](& $app.Test)
    if ($DryRun) {
        $actual = if ($found) { 'actually installed' } else { 'actually missing' }
        Write-Host "[missing] $($app.Name) (dry run; $actual)"
    } elseif ($found) {
        Write-Host "[ok]      $($app.Name) is already installed."
        continue
    } else {
        Write-Host "[missing] $($app.Name) is not installed."
    }
    if (-not (Read-YesNo "  Install $($app.Name) now?")) {
        Write-Host "  Skipped $($app.Name)."
        continue
    }
    if ($DryRun) {
        Write-Host "  Would install with: $($app.Command)"
        continue
    }
    try {
        & $app.Install
        Update-SessionPath
        if (& $app.Test) {
            Write-Host "  $($app.Name) installed. Check with: $($app.Verify)"
        } else {
            Write-Warning "$($app.Name) install finished but it was not detected. Open a new terminal and check with: $($app.Verify)"
        }
    } catch {
        Write-Warning "Installing $($app.Name) failed: $($_.Exception.Message)"
    }
}

Write-Host ''
if ($DryRun) {
    Write-Host 'Dry run finished. Nothing was installed.'
} else {
    Write-Host 'Done. Open a new terminal before using anything that was just installed.'
}
