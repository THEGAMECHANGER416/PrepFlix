<#
.SYNOPSIS
    Builds PrepFlix, and optionally packages release archives.

.DESCRIPTION
    Three modes:

      .\build.ps1                 Build with FFmpeg bundled, install it, done.
      .\build.ps1 -Slim           Build without FFmpeg; the app uses whatever is on PATH.
      .\build.ps1 -Package        Build BOTH variants and zip them into dist\release\.

    A normal build installs to %LOCALAPPDATA%\Programs\PrepFlix so the desktop shortcut
    keeps working across rebuilds; -Package skips installing and only produces archives.

.PARAMETER FfmpegDir
    Folder containing ffmpeg.exe and ffprobe.exe. Defaults to whatever is on PATH.

.PARAMETER SkipTests
    Skip the test suite. Tests run by default so a broken build cannot ship.

.PARAMETER Shortcut
    Create a desktop shortcut once the build succeeds. Ignored with -Package.

.PARAMETER Slim
    Do not bundle FFmpeg. Produces a far smaller build that requires FFmpeg on PATH.

.PARAMETER Package
    Build both variants and write release archives to dist\release\.

.EXAMPLE
    .\build.ps1 -Shortcut
    .\build.ps1 -Package
#>
[CmdletBinding()]
param(
    [string]$FfmpegDir,
    [switch]$SkipTests,
    [switch]$Shortcut,
    [switch]$Slim,
    [switch]$Package
)

# Native tools write progress to stderr, which "Stop" would misread as a failure.
# Every external call is checked explicitly via $LASTEXITCODE instead.
$ErrorActionPreference = "Continue"
$root = $PSScriptRoot
Set-Location $root

$vendor = Join-Path $root "vendor\ffmpeg"
$distApp = Join-Path $root "dist\PrepFlix"
$releaseDir = Join-Path $root "dist\release"

function Get-AppVersion {
    $init = Get-Content (Join-Path $root "src\prepflix\__init__.py") -Raw
    if ($init -match '__version__\s*=\s*"([^"]+)"') { return $Matches[1] }
    throw "Could not read __version__ from src\prepflix\__init__.py"
}

function Resolve-FfmpegDir {
    param([string]$Provided)

    if ($Provided) {
        if (-not (Test-Path (Join-Path $Provided "ffmpeg.exe"))) {
            throw "ffmpeg.exe was not found in $Provided"
        }
        return (Resolve-Path $Provided).Path
    }

    $command = Get-Command ffmpeg -ErrorAction SilentlyContinue
    if (-not $command) {
        throw "FFmpeg is not on PATH. Install it, or pass -FfmpegDir <folder>."
    }

    # WinGet installs a shim on PATH, so follow it back to the real binaries.
    $target = $command.Source
    $item = Get-Item $target
    if ($item.LinkType -eq "SymbolicLink" -and $item.Target) { $target = $item.Target[0] }
    return (Split-Path -Parent $target)
}

function Set-VendoredFfmpeg {
    <# Stages or clears vendor\ffmpeg. The spec bundles whatever it finds there. #>
    param([switch]$Enabled)

    Remove-Item $vendor -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force $vendor | Out-Null
    if (-not $Enabled) {
        Write-Host "    FFmpeg not bundled; the app will use PATH"
        return
    }

    $sourceDir = Resolve-FfmpegDir -Provided $FfmpegDir
    foreach ($name in @("ffmpeg.exe", "ffprobe.exe")) {
        $source = Join-Path $sourceDir $name
        if (-not (Test-Path $source)) { throw "$name was not found in $sourceDir" }
        Copy-Item $source (Join-Path $vendor $name) -Force
        $size = [math]::Round((Get-Item $source).Length / 1MB, 1)
        Write-Host "    bundled $name ($size MB)"
    }
}

function Invoke-PyInstaller {
    Remove-Item (Join-Path $root "build") -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item $distApp -Recurse -Force -ErrorAction SilentlyContinue
    uv run pyinstaller prepflix.spec --noconfirm --clean
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
    if (-not (Test-Path (Join-Path $distApp "PrepFlix.exe"))) {
        throw "Build finished but PrepFlix.exe is missing"
    }
}

function Write-ThirdPartyNotices {
    <# GPL FFmpeg may be redistributed alongside MIT code, but its licence and a
       pointer to its source have to travel with the binaries. #>
    param([string]$Destination)

    $version = (& ffmpeg -version 2>&1 | Select-Object -First 1)
    @"
THIRD-PARTY NOTICES
===================

This archive bundles FFmpeg.

  $version

FFmpeg is free software licensed under the GNU General Public License v3 or
later. It is NOT covered by PrepFlix's MIT licence. PrepFlix runs FFmpeg as a
separate program and does not link against it; the two are merely distributed
together here for convenience.

  FFmpeg homepage : https://ffmpeg.org/
  FFmpeg source   : https://ffmpeg.org/download.html
  Licence text    : https://www.gnu.org/licenses/gpl-3.0.html
  Windows build   : https://www.gyan.dev/ffmpeg/builds/

To obtain the exact source for the bundled build, see the version string above
and download the matching release from ffmpeg.org.

If you prefer not to receive FFmpeg binaries, use the slim PrepFlix archive and
install FFmpeg yourself:

  winget install Gyan.FFmpeg
"@ | Set-Content (Join-Path $Destination "THIRD-PARTY-NOTICES.txt") -Encoding utf8
}

