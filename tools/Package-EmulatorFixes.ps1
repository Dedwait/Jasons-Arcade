#requires -Version 5.1
<#
    Packages the four patched emulator builds (PS2TV, Dolphin TV, Xemu TV, and
    the Project64 GLideN64 TV plugin) into one release ZIP.

    The ZIP contains ready-to-copy builds plus the four source patches and a
    README.txt with install steps. Debug symbols, backups, logs, local configs,
    saves, BIOS files, ROMs, and hard-drive images are left out.

    Examples:
        powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\Package-EmulatorFixes.ps1
        powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\Package-EmulatorFixes.ps1 -Output "D:\Jasons-Arcade-Emulator-Fixes.zip"
#>

param(
    [string]$PS2TVSource = 'D:\Vodka\PS2TEST\pcsx2\bin',
    [string]$DolphinExe = 'D:\Dolphin-x64\Dolphin.exe',
    [string]$XemuDir = 'D:\Xemu',
    [string]$GLideN64Dll = 'C:\Program Files (x86)\Project64 3.0\Plugin\GFX\GLideN64\GLideN64.dll',
    [string]$Output
)

$ErrorActionPreference = 'Stop'

trap {
    Write-Host ''
    Write-Host ('Could not package emulator fixes: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
}

function Ensure-Dir([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Container)) {
        New-Item -ItemType Directory -Path $Path -Force | Out-Null
    }
}

$ps2Source = [IO.Path]::GetFullPath($PS2TVSource.Trim().Trim('"'))
$dolphinFile = [IO.Path]::GetFullPath($DolphinExe.Trim().Trim('"'))
$xemuSource = [IO.Path]::GetFullPath($XemuDir.Trim().Trim('"'))
$glideFile = [IO.Path]::GetFullPath($GLideN64Dll.Trim().Trim('"'))

if (-not (Test-Path -LiteralPath (Join-Path $ps2Source 'pcsx2-qt.exe') -PathType Leaf)) { throw ('pcsx2-qt.exe was not found in ' + $ps2Source) }
if (-not (Test-Path -LiteralPath $dolphinFile -PathType Leaf)) { throw ('Dolphin.exe was not found: ' + $dolphinFile) }
if (-not (Test-Path -LiteralPath (Join-Path $xemuSource 'xemu.exe') -PathType Leaf)) { throw ('xemu.exe was not found in ' + $xemuSource) }
if (-not (Test-Path -LiteralPath $glideFile -PathType Leaf)) { throw ('GLideN64.dll was not found: ' + $glideFile) }

if ([string]::IsNullOrWhiteSpace($Output)) {
    $Output = Join-Path (Get-Location).Path 'Jasons-Arcade-Emulator-Fixes.zip'
} else {
    $Output = [IO.Path]::GetFullPath($Output.Trim().Trim('"'))
}
Ensure-Dir (Split-Path -Parent $Output)
if (Test-Path -LiteralPath $Output) { Remove-Item -LiteralPath $Output -Force }

$repoRoot = Split-Path -Parent $PSScriptRoot
$patchFiles = [ordered]@{
    'pcsx2-tv-picture.patch' = Join-Path $repoRoot 'extras\ps2tv\pcsx2-tv-picture.patch'
    'dolphin-tv-picture.patch' = Join-Path $repoRoot 'extras\dolphin-tv\dolphin-tv-picture.patch'
    'xemu-tv-picture.patch' = Join-Path $repoRoot 'extras\xemu-tv\xemu-tv-picture.patch'
    'gliden64-tv.patch' = Join-Path $repoRoot 'extras\project64-tv\gliden64-tv.patch'
}
foreach ($name in $patchFiles.Keys) {
    if (-not (Test-Path -LiteralPath $patchFiles[$name] -PathType Leaf)) { throw ('Patch file was not found: ' + $patchFiles[$name]) }
}

