# configure-claude-permissions.ps1
#
# Kept so the old command still works. It now runs the cross-OS runner:
#   python machine_setup.py permissions [--dry-run]
# which merges this repo's allow / ask / deny rules into
# %USERPROFILE%\.claude\settings.json (backed up first, safe to re-run).
#
# Run it yourself, in your own terminal, from the repo's root folder. Claude
# doesn't change its own permissions, and the runner refuses to write when
# started from inside Claude Code:
#   pwsh -NoProfile -ExecutionPolicy Bypass -File .\windows\configure-claude-permissions.ps1
#
# Add -DryRun to print the merged settings without writing anything.
#
# Kept ASCII-only on purpose: Windows PowerShell 5.1 misreads UTF-8 files
# that have no BOM.

param(
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot

$runnerArgs = @('permissions')
if ($DryRun) { $runnerArgs += '--dry-run' }

if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 (Join-Path $repo 'machine_setup.py') @runnerArgs
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python (Join-Path $repo 'machine_setup.py') @runnerArgs
} else {
    Write-Warning 'Python 3.12+ not found. Install it first: winget install --id Python.Python.3.13 --exact'
    exit 1
}
exit $LASTEXITCODE
