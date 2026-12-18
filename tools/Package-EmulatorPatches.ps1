#requires -Version 5.1
<#
    Packages each patched emulator build as its own release ZIP, beside the
    main Jason's Arcade release:

        Jasons-Arcade-Patch-PS2TV.zip      (PS2TV patched PCSX2 runtime)
        Jasons-Arcade-Patch-Dolphin.zip    (Dolphin TV Dolphin.exe)
        Jasons-Arcade-Patch-Xemu.zip       (Xemu TV xemu.exe and runtime DLLs)
        Jasons-Arcade-Patch-Project64.zip  (Project64 GLideN64 TV plugin)

    Each ZIP holds the patched build, its source patch in Patches\, a README.txt
    with manual copy steps, and SHA256SUMS.txt. Debug symbols, backups, logs,
    local configs, saves, BIOS files, ROMs, and hard-drive images are left out.

    Setup downloads only the ZIPs for the emulators the player selected, so the
    main setup download stays small. Upload each ZIP as a GitHub Release asset,
    then put its URL and SHA-256 in sources.json under emulatorpatches.

    Examples:
        powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\Package-EmulatorPatches.ps1
        powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\Package-EmulatorPatches.ps1 -OutputDir "D:\Release"
#>

param(
    [string]$PS2TVSource = 'D:\Vodka\PS2TEST\pcsx2\bin',
    [string]$DolphinExe = 'D:\Dolphin-x64\Dolphin.exe',
    [string]$XemuDir = 'D:\Xemu',
    [string]$GLideN64Dll = 'C:\Program Files (x86)\Project64 3.0\Plugin\GFX\GLideN64\GLideN64.dll',
    [string]$OutputDir
)

$ErrorActionPreference = 'Stop'

trap {
    Write-Host ''
    Write-Host ('Could not package emulator patches: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
}

function Ensure-Dir([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Container)) {
        New-Item -ItemType Directory -Path $Path -Force | Out-Null
    }
}

function Write-TextFile([string]$Path, [string]$Text) {
    $out = ($Text -replace "`r?`n", "`r`n") + "`r`n"
    [IO.File]::WriteAllText($Path, $out, (New-Object System.Text.UTF8Encoding($false)))
}

function Write-PatchMeta([string]$StageDir, [string]$Readme, [string]$PatchSource, [string]$PatchName, [string[]]$HashRels) {
    $patchDir = Join-Path $StageDir 'Patches'
    Ensure-Dir $patchDir
    Copy-Item -LiteralPath $PatchSource -Destination (Join-Path $patchDir $PatchName) -Force
    Write-TextFile (Join-Path $StageDir 'README.txt') $Readme
    $hashLines = @()
    foreach ($rel in $HashRels) {
        $full = Join-Path $StageDir $rel
        if (-not (Test-Path -LiteralPath $full -PathType Leaf)) { throw ('Missing file for hash list: ' + $rel) }
        $hashLines += ((Get-FileHash -LiteralPath $full -Algorithm SHA256).Hash.ToLowerInvariant() + '  ' + $rel)
    }
    Write-TextFile (Join-Path $StageDir 'SHA256SUMS.txt') ($hashLines -join "`n")
}

function New-PatchZip([string]$StageDir, [string]$ZipPath) {
    if (Test-Path -LiteralPath $ZipPath) { Remove-Item -LiteralPath $ZipPath -Force }
    Compress-Archive -Path (Join-Path $StageDir '*') -DestinationPath $ZipPath -CompressionLevel Optimal
}

$ps2Source = [IO.Path]::GetFullPath($PS2TVSource.Trim().Trim('"'))
$dolphinFile = [IO.Path]::GetFullPath($DolphinExe.Trim().Trim('"'))
$xemuSource = [IO.Path]::GetFullPath($XemuDir.Trim().Trim('"'))
$glideFile = [IO.Path]::GetFullPath($GLideN64Dll.Trim().Trim('"'))

