#Requires -RunAsAdministrator
<#
.SYNOPSIS
Create the standard ZenolithAI account and its startup tasks.

Run this once from your own elevated PowerShell, not as ZenolithAI.
The generated password is printed once and stored only by Task Scheduler.
#>
$ErrorActionPreference = "Stop"
$Account = "ZenolithAI"
$AccountProfile = "C:\Users\ZenolithAI"
$DataRoot = "C:\ProgramData\ZenolithAI"
$ZenolithHome = Join-Path $AccountProfile "AppData\Local\ZenolithAI"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Interactive = $env:USERNAME

if ($Interactive -eq $Account) {
    throw "Run this from your own administrator session, not as ZenolithAI."
}

$accountExisted = [bool](Get-LocalUser -Name $Account -ErrorAction SilentlyContinue)
if (-not $accountExisted) {
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $bytes = New-Object byte[] 24
    $rng.GetBytes($bytes)
    $password = [Convert]::ToBase64String($bytes)
    $secure = ConvertTo-SecureString $password -AsPlainText -Force
    New-LocalUser -Name $Account -Password $secure -FullName "ZenolithAI" -Description "ZenolithAI local companion standard user" -PasswordNeverExpires
} else {
    Set-LocalUser -Name $Account -FullName "ZenolithAI" -Description "ZenolithAI local companion standard user" -PasswordNeverExpires $true
}
Enable-LocalUser -Name $Account
Add-LocalGroupMember -Group "Users" -Member $Account -ErrorAction SilentlyContinue
Remove-LocalGroupMember -Group "Administrators" -Member $Account -ErrorAction SilentlyContinue
Remove-LocalGroupMember -Group "Guests" -Member $Account -ErrorAction SilentlyContinue
$admins = Get-LocalGroupMember -Group "Administrators" | ForEach-Object { $_.Name }
if ($admins -match [regex]::Escape($Account)) {
    throw "ZenolithAI must not be an administrator."
}
$users = Get-LocalGroupMember -Group "Users" | ForEach-Object { $_.Name }
if (-not ($users -match [regex]::Escape($Account))) {
    throw "ZenolithAI must be a member of Users."
}

