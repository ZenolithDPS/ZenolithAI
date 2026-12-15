#Requires -RunAsAdministrator
<#
.SYNOPSIS
Stop Zenolith from starting. Does not delete the account or its data.
#>
param([switch]$DeactivateAccount)
$ErrorActionPreference = "Stop"
schtasks /Change /TN "\ZenolithAI\Backend" /DISABLE
schtasks /Change /TN "\ZenolithAI\Scheduler" /DISABLE
schtasks /Change /TN "\ZenolithAI\Frontend" /DISABLE
schtasks /Change /TN "\ZenolithAI\Tray" /DISABLE
if ($DeactivateAccount) {
    net user ZenolithAI /active:no
    Write-Host "ZenolithAI account deactivated. Data is still on disk."
} else {
    Write-Host "Startup tasks disabled. The ZenolithAI account and its data were kept."
}
