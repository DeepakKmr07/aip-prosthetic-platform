<#
.SYNOPSIS
    Uninstalls AiP Clinical Studio from the current Windows workstation.
.DESCRIPTION
    Removes shortcuts, Windows Installed Apps registry key, and application binaries.
    Preserves patient clinical database/scans under %LOCALAPPDATA%\AiP Clinical Studio\data unless -PurgeData is passed.
#>
[CmdletBinding()]
param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA "AiP Clinical Studio"),
    [switch]$PurgeData
)

$ErrorActionPreference = "SilentlyContinue"

Write-Host "Uninstalling AiP Clinical Studio..." -ForegroundColor Yellow

# Stop running launcher / backend processes inside InstallDir (excluding this uninstaller process)
Get-CimInstance Win32_Process | Where-Object {
    $_.ProcessId -ne $PID -and $_.CommandLine -and $_.CommandLine -like "*$InstallDir*" -and (
        $_.Name -like "python*" -or $_.Name -like "msedge*" -or $_.Name -like "chrome*"
    )
} | ForEach-Object {
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
}

# Remove shortcuts
$StartMenuDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\AiP Clinical Studio"
if (Test-Path $StartMenuDir) { Remove-Item $StartMenuDir -Recurse -Force }

$DesktopShortcut = Join-Path ([Environment]::GetFolderPath("Desktop")) "AiP Clinical Studio.lnk"
if (Test-Path $DesktopShortcut) { Remove-Item $DesktopShortcut -Force }

# Remove Uninstall Registry Key
$RegPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AiPClinicalStudio"
if (Test-Path $RegPath) { Remove-Item $RegPath -Force }

# Remove application directories while keeping clinical database/data unless PurgeData is requested
foreach ($sub in @("backend", "frontend", "desktop", "installer", ".venv", "webview-profile", "logs")) {
    $p = Join-Path $InstallDir $sub
    if (Test-Path $p) { Remove-Item $p -Recurse -Force }
}
foreach ($file in @("AiPClinicalStudio.exe", "ai_prosthetic_socket_architecture_explorer.html")) {
    $f = Join-Path $InstallDir $file
    if (Test-Path $f) { Remove-Item $f -Force }
}

if ($PurgeData) {
    $dataPath = Join-Path $InstallDir "data"
    if (Test-Path $dataPath) { Remove-Item $dataPath -Recurse -Force }
    if (Test-Path $InstallDir) { Remove-Item $InstallDir -Recurse -Force }
    Write-Host "Removed application and all clinical data." -ForegroundColor Green
} else {
    Write-Host "Uninstalled program binaries cleanly. Clinical patient data kept at: $(Join-Path $InstallDir 'data')" -ForegroundColor Green
}
