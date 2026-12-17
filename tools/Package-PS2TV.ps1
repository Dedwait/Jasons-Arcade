#requires -Version 5.1
<#
    Packages a custom PS2TV PCSX2 build folder for use as a release asset.

    The ZIP has pcsx2-qt.exe and its runtime files at the top level. Debug
    symbols, .bak backups, logs, portable.txt, and local config/save folders
    are left out. Upload the ZIP as a GitHub Release asset, then put its URL
    and SHA-256 in sources.json under emulators.ps2tv.

    Examples:
        powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\Package-PS2TV.ps1 -Source "D:\Vodka\PS2TEST\pcsx2\bin"
        powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\Package-PS2TV.ps1 -Source "D:\PS2TV\bin" -Output "D:\PS2TV.zip"
#>

param(
    [Parameter(Mandatory = $true)]
    [string]$Source,
    [string]$Output
)

$ErrorActionPreference = 'Stop'

trap {
    Write-Host ''
    Write-Host ('Could not package PS2TV: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
}

function Ensure-Dir([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Container)) {
        New-Item -ItemType Directory -Path $Path -Force | Out-Null
    }
}

$src = [IO.Path]::GetFullPath($Source.Trim().Trim('"'))
if (-not (Test-Path -LiteralPath $src -PathType Container)) { throw ('Source folder not found: ' + $src) }
if (-not (Test-Path -LiteralPath (Join-Path $src 'pcsx2-qt.exe') -PathType Leaf)) { throw ('pcsx2-qt.exe was not found in ' + $src) }

$version = '2.8.2-tv'
$sourcesPath = Join-Path (Split-Path -Parent $PSScriptRoot) 'sources.json'
if (Test-Path -LiteralPath $sourcesPath -PathType Leaf) {
    try {
        $info = ([IO.File]::ReadAllText($sourcesPath) | ConvertFrom-Json).emulators.ps2tv
        if ($info -and $info.version) { $version = [string]$info.version }
    } catch { }
}

if ([string]::IsNullOrWhiteSpace($Output)) {
    $Output = Join-Path (Get-Location).Path ('PS2TV-' + $version + '.zip')
} else {
    $Output = [IO.Path]::GetFullPath($Output.Trim().Trim('"'))
}
Ensure-Dir (Split-Path -Parent $Output)
if (Test-Path -LiteralPath $Output) { Remove-Item -LiteralPath $Output -Force }

$stage = Join-Path $env:TEMP ('jasons-arcade-ps2tv-' + [guid]::NewGuid().ToString('N'))
Ensure-Dir $stage
try {
    Write-Host ('Copying build files from {0}...' -f $src)
    Copy-Item -Path (Join-Path $src '*') -Destination $stage -Recurse -Force -Exclude '*.pdb', '*.bak*'
    foreach ($name in @('logs', 'saves', 'sstates', 'inis', 'bios', 'memcards', 'cheats', 'patches', 'textures', 'portable.txt')) {
        $extra = Join-Path $stage $name
        if (Test-Path -LiteralPath $extra) { Remove-Item -LiteralPath $extra -Recurse -Force }
    }
    Write-Host 'Compressing package...'
    Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $Output -CompressionLevel Optimal
} finally {
    if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue }
}

$hash = (Get-FileHash -LiteralPath $Output -Algorithm SHA256).Hash.ToLowerInvariant()
$sizeMb = [math]::Round((Get-Item -LiteralPath $Output).Length / 1MB, 1)
$name = Split-Path -Leaf $Output
Write-Host ''
Write-Host ('Created {0} ({1} MB)' -f $Output, $sizeMb) -ForegroundColor Green
Write-Host ('SHA-256: {0}' -f $hash)
Write-Host ''
Write-Host 'Upload the ZIP as a release asset, then set these in sources.json under emulators.ps2tv:'
Write-Host ('  "url": "https://github.com/<owner>/<repo>/releases/download/<tag>/{0}"' -f $name)
Write-Host ('  "sha256": "{0}"' -f $hash)