$stage = Join-Path $env:TEMP ('jasons-arcade-emulator-fixes-' + [guid]::NewGuid().ToString('N'))
Ensure-Dir $stage
try {
    Write-Host ('Copying PS2TV build from {0}...' -f $ps2Source)
    $ps2Dir = Join-Path $stage 'PS2TV'
    Ensure-Dir $ps2Dir
    Copy-Item -Path (Join-Path $ps2Source '*') -Destination $ps2Dir -Recurse -Force -Exclude '*.pdb', '*.bak*'
    foreach ($name in @('logs', 'saves', 'sstates', 'inis', 'bios', 'memcards', 'cheats', 'patches', 'textures', 'portable.txt')) {
        $extra = Join-Path $ps2Dir $name
        if (Test-Path -LiteralPath $extra) { Remove-Item -LiteralPath $extra -Recurse -Force }
    }
    if (-not (Test-Path -LiteralPath (Join-Path $ps2Dir 'pcsx2-qt.exe') -PathType Leaf)) { throw 'PS2TV package is missing pcsx2-qt.exe.' }

    Write-Host 'Copying Dolphin TV build...'
    $dolphinDir = Join-Path $stage 'Dolphin'
    Ensure-Dir $dolphinDir
    Copy-Item -LiteralPath $dolphinFile -Destination (Join-Path $dolphinDir 'Dolphin.exe') -Force

    Write-Host 'Copying Xemu TV build and runtime DLLs...'
    $xemuStage = Join-Path $stage 'Xemu'
    Ensure-Dir $xemuStage
    $xemuFiles = @(Get-ChildItem -LiteralPath $xemuSource -File | Where-Object {
        $_.Name -ieq 'xemu.exe' -or $_.Extension -ieq '.dll' -or $_.Name -ieq 'LICENSE.txt'
    })
    foreach ($file in $xemuFiles) {
        Copy-Item -LiteralPath $file.FullName -Destination (Join-Path $xemuStage $file.Name) -Force
    }
    if (-not (Test-Path -LiteralPath (Join-Path $xemuStage 'xemu.exe') -PathType Leaf)) { throw 'Xemu package is missing xemu.exe.' }

    Write-Host 'Copying Project64 GLideN64 TV plugin...'
    $glideDir = Join-Path $stage 'Project64\Plugin\GFX\GLideN64'
    Ensure-Dir $glideDir
    Copy-Item -LiteralPath $glideFile -Destination (Join-Path $glideDir 'GLideN64.dll') -Force

    Write-Host 'Copying source patches...'
    $patchDir = Join-Path $stage 'Patches'
    Ensure-Dir $patchDir
    foreach ($name in $patchFiles.Keys) {
        Copy-Item -LiteralPath $patchFiles[$name] -Destination (Join-Path $patchDir $name) -Force
    }

    $readme = @'
Jason's Arcade - Emulator Fixes
================================

This bundle contains the latest patched emulator builds used by Jason's Arcade.
The Jason's Arcade Setup installer applies these files automatically; the
steps below are for manual installs or repairs.

Included:

- 2560x1440 direct-to-TV shared-memory output for all four emulators
- the restored shadow-only contrast curve (0.35) with clean highlights
- Xemu snapshot save/load/delete fixes and the APU snapshot-load pause fix
- Dolphin, PCSX2, Xemu, and GLideN64 changes compiled into the files below

Folders
-------

PS2TV\
  Copy the CONTENTS of this folder into <Jasons Arcade>\Emulators\PS2TV\ so
  pcsx2-qt.exe is directly inside that folder. Run Setup.cmd again; it detects
  PS2TV and switches PS2 to in-TV mode.

Dolphin\
  Copy Dolphin.exe over the Dolphin.exe in your Dolphin 2609b folder. Back up
  the old Dolphin.exe first. Set the GameCube / Wii entry in emulators.json to
  "kind": "tv" with "args": ["-b", "-e", "{game}"].

Xemu\
  Copy the contents into your Xemu folder, replacing xemu.exe and keeping the
  DLLs beside it. Keep your existing BIOS, hard-drive image, and ROMs. Set the
  Xbox entry in emulators.json to "kind": "tv" with
  "args": ["-dvd_path", "{game}"].

Project64\
  Copy Plugin\GFX\GLideN64\GLideN64.dll over the same file in your Project64
  folder. Back up the old GLideN64.dll first. Set the Nintendo 64 entry in
  emulators.json to "kind": "tv" with "args": ["{game}"].

Patches\
  Source patches for the four builds, for rebuilding from the official source.
  PCSX2 v2.8.2, Dolphin 2609b, Xemu 0.8.140 / 0.8.141 OpenGL, and GLideN64
  c36ffa9 are the tested sources.

Notes
-----

- Do not copy BIOS files, ROMs, saves, or personal emulator settings from this
  bundle. None are included.
- Jason's Arcade still sets 1440p, autosave, the Dolphin controller
  starter files, and the Dolphin exit popup fix.
- If you want to change controller settings later, open Dolphin.exe by itself:
  https://dolphin-emu.org/docs/guides/configuring-controllers/?nocr=true#Emulated_Wii_Remote
'@
    $readme = ($readme -replace "`r?`n", "`r`n") + "`r`n"
    [IO.File]::WriteAllText((Join-Path $stage 'README.txt'), $readme, (New-Object System.Text.UTF8Encoding($false)))

    $hashLines = @()
    foreach ($rel in @('PS2TV\pcsx2-qt.exe', 'Dolphin\Dolphin.exe', 'Xemu\xemu.exe', 'Project64\Plugin\GFX\GLideN64\GLideN64.dll')) {
        $full = Join-Path $stage $rel
        $hashLines += ((Get-FileHash -LiteralPath $full -Algorithm SHA256).Hash.ToLowerInvariant() + '  ' + $rel)
    }
    [IO.File]::WriteAllText((Join-Path $stage 'SHA256SUMS.txt'), (($hashLines -join "`r`n") + "`r`n"), (New-Object System.Text.UTF8Encoding($false)))

    Write-Host 'Compressing package...'
    Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $Output -CompressionLevel Optimal
} finally {
    if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue }
}

$hash = (Get-FileHash -LiteralPath $Output -Algorithm SHA256).Hash.ToLowerInvariant()
$sizeMb = [math]::Round((Get-Item -LiteralPath $Output).Length / 1MB, 1)
$setupCopy = Join-Path $repoRoot 'Jasons-Arcade-Emulator-Fixes.zip'
if ($Output -ine $setupCopy) {
    Copy-Item -LiteralPath $Output -Destination $setupCopy -Force
    Write-Host ('Copied into setup folder: {0}' -f $setupCopy)
}

Write-Host ''
Write-Host ('Created {0} ({1} MB)' -f $Output, $sizeMb) -ForegroundColor Green
Write-Host ('SHA-256: {0}' -f $hash)
