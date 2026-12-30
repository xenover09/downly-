<#
.SYNOPSIS
    Builds the DOWNLY Windows desktop executable (DOWNLY.exe).

.DESCRIPTION
    Produces a self-contained Windows application containing:
      - the FastAPI backend (PyInstaller-frozen Python runtime)
      - the production React frontend
      - FFmpeg essentials build (merging streams, MP3 conversion, and strict
        FFprobe MP4/MP3 container + codec validation)
      - Node.js (for yt-dlp YouTube JS challenge solving)
      - pywebview, so DOWNLY opens in its own app window (WebView2)
      - the browser extension's native messaging host + per-user registrar
        (native\downly_native_host.exe and native\downly_native_installer.exe)

    Output: release\DOWNLY\DOWNLY.exe (one-directory build, recommended)
            release\DOWNLY-windows-x64.zip (portable)
            release\DOWNLY-Setup.exe (when -Installer is used)

.PARAMETER SkipFrontend
    Reuse an existing frontend\dist build.

.PARAMETER SkipTests
    Skip the backend and frontend test suites before packaging.

.PARAMETER OneFile
    Build a single-file DOWNLY.exe. Slower to start because it extracts its
    payload on every launch; the one-directory build is recommended.

.PARAMETER NoZip
    Do not create the release zip archive.
