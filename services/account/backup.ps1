#Requires -RunAsAdministrator
<#
.SYNOPSIS
Copy only the ZenolithAI data roots to a folder you choose.
#>
param([Parameter(Mandatory = $true)][string]$Destination)
$ErrorActionPreference = "Stop"
$roots = @{
    "profile-data" = "C:\Users\ZenolithAI\AppData\Local\ZenolithAI"
    "program-data" = "C:\ProgramData\ZenolithAI"
}
$destFull = [IO.Path]::GetFullPath($Destination)
foreach ($name in $roots.Keys) {
    $full = [IO.Path]::GetFullPath($roots[$name])
    if ($full -ne "C:\Users\ZenolithAI\AppData\Local\ZenolithAI" -and $full -ne "C:\ProgramData\ZenolithAI") {
        throw "Refusing to back up $full"
    }
    if ($destFull.StartsWith($full)) {
        throw "Refusing to store the backup inside the data being copied."
    }
    if (-not (Test-Path -LiteralPath $full)) { continue }
    Copy-Item -LiteralPath $full -Destination (Join-Path $destFull $name) -Recurse -Force
}
Write-Host "Backup written under $destFull"
