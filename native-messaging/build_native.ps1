<#
.SYNOPSIS
    Builds the DOWNLY native messaging host and its per-user installer.

.DESCRIPTION
    Produces two self-contained console executables with PyInstaller:
      native-messaging\dist\downly_native_host.exe
      native-messaging\dist\downly_native_installer.exe

    build_windows_exe.ps1 calls this script and copies both executables into
    release\DOWNLY\native\, which the Inno Setup installer ships under
    {app}\native.

.PARAMETER Python
    Python interpreter to use for PyInstaller. Defaults to backend\.venv.

.PARAMETER Force
    Rebuild even when the executables are newer than their sources.
#>
[CmdletBinding()]
param(
    [string]$Python = "",
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Repo = Split-Path -Parent $Root
$Dist = Join-Path $Root "dist"
$Work = Join-Path $Repo "build\native-messaging"

if (-not $Python) {
    $Python = Join-Path $Repo "backend\.venv\Scripts\python.exe"
    if (-not (Test-Path $Python)) {
        $cmd = Get-Command python -ErrorAction SilentlyContinue
        if (-not $cmd) { throw "Python was not found. Create backend\.venv or pass -Python." }
        $Python = $cmd.Source
    }
}

$hostExe = Join-Path $Dist "downly_native_host.exe"
$installerExe = Join-Path $Dist "downly_native_installer.exe"

function Get-LatestSourceTime {
    $paths = @(
        (Join-Path $Root "host"),
        (Join-Path $Root "installer"),
        (Join-Path $Root "configuration")
    )
    $latest = [datetime]::MinValue
    foreach ($path in $paths) {
        Get-ChildItem $path -Recurse -File -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -notmatch '\\dist\\|\\build\\|__pycache__' } |
            ForEach-Object {
                if ($_.LastWriteTime -gt $latest) { $latest = $_.LastWriteTime }
            }
    }
    return $latest
}

if (-not $Force -and (Test-Path $hostExe) -and (Test-Path $installerExe)) {
    $latestSource = Get-LatestSourceTime
    $oldestBinary = (Get-Item $hostExe).LastWriteTime
    if ((Get-Item $installerExe).LastWriteTime -lt $oldestBinary) { $oldestBinary = (Get-Item $installerExe).LastWriteTime }
    if ($oldestBinary -gt $latestSource) {
        Write-Host "Native messaging helpers are up to date."
        return
    }
}

Write-Host "==> Verifying PyInstaller" -ForegroundColor Cyan
& $Python -m PyInstaller --version | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller is not installed for $Python. Run: $Python -m pip install pyinstaller"
}

New-Item -ItemType Directory -Force -Path $Dist | Out-Null
if (Test-Path $Work) { Remove-Item -Recurse -Force $Work }

$specs = @(
    (Join-Path $Root "host\downly_native_host.spec"),
    (Join-Path $Root "installer\downly_native_installer.spec")
)

foreach ($spec in $specs) {
    Write-Host "==> Packaging $(Split-Path -Leaf $spec)" -ForegroundColor Cyan
    Push-Location $Repo
    try {
        & $Python -m PyInstaller --noconfirm --clean --distpath $Dist --workpath $Work $spec
        if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed for $spec" }
    } finally {
        Pop-Location
    }
}

foreach ($exe in @($hostExe, $installerExe)) {
    if (-not (Test-Path $exe)) { throw "Expected build output was not created: $exe" }
}

$hostVersion = (& $hostExe --version | Select-Object -First 1).Trim()
Write-Host "  Host      : $hostExe (version $hostVersion)"
Write-Host "  Installer : $installerExe"
