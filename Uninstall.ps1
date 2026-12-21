#requires -Version 5.1
<#
    Jason's Arcade uninstaller.

    Removes what Setup installs into the game folder and into the Jason's
    Arcade data folder. It keeps:
      - the ROMS folder and all games inside it,
      - the Covers folder and all cover art inside it,
      - emulator setting and controller/keyboard files (*.ini, *.cfg, *.toml, *.xcc)
        under Emulators\, so a later Setup run uses them again,
      - Dolphin settings in %APPDATA%\Dolphin Emulator (not touched).

    Examples:
        Uninstall.cmd
        powershell -NoProfile -ExecutionPolicy Bypass -File .\Uninstall.ps1 -GameFolder "D:\Vodka" -Yes
        powershell -NoProfile -ExecutionPolicy Bypass -File .\Uninstall.ps1 -GameFolder "D:\Larp" -ArcadeFolder "D:\Jasons Arcade" -Yes
        powershell -NoProfile -ExecutionPolicy Bypass -File .\Uninstall.ps1 -GameFolder "D:\OtherLayer" -GameType Other -GameExe "game.exe" -Yes
#>
[CmdletBinding()]
param(
    [string]$GameFolder,
    [ValidateSet('', 'Vodka', 'Larp', 'Other')]
    [string]$GameType = '',
    [string]$GameExe = '',
    [string]$ArcadeFolder,
    [switch]$Yes
)

