param(
    [switch]$Apply
)

$ErrorActionPreference = "Stop"

if ($Apply) {
    Write-Error "Apply is refused. This script only prints the dry run."
    exit 2
}

Write-Output "ZenolithAI permissions dry run. Nothing is applied."
Write-Output "Account DESKTOP-M19GFLI\ZenolithAI stays a standard user in Users. It is not an administrator."
Write-Output "REFUSED. Do not add ZenolithAI to Administrators. Do not grant it system-wide administrator rights."
Write-Output "REFUSED. Do not set AutoAdminLogon, DefaultUserName, DefaultPassword, or ForceAutoLogon."
Write-Output "KEPT. ZenolithAI:(OI)(CI)(F) on C:\Users\ZenolithAI\AppData\Local\ZenolithAI stays so the standard account can develop and edit its own files."
Write-Output "That folder right is limited to the account's own home. It does not make ZenolithAI an administrator."
Write-Output "Automatic sign-in stays off. No Winlogon write. No Switch User. No interactive desktop logon."
Write-Output "approved-folders.txt under the Zenolith home is a protected list. ZenolithAI must not be given a write grant that lets it rewrite that file."
Write-Output "The API already requires the tray key before writing approved-folders.txt. The future deny-write ACL covers that file. This script does not apply it."
Write-Output "The tray desktop key file is for the interactive user, at LocalAppData\Zenolith\desktop-key, outside the ZenolithAI profile and outside the project."
Write-Output "This plan does not grant the ZenolithAI account access to that file. This script does not create or lock that file."
Write-Output "Leave services\account\install.ps1 unused. It would replace the account password."
Write-Output "Observed from a non-elevated session: the account is enabled, it is in Users, it is not in Administrators, no \ZenolithAI\ tasks exist, AutoAdminLogon and DefaultUserName are empty, and DefaultPassword is absent."
Write-Output "Observed: listing C:\Users\ZenolithAI\AppData\Local\ZenolithAI was denied. The store path was not visible. C:\ProgramData\ZenolithAI\api.token already allows read for ZenolithAI, DaeliaCyberPunk, Administrators, and SYSTEM."
Write-Output "Approve one step at a time. The first command only displays ACLs."
Write-Output ""
Write-Output "STEP 0, read only, run from an elevated PowerShell. Approve this first."
Write-Output 'icacls "C:\Users\ZenolithAI\AppData\Local\ZenolithAI"'
Write-Output 'icacls "C:\ProgramData\ZenolithAI"'
Write-Output 'icacls "C:\ProgramData\ZenolithAI\api.token"'
Write-Output 'Get-LocalGroupMember -Group Users | Where-Object { $_.Name -match "\\ZenolithAI$" }'
Write-Output 'Get-LocalGroupMember -Group Administrators | Where-Object { $_.Name -match "\\ZenolithAI$" }'
Write-Output 'Get-ScheduledTask | Where-Object { $_.TaskPath -like "\ZenolithAI\*" }'
Write-Output 'Get-ItemProperty -Path "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon" | Select-Object AutoAdminLogon, DefaultUserName, DefaultPassword'
Write-Output ""
Write-Output "STEP 1, backup ACL text into the project. This writes backup files and does not copy api.token."
Write-Output '$stamp = Get-Date -Format "yyyyMMdd-HHmmss"'
Write-Output '$dest = "D:\x141\ZenolithProjects\ZenolithAI\backups\permissions-$stamp"'
Write-Output 'New-Item -ItemType Directory -Force -Path $dest | Out-Null'
Write-Output 'icacls "D:\x141\ZenolithProjects\ZenolithAI" /save "$dest\project.acl" /T /C'
Write-Output 'icacls "C:\ProgramData\ZenolithAI" /save "$dest\program-data.acl" /T /C'
Write-Output 'icacls "C:\Users\ZenolithAI\AppData\Local\ZenolithAI" /save "$dest\home.acl" /T /C'
Write-Output ""
Write-Output "STEP 1b, only if step 0 still says Access is denied for Administrators. This lets an elevated session create the store and set the later denies. It does not give ZenolithAI more rights."
Write-Output 'takeown /F "C:\Users\ZenolithAI\AppData\Local\ZenolithAI" /A /R /D Y'
Write-Output 'icacls "C:\Users\ZenolithAI\AppData\Local\ZenolithAI" /grant "BUILTIN\Administrators:(OI)(CI)F"'
Write-Output ""
Write-Output "STEP 2, create the empty store under the profile. Run this from the backend directory so Python can import the app. This writes folders and seed notes."
Write-Output '$env:ZENOLITH_HOME = "C:\Users\ZenolithAI\AppData\Local\ZenolithAI"'
Write-Output 'Set-Location "D:\x141\ZenolithProjects\ZenolithAI\backend"'
Write-Output 'D:\x141\ZenolithProjects\ZenolithAI\.venv\Scripts\python.exe -c "from app.vault import ensure_layout; print(ensure_layout())"'
Write-Output ""
Write-Output "STEP 3, project folder only. ZenolithAI can read and run the code. The working files stay in the profile."
Write-Output 'icacls "D:\x141\ZenolithProjects\ZenolithAI" /grant:r "DESKTOP-M19GFLI\ZenolithAI:(OI)(CI)RX"'
Write-Output ""
Write-Output "STEP 4 is held. Do not run it. Daelia kept write access so ZenolithAI can develop and edit its own files. The commands below would remove that write access."
Write-Output '$root = "C:\Users\ZenolithAI\AppData\Local\ZenolithAI\store"'
Write-Output '$protected = @("identity","memory\personal","memory\relationship","model","training-data\raw","training-data","knowledge","system\schedules","skills","backups")'
Write-Output 'foreach ($rel in $protected) { $path = Join-Path $root $rel; takeown /F $path /A /R /D Y; icacls $path /setowner "BUILTIN\Administrators" /T /C; icacls $path /inheritance:r /grant:r "BUILTIN\Administrators:(OI)(CI)F" "NT AUTHORITY\SYSTEM:(OI)(CI)F" "DESKTOP-M19GFLI\ZenolithAI:(OI)(CI)RX"; icacls $path /deny "DESKTOP-M19GFLI\ZenolithAI:(OI)(CI)(W,D,WDAC,WO)" }'
Write-Output 'foreach ($rel in @("system\permissions.json","system\tool-allowlist.json")) { $path = Join-Path $root $rel; icacls $path /setowner "BUILTIN\Administrators"; icacls $path /inheritance:r /grant:r "BUILTIN\Administrators:F" "NT AUTHORITY\SYSTEM:F" "DESKTOP-M19GFLI\ZenolithAI:RX"; icacls $path /deny "DESKTOP-M19GFLI\ZenolithAI:(W,D,WDAC,WO)" }'
Write-Output '$path = "C:\Users\ZenolithAI\AppData\Local\ZenolithAI\approved-folders.txt"; icacls $path /setowner "BUILTIN\Administrators"; icacls $path /inheritance:r /grant:r "BUILTIN\Administrators:F" "NT AUTHORITY\SYSTEM:F" "DESKTOP-M19GFLI\ZenolithAI:RX"; icacls $path /deny "DESKTOP-M19GFLI\ZenolithAI:(W,D,WDAC,WO)"'
Write-Output "These paths are proposal-only or tray-key protected in the API and were not named above. The lines stay printed. This script does not apply them."
Write-Output '$path = "C:\Users\ZenolithAI\AppData\Local\ZenolithAI\store\memory\personal-memory.db"; icacls $path /setowner "BUILTIN\Administrators"; icacls $path /inheritance:r /grant:r "BUILTIN\Administrators:F" "NT AUTHORITY\SYSTEM:F" "DESKTOP-M19GFLI\ZenolithAI:RX"; icacls $path /deny "DESKTOP-M19GFLI\ZenolithAI:(W,D,WDAC,WO)"'
Write-Output '$path = "C:\Users\ZenolithAI\AppData\Local\ZenolithAI\store\memory\relationship-memory"; icacls $path /setowner "BUILTIN\Administrators"; icacls $path /inheritance:r /grant:r "BUILTIN\Administrators:(OI)(CI)F" "NT AUTHORITY\SYSTEM:(OI)(CI)F" "DESKTOP-M19GFLI\ZenolithAI:(OI)(CI)RX"; icacls $path /deny "DESKTOP-M19GFLI\ZenolithAI:(OI)(CI)(W,D,WDAC,WO)"'
Write-Output '$path = "C:\Users\ZenolithAI\AppData\Local\ZenolithAI\store\system\config"; icacls $path /setowner "BUILTIN\Administrators"; icacls $path /inheritance:r /grant:r "BUILTIN\Administrators:(OI)(CI)F" "NT AUTHORITY\SYSTEM:(OI)(CI)F" "DESKTOP-M19GFLI\ZenolithAI:(OI)(CI)RX"; icacls $path /deny "DESKTOP-M19GFLI\ZenolithAI:(OI)(CI)(W,D,WDAC,WO)"'
Write-Output '$path = "C:\Users\ZenolithAI\AppData\Local\ZenolithAI\store\system\external-accounts.json"; icacls $path /setowner "BUILTIN\Administrators"; icacls $path /inheritance:r /grant:r "BUILTIN\Administrators:F" "NT AUTHORITY\SYSTEM:F" "DESKTOP-M19GFLI\ZenolithAI:RX"; icacls $path /deny "DESKTOP-M19GFLI\ZenolithAI:(W,D,WDAC,WO)"'
Write-Output ""
Write-Output "STEP 5, working profile folders. ZenolithAI can modify files and cannot rewrite the ACL."
Write-Output '$working = @("workspace","projects","drafts","downloads","cache","temporary","indexes","memory\working","memory\proposals","memory\inbox","logs","sub-agents","moltbook\drafts","music-production","system\scheduler")'
Write-Output 'foreach ($rel in $working) { $path = Join-Path $root $rel; icacls $path /grant:r "DESKTOP-M19GFLI\ZenolithAI:(OI)(CI)M"; icacls $path /deny "DESKTOP-M19GFLI\ZenolithAI:(OI)(CI)(WDAC,WO)" }'
Write-Output 'foreach ($rel in @("data","logs","browser-profile")) { $path = Join-Path "C:\Users\ZenolithAI\AppData\Local\ZenolithAI" $rel; New-Item -ItemType Directory -Force -Path $path | Out-Null; icacls $path /grant:r "DESKTOP-M19GFLI\ZenolithAI:(OI)(CI)M"; icacls $path /deny "DESKTOP-M19GFLI\ZenolithAI:(OI)(CI)(WDAC,WO)" }'
Write-Output ""
Write-Output "STEP 6, exception outside the profile. C:\ProgramData\ZenolithAI already holds api.token so the background account and the tray can both read it. Approve this only if the elevated ACL display shows Users can still write the folder."
Write-Output 'icacls "C:\ProgramData\ZenolithAI" /inheritance:r /grant:r "NT AUTHORITY\SYSTEM:(OI)(CI)F" "BUILTIN\Administrators:(OI)(CI)F" "DESKTOP-M19GFLI\ZenolithAI:(OI)(CI)RX" "DESKTOP-M19GFLI\DaeliaCyberPunk:(OI)(CI)RX"'
Write-Output 'icacls "C:\ProgramData\ZenolithAI\api.token" /inheritance:r /grant:r "NT AUTHORITY\SYSTEM:R" "BUILTIN\Administrators:R" "DESKTOP-M19GFLI\ZenolithAI:R" "DESKTOP-M19GFLI\DaeliaCyberPunk:R"'
Write-Output ""
Write-Output "STEP 7, batch logon right. This is a local security policy change, not a folder. The password stays in the Windows prompt and is never written here."
Write-Output "Ask for this step in a separate approval. The command is the reviewed LSA grant inside install.ps1, and that whole installer must still not be run."
Write-Output ""
Write-Output "STEP 8, scheduled tasks. No Windows service is created. Each task uses a password prompt, Limited rights, and runs whether ZenolithAI is signed in or not."
Write-Output '$cred = Get-Credential -UserName "DESKTOP-M19GFLI\ZenolithAI" -Message "Task registration only. Do not paste this into chat."'
Write-Output 'Register-ScheduledTask -TaskPath "\ZenolithAI\" -TaskName "Backend" -Action (New-ScheduledTaskAction -Execute "D:\x141\ZenolithProjects\ZenolithAI\services\account\run-backend.cmd") -Trigger (New-ScheduledTaskTrigger -AtStartup) -User $cred.UserName -Password $cred.GetNetworkCredential().Password -RunLevel Limited'
Write-Output 'Register-ScheduledTask -TaskPath "\ZenolithAI\" -TaskName "Scheduler" -Action (New-ScheduledTaskAction -Execute "D:\x141\ZenolithProjects\ZenolithAI\services\account\run-scheduler.cmd") -Trigger (New-ScheduledTaskTrigger -AtStartup) -User $cred.UserName -Password $cred.GetNetworkCredential().Password -RunLevel Limited'
Write-Output 'Register-ScheduledTask -TaskPath "\ZenolithAI\" -TaskName "Frontend" -Action (New-ScheduledTaskAction -Execute "D:\x141\ZenolithProjects\ZenolithAI\services\account\run-frontend.cmd") -Trigger (New-ScheduledTaskTrigger -AtStartup) -User $cred.UserName -Password $cred.GetNetworkCredential().Password -RunLevel Limited'
Write-Output ""
Write-Output "STEP 9, tray task in the current interactive session. It runs as DaeliaCyberPunk at logon. It does not sign in ZenolithAI."
Write-Output 'Register-ScheduledTask -TaskPath "\ZenolithAI\" -TaskName "Tray" -Action (New-ScheduledTaskAction -Execute "D:\x141\ZenolithProjects\ZenolithAI\services\account\run-tray.cmd") -Trigger (New-ScheduledTaskTrigger -AtLogOn -User "DESKTOP-M19GFLI\DaeliaCyberPunk") -User "DESKTOP-M19GFLI\DaeliaCyberPunk" -RunLevel Limited'
Write-Output ""
Write-Output "STEP 10, WSL, later and separate. Do not shut down WSL. Do not copy Ubuntu or docker-desktop. A new distro would live at C:\Users\ZenolithAI\AppData\Local\ZenolithAI\wsl."
Write-Output 'wsl --import ZenolithAI "C:\Users\ZenolithAI\AppData\Local\ZenolithAI\wsl" "<approved-rootfs.tar.gz>" --version 2'
Write-Output ""
Write-Output "VERIFY after the ACL steps, from a ZenolithAI prompt. The password stays in the prompt."
Write-Output '$cred = Get-Credential -UserName "DESKTOP-M19GFLI\ZenolithAI" -Message "Verification only."'
Write-Output 'Start-Process -FilePath "cmd.exe" -Credential $cred -Wait -ArgumentList "/c","echo workspace>C:\Users\ZenolithAI\AppData\Local\ZenolithAI\store\workspace\probe.txt"'
Write-Output 'Start-Process -FilePath "cmd.exe" -Credential $cred -Wait -ArgumentList "/c","echo denied>C:\Users\ZenolithAI\AppData\Local\ZenolithAI\store\identity\probe.txt"'
Write-Output ""
Write-Output "ROLLBACK. Use the stamp folder from step 1. Do not delete the profile, NTUSER.DAT, or the account."
Write-Output 'icacls "D:\x141\ZenolithProjects\ZenolithAI" /restore "$dest\project.acl"'
Write-Output 'icacls "C:\ProgramData\ZenolithAI" /restore "$dest\program-data.acl"'
Write-Output 'icacls "C:\Users\ZenolithAI\AppData\Local\ZenolithAI" /restore "$dest\home.acl"'
Write-Output 'Unregister-ScheduledTask -TaskPath "\ZenolithAI\" -TaskName "Backend" -Confirm:$false'
Write-Output 'Unregister-ScheduledTask -TaskPath "\ZenolithAI\" -TaskName "Scheduler" -Confirm:$false'
Write-Output 'Unregister-ScheduledTask -TaskPath "\ZenolithAI\" -TaskName "Frontend" -Confirm:$false'
Write-Output 'Unregister-ScheduledTask -TaskPath "\ZenolithAI\" -TaskName "Tray" -Confirm:$false'
Write-Output "End of dry run. Nothing is applied."