function New-ReleaseArchive {
    param([string]$Name, [switch]$WithFfmpeg)

    $staging = Join-Path $releaseDir $Name
    Remove-Item $staging -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force $staging | Out-Null

    Copy-Item (Join-Path $distApp "*") $staging -Recurse -Force
    Copy-Item (Join-Path $root "LICENSE") $staging -Force
    Copy-Item (Join-Path $root "README.md") $staging -Force
    if ($WithFfmpeg) { Write-ThirdPartyNotices -Destination $staging }

    $zip = Join-Path $releaseDir "$Name.zip"
    Remove-Item $zip -Force -ErrorAction SilentlyContinue
    Compress-Archive -Path (Join-Path $staging "*") -DestinationPath $zip -CompressionLevel Optimal
    Remove-Item $staging -Recurse -Force

    $mb = [math]::Round((Get-Item $zip).Length / 1MB, 1)
    Write-Host ("    {0}  ({1} MB)" -f (Split-Path -Leaf $zip), $mb) -ForegroundColor Green
    return $zip
}

# ---------------------------------------------------------------------------- checks

Write-Host "==> Syncing dependencies" -ForegroundColor Cyan
uv sync --frozen
if ($LASTEXITCODE -ne 0) { throw "uv sync failed" }

$icon = Join-Path $root "src\prepflix\resources\prepflix.ico"
if (-not (Test-Path $icon)) {
    Write-Host "==> Generating the application icon" -ForegroundColor Cyan
    uv run python tools\make_icon.py
    if ($LASTEXITCODE -ne 0) { throw "icon generation failed" }
}

Write-Host "==> Linting" -ForegroundColor Cyan
uv run ruff check .
if ($LASTEXITCODE -ne 0) { throw "ruff reported problems" }

if (-not $SkipTests) {
    Write-Host "==> Running tests" -ForegroundColor Cyan
    uv run pytest -q
    if ($LASTEXITCODE -ne 0) { throw "tests failed" }
}

# ---------------------------------------------------------------------------- build

$version = Get-AppVersion

if ($Package) {
    Remove-Item $releaseDir -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force $releaseDir | Out-Null

    Write-Host "==> Building slim (FFmpeg from PATH)" -ForegroundColor Cyan
    Set-VendoredFfmpeg
    Invoke-PyInstaller
    New-ReleaseArchive -Name "PrepFlix-$version-win64" | Out-Null

    Write-Host "==> Building full (FFmpeg bundled)" -ForegroundColor Cyan
    Set-VendoredFfmpeg -Enabled
    Invoke-PyInstaller
    New-ReleaseArchive -Name "PrepFlix-$version-win64-full" -WithFfmpeg | Out-Null

    Write-Host ""
    Write-Host "Release archives in $releaseDir" -ForegroundColor Green
    Get-ChildItem $releaseDir -Filter *.zip | ForEach-Object {
        "  {0,-40} {1,8:N1} MB" -f $_.Name, ($_.Length / 1MB)
    }
    return
}

Write-Host "==> Building" -ForegroundColor Cyan
Set-VendoredFfmpeg -Enabled:(-not $Slim)
Invoke-PyInstaller

$total = (Get-ChildItem $distApp -Recurse -File | Measure-Object -Property Length -Sum).Sum
Write-Host ("Built (bundle size: {0} MB)" -f [math]::Round($total / 1MB, 1)) -ForegroundColor Green

# Install outside the repo. `dist` is wiped at the start of every build, so a shortcut
# pointing there breaks on each rebuild - and a shortcut with a missing target is exactly
# when Windows falls back to a generic icon.
Write-Host "==> Installing" -ForegroundColor Cyan
$installDir = Join-Path $env:LOCALAPPDATA "Programs\PrepFlix"

Get-Process -Name PrepFlix -ErrorAction SilentlyContinue | ForEach-Object {
    Write-Host "    stopping a running instance"
    $_ | Stop-Process -Force
    Start-Sleep -Milliseconds 500
}

Remove-Item $installDir -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $installDir | Out-Null
Copy-Item (Join-Path $distApp "*") $installDir -Recurse -Force

$exe = Join-Path $installDir "PrepFlix.exe"
if (-not (Test-Path $exe)) { throw "Install failed: $exe is missing" }
Write-Host "Installed to $exe" -ForegroundColor Green

if ($Shortcut) {
    $link = Join-Path ([Environment]::GetFolderPath("Desktop")) "PrepFlix.lnk"

    # Recreate rather than update: a stale .lnk can hold an icon index pointing at the
    # previous build, and Explorer trusts that over the target's current resources.
    Remove-Item $link -Force -ErrorAction SilentlyContinue

    $shell = New-Object -ComObject WScript.Shell
    $item = $shell.CreateShortcut($link)
    $item.TargetPath = $exe
    $item.WorkingDirectory = Split-Path -Parent $exe
    $item.Description = "Remove flagged scenes from movies and TV shows"
    # Naming the icon explicitly, rather than leaving it to be inherited from the target,
    # is what makes Explorer pick up a changed icon without a reboot.
    $item.IconLocation = "$exe,0"
    $item.Save()
    Write-Host "Desktop shortcut created at $link" -ForegroundColor Green

    # Explorer caches icons per path; nudge it so the new artwork shows immediately.
    Start-Process -FilePath "$env:SystemRoot\system32\ie4uinit.exe" -ArgumentList "-show" `
        -NoNewWindow -Wait -ErrorAction SilentlyContinue
    Write-Host "Shell icon cache refreshed"
}
