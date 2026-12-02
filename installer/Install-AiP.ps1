<#
.SYNOPSIS
    Installs AiP Clinical Studio as a local Windows workstation desktop application.
.DESCRIPTION
    Installs the application into %LOCALAPPDATA%\AiP Clinical Studio (no admin required),
    creates a Smart-App-Control-compatible Python virtual environment, registers Desktop &
    Start Menu shortcuts with custom icon launching via signed pythonw.exe (zero console
    window), and adds an Uninstall entry under Windows Installed Apps.
#>
[CmdletBinding()]
param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA "AiP Clinical Studio"),
    [switch]$NoDesktopShortcut,
    [switch]$SkipVenvInstall,
    [switch]$LaunchAfterInstall
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SourceRoot = Resolve-Path (Join-Path $ScriptDir "..")

Write-Host "=== AiP Clinical Studio Installer ===" -ForegroundColor Cyan
Write-Host "Source : $SourceRoot"
Write-Host "Target : $InstallDir"

# 1. Verify Python 3.11+
$pythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCmd) {
    throw "Python 3.11+ is required on PATH. Install Python from https://www.python.org/downloads/ and re-run."
}
$pyVer = & python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
$pyMajor, $pyMinor = $pyVer.Split('.') | ForEach-Object { [int]$_ }
if ($pyMajor -lt 3 -or ($pyMajor -eq 3 -and $pyMinor -lt 11)) {
    throw "Python 3.11+ is required (found $pyVer)."
}
Write-Host "Found Python $pyVer" -ForegroundColor Green

# 2. Ensure frontend/dist exists when installing from source checkout
$DistSrc = Join-Path $SourceRoot "frontend\dist"
if (-not (Test-Path (Join-Path $DistSrc "index.html"))) {
    Write-Host "Building frontend production bundle..." -ForegroundColor Yellow
    Push-Location (Join-Path $SourceRoot "frontend")
    try {
        if (-not (Test-Path "node_modules")) { npm install }
        npm run build
    } finally {
        Pop-Location
    }
}

# 3. Copy application files cleanly without touching existing clinical database/scans
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $InstallDir "backend") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $InstallDir "frontend\dist") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $InstallDir "desktop") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $InstallDir "installer") | Out-Null

robocopy (Join-Path $SourceRoot "backend") (Join-Path $InstallDir "backend") /E /XD data __pycache__ .pytest_cache .venv venv /XF *.pyc *.db *.sqlite3 .env .env.* | Out-Null
if ($LASTEXITCODE -ge 8) { throw "Failed copying backend files (robocopy exit $LASTEXITCODE)." }

robocopy $DistSrc (Join-Path $InstallDir "frontend\dist") /E | Out-Null
if ($LASTEXITCODE -ge 8) { throw "Failed copying frontend bundle (robocopy exit $LASTEXITCODE)." }

Copy-Item (Join-Path $SourceRoot "ai_prosthetic_socket_architecture_explorer.html") (Join-Path $InstallDir "ai_prosthetic_socket_architecture_explorer.html") -Force
Copy-Item (Join-Path $SourceRoot "desktop\*") (Join-Path $InstallDir "desktop") -Force
Copy-Item (Join-Path $SourceRoot "installer\Uninstall-AiP.ps1") (Join-Path $InstallDir "installer\Uninstall-AiP.ps1") -Force
foreach ($legacy in @((Join-Path $InstallDir "AiPClinicalStudio.exe"), (Join-Path $InstallDir "desktop\AiPClinicalStudio.exe"), (Join-Path $InstallDir "desktop\launcher.cs"))) {
    if (Test-Path $legacy) { Remove-Item $legacy -Force }
}

# 4. Provision Python environment (--system-site-packages preserves Smart-App-Control-trusted wheels if already present)
function Test-PythonImport {
    param([string]$PythonExe, [string]$ImportStmt)
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        cmd /c "`"$PythonExe`" -c `"$ImportStmt`" >nul 2>nul" | Out-Null
        return ($LASTEXITCODE -eq 0)
    } finally {
        $ErrorActionPreference = $prev
    }
}