if (-not (Test-Path -LiteralPath (Join-Path $ps2Source 'pcsx2-qt.exe') -PathType Leaf)) { throw ('pcsx2-qt.exe was not found in ' + $ps2Source) }
if (-not (Test-Path -LiteralPath $dolphinFile -PathType Leaf)) { throw ('Dolphin.exe was not found: ' + $dolphinFile) }
if (-not (Test-Path -LiteralPath (Join-Path $xemuSource 'xemu.exe') -PathType Leaf)) { throw ('xemu.exe was not found in ' + $xemuSource) }
if (-not (Test-Path -LiteralPath $glideFile -PathType Leaf)) { throw ('GLideN64.dll was not found: ' + $glideFile) }

$repoRoot = Split-Path -Parent $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    $OutputDir = Split-Path -Parent $repoRoot
} else {
    $OutputDir = [IO.Path]::GetFullPath($OutputDir.Trim().Trim('"'))
}
Ensure-Dir $OutputDir

$patches = @{
    ps2 = @{ Name = 'pcsx2-tv-picture.patch'; Path = Join-Path $repoRoot 'extras\ps2tv\pcsx2-tv-picture.patch' }
    gc = @{ Name = 'dolphin-tv-picture.patch'; Path = Join-Path $repoRoot 'extras\dolphin-tv\dolphin-tv-picture.patch' }
    xbox = @{ Name = 'xemu-tv-picture.patch'; Path = Join-Path $repoRoot 'extras\xemu-tv\xemu-tv-picture.patch' }
    n64 = @{ Name = 'gliden64-tv.patch'; Path = Join-Path $repoRoot 'extras\project64-tv\gliden64-tv.patch' }
}
foreach ($key in $patches.Keys) {
    if (-not (Test-Path -LiteralPath $patches[$key].Path -PathType Leaf)) { throw ('Patch file was not found: ' + $patches[$key].Path) }
}

