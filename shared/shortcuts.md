# Straker's ridiculous shortcuts

`u` goes up one folder, `uu` two, and so on up to `uuuuu`. A good builder is a
lazy builder. Shoutout to @markusp; may his trolling never die.

Both guides add them to the shell profile. Same names, same behaviour.

## Mac: zsh aliases (`~/.zshrc`)

```zsh
# Straker's ridiculous shortcuts: go up 1-5 folders
alias u="cd ../"
alias uu="cd ../.."
alias uuu="cd ../../.."
alias uuuu="cd ../../../.."
alias uuuuu="cd ../../../../.."
```

Reload with `source ~/.zshrc`.

## Windows: PowerShell functions (`$PROFILE`)

```powershell
# Straker's ridiculous shortcuts: go up 1-5 folders
function u     { Set-Location .. }
function uu    { Set-Location ..\.. }
function uuu   { Set-Location ..\..\.. }
function uuuu  { Set-Location ..\..\..\.. }
function uuuuu { Set-Location ..\..\..\..\.. }
```

Reload with `. $PROFILE`. These are functions rather than aliases because a
PowerShell alias can only name a command; it can't carry arguments like
`..\..`. None of the five names is taken in Windows PowerShell 5.1 or
PowerShell 7, and at the drive root they stay put without an error.

## Check

From any subfolder, `u` then `pwd` (zsh) or `(Get-Location).Path`
(PowerShell) should print the parent folder.
