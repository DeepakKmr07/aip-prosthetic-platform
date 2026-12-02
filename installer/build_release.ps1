<#
.SYNOPSIS
    Packages an offline-ready installer ZIP (prebuilt frontend dist + signed-pythonw launcher + icon + scripts).
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = Resolve-Path (Join-Path $ScriptDir "..")
$ReleaseDir = Join-Path $RootDir "release"
$StagingDir = Join-Path $ReleaseDir "AiP-Clinical-Studio-Win64"
$ZipPath = Join-Path $ReleaseDir "AiP-Clinical-Studio-Win64-Setup.zip"

Write-Host "=== Packaging AiP Clinical Studio Release ===" -ForegroundColor Cyan

# 1. Build clean frontend bundle
Push-Location (Join-Path $RootDir "frontend")
try {
    npm run build
} finally {
    Pop-Location
}

# 2. Generate app icon
& python (Join-Path $RootDir "desktop\generate_icon.py")

# 3. Assemble clean staging tree (zero patient data or secrets included)
if (Test-Path $StagingDir) { Remove-Item $StagingDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $StagingDir | Out-Null

robocopy (Join-Path $RootDir "backend") (Join-Path $StagingDir "backend") /E /XD data __pycache__ .pytest_cache .venv venv /XF *.pyc *.db *.sqlite3 .env .env.* | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy backend failed" }

robocopy (Join-Path $RootDir "frontend\dist") (Join-Path $StagingDir "frontend\dist") /E | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy frontend/dist failed" }

New-Item -ItemType Directory -Force -Path (Join-Path $StagingDir "desktop") | Out-Null
Copy-Item (Join-Path $RootDir "desktop\launcher.pyw") (Join-Path $StagingDir "desktop\launcher.pyw") -Force
Copy-Item (Join-Path $RootDir "desktop\generate_icon.py") (Join-Path $StagingDir "desktop\generate_icon.py") -Force
Copy-Item (Join-Path $RootDir "desktop\aip_studio.ico") (Join-Path $StagingDir "desktop\aip_studio.ico") -Force

New-Item -ItemType Directory -Force -Path (Join-Path $StagingDir "installer") | Out-Null
Copy-Item (Join-Path $RootDir "installer\*") (Join-Path $StagingDir "installer") -Force
Copy-Item (Join-Path $RootDir "ai_prosthetic_socket_architecture_explorer.html") (Join-Path $StagingDir "ai_prosthetic_socket_architecture_explorer.html") -Force

# 4. Compress self-contained distribution package
if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
Compress-Archive -Path "$StagingDir\*" -DestinationPath $ZipPath -CompressionLevel Optimal

$zipInfo = Get-Item $ZipPath
Write-Host "Built installer package cleanly: $($zipInfo.FullName) ($([Math]::Round($zipInfo.Length / 1KB, 1)) KB)" -ForegroundColor Green
