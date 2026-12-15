#Requires -RunAsAdministrator
<#
.SYNOPSIS
Delete the ZenolithAI account, its profile, and ProgramData\ZenolithAI.

This does not delete your Windows profile. Type ZenolithAI to confirm.
#>
$ErrorActionPreference = "Stop"
$typed = Read-Host "Type ZenolithAI to delete the account and only its data"
if ($typed -ne "ZenolithAI") { throw "Cancelled." }

schtasks /Delete /TN "\ZenolithAI\Backend" /F
schtasks /Delete /TN "\ZenolithAI\Scheduler" /F
schtasks /Delete /TN "\ZenolithAI\Frontend" /F
schtasks /Delete /TN "\ZenolithAI\Tray" /F
net user ZenolithAI /delete

$targets = @(
    "C:\Users\ZenolithAI",
    "C:\ProgramData\ZenolithAI"
)
foreach ($target in $targets) {
    $full = [IO.Path]::GetFullPath($target)
    $allowed = $full -eq "C:\Users\ZenolithAI" -or $full -eq "C:\ProgramData\ZenolithAI"
    if (-not $allowed) { throw "Refusing to delete $full" }
    if (Test-Path -LiteralPath $full) {
        Remove-Item -LiteralPath $full -Recurse -Force
    }
}
Write-Host "ZenolithAI account and its two data roots were removed."
