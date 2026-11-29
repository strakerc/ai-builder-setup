# configure-claude-permissions.ps1
#
# Adds allow rules to %USERPROFILE%\.claude\settings.json so Claude Code can
# run this guide's setup commands without being refused: git push, winget
# install, npm install -g and the install-core-apps.ps1 script. In auto mode
# Claude Code otherwise refuses some of these outright (no prompt you can
# click), for example a push straight to main.
#
# Run it yourself, in your own terminal. Claude should not change its own
# permission settings, so this is the user's step:
#   pwsh -NoProfile -ExecutionPolicy Bypass -File .\windows\configure-claude-permissions.ps1
# (from the repo's root folder).
#
# Add -DryRun to print the merged settings without writing anything.
#
# Safe to re-run: rules already present are left alone, every other setting
# is kept, and the old file is backed up next to it before any write.
#
# Kept ASCII-only on purpose: Windows PowerShell 5.1 misreads UTF-8 files
# that have no BOM.

param(
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'

# Same commands for both of Claude Code's shell tools on Windows.
# The script path is relative to the repo's root folder, which is where the
# guide runs it from. (Older versions of this script added the same rule
# without "windows\"; if you have it, it is harmless and is left alone.)
$commands = @(
    'git push *',
    'winget install *',
    'npm install -g *',
    'npm.cmd install -g *',
    'pwsh -NoProfile -ExecutionPolicy Bypass -File .\windows\install-core-apps.ps1 *'
)
$rules = @()
foreach ($tool in @('Bash', 'PowerShell')) {
    foreach ($c in $commands) { $rules += "$tool($c)" }
}

$dir  = Join-Path $env:USERPROFILE '.claude'
$path = Join-Path $dir 'settings.json'

if (Test-Path $path) {
    $raw = [IO.File]::ReadAllText($path)
    if ($raw.Trim()) {
        try {
            $settings = $raw | ConvertFrom-Json
        } catch {
            throw "$path is not valid JSON, so it was left alone. Fix it and re-run. ($($_.Exception.Message))"
        }
    } else {
        $settings = New-Object PSObject
    }
} else {
    $settings = New-Object PSObject
}

if (-not $settings.PSObject.Properties['permissions']) {
    $settings | Add-Member -NotePropertyName permissions -NotePropertyValue (New-Object PSObject)
}
$perms = $settings.permissions
if (-not $perms.PSObject.Properties['allow']) {
    $perms | Add-Member -NotePropertyName allow -NotePropertyValue @()
}

$allow = @($perms.allow | Where-Object { $_ -ne $null })
$added = @()
foreach ($r in $rules) {
    if ($allow -notcontains $r) {
        $allow += $r
        $added += $r
    }
}

if ($added.Count -eq 0) {
    Write-Host "[ok] $path already has all $($rules.Count) rules. Nothing to change."
    return
}

$perms.allow = [object[]]$allow
$json = $settings | ConvertTo-Json -Depth 32

Write-Host "Rules to add to $($path):"
foreach ($r in $added) { Write-Host "  + $r" }
Write-Host ''

if ($DryRun) {
    Write-Host 'Dry run: settings.json would become:'
    Write-Host $json
    Write-Host ''
    Write-Host 'Dry run finished. Nothing was written.'
    return
}

if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
if (Test-Path $path) {
    $backup = "$path.bak-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
    Copy-Item $path $backup
    Write-Host "Backed up the old file to $backup"
}
[IO.File]::WriteAllText($path, $json + "`n", (New-Object Text.UTF8Encoding($false)))
Write-Host "Wrote $path. Restart Claude Code (or start a new session) to pick it up."