#>
[CmdletBinding()]
param(
    [switch]$SkipFrontend,
    [switch]$SkipTests,
    [switch]$OneFile,
    [switch]$NoZip,
    [switch]$Installer,
    [string]$Version = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if (-not $Version) {
    $versionFile = Join-Path $Root "backend\app\version.py"
    if (Test-Path $versionFile) {
        $versionMatch = Select-String -Path $versionFile -Pattern 'APP_VERSION\s*=\s*["'']([^"'']+)["'']' | Select-Object -First 1
        if ($versionMatch) { $Version = $versionMatch.Matches[0].Groups[1].Value }
    }
    if (-not $Version) { throw "Could not determine app version. Pass -Version x.y.z." }
}

$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"
$VendorBin = Join-Path $Root "vendor\bin"
$VendorIcon = Join-Path $Root "vendor\downly.ico"
$VenvDir = Join-Path $Backend ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$VenvPyInstaller = Join-Path $VenvDir "Scripts\pyinstaller.exe"
$ReleaseDir = Join-Path $Root "release"

function Write-Step([string]$Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Invoke-Checked([scriptblock]$Command, [string]$ErrorMessage) {
    & $Command
    if ($LASTEXITCODE -ne 0) { throw $ErrorMessage }
}

# ------------------------------------------------------------------ version
# Stamp the release version into the app so About/health/log/exe properties
# all report the real version (previously hardcoded 1.0.0 everywhere, so
# nobody could tell which version was actually installed).
Write-Step "Stamping version $Version"
$versionParts = $Version.Split(".")
while ($versionParts.Count -lt 3) { $versionParts += "0" }
$versionTuple = ($versionParts[0..2] -join ", ") + ", 0"
$versionFile = Join-Path $Backend "app\version.py"
$existingVersion = ""
if (Test-Path $versionFile) {
    $existingMatch = Select-String -Path $versionFile -Pattern 'APP_VERSION\s*=\s*["'']([^"'']+)["'']' | Select-Object -First 1
    if ($existingMatch) { $existingVersion = $existingMatch.Matches[0].Groups[1].Value }
}
if ($existingVersion -ne $Version) {
    @"
"""Single source of truth for the DOWNLY version (stamped by build)."""

APP_VERSION = "$Version"
"@ | Set-Content -Path $versionFile -Encoding utf8
}
$versionInfo = Get-Content (Join-Path $Root "packaging\version_info.txt") -Raw
$versionInfo = $versionInfo -replace "filevers=\([0-9, ]+\)", "filevers=($versionTuple)"
$versionInfo = $versionInfo -replace "prodvers=\([0-9, ]+\)", "prodvers=($versionTuple)"
$versionInfo = $versionInfo -replace "StringStruct\('FileVersion', '[^']+'\)", "StringStruct('FileVersion', '$Version.0')"
$versionInfo = $versionInfo -replace "StringStruct\('ProductVersion', '[^']+'\)", "StringStruct('ProductVersion', '$Version')"
Set-Content -Path (Join-Path $Root "packaging\version_info.txt") -Value $versionInfo -Encoding utf8
$env:VITE_APP_VERSION = $Version

# ------------------------------------------------------------------ toolchain
if (-not (Test-Path $VenvPython)) {
    Write-Step "Creating backend virtual environment (Python 3.12)"
    py -3.12 -m venv $VenvDir
    if ($LASTEXITCODE -ne 0) { throw "Could not create the Python 3.12 virtual environment. Install Python 3.12 first." }
}

Write-Step "Ensuring Python dependencies"
Invoke-Checked { & $VenvPython -m pip install --disable-pip-version-check --quiet -r (Join-Path $Backend "requirements.txt") } "Backend requirements install failed."
Invoke-Checked { & $VenvPython -m pip install --disable-pip-version-check --quiet -r (Join-Path $Backend "requirements-desktop.txt") } "Desktop build requirements install failed."

$npmCommand = Get-Command npm.cmd -ErrorAction SilentlyContinue
if (-not $npmCommand) { $npmCommand = Get-Command npm -ErrorAction SilentlyContinue }
if (-not $npmCommand) { throw "npm was not found. Install Node.js 20+ to build the frontend." }

# -------------------------------------------------------------------- frontend
if (-not $SkipFrontend) {
    Write-Step "Building production frontend"
    Push-Location $Frontend
    try {
        if (-not (Test-Path (Join-Path $Frontend "node_modules"))) {
            Invoke-Checked { & $npmCommand.Source ci } "npm ci failed."
        }
        Invoke-Checked { & $npmCommand.Source run build } "Frontend production build failed."
    } finally {
        Pop-Location
    }
}
if (-not (Test-Path (Join-Path $Frontend "dist\index.html"))) {
    throw "frontend\dist\index.html is missing. Run the script without -SkipFrontend."
}

# ---------------------------------------------------------------------- vendor
New-Item -ItemType Directory -Force -Path $VendorBin | Out-Null

$ffmpegExe = Join-Path $VendorBin "ffmpeg.exe"
$ffprobeExe = Join-Path $VendorBin "ffprobe.exe"
if (-not (Test-Path $ffmpegExe) -or -not (Test-Path $ffprobeExe)) {
    # Essentials build (gyan.dev) covers merging, MP3 conversion and the
    # FFprobe validation pass. Both binaries are bundled in the app.
    Write-Step "Downloading FFmpeg essentials build (gyan.dev)"
    $zip = Join-Path $env:TEMP "downly-ffmpeg-essentials.zip"
    if (-not (Test-Path $zip)) {
        Invoke-Checked { curl.exe -L --fail --connect-timeout 20 --max-time 1200 --retry 2 --retry-delay 3 -o $zip "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" } "FFmpeg download failed."
    }
    $extract = Join-Path $env:TEMP "downly-ffmpeg-extract"
    if (Test-Path $extract) { Remove-Item -Recurse -Force $extract }
    Expand-Archive -Path $zip -DestinationPath $extract -Force
    foreach ($tool in @("ffmpeg.exe", "ffprobe.exe")) {
        $found = Get-ChildItem $extract -Recurse -Filter $tool | Select-Object -First 1
        if (-not $found) { throw "$tool was not found in the downloaded archive." }
        Copy-Item $found.FullName (Join-Path $VendorBin $tool) -Force
    }
}

if (-not (Test-Path (Join-Path $VendorBin "node.exe"))) {
    Write-Step "Vendoring Node.js runtime"
    $nodeCandidates = @()
    if ($env:DOWNLY_NODE_EXE) { $nodeCandidates += $env:DOWNLY_NODE_EXE }
    $nodeCmd = Get-Command node.exe -ErrorAction SilentlyContinue
    if ($nodeCmd) { $nodeCandidates += $nodeCmd.Source }
    $nodeCandidates += "C:\Program Files\nodejs\node.exe"
    $nodeExe = $nodeCandidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
    if (-not $nodeExe) {
        throw "Node.js was not found. Install Node.js or set DOWNLY_NODE_EXE to a node.exe path."
    }
    Copy-Item $nodeExe (Join-Path $VendorBin "node.exe") -Force
}

if (-not (Test-Path $VendorIcon)) {
    Write-Step "Generating application icon"
    $env:DOWNLY_ICON_OUT = $VendorIcon
    Push-Location $Root
    try {
        Invoke-Checked {
            & $VenvPython -c "import os; from PIL import Image; img = Image.open('frontend/public/downly-logo.png').convert('RGBA'); img.save(os.environ['DOWNLY_ICON_OUT'], format='ICO', sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])"
        } "Application icon generation failed."
    } finally {
        Pop-Location
        Remove-Item Env:DOWNLY_ICON_OUT -ErrorAction SilentlyContinue
    }
}

# ----------------------------------------------------------------------- tests
if (-not $SkipTests) {
    Write-Step "Running backend tests (pytest)"
    Push-Location $Backend
    try {
        Invoke-Checked { & $VenvPython -m pytest -q } "Backend tests failed."
    } finally {
        Pop-Location
    }

    Write-Step "Running frontend tests (vitest)"
    Push-Location $Frontend
    try {
        Invoke-Checked { & $npmCommand.Source test } "Frontend tests failed."
    } finally {
        Pop-Location
    }
}

# -------------------------------------------------------------------- package
Write-Step "Packaging DOWNLY.exe with PyInstaller"
if (Test-Path $ReleaseDir) { Remove-Item -Recurse -Force $ReleaseDir }
New-Item -ItemType Directory -Force -Path $ReleaseDir | Out-Null
$buildDir = Join-Path $Root "build\pyinstaller"

if ($OneFile) {
    $env:DOWNLY_ONEFILE = "1"
} else {
    Remove-Item Env:DOWNLY_ONEFILE -ErrorAction SilentlyContinue
}

Push-Location $Root
try {
    Invoke-Checked {
        & $VenvPyInstaller --noconfirm --clean --distpath $ReleaseDir --workpath $buildDir (Join-Path $Root "packaging\downly.spec")
    } "PyInstaller packaging failed."
} finally {
    Pop-Location
    Remove-Item Env:DOWNLY_ONEFILE -ErrorAction SilentlyContinue
}

if ($OneFile) {
    $exePath = Join-Path $ReleaseDir "DOWNLY.exe"
    $archiveTarget = "DOWNLY.exe"
    $archiveSource = $exePath
} else {
    $exePath = Join-Path $ReleaseDir "DOWNLY\DOWNLY.exe"
    $archiveTarget = "DOWNLY"
    $archiveSource = Join-Path $ReleaseDir "DOWNLY"
}
if (-not (Test-Path $exePath)) { throw "Build finished but $exePath was not found." }

# ----------------------------------------------------- native messaging host
# The browser extension talks to DOWNLY through a small stdlib-only native
# messaging host. Both static executables ship inside {app}\native and are
# registered per-user (HKCU) by downly_native_installer.exe.
if (-not $OneFile) {
    Write-Step "Building native messaging host and installer"
    & (Join-Path $Root "native-messaging\build_native.ps1")
    if (-not $?) { throw "Native messaging helper build failed." }
    $nativeRelease = Join-Path $ReleaseDir "DOWNLY\native"
    New-Item -ItemType Directory -Force -Path $nativeRelease | Out-Null
    foreach ($nativeExe in @("downly_native_host.exe", "downly_native_installer.exe")) {
        $nativeSource = Join-Path $Root "native-messaging\dist\$nativeExe"
        if (-not (Test-Path $nativeSource)) { throw "Native messaging output missing: $nativeSource" }
        Copy-Item $nativeSource $nativeRelease -Force
    }
} else {
    Write-Host "  Note: -OneFile builds skip the browser extension native helpers; use the default one-directory build." -ForegroundColor Yellow
}

# ------------------------------------------------------------------------ zip
$zipPath = Join-Path $ReleaseDir "DOWNLY-windows-x64.zip"
if (-not $NoZip) {
    Write-Step "Creating release archive"
    $tar = Get-Command tar.exe -ErrorAction SilentlyContinue
    if ($tar) {
        & $tar.Source -a -c -f $zipPath -C $ReleaseDir $archiveTarget
    }
    if (-not (Test-Path $zipPath)) {
        Compress-Archive -Path $archiveSource -DestinationPath $zipPath -Force
    }
}

$sizeMb = [math]::Round(((Get-ChildItem $ReleaseDir -Recurse -File | Measure-Object Length -Sum).Sum / 1MB), 1)
Write-Host ""
Write-Host "Build complete." -ForegroundColor Green
Write-Host "  Executable : $exePath"
if (Test-Path $zipPath) { Write-Host "  Archive    : $zipPath" }
Write-Host "  Size       : $sizeMb MB"
if ($Installer -and -not $OneFile) {
    Write-Step "Building DOWNLY-Setup.exe (Inno Setup)"
    $isccCandidates = @(
        (Get-Command ISCC.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
        (Join-Path $env:LOCALAPPDATA "Programs\Inno\ISCC.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 7\ISCC.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
        "C:\Program Files (x86)\Inno Setup 7\ISCC.exe",
        "C:\Program Files\Inno Setup 7\ISCC.exe",
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe"
    )
    $iscc = $isccCandidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
    if (-not $iscc) { throw "Inno Setup (ISCC.exe) was not found. Install Inno Setup 6 or 7 from https://jrsoftware.org/isinfo.php or drop -Installer." }
    Invoke-Checked { & $iscc "/DAppVersion=$Version" (Join-Path $Root "packaging\downly.iss") } "Inno Setup compilation failed."
    $setupPath = Join-Path $ReleaseDir "DOWNLY-Setup.exe"
    if (-not (Test-Path $setupPath)) { throw "Installer finished but $setupPath was not found." }
    Write-Host "  Installer  : $setupPath"
}

Write-Host "Run DOWNLY.exe; it opens in its own app window (WebView2) with a system tray icon."
