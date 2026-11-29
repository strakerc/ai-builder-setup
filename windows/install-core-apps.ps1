# install-core-apps.ps1
#
# Kept so the old command still works. It now runs the cross-OS runner:
#   python machine_setup.py fix [--dry-run] [--tools] [--optional]
# which checks everything in catalog.toml and asks y/n for each missing item.
#
# Run from the repo's root folder in PowerShell 7 (works in 5.1 too):
#   pwsh -NoProfile -ExecutionPolicy Bypass -File .\windows\install-core-apps.ps1
#   pwsh -NoProfile -ExecutionPolicy Bypass -File .\windows\install-core-apps.ps1 -DryRun -Tools
#
# Kept ASCII-only on purpose: Windows PowerShell 5.1 misreads UTF-8 files
# that have no BOM.

param(
    [switch]$DryRun,
    [switch]$Tools,
    [switch]$Optional
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot

$runnerArgs = @('fix')
if ($DryRun)   { $runnerArgs += '--dry-run' }
if ($Tools)    { $runnerArgs += '--tools' }
if ($Optional) { $runnerArgs += '--optional' }

# Prefer the py launcher; plain "python" can be the Microsoft Store stub.
if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 (Join-Path $repo 'machine_setup.py') @runnerArgs
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python (Join-Path $repo 'machine_setup.py') @runnerArgs
} else {
    Write-Warning 'Python 3.12+ not found. Install it first: winget install --id Python.Python.3.13 --exact'
    exit 1
}
exit $LASTEXITCODE