$VenvDir = Join-Path $InstallDir ".venv"
$VenvPy = Join-Path $VenvDir "Scripts\python.exe"
$VenvPyw = Join-Path $VenvDir "Scripts\pythonw.exe"
$SysPyw = Join-Path (Split-Path $pythonCmd.Source) "pythonw.exe"
if (-not $SkipVenvInstall) {
    $needsFreshVenv = -not (Test-Path $VenvPy)
    if (-not $needsFreshVenv) {
        Push-Location (Join-Path $InstallDir "backend")
        try {
            if (-not (Test-PythonImport -PythonExe $VenvPy -ImportStmt "import app.main")) {
                $needsFreshVenv = $true
            }
        } finally {
            Pop-Location
        }
    }
    if ($needsFreshVenv) {
        if (Test-Path $VenvDir) { Remove-Item $VenvDir -Recurse -Force }
        Write-Host "Creating Python workstation environment..." -ForegroundColor Cyan
        & python -m venv --system-site-packages $VenvDir
    }
    Push-Location (Join-Path $InstallDir "backend")
    try {
        if (-not (Test-PythonImport -PythonExe $VenvPy -ImportStmt "import fastapi, uvicorn, pydantic, pydantic_settings, sqlalchemy, multipart, numpy, scipy, sklearn, app.main")) {
            Write-Host "Installing missing clinical Python packages..." -ForegroundColor Cyan
            & $VenvPy -m pip install --upgrade pip --quiet
            & $VenvPy -m pip install -r (Join-Path $InstallDir "backend\requirements.txt") --quiet
        } else {
            Write-Host "Verified trusted clinical Python packages cleanly." -ForegroundColor Green
        }
        if (-not (Test-PythonImport -PythonExe $VenvPy -ImportStmt "import app.main")) {
            throw "Clinical backend self-test failed under $VenvPy."
        }
    } finally {
        Pop-Location
    }
}

$LauncherScript = Join-Path $InstallDir "desktop\launcher.pyw"
$TargetPyw = if (Test-Path $VenvPyw) { $VenvPyw } else { $SysPyw }

# 5. Generate Windows Icon
$IcoPath = Join-Path $InstallDir "desktop\aip_studio.ico"
if (-not (Test-Path $IcoPath)) {
    & python (Join-Path $InstallDir "desktop\generate_icon.py")
}

# 6. Register Start Menu & Desktop shortcuts via signed pythonw.exe (windowless)
$WshShell = New-Object -ComObject WScript.Shell
$StartMenuDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\AiP Clinical Studio"
New-Item -ItemType Directory -Force -Path $StartMenuDir | Out-Null

$AppShortcut = $WshShell.CreateShortcut((Join-Path $StartMenuDir "AiP Clinical Studio.lnk"))
$AppShortcut.TargetPath = $TargetPyw
$AppShortcut.Arguments = "`"$LauncherScript`""
$AppShortcut.WorkingDirectory = $InstallDir
$AppShortcut.IconLocation = "$IcoPath,0"
$AppShortcut.Description = "AiP Prosthetic Socket AI & Parametric CAD Studio"
$AppShortcut.Save()

$UninstallScript = Join-Path $InstallDir "installer\Uninstall-AiP.ps1"
$UninstShortcut = $WshShell.CreateShortcut((Join-Path $StartMenuDir "Uninstall AiP Clinical Studio.lnk"))
$UninstShortcut.TargetPath = "powershell.exe"
$UninstShortcut.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$UninstallScript`""
$UninstShortcut.WorkingDirectory = $InstallDir
$UninstShortcut.IconLocation = "$IcoPath,0"
$UninstShortcut.Save()

if (-not $NoDesktopShortcut) {
    $DesktopDir = [Environment]::GetFolderPath("Desktop")
    $DesktopShortcut = $WshShell.CreateShortcut((Join-Path $DesktopDir "AiP Clinical Studio.lnk"))
    $DesktopShortcut.TargetPath = $TargetPyw
    $DesktopShortcut.Arguments = "`"$LauncherScript`""
    $DesktopShortcut.WorkingDirectory = $InstallDir
    $DesktopShortcut.IconLocation = "$IcoPath,0"
    $DesktopShortcut.Description = "AiP Prosthetic Socket AI & Parametric CAD Studio"
    $DesktopShortcut.Save()
}

# 7. Register in Windows Installed Apps (Per-User HKCU)
$RegPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AiPClinicalStudio"
New-Item -Path $RegPath -Force | Out-Null
Set-ItemProperty -Path $RegPath -Name "DisplayName" -Value "AiP Clinical Studio"
Set-ItemProperty -Path $RegPath -Name "DisplayVersion" -Value "1.0.0"
Set-ItemProperty -Path $RegPath -Name "Publisher" -Value "Deepak Kumar"
Set-ItemProperty -Path $RegPath -Name "InstallLocation" -Value $InstallDir
Set-ItemProperty -Path $RegPath -Name "DisplayIcon" -Value $IcoPath
Set-ItemProperty -Path $RegPath -Name "UninstallString" -Value "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$UninstallScript`""
Set-ItemProperty -Path $RegPath -Name "NoModify" -Value 1 -Type DWord
Set-ItemProperty -Path $RegPath -Name "NoRepair" -Value 1 -Type DWord

Write-Host ""
Write-Host "Installation complete!" -ForegroundColor Green
Write-Host "Launch from Desktop / Start Menu: AiP Clinical Studio"
Write-Host "App Launcher  : $TargetPyw `"$LauncherScript`""
Write-Host "Clinical Data : $(Join-Path $env:LOCALAPPDATA 'AiP Clinical Studio\data')"

if ($LaunchAfterInstall) {
    Start-Process -FilePath $TargetPyw -ArgumentList "`"$LauncherScript`""
}