if (-not ("ZenolithProfile" -as [type])) {
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using System.Text;

public class ZenolithProfile {
    [DllImport("userenv.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern int CreateProfile(string sid, string userName, StringBuilder path, uint pathChars);

    public static string Create(string sid, string userName) {
        StringBuilder path = new StringBuilder(260);
        int hr = CreateProfile(sid, userName, path, 260);
        if (hr == 0 || hr == unchecked((int)0x800700B7)) {
            return path.ToString();
        }
        Marshal.ThrowExceptionForHR(hr);
        return path.ToString();
    }
}
"@
}

$sid = (New-Object System.Security.Principal.NTAccount($Account)).Translate([System.Security.Principal.SecurityIdentifier]).Value
$profileKey = "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\$sid"
if (-not (Test-Path -LiteralPath $profileKey)) {
    [ZenolithProfile]::Create($sid, $Account) | Out-Null
}
$image = (Get-ItemProperty -LiteralPath $profileKey).ProfileImagePath.TrimEnd('\')
if ($image -ne $AccountProfile) {
    throw "ZenolithAI profile is '$image'. It must be $AccountProfile so the account, its services, and its own files stay on C:\Users."
}
if (-not (Test-Path -LiteralPath (Join-Path $image "NTUSER.DAT"))) {
    throw "The ZenolithAI profile at $AccountProfile is missing NTUSER.DAT."
}

New-Item -ItemType Directory -Force -Path $ZenolithHome, (Join-Path $ZenolithHome "data"), (Join-Path $ZenolithHome "logs"), (Join-Path $ZenolithHome "browser-profile"), $DataRoot | Out-Null
$tokenPath = Join-Path $DataRoot "api.token"
if ((Test-Path -LiteralPath $tokenPath) -and ((Get-Item -LiteralPath $tokenPath).Length -gt 0)) {
    $token = (Get-Content -LiteralPath $tokenPath -Raw).Trim()
} else {
    $tokenRng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $tokenBytes = New-Object byte[] 24
    $tokenRng.GetBytes($tokenBytes)
    $token = -join ($tokenBytes | ForEach-Object { $_.ToString("x2") })
    Set-Content -LiteralPath $tokenPath -Value $token -NoNewline
}
icacls $tokenPath /inheritance:r /grant:r "SYSTEM:(R)" "Administrators:(R)" "${Account}:(R)" "${Interactive}:(R)" | Out-Null
icacls $ZenolithHome /inheritance:r /grant:r "SYSTEM:(OI)(CI)F" "Administrators:(OI)(CI)F" "${Account}:(OI)(CI)F" | Out-Null
icacls (Join-Path $ZenolithHome "browser-profile") /inheritance:r /grant:r "SYSTEM:(OI)(CI)F" "${Account}:(OI)(CI)M" "${Interactive}:(OI)(CI)M" | Out-Null
icacls $Repo /grant:r "${Account}:(OI)(CI)RX" | Out-Null

$approved = Join-Path $ZenolithHome "approved-folders.txt"
if (-not (Test-Path -LiteralPath $approved)) {
    Set-Content -LiteralPath $approved -Value "# One approved folder per line. The installer does not grant extra folders until you list them here and re-run with -ApplyFolders."
}

if (-not ("ZenolithLsa" -as [type])) {
    Add-Type -TypeDefinition @"
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Security.Principal;

public class ZenolithLsa {
    [StructLayout(LayoutKind.Sequential)]
    struct LSA_UNICODE_STRING {
        public UInt16 Length;
        public UInt16 MaximumLength;
        public IntPtr Buffer;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct LSA_OBJECT_ATTRIBUTES {
        public int Length;
        public IntPtr RootDirectory;
        public IntPtr ObjectName;
        public int Attributes;
        public IntPtr SecurityDescriptor;
        public IntPtr SecurityQualityOfService;
    }
    [DllImport("advapi32.dll", SetLastError = true)]
    static extern uint LsaOpenPolicy(IntPtr system, ref LSA_OBJECT_ATTRIBUTES attr, uint access, out IntPtr handle);
    [DllImport("advapi32.dll", SetLastError = true)]
    static extern uint LsaAddAccountRights(IntPtr policy, byte[] sid, LSA_UNICODE_STRING[] rights, uint count);
    [DllImport("advapi32.dll")]
    static extern uint LsaClose(IntPtr handle);
    [DllImport("advapi32.dll")]
    static extern uint LsaNtStatusToWinError(uint status);

    public static void Grant(string account, string right) {
        SecurityIdentifier sid = (SecurityIdentifier)new NTAccount(account).Translate(typeof(SecurityIdentifier));
        byte[] sidBytes = new byte[sid.BinaryLength];
        sid.GetBinaryForm(sidBytes, 0);
        LSA_OBJECT_ATTRIBUTES attr = new LSA_OBJECT_ATTRIBUTES();
        attr.Length = Marshal.SizeOf(typeof(LSA_OBJECT_ATTRIBUTES));
        IntPtr handle;
        uint result = LsaOpenPolicy(IntPtr.Zero, ref attr, 0x00000800 | 0x00000010, out handle);
        if (result != 0) throw new Win32Exception((int)LsaNtStatusToWinError(result));
        IntPtr buffer = IntPtr.Zero;
        try {
            buffer = Marshal.StringToHGlobalUni(right);
            LSA_UNICODE_STRING unicode = new LSA_UNICODE_STRING();
            unicode.Buffer = buffer;
            unicode.Length = (UInt16)(right.Length * 2);
            unicode.MaximumLength = (UInt16)(unicode.Length + 2);
            result = LsaAddAccountRights(handle, sidBytes, new LSA_UNICODE_STRING[] { unicode }, 1);
            if (result != 0) throw new Win32Exception((int)LsaNtStatusToWinError(result));
        } finally {
            if (buffer != IntPtr.Zero) Marshal.FreeHGlobal(buffer);
            LsaClose(handle);
        }
    }
}
"@
}
[ZenolithLsa]::Grant($Account, "SeBatchLogonRight")

function Register-BackgroundTask {
    param($Name, $Command, $Description)
    $commandXml = [System.Security.SecurityElement]::Escape($Command)
    $repoXml = [System.Security.SecurityElement]::Escape($Repo)
    $xml = @"
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>$Description Your administrator session stays signed in.</Description>
  </RegistrationInfo>
  <Triggers>
    <BootTrigger>
      <Enabled>true</Enabled>
      <Delay>PT20S</Delay>
    </BootTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>$Account</UserId>
      <LogonType>Password</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>true</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
    <RestartOnFailure>
      <Interval>PT1M</Interval>
      <Count>999</Count>
    </RestartOnFailure>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>$commandXml</Command>
      <WorkingDirectory>$repoXml</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"@
    $xmlPath = Join-Path $env:TEMP "zenolith-$Name.xml"
    $xml | Out-File -FilePath $xmlPath -Encoding unicode
    try {
        schtasks /Create /TN "\ZenolithAI\$Name" /XML $xmlPath /RU $Account /RP $password /F | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Could not register \ZenolithAI\$Name" }
    } finally {
        Remove-Item -LiteralPath $xmlPath -Force -ErrorAction SilentlyContinue
    }
}

if (-not $accountExisted) {
    Register-BackgroundTask "Backend" (Join-Path $PSScriptRoot "run-backend.cmd") "ZenolithAI backend. Non-interactive password logon, limited privileges."
    Register-BackgroundTask "Scheduler" (Join-Path $PSScriptRoot "run-scheduler.cmd") "ZenolithAI scheduler. Non-interactive password logon, limited privileges."
    Register-BackgroundTask "Frontend" (Join-Path $PSScriptRoot "run-frontend.cmd") "ZenolithAI frontend worker. Non-interactive password logon, limited privileges."
} else {
    Write-Host "The existing ZenolithAI password was not changed or printed."
    Write-Host "Background tasks were not registered. Register them only from a reviewed script that prompts in this window."
}

$tray = Join-Path $PSScriptRoot "run-tray.cmd"
schtasks /Create /TN "\ZenolithAI\Tray" /SC ONLOGON /RU $Interactive /TR "`"$tray`"" /RL LIMITED /F | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Could not register \ZenolithAI\Tray" }

Write-Host "Tasks: \ZenolithAI\Backend, \ZenolithAI\Scheduler, \ZenolithAI\Frontend, and \ZenolithAI\Tray."
Write-Host "Backend, scheduler, and frontend run at startup whether ZenolithAI is logged on or not."
Write-Host "They use a password logon in the background and leave this administrator session active."
Write-Host "Tray task: \ZenolithAI\Tray at your logon, for notifications, approved apps, microphone, and speakers."
Write-Host "Data stays in $ZenolithHome and $DataRoot."
