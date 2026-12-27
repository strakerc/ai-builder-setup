# setup.ps1
#
# Step 0 of the setup: works out which OS this is and prints which guide and
# scripts to use. It changes nothing.
#
#   pwsh -NoProfile -File .\setup.ps1
#
# Works in PowerShell 7 (Windows or Mac) and Windows PowerShell 5.1.
# Kept ASCII-only on purpose: Windows PowerShell 5.1 misreads UTF-8 files
# that have no BOM.

$ErrorActionPreference = 'Stop'

# $IsWindows only exists in PowerShell 6+; 5.1 runs only on Windows.
$onWindows = if (Test-Path variable:IsWindows) { $IsWindows } else { $env:OS -eq 'Windows_NT' }
$onMac     = (Test-Path variable:IsMacOS) -and $IsMacOS

if ($onWindows) {
    Write-Host 'This is Windows. Follow windows/README.md.'
    Write-Host ''
    Write-Host 'Then, from the repo root, once Python 3.12+ is installed:'
    Write-Host '  python machine_setup.py check'
    Write-Host '  python machine_setup.py fix --tools'
    Write-Host '  python machine_setup.py rules'
    Write-Host '  python machine_setup.py permissions'
    Write-Host ''
    Write-Host 'Run the permissions step yourself; Claude will not change its own permissions.'
} elseif ($onMac) {
    Write-Host 'Wrong OS for setup.ps1: this is a Mac. Use ./setup.sh in Terminal instead,'
    Write-Host 'and follow mac/README.md.'
    exit 1
} else {
    Write-Host 'Wrong OS for setup.ps1: this is neither Windows nor macOS.'
    Write-Host 'On your own Linux machine, use sh ./setup.sh instead, and follow linux/README.md.'
    Write-Host 'If you are Claude, you may be in the cloud sandbox: stop and install nothing here.'
    Write-Host 'See "If Claude is running this setup" in README.md.'
    exit 1
}