trap {
    Write-Host ''
    Write-Host ('Uninstall could not finish: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
}

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$script:Here = $PSScriptRoot
if (-not $script:Here) { $script:Here = Split-Path -Parent $MyInvocation.MyCommand.Path }
$script:Errors = New-Object System.Collections.Generic.List[string]
$script:RemovedGameItems = 0
$script:RemovedArcadeFiles = 0
$script:KeptConfigFiles = 0
$script:KeptRoms = $false
$script:KeptCovers = $false

function Write-Step([string]$Message) {
    Write-Host ''
    Write-Host ('== ' + $Message) -ForegroundColor Cyan
}

function Fail([string]$Message) {
    throw $Message
}

function Read-Answer([string]$Question) {
    Write-Host ($Question + ' ') -ForegroundColor Green -NoNewline
    $answer = Read-Host
    Write-Host ''
    return $answer
}

function Get-NormalizedPath([string]$Path) {
    if ([string]::IsNullOrWhiteSpace($Path)) { return '' }
    $p = $Path.Trim().Trim('"').Trim()
    if (-not [IO.Path]::IsPathRooted($p)) { $p = Join-Path (Get-Location).Path $p }
    $full = [IO.Path]::GetFullPath($p)
    if ($full.Length -gt 3) { $full = $full.TrimEnd('\') }
    return $full
}

function Test-PathInside([string]$Child, [string]$Parent) {
    $c = Get-NormalizedPath $Child
    $p = Get-NormalizedPath $Parent
    if ($c -ieq $p) { return $true }
    return $c.StartsWith($p.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)
}

function Select-FolderDialog([string]$Description, [string]$StartPath) {
    try {
        Add-Type -AssemblyName System.Windows.Forms | Out-Null
        $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
        $dlg.Description = $Description
        $dlg.ShowNewFolderButton = $false
        if ($StartPath -and (Test-Path -LiteralPath $StartPath -PathType Container)) {
            $dlg.SelectedPath = Get-NormalizedPath $StartPath
        }
        if ($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
            return $dlg.SelectedPath
        }
    } catch {
        Write-Host ('Could not open the folder picker: {0}' -f $_.Exception.Message) -ForegroundColor Yellow
    }
    return $null
}

function Find-GameInstall([string]$Path) {
    if ([string]::IsNullOrWhiteSpace($Path)) { return $null }
    try { $p = Get-NormalizedPath $Path } catch { return $null }
    if (-not (Test-Path -LiteralPath $p -PathType Container)) { return $null }

    if (Test-Path -LiteralPath (Join-Path $p 'vodka.exe') -PathType Leaf) {
        return [pscustomobject]@{
            Root = $p; Type = 'Vodka'; ExeName = 'vodka.exe'; ExePath = (Join-Path $p 'vodka.exe'); ModDir = $p;
            ModsDir = (Join-Path $p 'mods'); PS2VIDir = (Join-Path $p 'PS2VI')
        }
    }
    if ((Split-Path -Leaf $p) -ieq 'bin' -and (Test-Path -LiteralPath (Join-Path $p 'larp.exe') -PathType Leaf)) {
        $root = Split-Path -Parent $p
        return [pscustomobject]@{
            Root = $root; Type = 'Larp'; ExeName = 'larp.exe'; ExePath = (Join-Path $p 'larp.exe'); ModDir = $p;
            ModsDir = (Join-Path $root 'mods'); PS2VIDir = (Join-Path $p 'PS2VI')
        }
    }
    if (Test-Path -LiteralPath (Join-Path $p 'larp.exe') -PathType Leaf) {
        return [pscustomobject]@{
            Root = $p; Type = 'Larp'; ExeName = 'larp.exe'; ExePath = (Join-Path $p 'larp.exe'); ModDir = $p;
            ModsDir = (Join-Path $p 'mods'); PS2VIDir = (Join-Path $p 'PS2VI')
        }
    }
    $bin = Join-Path $p 'bin'
    if (Test-Path -LiteralPath (Join-Path $bin 'larp.exe') -PathType Leaf) {
        return [pscustomobject]@{
            Root = $p; Type = 'Larp'; ExeName = 'larp.exe'; ExePath = (Join-Path $bin 'larp.exe'); ModDir = $bin;
            ModsDir = (Join-Path $p 'mods'); PS2VIDir = (Join-Path $bin 'PS2VI')
        }
    }
    return $null
}

function Find-OtherGameInstall([string]$Folder, [string]$ExeName) {
    if ([string]::IsNullOrWhiteSpace($Folder) -or [string]::IsNullOrWhiteSpace($ExeName)) { return $null }
    try { $folderPath = Get-NormalizedPath $Folder } catch { return $null }
    if (-not (Test-Path -LiteralPath $folderPath -PathType Container)) { return $null }
    $raw = $ExeName.Trim().Trim('"')
    if ([string]::IsNullOrWhiteSpace($raw)) { return $null }
    $names = @($raw)
    if (-not [IO.Path]::HasExtension($raw)) { $names += ($raw + '.exe') }
    $exePath = $null
    foreach ($name in $names) {
        try {
            if ([IO.Path]::IsPathRooted($name)) { $candidate = Get-NormalizedPath $name }
            else { $candidate = Get-NormalizedPath (Join-Path $folderPath $name) }
            if (Test-Path -LiteralPath $candidate -PathType Leaf) { $exePath = $candidate; break }
        } catch { }
    }
    if (-not $exePath) { return $null }
    $exeDir = Split-Path -Parent $exePath
    $gameRoot = $exeDir
    if ((Split-Path -Leaf $exeDir) -ieq 'bin') {
        $parent = Split-Path -Parent $exeDir
        if ($parent) { $gameRoot = $parent }
    }
    return [pscustomobject]@{
        Root = $gameRoot; Type = 'Other'; ExeName = (Split-Path -Leaf $exePath); ExePath = $exePath;
        ModDir = $exeDir; ModsDir = (Join-Path $gameRoot 'mods'); PS2VIDir = (Join-Path $exeDir 'PS2VI')
    }
}

function Get-RunningGameProcesses([string]$ExeName) {
    $proc = [IO.Path]::GetFileNameWithoutExtension($ExeName)
    if ([string]::IsNullOrWhiteSpace($proc)) { return @() }
    return @(Get-Process -Name $proc -ErrorAction SilentlyContinue)
}

function Get-ArcadeFolderFromGame($GameInfo) {
    $emPath = Join-Path (Join-Path $GameInfo.PS2VIDir 'Arcade') 'emulators.json'
    if (-not (Test-Path -LiteralPath $emPath -PathType Leaf)) { return '' }
    try {
        $json = [IO.File]::ReadAllText($emPath) | ConvertFrom-Json
        foreach ($e in @($json.emulators)) {
            if ($e -and $e.roms) {
                try {
                    $roms = Get-NormalizedPath ([string]$e.roms)
                    $romsDir = Split-Path -Parent $roms
                    if ((Split-Path -Leaf $romsDir) -ieq 'ROMS') {
                        $root = Split-Path -Parent $romsDir
                        if ($root -and (Test-Path -LiteralPath $root -PathType Container)) { return $root }
                    }
                } catch { }
            }
        }
    } catch { }
    return ''
}

function Find-ArcadeDataFolder([string]$GameRoot) {
    $root = Get-NormalizedPath $GameRoot
    $parent = Split-Path -Parent $root
    if ([string]::IsNullOrWhiteSpace($parent)) { return (Get-NormalizedPath (Join-Path $root 'Jasons Arcade')) }
    $names = @('Jasons Arcade', 'Jasons Arcade Data', 'Jasons Arcade Data 2', 'Jasons Arcade Data 3')
    foreach ($name in $names) {
        $candidate = Get-NormalizedPath (Join-Path $parent $name)
        if ((Test-PathInside $candidate $root) -or (Test-PathInside $root $candidate)) { continue }
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { continue }
        if (Test-Path -LiteralPath $candidate -PathType Container) { return $candidate }
    }
    foreach ($name in $names) {
        $candidate = Get-NormalizedPath (Join-Path $parent $name)
        if ((Test-PathInside $candidate $root) -or (Test-PathInside $root $candidate)) { continue }
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { continue }
        return $candidate
    }
    return (Get-NormalizedPath (Join-Path $parent 'Jasons Arcade'))
}

function Assert-SafeArcadeFolder([string]$ArcadePath, [string]$GameRoot) {
    if ([string]::IsNullOrWhiteSpace($ArcadePath)) { Fail 'The Jason''s Arcade data folder path is empty.' }
    $a = Get-NormalizedPath $ArcadePath
    if ($a.Length -le 3) { Fail ('Refusing to use a drive root as the Jason''s Arcade data folder: {0}' -f $a) }
    $g = Get-NormalizedPath $GameRoot
    if ((Test-PathInside $a $g) -or (Test-PathInside $g $a)) {
        Fail ('The Jason''s Arcade data folder must be beside the game folder, not inside or above it: {0}' -f $a)
    }
    $protected = @($env:SystemRoot, $env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:ProgramData, $env:USERPROFILE, [Environment]::GetFolderPath('MyDocuments'), [Environment]::GetFolderPath('Desktop'))
    foreach ($p in $protected) {
        if ([string]::IsNullOrWhiteSpace($p)) { continue }
        try { $pn = Get-NormalizedPath $p } catch { continue }
        if ($a -ieq $pn -or (Test-PathInside $pn $a)) {
            Fail ('Refusing to use a system or profile folder as the Jason''s Arcade data folder: {0}' -f $a)
        }
    }
    if (Test-Path -LiteralPath $a -PathType Leaf) { Fail ('The Jason''s Arcade data path is a file, not a folder: {0}' -f $a) }
    if (Test-Path -LiteralPath $a -PathType Container) {
        $items = @(Get-ChildItem -LiteralPath $a -Force -ErrorAction SilentlyContinue)
        if ($items.Count -gt 0) {
            $known = $false
            foreach ($n in @('ROMS', 'Emulators', 'Covers', 'cache', 'runtime', 'Backups', 'Emulator Fixes')) {
                if (Test-Path -LiteralPath (Join-Path $a $n)) { $known = $true; break }
            }
            if (-not $known) {
                Fail ('This folder does not look like a Jason''s Arcade data folder: {0}' -f $a)
            }
        }
    }
    return $a
}

function Get-BlockedProcesses([string]$GameExeName, [string]$ArcadePath) {
    $list = New-Object System.Collections.Generic.List[string]
    foreach ($p in @(Get-RunningGameProcesses $GameExeName)) { $list.Add([string]$p.ProcessName) }
    if (Test-Path -LiteralPath $ArcadePath -PathType Container) {
        foreach ($proc in @(Get-Process -ErrorAction SilentlyContinue)) {
            $path = ''
            try { $path = [string]$proc.Path } catch { $path = '' }
            if ($path -and (Test-PathInside $path $ArcadePath)) { $list.Add([string]$proc.ProcessName) }
        }
    }
    return @($list | Select-Object -Unique)
}

function Remove-FileSafe([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $false }
    try {
        Remove-Item -LiteralPath $Path -Force -ErrorAction Stop
        return $true
    } catch {
        $script:Errors.Add(('{0}: {1}' -f $Path, $_.Exception.Message))
        return $false
    }
}

function Remove-TreeSafe([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Container)) { return 0 }
    try {
        $count = @(Get-ChildItem -LiteralPath $Path -Recurse -Force -ErrorAction Stop).Count
        Remove-Item -LiteralPath $Path -Recurse -Force -ErrorAction Stop
        return $count
    } catch {
        $script:Errors.Add(('{0}: {1}' -f $Path, $_.Exception.Message))
        return 0
    }
}

function Clear-GameFolder($GameInfo) {
    $ps2vi = $GameInfo.PS2VIDir
    $arcadeDir = Join-Path $ps2vi 'Arcade'
    $script:RemovedGameItems += Remove-TreeSafe $arcadeDir
    foreach ($name in @('Start-Arcade.cmd', 'Start-Arcade.vbs', 'TV-App.txt', 'Arcade-Key.txt', 'arcade-running.on', 'tv-live.rgba', 'tv-live.rgba.tmp')) {
        if (Remove-FileSafe (Join-Path $ps2vi $name)) { $script:RemovedGameItems++ }
    }
    foreach ($name in @('xinput1_4.dll', 'bbc_mods.dll')) {
        if (Remove-FileSafe (Join-Path $GameInfo.ModDir $name)) { $script:RemovedGameItems++ }
    }
    if (Remove-FileSafe (Join-Path $GameInfo.ModsDir 'custom_radio.dll')) { $script:RemovedGameItems++ }
    if ($GameInfo.Root) {
        foreach ($name in @('custom-radio.log', 'bbc-mods.log', 'bbc-loader.log')) {
            if (Remove-FileSafe (Join-Path $GameInfo.Root ('logs\' + $name))) { $script:RemovedGameItems++ }
        }
    }
    foreach ($d in @($GameInfo.ModsDir, $ps2vi)) {
        if (-not (Test-Path -LiteralPath $d -PathType Container)) { continue }
        try {
            $left = @(Get-ChildItem -LiteralPath $d -Force -ErrorAction SilentlyContinue)
            if ($left.Count -eq 0) { Remove-Item -LiteralPath $d -Force -ErrorAction Stop }
        } catch {
            $script:Errors.Add(('{0}: {1}' -f $d, $_.Exception.Message))
        }
    }
}

function Clear-ArcadeDataFolder([string]$ArcadePath) {
    if (-not (Test-Path -LiteralPath $ArcadePath -PathType Container)) { return }
    $romsPath = Join-Path $ArcadePath 'ROMS'
    if (Test-Path -LiteralPath $romsPath -PathType Container) { $script:KeptRoms = $true }
    $coversPath = Join-Path $ArcadePath 'Covers'
    if (Test-Path -LiteralPath $coversPath -PathType Container) { $script:KeptCovers = $true }
    $keepExt = @('.ini', '.cfg', '.toml', '.xcc')

    $files = @(Get-ChildItem -LiteralPath $ArcadePath -Recurse -File -Force -ErrorAction SilentlyContinue)
    foreach ($f in $files) {
        if (Test-PathInside $f.FullName $romsPath) { continue }
        if (Test-PathInside $f.FullName $coversPath) { continue }
        $rel = $f.FullName.Substring($ArcadePath.Length).TrimStart('\')
        $parts = @($rel -split '\\')
        $ext = $f.Extension.ToLowerInvariant()
        # Keep emulator settings: controller, keyboard and other config files.
        if ($parts.Count -ge 2 -and $parts[0] -ieq 'Emulators' -and ($keepExt -contains $ext)) {
            $script:KeptConfigFiles++
            continue
        }
        if (Remove-FileSafe $f.FullName) { $script:RemovedArcadeFiles++ }
    }

    $dirs = @(Get-ChildItem -LiteralPath $ArcadePath -Recurse -Directory -Force -ErrorAction SilentlyContinue | Sort-Object { $_.FullName.Length } -Descending)
    foreach ($d in $dirs) {
        if ($d.FullName -ieq $romsPath -or (Test-PathInside $d.FullName $romsPath)) { continue }
        if ($d.FullName -ieq $coversPath -or (Test-PathInside $d.FullName $coversPath)) { continue }
        try {
            $children = @(Get-ChildItem -LiteralPath $d.FullName -Force -ErrorAction SilentlyContinue)
            if ($children.Count -eq 0) { Remove-Item -LiteralPath $d.FullName -Force -ErrorAction Stop }
        } catch {
            $script:Errors.Add(('{0}: {1}' -f $d.FullName, $_.Exception.Message))
        }
    }

    try {
        $left = @(Get-ChildItem -LiteralPath $ArcadePath -Force -ErrorAction SilentlyContinue)
        if ($left.Count -eq 0) { Remove-Item -LiteralPath $ArcadePath -Force -ErrorAction Stop }
    } catch {
        $script:Errors.Add(('{0}: {1}' -f $ArcadePath, $_.Exception.Message))
    }
}

# ------------------------------------------------------------------ choose folders

Write-Host "Jason's Arcade uninstall" -ForegroundColor Magenta
Write-Host 'This removes the Jason''s Arcade files from the game folder and its data folder.'
Write-Host 'ROMS, Covers and emulator controller/keyboard settings are kept.'

$chosenType = [string]$GameType
$gameInfo = $null

if (-not $chosenType -and $GameFolder) {
    $found = Find-GameInstall $GameFolder
    if ($found) { $chosenType = $found.Type }
}
if ($chosenType -and $chosenType -ine 'Other' -and $GameFolder) {
    $found = Find-GameInstall $GameFolder
    if ($found -and $found.Type -ieq $chosenType) { $gameInfo = $found }
    elseif ($Yes) { Fail ('{0} does not look like {1}.' -f $GameFolder, $chosenType) }
}
if ($chosenType -ieq 'Other' -and $Yes) {
    $gameInfo = Find-OtherGameInstall $GameFolder $GameExe
    if (-not $gameInfo) { Fail ('Could not find the executable "{0}" in: {1}. Use -GameFolder and -GameExe with -GameType Other.' -f $GameExe, $GameFolder) }
}

$attempts = 0
while (-not $gameInfo) {
    if ($Yes) { Fail ('Could not find a game install in: {0}' -f $GameFolder) }
    Write-Host ''
    Write-Host 'Are you running Vodka, Larp or a different Compatibility Layer:' -ForegroundColor Yellow
    if (-not $chosenType) {
        $typeAnswer = Read-Answer 'Type 1 for Vodka, 2 for Larp, or 3 for Other:'
        if ($typeAnswer -match '^(1|v|vodka)$') { $chosenType = 'Vodka' }
        elseif ($typeAnswer -match '^(2|l|larp)$') { $chosenType = 'Larp' }
        elseif ($typeAnswer -match '^(3|o|other)$') { $chosenType = 'Other' }
        else { Write-Host 'Please type 1 for Vodka, 2 for Larp, or 3 for Other.' -ForegroundColor Yellow; continue }
    }
    if ($chosenType -ieq 'Other') {
        Write-Host ''
        if (-not $GameFolder) {
            $picked = Select-FolderDialog 'Pick the folder with your compatibility layer executable' ''
            if (-not $picked) {
                $picked = Read-Answer 'Type the full path to the folder with your compatibility layer exe (or press Enter to quit):'
                if ([string]::IsNullOrWhiteSpace($picked)) { Fail 'Uninstall cancelled.' }
            }
            $GameFolder = $picked
        }
        if ([string]::IsNullOrWhiteSpace($GameExe)) {
            $GameExe = Read-Answer "Other compatibility layer: Type the name of the .exe you use to run the game`n(for example victory.exe):"
        }
        $found = Find-OtherGameInstall $GameFolder $GameExe
        if ($found) {
            $gameInfo = $found
        } else {
            Write-Host ('Could not find "{0}" in: {1}' -f $GameExe, $GameFolder) -ForegroundColor Yellow
            $folderExists = $false
            try { $folderExists = Test-Path -LiteralPath (Get-NormalizedPath $GameFolder) -PathType Container } catch { }
            if (-not $folderExists) { $GameFolder = '' }
            $GameExe = ''
        }
        $attempts++
        if ($attempts -ge 20) { Fail 'Could not find the compatibility layer executable.' }
        continue
    }
    if ($GameFolder) {
        Write-Host ('That folder did not look like {0}: {1}' -f $chosenType, $GameFolder) -ForegroundColor Yellow
    }
    Write-Host ''
    Write-Host ('Pick your {0} folder:' -f $chosenType) -ForegroundColor Yellow
    if ($chosenType -eq 'Vodka') { Write-Host '  Vodka: the folder that has vodka.exe (for example D:\Vodka)' }
    else { Write-Host '  Larp:  the folder that has bin\larp.exe (for example D:\Larp)' }
    $picked = Select-FolderDialog ("Pick your {0} folder" -f $chosenType) ''
    if (-not $picked) {
        $picked = Read-Answer ('Type the full path to your {0} folder (or press Enter to quit):' -f $chosenType)
        if ([string]::IsNullOrWhiteSpace($picked)) { Fail 'Uninstall cancelled.' }
    }
    $GameFolder = $picked
    $found = Find-GameInstall $GameFolder
    if ($found -and ($found.Type -ieq $chosenType)) {
        $gameInfo = $found
    } elseif ($found) {
        Write-Host ('That folder is {0}, not {1}. Pick the {1} folder.' -f $found.Type, $chosenType) -ForegroundColor Yellow
        $GameFolder = ''
    } else {
        Write-Host ('That folder does not look like {0}.' -f $chosenType) -ForegroundColor Yellow
    }
    $attempts++
    if ($attempts -ge 20) { Fail ('Could not find a {0} folder.' -f $chosenType) }
}
$chosenType = $gameInfo.Type
$gameRootFull = Get-NormalizedPath $gameInfo.Root

if ([string]::IsNullOrWhiteSpace($ArcadeFolder)) {
    $fromGame = Get-ArcadeFolderFromGame $gameInfo
    if ($fromGame) { $ArcadeFolder = $fromGame }
    else { $ArcadeFolder = Find-ArcadeDataFolder $gameRootFull }
}

if (-not $Yes -and -not $PSBoundParameters.ContainsKey('ArcadeFolder')) {
    Write-Host ''
    Write-Host "Jason's Arcade data folder:" -ForegroundColor Yellow
    Write-Host ('  Found: {0}' -f $ArcadeFolder) -ForegroundColor Green
    while ($true) {
        $locationAnswer = Read-Answer "Use this folder? [Y/N]"
        if ($locationAnswer -match '^(y|yes)$') { break }
        if ($locationAnswer -match '^(n|no)$') {
            $startDir = Split-Path -Parent $ArcadeFolder
            $picked = Select-FolderDialog "Pick your Jason's Arcade data folder" $startDir
            if (-not $picked) {
                $picked = Read-Answer "Type the full path to your Jason's Arcade data folder (or press Enter to quit):"
                if ([string]::IsNullOrWhiteSpace($picked)) { Fail 'Uninstall cancelled.' }
            }
            try { $tryArcade = Get-NormalizedPath $picked } catch {
                Write-Host ('That path is not valid: {0}' -f $_.Exception.Message) -ForegroundColor Yellow
                continue
            }
            if (Test-Path -LiteralPath $tryArcade -PathType Leaf) {
                Write-Host ('That path is a file, not a folder: {0}' -f $tryArcade) -ForegroundColor Yellow
                continue
            }
            if ((Test-PathInside $tryArcade $gameRootFull) -or (Test-PathInside $gameRootFull $tryArcade)) {
                Write-Host ("Jason's Arcade folder must be beside the game folder, not inside or above it: {0}" -f $tryArcade) -ForegroundColor Yellow
                continue
            }
            $ArcadeFolder = $tryArcade
            break
        }
        Write-Host 'Please type Y for yes or N for no.' -ForegroundColor Yellow
    }
}
$arcadeFull = Assert-SafeArcadeFolder $ArcadeFolder $gameRootFull

$blocked = @(Get-BlockedProcesses $gameInfo.ExeName $arcadeFull)
while ($blocked.Count -gt 0 -and -not $Yes) {
    Write-Host ('Please close these programs first: {0}' -f ($blocked -join ', ')) -ForegroundColor Yellow
    Read-Answer 'Press Enter when they are closed:' | Out-Null
    $blocked = @(Get-BlockedProcesses $gameInfo.ExeName $arcadeFull)
}
if ($blocked.Count -gt 0) {
    Fail ('Close {0} before running Uninstall, then run it again.' -f ($blocked -join ', '))
}

# ------------------------------------------------------------------ show plan

Write-Step 'Remove these files'
Write-Host ("  Game:         {0}" -f $gameInfo.Root)
Write-Host '    xinput1_4.dll, bbc_mods.dll, mods\custom_radio.dll'
Write-Host '    PS2VI\Arcade, Start-Arcade.cmd, Start-Arcade.vbs, TV-App.txt, Arcade-Key.txt'
Write-Host ("  Arcade data:  {0}" -f $arcadeFull)
if (Test-Path -LiteralPath $arcadeFull -PathType Container) {
    Write-Host '    Emulators, cache, runtime, Backups, Emulator Fixes and other files'
} else {
    Write-Host '    (folder not found; only the game folder is cleaned)'
}
Write-Host ''
Write-Host 'Keep these files:' -ForegroundColor Green
Write-Host '    ROMS folder and all games in it'
Write-Host '    Covers folder and all cover art in it'
Write-Host '    Emulator settings and controller/keyboard files (*.ini, *.cfg, *.toml, *.xcc) in Emulators\'
Write-Host '    Dolphin settings in %APPDATA%\Dolphin Emulator\Config'

if (-not $Yes) {
    Write-Host ''
    $answer = Read-Answer 'Continue? [Y/N]'
    if ($answer -notmatch '^(y|yes)$') {
        Write-Host 'Uninstall cancelled.'
        return
    }
}

Write-Step 'Removing Jason''s Arcade files'
Clear-GameFolder $gameInfo
Clear-ArcadeDataFolder $arcadeFull

Write-Host ''
Write-Host ("  Removed {0} game files/folders." -f $script:RemovedGameItems)
Write-Host ("  Removed {0} Arcade data files." -f $script:RemovedArcadeFiles)
if ($script:KeptRoms) { Write-Host '  Kept ROMS folder.' -ForegroundColor Green }
if ($script:KeptCovers) { Write-Host '  Kept Covers folder.' -ForegroundColor Green }
if ($script:KeptConfigFiles -gt 0) {
    Write-Host ("  Kept {0} emulator setting/controller files." -f $script:KeptConfigFiles) -ForegroundColor Green
} else {
    Write-Host '  No emulator setting files were in the Arcade data folder.' -ForegroundColor Green
}
Write-Host '  Dolphin settings in %APPDATA%\Dolphin Emulator were not changed.' -ForegroundColor Green

if ($script:Errors.Count -gt 0) {
    Write-Host ''
    Write-Host 'Some files could not be removed:' -ForegroundColor Yellow
    foreach ($e in $script:Errors) { Write-Host ('  ' + $e) -ForegroundColor Yellow }
    Write-Host ''
    Write-Host 'Close any program using those files and run Uninstall again.' -ForegroundColor Yellow
    exit 1
}

Write-Host ''
Write-Host 'Uninstall finished.' -ForegroundColor Green
Write-Host ''
