param(
    [switch]$Apply
)

$ErrorActionPreference = "Stop"

if ($Apply) {
    Write-Error "Apply is refused. This script only prints the plan."
    exit 2
}

Write-Output "ZenolithAI setup plan. Nothing is applied."
Write-Output "Account: ZenolithAI remains a standard user in Users, not Administrators."
Write-Output "Profile: C:\Users\ZenolithAI stays in place. NTUSER.DAT is not edited."
Write-Output "Sign-in: automatic sign-in is not configured. No default sign-in change. No Switch User. No interactive desktop logon."
Write-Output "Rights: SeBatchLogonRight only if it is still missing, using a local password prompt. The password is not printed or stored in this file."
Write-Output "Tasks: backend, scheduler, and frontend would run as ZenolithAI with limited privileges whether that account is signed in or not."
Write-Output "Tray: stays in the interactive administrator session for notifications, approved apps, microphone, and speakers."
Write-Output "Permissions: the detailed dry run is services\account\permissions-dry-run.ps1. It prints commands and applies nothing."
Write-Output "WSL: a new distro would be registered to ZenolithAI. The existing Ubuntu distro is not copied or shut down."
Write-Output "GPU: RX 9070 XT access is checked only after that distro exists."
Write-Output "Settings: per-user only. Show file extensions. No OneDrive sign-in. No machine-wide policy."

$account = Get-LocalUser -Name "ZenolithAI" -ErrorAction SilentlyContinue
if ($null -eq $account) {
    Write-Output "Observed account: not found."
} else {
    Write-Output ("Observed account enabled: " + $account.Enabled)
}
Write-Output "End of plan."