$rootStage = Join-Path $env:TEMP ('jasons-arcade-patches-' + [guid]::NewGuid().ToString('N'))
Ensure-Dir $rootStage
$results = [ordered]@{}
try {
    # ---------------------------------------------------------------- PS2TV
    Write-Host ('Packaging PS2TV patch from {0}...' -f $ps2Source)
    $stage = Join-Path $rootStage 'ps2'
    Ensure-Dir $stage
    Copy-Item -Path (Join-Path $ps2Source '*') -Destination $stage -Recurse -Force -Exclude '*.pdb', '*.bak*'
    foreach ($name in @('logs', 'saves', 'sstates', 'inis', 'bios', 'memcards', 'cheats', 'patches', 'textures', 'portable.txt')) {
        $extra = Join-Path $stage $name
        if (Test-Path -LiteralPath $extra) { Remove-Item -LiteralPath $extra -Recurse -Force }
    }
    if (-not (Test-Path -LiteralPath (Join-Path $stage 'pcsx2-qt.exe') -PathType Leaf)) { throw 'PS2TV package is missing pcsx2-qt.exe.' }
    $readme = @'
Jason's Arcade - PS2TV Patch (PlayStation 2)
===========================================

This ZIP holds the patched PCSX2 TV build for the PS2 emulator.

What it does:

- 2560x1440 direct-to-TV output through shared memory, so the game gets the
  PCSX2 picture with no window capture
- shadow-only contrast curve (0.35) with clean highlights (covers and the
  arcade UI are unchanged)
- hides the PCSX2 windows in -nogui mode

Manual install
--------------

1. Copy the CONTENTS of this ZIP (except README.txt, SHA256SUMS.txt, and
   Patches\) into <Jasons Arcade>\Emulators\PS2TV\ so pcsx2-qt.exe is directly
   inside that folder. Keep the existing inis\ and bios\ folders.
2. Run Setup.cmd again; it detects PS2TV and switches PS2 to in-TV mode.

Patches\pcsx2-tv-picture.patch is the source patch for PCSX2 v2.8.2.

Notes
-----

- Do not copy BIOS files, saves, or personal settings from this ZIP. None are
  included.
'@
    Write-PatchMeta $stage $readme $patches.ps2.Path $patches.ps2.Name @('pcsx2-qt.exe')
    $zip = Join-Path $OutputDir 'Jasons-Arcade-Patch-PS2TV.zip'
    New-PatchZip $stage $zip
    $results['ps2'] = @{ File = (Split-Path -Leaf $zip); Path = $zip; Hash = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant() }

    # ---------------------------------------------------------------- Dolphin
    Write-Host 'Packaging Dolphin TV patch...'
    $stage = Join-Path $rootStage 'gc'
    Ensure-Dir $stage
    Copy-Item -LiteralPath $dolphinFile -Destination (Join-Path $stage 'Dolphin.exe') -Force
    $readme = @'
Jason's Arcade - Dolphin TV Patch (GameCube / Wii)
==================================================

This ZIP holds the patched Dolphin.exe for the GameCube / Wii emulator.

What it does:

- 2560x1440 direct-to-TV output through shared memory, so the game gets the
  Dolphin picture with no window capture
- shadow-only contrast curve (0.35) with clean highlights (covers and the
  arcade UI are unchanged)
- keeps Dolphin's colour correction, aspect ratio, and selected shader

Manual install
--------------

1. Copy Dolphin.exe over the Dolphin.exe in your Dolphin 2609b folder. Back
   up the old Dolphin.exe first.
2. Set the GameCube / Wii entry in emulators.json to "kind": "tv" with
   "args": ["-b", "-e", "{game}"].
3. Run Setup.cmd again if the Arcade still uses another entry.

Patches\dolphin-tv-picture.patch is the source patch for Dolphin 2609b.

Notes
-----

- Do not copy saves, controller files, or personal settings from this ZIP.
  None are included.
'@
    Write-PatchMeta $stage $readme $patches.gc.Path $patches.gc.Name @('Dolphin.exe')
    $zip = Join-Path $OutputDir 'Jasons-Arcade-Patch-Dolphin.zip'
    New-PatchZip $stage $zip
    $results['gc'] = @{ File = (Split-Path -Leaf $zip); Path = $zip; Hash = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant() }

    # ---------------------------------------------------------------- Xemu
    Write-Host 'Packaging Xemu TV patch...'
    $stage = Join-Path $rootStage 'xbox'
    Ensure-Dir $stage
    $xemuFiles = @(Get-ChildItem -LiteralPath $xemuSource -File | Where-Object {
        $_.Name -ieq 'xemu.exe' -or $_.Extension -ieq '.dll' -or $_.Name -ieq 'LICENSE.txt'
    })
    foreach ($file in $xemuFiles) {
        Copy-Item -LiteralPath $file.FullName -Destination (Join-Path $stage $file.Name) -Force
    }
    if (-not (Test-Path -LiteralPath (Join-Path $stage 'xemu.exe') -PathType Leaf)) { throw 'Xemu package is missing xemu.exe.' }
    $readme = @'
Jason's Arcade - Xemu TV Patch (Xbox)
======================================

This ZIP holds the patched xemu.exe and its runtime DLLs for the Xbox
emulator.

What it does:

- 2560x1440 direct-to-TV output through shared memory, so the game gets the
  Xemu picture with no window capture
- shadow-only contrast curve (0.35) with clean highlights (covers and the
  arcade UI are unchanged)
- snapshot save/load/delete fixes and the APU snapshot-load pause fix

Manual install
--------------

1. Copy the contents of this ZIP (except README.txt, SHA256SUMS.txt, and
   Patches\) into your Xemu folder, replacing xemu.exe and keeping the DLLs
   beside it. Keep your existing BIOS, hard-drive image, and ROMs.
2. Set the Xbox entry in emulators.json to "kind": "tv" with
   "args": ["-dvd_path", "{game}"].
3. Run Setup.cmd again if the Arcade still uses another entry.

Patches\xemu-tv-picture.patch is the source patch for Xemu 0.8.140 / 0.8.141
OpenGL.

Notes
-----

- Do not copy BIOS files, hard-drive images, saves, or personal settings from
  this ZIP. None are included.
'@
    Write-PatchMeta $stage $readme $patches.xbox.Path $patches.xbox.Name @('xemu.exe')
    $zip = Join-Path $OutputDir 'Jasons-Arcade-Patch-Xemu.zip'
    New-PatchZip $stage $zip
    $results['xbox'] = @{ File = (Split-Path -Leaf $zip); Path = $zip; Hash = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant() }

    # ---------------------------------------------------------------- Project64
    Write-Host 'Packaging Project64 GLideN64 TV patch...'
    $stage = Join-Path $rootStage 'n64'
    $glideDir = Join-Path $stage 'Plugin\GFX\GLideN64'
    Ensure-Dir $glideDir
    Copy-Item -LiteralPath $glideFile -Destination (Join-Path $glideDir 'GLideN64.dll') -Force
    $readme = @'
Jason's Arcade - Project64 GLideN64 TV Patch (Nintendo 64)
==========================================================

This ZIP holds the patched GLideN64.dll graphics plugin for the Nintendo 64
emulator.

What it does:

- 2560x1440 direct-to-TV output through shared memory, so the game gets the
  Project64 picture with no window capture
- shadow-only contrast curve (0.35) with clean highlights (covers and the
  arcade UI are unchanged)
- keeps GLideN64's graphics enhancements

Manual install
--------------

1. Back up your existing Plugin\GFX\GLideN64\GLideN64.dll.
2. Copy Plugin\GFX\GLideN64\GLideN64.dll from this ZIP over the same file in
   your Project64 folder.
3. Set the Nintendo 64 entry in emulators.json to "kind": "tv" with
   "args": ["{game}"].
4. Run Setup.cmd again if the Arcade still uses another entry.

Patches\gliden64-tv.patch is the source patch for GLideN64 c36ffa9 (the
revision bundled with Project64 3.0.1.5664-2df3434).

Notes
-----

- Do not copy saves or personal settings from this ZIP. None are included.
'@
    Write-PatchMeta $stage $readme $patches.n64.Path $patches.n64.Name @('Plugin\GFX\GLideN64\GLideN64.dll')
    $zip = Join-Path $OutputDir 'Jasons-Arcade-Patch-Project64.zip'
    New-PatchZip $stage $zip
    $results['n64'] = @{ File = (Split-Path -Leaf $zip); Path = $zip; Hash = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant() }
} finally {
    if (Test-Path -LiteralPath $rootStage) { Remove-Item -LiteralPath $rootStage -Recurse -Force -ErrorAction SilentlyContinue }
}

Write-Host ''
foreach ($key in $results.Keys) {
    $r = $results[$key]
    $sizeMb = [math]::Round((Get-Item -LiteralPath $r.Path).Length / 1MB, 1)
    Write-Host ('Created {0} ({1} MB)' -f $r.Path, $sizeMb) -ForegroundColor Green
    Write-Host ('  SHA-256: {0}' -f $r.Hash)
}
Write-Host ''
Write-Host 'Upload the four ZIPs as GitHub Release assets, then set these values in sources.json under emulatorpatches:'
foreach ($key in $results.Keys) {
    $r = $results[$key]
    Write-Host ('  emulatorpatches.{0}.url    = https://github.com/<owner>/<repo>/releases/download/<tag>/{1}' -f $key, $r.File)
    Write-Host ('  emulatorpatches.{0}.sha256 = {1}' -f $key, $r.Hash)
}
