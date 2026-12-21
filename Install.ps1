#requires -Version 5.1
<#
    Jason's Arcade installer.

    Asks where Vodka, Larp, or another compatibility layer is installed. Builds
    a folder beside it that holds the emulators, ROMS and covers, downloads the
    emulators, sets up portable configs, and copies the TV mod + arcade into the
    game folder.

    Examples:
        Setup.cmd
        powershell -NoProfile -ExecutionPolicy Bypass -File .\Install.ps1 -GameFolder "D:\Vodka" -Yes
        powershell -NoProfile -ExecutionPolicy Bypass -File .\Install.ps1 -GameFolder "D:\Larp" -ArcadeFolder "D:\Jasons Arcade" -Yes
        powershell -NoProfile -ExecutionPolicy Bypass -File .\Install.ps1 -GameFolder "D:\OtherLayer" -GameType Other -GameExe "game.exe" -Yes
#>
[CmdletBinding()]
param(
    [string]$GameFolder,
    [ValidateSet('', 'Vodka', 'Larp', 'Other')]
    [string]$GameType = '',
    [string]$GameExe = '',
    [string]$ArcadeFolder,
    [string[]]$Emulators = @('PS2', 'Xbox', 'N64', 'GC'),
    [switch]$Yes,
    [switch]$ForceEmulators,
    [switch]$ForcePython,
    [switch]$SkipMods,
    [switch]$KeyboardMouse,
    [string]$ArcadeKey = 'F7'
)

trap {
    Write-Host ''
    Write-Host ('Setup could not finish: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
}

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
} catch { }

$script:Here = $PSScriptRoot
if (-not $script:Here) { $script:Here = Split-Path -Parent $MyInvocation.MyCommand.Path }
$script:Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$script:Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$script:Unicode = [System.Text.Encoding]::Unicode
$script:BackupRoot = $null
$script:ArcadeRoot = $null
$script:CacheDir = $null
$script:Sources = $null
$script:DolphinControllerGuide = 'https://dolphin-emu.org/docs/guides/configuring-controllers/?nocr=true#Emulated_Wii_Remote'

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

function Write-Divider([int]$Before = 1, [int]$After = 1) {
    $width = 79
    try {
        $consoleWidth = $Host.UI.RawUI.WindowSize.Width
        if ($consoleWidth -gt 10) { $width = $consoleWidth - 1 }
    } catch { }
    for ($i = 0; $i -lt $Before; $i++) { Write-Host '' }
    Write-Host ('-' * $width) -ForegroundColor White
    for ($i = 0; $i -lt $After; $i++) { Write-Host '' }
}

function Ensure-Dir([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Container)) {
        New-Item -ItemType Directory -Path $Path -Force | Out-Null
    }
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

function Test-WritableDir([string]$Path) {
    try {
        $probe = Join-Path $Path ('.jasons-arcade-write-test-' + [guid]::NewGuid().ToString('N') + '.tmp')
        [IO.File]::WriteAllText($probe, 'test')
        Remove-Item -LiteralPath $probe -Force
        return $true
    } catch {
        return $false
    }
}

function Find-ExistingParentDir([string]$Path) {
    $parent = Split-Path -Parent $Path
    while ($parent -and -not (Test-Path -LiteralPath $parent -PathType Container)) {
        if (Test-Path -LiteralPath $parent -PathType Leaf) { return '' }
        $parent = Split-Path -Parent $parent
    }
    return $parent
}

function Test-WritableDirectoryPath([string]$Path) {
    if (Test-Path -LiteralPath $Path -PathType Leaf) { return $false }
    if (Test-Path -LiteralPath $Path -PathType Container) { return (Test-WritableDir $Path) }
    $parent = Find-ExistingParentDir $Path
    if (-not $parent) { return $false }
    return (Test-WritableDir $parent)
}

function Test-WritableFilePath([string]$Path) {
    if (Test-Path -LiteralPath $Path -PathType Container) { return $false }
    if (Test-Path -LiteralPath $Path -PathType Leaf) {
        try {
            $fs = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Write, [IO.FileShare]::None)
            $fs.Close()
            return $true
        } catch {
            return $false
        }
    }
    $parent = Find-ExistingParentDir $Path
    if (-not $parent) { return $false }
    return (Test-WritableDir $parent)
}

function Get-DefaultArcadeFolder([string]$GameRoot) {
    $root = Get-NormalizedPath $GameRoot
    $parent = Split-Path -Parent $root
    if ([string]::IsNullOrWhiteSpace($parent)) { return (Join-Path $root 'Jasons Arcade') }
    $names = @('Jasons Arcade', 'Jasons Arcade Data', 'Jasons Arcade Data 2', 'Jasons Arcade Data 3')
    foreach ($name in $names) {
        $candidate = Get-NormalizedPath (Join-Path $parent $name)
        if ((Test-PathInside $candidate $root) -or (Test-PathInside $root $candidate)) { continue }
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { continue }
        return $candidate
    }
    return Get-NormalizedPath (Join-Path $parent ('Jasons Arcade Data ' + [guid]::NewGuid().ToString('N').Substring(0, 8)))
}

function Read-FileText([string]$Path) {
    return [IO.File]::ReadAllText($Path)
}

function Write-Text([string]$Path, [string]$Text, $Encoding = $null) {
    if ($null -eq $Encoding) { $Encoding = $script:Utf8NoBom }
    Ensure-Dir (Split-Path -Parent $Path)
    [IO.File]::WriteAllText($Path, $Text, $Encoding)
}

function Backup-File([string]$Path, [string]$RelPath) {
    if (-not $script:BackupRoot) {
        $script:BackupRoot = Join-Path (Join-Path $script:ArcadeRoot 'Backups') $script:Stamp
    }
    $dest = Join-Path $script:BackupRoot $RelPath
    Ensure-Dir (Split-Path -Parent $dest)
    Copy-Item -LiteralPath $Path -Destination $dest -Force
    Write-Host ('  Backed up existing {0}' -f $RelPath)
}

function Copy-WithBackup([string]$SourcePath, [string]$DestPath, [string]$RelPath) {
    Ensure-Dir (Split-Path -Parent $DestPath)
    if (Test-Path -LiteralPath $DestPath -PathType Leaf) {
        $same = ((Get-FileHash -LiteralPath $SourcePath -Algorithm SHA256).Hash -eq
                 (Get-FileHash -LiteralPath $DestPath -Algorithm SHA256).Hash)
        if ($same) { return $false }
        Backup-File $DestPath $RelPath
    }
    Copy-Item -LiteralPath $SourcePath -Destination $DestPath -Force
    return $true
}

function Write-WithBackup([string]$Path, [string]$Text, [string]$RelPath, $Encoding = $null) {
    if ($null -eq $Encoding) { $Encoding = $script:Utf8NoBom }
    if (Test-Path -LiteralPath $Path -PathType Leaf) {
        $old = [IO.File]::ReadAllText($Path)
        if ($old -ceq $Text) { return $false }
        Backup-File $Path $RelPath
    }
    Write-Text $Path $Text $Encoding
    return $true
}

function Select-FolderDialog([string]$Description, [string]$StartPath) {
    try {
        Add-Type -AssemblyName System.Windows.Forms | Out-Null
        $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
        $dlg.Description = $Description
        $dlg.ShowNewFolderButton = $true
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

function Get-Sha256([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Get-DownloadedFile([string]$Url, [string]$FileName, [string]$Sha256, [string]$Label) {
    Ensure-Dir $script:CacheDir
    $target = Join-Path $script:CacheDir $FileName
    $wanted = $Sha256.ToLowerInvariant()
    if (Test-Path -LiteralPath $target -PathType Leaf) {
        if ((Get-Sha256 $target) -eq $wanted) {
            Write-Host ('  Using cached {0}' -f $FileName)
            return $target
        }
        Write-Host ('  Cached {0} has a different hash; downloading it again.' -f $FileName) -ForegroundColor Yellow
        Remove-Item -LiteralPath $target -Force
    }
    $part = $target + '.part'
    if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part -Force }
    Write-Host ('  Downloading {0} ({1})...' -f $Label, $FileName)
    try {
        Invoke-WebRequest -Uri $Url -OutFile $part -UseBasicParsing -Headers @{ 'User-Agent' = 'Jasons-Arcade/1.0' }
    } catch {
        if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part -Force }
        Fail ('Download failed for {0}: {1}' -f $Url, $_.Exception.Message)
    }
    $actual = Get-Sha256 $part
    if ($actual -ne $wanted) {
        if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part -Force }
        Fail ('Hash mismatch for {0}. Expected {1}, got {2}.' -f $FileName, $wanted, $actual)
    }
    Move-Item -LiteralPath $part -Destination $target -Force
    return $target
}

function Expand-AppArchive([string]$ArchivePath, [string]$StageDir, [string]$Label) {
    if (Test-Path -LiteralPath $StageDir) { Remove-Item -LiteralPath $StageDir -Recurse -Force }
    Ensure-Dir $StageDir
    $ext = [IO.Path]::GetExtension($ArchivePath).ToLowerInvariant()
    if ($ext -eq '.zip') {
        Expand-Archive -LiteralPath $ArchivePath -DestinationPath $StageDir -Force
    } elseif ($ext -eq '.7z') {
        $tar = Join-Path $env:SystemRoot 'System32\tar.exe'
        if (-not (Test-Path -LiteralPath $tar)) {
            $tarCmd = Get-Command tar.exe -ErrorAction SilentlyContinue
            if ($tarCmd -and $tarCmd.Source) { $tar = $tarCmd.Source }
            else { Fail 'Windows tar.exe was not found. Windows 10 1803 or newer is needed to unpack 7z files.' }
        }
        $prev = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try {
            & $tar -xf $ArchivePath -C $StageDir *> $null
            $code = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $prev
        }
        if ($code -ne 0) { Fail ('Could not unpack {0}.' -f $Label) }
    } else {
        Fail ('Unknown archive type: {0}' -f $ArchivePath)
    }
    $first = Get-ChildItem -LiteralPath $StageDir -Force -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $first) { Fail ('The {0} archive is empty.' -f $Label) }
}

function Install-EmulatorPackage([string]$Key, [string]$DestDir) {
    $info = $script:Sources.emulators.$Key
    if (-not $info) { Fail ('sources.json has no entry for {0}.' -f $Key) }
    $exeName = [string]$info.exe
    if ([string]::IsNullOrWhiteSpace([string]$info.url) -or [string]::IsNullOrWhiteSpace([string]$info.sha256)) { Fail ('sources.json entry for {0} is missing url or sha256.' -f $Key) }
    $versionFile = Join-Path $DestDir '.jasons-arcade-version'
    $exePath = Join-Path $DestDir $exeName
    $marker = ''
    if (Test-Path -LiteralPath $versionFile -PathType Leaf) { $marker = (Read-FileText $versionFile).Trim() }
    if (-not $ForceEmulators -and (Test-Path -LiteralPath $exePath -PathType Leaf) -and ($marker -eq [string]$info.version)) {
        Write-Host ('  {0} {1} is already installed.' -f $info.name, $info.version)
        return
    }
    $archive = Get-DownloadedFile ([string]$info.url) ([string]$info.file) ([string]$info.sha256) ([string]$info.name)
    $stage = Join-Path $script:CacheDir ('stage-' + $Key)
    Write-Host ('  Unpacking {0} {1}...' -f $info.name, $info.version)
    Expand-AppArchive $archive $stage ([string]$info.name)
    $sourceRoot = $stage
    if (-not (Test-Path -LiteralPath (Join-Path $stage $exeName) -PathType Leaf)) {
        $wrapped = @(Get-ChildItem -LiteralPath $stage -Directory -ErrorAction SilentlyContinue | Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName $exeName) -PathType Leaf })
        if ($wrapped.Count -eq 1) { $sourceRoot = $wrapped[0].FullName }
    }
    Ensure-Dir $DestDir
    $keepConfigExt = @('.ini', '.cfg', '.toml', '.xcc')
    foreach ($dir in @(Get-ChildItem -LiteralPath $sourceRoot -Recurse -Directory -Force -ErrorAction SilentlyContinue)) {
        $relDir = $dir.FullName.Substring($sourceRoot.Length).TrimStart('\')
        Ensure-Dir (Join-Path $DestDir $relDir)
    }
    foreach ($file in @(Get-ChildItem -LiteralPath $sourceRoot -Recurse -File -Force -ErrorAction SilentlyContinue)) {
        $relFile = $file.FullName.Substring($sourceRoot.Length).TrimStart('\')
        $destFile = Join-Path $DestDir $relFile
        # Keep existing emulator settings and controller/keyboard files.
        if (($keepConfigExt -contains $file.Extension.ToLowerInvariant()) -and (Test-Path -LiteralPath $destFile -PathType Leaf)) { continue }
        Copy-Item -LiteralPath $file.FullName -Destination $destFile -Force
    }
    Remove-Item -LiteralPath $stage -Recurse -Force
    if (-not (Test-Path -LiteralPath $exePath -PathType Leaf)) {
        Fail ('{0} did not contain {1}.' -f $info.name, $exeName)
    }
    Write-Text $versionFile ([string]$info.version) $script:Utf8NoBom
    Write-Host ('  Installed {0} {1}.' -f $info.name, $info.version)
}

function Get-EmulatorPatchInfo([string]$Key) {
    if ($script:Sources -and ($script:Sources.PSObject.Properties.Name -contains 'emulatorpatches')) {
        $patches = $script:Sources.emulatorpatches
        if ($patches -and ($patches.PSObject.Properties.Name -contains $Key)) { return $patches.$Key }
    }
    return $null
}

function Get-EmulatorPatchFileName([string]$Key) {
    $info = Get-EmulatorPatchInfo $Key
    if ($info -and -not [string]::IsNullOrWhiteSpace([string]$info.file)) { return [string]$info.file }
    switch ($Key) {
        'ps2' { return 'Jasons-Arcade-Patch-PS2TV.zip' }
        'gc' { return 'Jasons-Arcade-Patch-Dolphin.zip' }
        'xbox' { return 'Jasons-Arcade-Patch-Xemu.zip' }
        'n64' { return 'Jasons-Arcade-Patch-Project64.zip' }
    }
    return ('Jasons-Arcade-Patch-' + $Key + '.zip')
}

function Find-EmulatorPatchArchive([string]$Key) {
    $fileName = Get-EmulatorPatchFileName $Key
    $candidates = @(
        (Join-Path $script:Here $fileName),
        (Join-Path (Split-Path -Parent $script:Here) $fileName),
        (Join-Path (Get-Location).Path $fileName)
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) { return $candidate }
    }
    return $null
}

function Test-EmulatorPatchAvailable([string]$Key) {
    if (Find-EmulatorPatchArchive $Key) { return $true }
    $info = Get-EmulatorPatchInfo $Key
    return [bool]($info -and -not [string]::IsNullOrWhiteSpace([string]$info.url) -and -not [string]::IsNullOrWhiteSpace([string]$info.sha256))
}

function Install-EmulatorPatches {
    param(
        [hashtable]$Installed,
        [string]$Ps2TvDir,
        [string]$DolphinDir,
        [string]$XemuDir,
        [string]$Project64Dir,
        [string]$ArcadeRoot
    )
    $patches = @(
        @{ Key = 'ps2'; InstalledKey = 'PS2'; Label = 'PS2TV'; DestDir = $Ps2TvDir; Check = 'pcsx2-qt.exe'; Message = 'PS2TV build applied (in-TV shared-memory output).' },
        @{ Key = 'gc'; InstalledKey = 'GC'; Label = 'Dolphin'; DestDir = $DolphinDir; Check = 'Dolphin.exe'; Message = 'Dolphin TV build applied (in-TV shared-memory output).' },
        @{ Key = 'xbox'; InstalledKey = 'Xbox'; Label = 'Xemu'; DestDir = $XemuDir; Check = 'xemu.exe'; Message = 'Xemu TV build applied (in-TV shared-memory output and snapshot fixes).' },
        @{ Key = 'n64'; InstalledKey = 'N64'; Label = 'Project64'; DestDir = $Project64Dir; Check = 'Plugin\GFX\GLideN64\GLideN64.dll'; Message = 'Project64 GLideN64 TV plugin applied (in-TV shared-memory output).' }
    )
    $fixesDir = Join-Path $ArcadeRoot 'Emulator Fixes'
    $patchDstDir = Join-Path $fixesDir 'Patches'
    $applied = 0
    $copiedPatches = 0
    foreach ($patch in $patches) {
        if (-not $Installed.ContainsKey($patch.InstalledKey)) { continue }
        $info = Get-EmulatorPatchInfo $patch.Key
        $fileName = Get-EmulatorPatchFileName $patch.Key
        $label = if ($info -and $info.name) { [string]$info.name } else { $patch.Label + ' patch' }
        $archive = Find-EmulatorPatchArchive $patch.Key
        if (-not $archive) {
            if ($info -and -not [string]::IsNullOrWhiteSpace([string]$info.url) -and -not [string]::IsNullOrWhiteSpace([string]$info.sha256)) {
                $archive = Get-DownloadedFile ([string]$info.url) $fileName ([string]$info.sha256) $label
            } else {
                Fail ('The {0} zip was not found. Put {1} beside Install.ps1, or set its url and sha256 in sources.json.' -f $patch.Label, $fileName)
            }
        } elseif ($info -and -not [string]::IsNullOrWhiteSpace([string]$info.sha256)) {
            $got = Get-Sha256 $archive
            $want = ([string]$info.sha256).ToLowerInvariant()
            if ($got -ne $want) { Fail ('Hash mismatch for {0}. Expected {1}, got {2}.' -f $fileName, $want, $got) }
        }
        Write-Host ('  Applying the {0} patch from {1}...' -f $patch.Label, $fileName)
        $stage = Join-Path $script:CacheDir ('stage-patch-' + $patch.Key)
        Expand-AppArchive $archive $stage $label
        try {
            $checkRel = $patch.Check -replace '/', '\'
            if (-not (Test-Path -LiteralPath (Join-Path $stage $checkRel) -PathType Leaf)) { Fail ('The {0} zip is missing {1}.' -f $patch.Label, $patch.Check) }
            Ensure-Dir $patch.DestDir
            $destLeaf = Split-Path -Leaf $patch.DestDir
            $copied = 0
            foreach ($file in @(Get-ChildItem -LiteralPath $stage -Recurse -File -ErrorAction SilentlyContinue)) {
                $rel = $file.FullName.Substring($stage.Length).TrimStart('\')
                $top = ($rel -split '\\')[0]
                if ($top -in @('README.txt', 'SHA256SUMS.txt', 'Patches')) { continue }
                $patchDestFile = Join-Path $patch.DestDir $rel
                if ((@('.ini', '.cfg', '.toml', '.xcc') -contains $file.Extension.ToLowerInvariant()) -and (Test-Path -LiteralPath $patchDestFile -PathType Leaf)) { continue }
                Copy-WithBackup $file.FullName $patchDestFile ('Emulators\' + $destLeaf + '\' + $rel) | Out-Null
                $copied++
            }
            if ($copied -eq 0) { Fail ('The {0} zip had no files to apply.' -f $patch.Label) }
            $srcPatchDir = Join-Path $stage 'Patches'
            if (Test-Path -LiteralPath $srcPatchDir -PathType Container) {
                Ensure-Dir $patchDstDir
                foreach ($file in @(Get-ChildItem -LiteralPath $srcPatchDir -File -ErrorAction SilentlyContinue)) {
                    Copy-WithBackup $file.FullName (Join-Path $patchDstDir $file.Name) ('Emulator Fixes\Patches\' + $file.Name) | Out-Null
                    $copiedPatches++
                }
            }
            foreach ($name in @('README.txt', 'SHA256SUMS.txt')) {
                $src = Join-Path $stage $name
                if (Test-Path -LiteralPath $src -PathType Leaf) {
                    Copy-WithBackup $src (Join-Path $fixesDir ($patch.Label + '-' + $name)) ('Emulator Fixes\' + $patch.Label + '-' + $name) | Out-Null
                }
            }
            Write-Host ('  ' + $patch.Message)
            $applied++
        } finally {
            if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue }
        }
    }
    if ($applied -eq 0) {
        Write-Host '  No emulator patches were needed.'
    } elseif ($copiedPatches -gt 0) {
        Write-Host ('  {0} emulator source patch(es) copied to {1}' -f $copiedPatches, $patchDstDir)
    }
}

function Install-YoutubeTools([string]$ArcadeDestDir) {
    if (-not $script:Sources -or -not ($script:Sources.PSObject.Properties.Name -contains 'youtubetools')) { return }
    $tools = $script:Sources.youtubetools
    if (-not $tools) { return }
    $binDir = Join-Path $ArcadeDestDir 'bin'
    Ensure-Dir $binDir

    $yt = $tools.ytdlp
    if ($yt -and -not [string]::IsNullOrWhiteSpace([string]$yt.url) -and -not [string]::IsNullOrWhiteSpace([string]$yt.sha256)) {
        $target = Join-Path $binDir 'yt-dlp.exe'
        $marker = Join-Path $binDir '.yt-dlp-version'
        $have = ''
        if (Test-Path -LiteralPath $marker -PathType Leaf) { $have = (Read-FileText $marker).Trim() }
        if ((Test-Path -LiteralPath $target -PathType Leaf) -and ($have -eq [string]$yt.version)) {
            Write-Host ('  yt-dlp {0} is already installed.' -f $yt.version)
        } else {
            $archive = Get-DownloadedFile ([string]$yt.url) ([string]$yt.file) ([string]$yt.sha256) ([string]$yt.name)
            Copy-Item -LiteralPath $archive -Destination $target -Force
            Write-Text $marker ([string]$yt.version) $script:Utf8NoBom
            Write-Host ('  Installed yt-dlp {0}.' -f $yt.version)
        }
    }

    $ff = $tools.ffmpeg
    if ($ff -and -not [string]::IsNullOrWhiteSpace([string]$ff.url) -and -not [string]::IsNullOrWhiteSpace([string]$ff.sha256)) {
        $target = Join-Path $binDir 'ffmpeg.exe'
        $marker = Join-Path $binDir '.ffmpeg-version'
        $have = ''
        if (Test-Path -LiteralPath $marker -PathType Leaf) { $have = (Read-FileText $marker).Trim() }
        if ((Test-Path -LiteralPath $target -PathType Leaf) -and ($have -eq [string]$ff.version)) {
            Write-Host ('  FFmpeg {0} is already installed.' -f $ff.version)
        } else {
            $archive = Get-DownloadedFile ([string]$ff.url) ([string]$ff.file) ([string]$ff.sha256) ([string]$ff.name)
            $stage = Join-Path $script:CacheDir 'stage-youtubetools'
            Expand-AppArchive $archive $stage ([string]$ff.name)
            try {
                $entry = ''
                if ($ff.entry) { $entry = ([string]$ff.entry) -replace '/', '\' }
                $src = Join-Path $stage $entry
                if (-not (Test-Path -LiteralPath $src -PathType Leaf)) {
                    $found = @(Get-ChildItem -LiteralPath $stage -Recurse -File -Filter 'ffmpeg-win*.exe' -ErrorAction SilentlyContinue | Select-Object -First 1)
                    if ($found.Count -eq 0) { $found = @(Get-ChildItem -LiteralPath $stage -Recurse -File -Filter 'ffmpeg*.exe' -ErrorAction SilentlyContinue | Select-Object -First 1) }
                    if ($found.Count -gt 0) { $src = $found[0].FullName } else { Fail 'The FFmpeg archive did not contain ffmpeg.exe.' }
                }
                Copy-Item -LiteralPath $src -Destination $target -Force
            } finally {
                if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue }
            }
            Write-Text $marker ([string]$ff.version) $script:Utf8NoBom
            Write-Host ('  Installed FFmpeg {0}.' -f $ff.version)
        }
    }
}

function Invoke-Logged([string]$Exe, [object[]]$Arguments, [string]$LogName) {
    Ensure-Dir $script:CacheDir
    $log = Join-Path $script:CacheDir $LogName
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $code = 1
    try {
        & $Exe @Arguments *> $log
        if ($null -ne $LASTEXITCODE) { $code = $LASTEXITCODE }
    } finally {
        $ErrorActionPreference = $prev
    }
    if (Test-Path -LiteralPath $log) {
        Get-Content -LiteralPath $log -ErrorAction SilentlyContinue | ForEach-Object { Write-Host ('  ' + $_) }
    }
    return $code
}

function Test-PythonRuntime([string]$Exe) {
    if ([string]::IsNullOrWhiteSpace($Exe)) { return $false }
    $Exe = $Exe.Trim().Trim('"')
    if (-not (Test-Path -LiteralPath $Exe -PathType Leaf)) { return $false }
    try {
        $prev = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try {
            & $Exe -c 'import numpy, PIL, cv2, windows_capture' *> $null
            $code = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = $prev
        }
        return ($code -eq 0)
    } catch {
        return $false
    }
}

function Find-SystemPython {
    $candidates = New-Object System.Collections.Generic.List[string]
    if ($env:JASONS_ARCADE_PYTHON) { $candidates.Add($env:JASONS_ARCADE_PYTHON) }
    $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source) { $candidates.Add($cmd.Source) }
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($py -and $py.Source) {
        try {
            $prev = $ErrorActionPreference
            $ErrorActionPreference = 'Continue'
            try {
                $exe = & $py.Source -3 -c 'import sys; print(sys.executable)' 2>$null
                $code = $LASTEXITCODE
            } finally {
                $ErrorActionPreference = $prev
            }
            if ($code -eq 0 -and $exe) {
                $first = @($exe)[0]
                if ($first) { $candidates.Add(([string]$first).Trim()) }
            }
        } catch { }
    }
    $patterns = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python3*\python.exe'),
        (Join-Path $env:ProgramFiles 'Python3*\python.exe'),
        (Join-Path $env:SystemDrive 'Python3*\python.exe')
    )
    foreach ($pat in $patterns) {
        foreach ($f in @(Get-ChildItem -Path $pat -File -ErrorAction SilentlyContinue)) {
            $candidates.Add($f.FullName)
        }
    }
    foreach ($candidate in $candidates) {
        if (-not $candidate) { continue }
        $c = $candidate.Trim().Trim('"')
        if ((Test-Path -LiteralPath $c -PathType Leaf) -and (Test-PythonRuntime $c)) { return $c }
    }
    return $null
}

function Install-BundledPython {
    $pyInfo = $script:Sources.python
    if (-not $pyInfo) { Fail 'sources.json has no Python entry.' }
    $runtimePython = Join-Path (Join-Path $script:ArcadeRoot 'runtime') 'python'
    $pyExe = Join-Path $runtimePython 'python.exe'
    if ($ForcePython -and (Test-Path -LiteralPath $runtimePython)) {
        Write-Host '  Removing the old bundled Python runtime...'
        Remove-Item -LiteralPath $runtimePython -Recurse -Force
    }
    if (-not (Test-Path -LiteralPath $pyExe -PathType Leaf)) {
        $zip = Get-DownloadedFile ([string]$pyInfo.url) ([string]$pyInfo.file) ([string]$pyInfo.sha256) 'Python runtime'
        Write-Host ('  Unpacking Python {0}...' -f $pyInfo.version)
        if (Test-Path -LiteralPath $runtimePython) { Remove-Item -LiteralPath $runtimePython -Recurse -Force }
        Ensure-Dir $runtimePython
        Expand-Archive -LiteralPath $zip -DestinationPath $runtimePython -Force
    }
    $pth = Get-ChildItem -LiteralPath $runtimePython -Filter 'python*._pth' -File -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $pth) { Fail 'The Python runtime is missing its ._pth file.' }
    $pthText = Read-FileText $pth.FullName
    $pthText = $pthText -replace '(?m)^#\s*import site\s*$', 'import site'
    if ($pthText -notmatch '(?m)^import site\s*$') { $pthText = $pthText.TrimEnd() + "`r`nimport site`r`n" }
    if ($pthText -notmatch '(?m)^Lib\\site-packages\s*$') { $pthText = $pthText.TrimEnd() + "`r`nLib\site-packages`r`n" }
    Write-Text $pth.FullName ($pthText.TrimEnd() + "`r`n") $script:Utf8NoBom

    if (-not (Test-PythonRuntime $pyExe)) {
        $getPip = Join-Path $script:CacheDir 'get-pip.py'
        if (-not (Test-Path -LiteralPath $getPip -PathType Leaf)) {
            Ensure-Dir $script:CacheDir
            Write-Host '  Downloading pip installer...'
            try {
                Invoke-WebRequest -Uri ([string]$pyInfo.get_pip_url) -OutFile $getPip -UseBasicParsing -Headers @{ 'User-Agent' = 'Jasons-Arcade/1.0' }
            } catch {
                Fail ('Could not download get-pip.py: {0}' -f $_.Exception.Message)
            }
        }
        Write-Host '  Installing pip...'
        $code = Invoke-Logged $pyExe @($getPip, '--no-warn-script-location', '--disable-pip-version-check') 'python-pip.log'
        if ($code -ne 0) { Fail 'pip setup failed for the bundled Python runtime.' }

        $requirements = Join-Path $script:Here 'requirements.txt'
        Write-Host '  Installing arcade Python packages (this can take a minute)...'
        $code = Invoke-Logged $pyExe @('-m', 'pip', 'install', '--no-warn-script-location', '--disable-pip-version-check', '--only-binary=:all:', '-r', $requirements) 'python-packages.log'
        if ($code -ne 0) {
            Write-Host '  Retrying the package install...' -ForegroundColor Yellow
            $code = Invoke-Logged $pyExe @('-m', 'pip', 'install', '--no-warn-script-location', '--disable-pip-version-check', '-r', $requirements) 'python-packages.log'
            if ($code -ne 0) { Fail 'Installing the Python packages failed. See the output above.' }
        }
    }
    if (-not (Test-PythonRuntime $pyExe)) {
        Fail 'The bundled Python runtime was installed, but the arcade packages did not import.'
    }
    return $pyExe
}

function Render-ConfigTemplate([string]$TemplateName, [hashtable]$Tokens) {
    $path = Join-Path (Join-Path $script:Here 'config') $TemplateName
    $text = [IO.File]::ReadAllText($path)
    foreach ($key in $Tokens.Keys) {
        $text = $text.Replace([string]$key, [string]$Tokens[$key])
    }
    return $text
}

function Set-IniValue([string]$Text, [string]$SectionName, [string]$KeyPattern, [string]$NewLine, [switch]$Single) {
    $lines = New-Object System.Collections.Generic.List[string]
    foreach ($line in ($Text -split "`r?`n")) { $lines.Add($line) }
    $inSection = $false
    $sectionIndex = -1
    $lastContent = -1
    $matchIndexes = New-Object System.Collections.Generic.List[int]
    for ($i = 0; $i -lt $lines.Count; $i++) {
        $trim = $lines[$i].Trim()
        if ($trim.StartsWith('[') -and $trim.EndsWith(']')) {
            if ($inSection) { break }
            if ($trim -ieq ('[' + $SectionName + ']')) {
                $inSection = $true
                $sectionIndex = $i
                $lastContent = $i
            }
            continue
        }
        if ($inSection) {
            if ($trim.Length -gt 0) { $lastContent = $i }
            if ($lines[$i] -match ('^\s*' + $KeyPattern + '\s*=')) { $matchIndexes.Add($i) }
        }
    }
    if ($matchIndexes.Count -gt 0) {
        $lines[$matchIndexes[0]] = $NewLine
        if ($Single -and $matchIndexes.Count -gt 1) {
            for ($j = $matchIndexes.Count - 1; $j -ge 1; $j--) { $lines.RemoveAt($matchIndexes[$j]) }
        }
        return ($lines -join "`r`n")
    }
    if ($sectionIndex -ge 0) {
        $insertAt = $lastContent + 1
        if ($insertAt -gt $lines.Count) { $insertAt = $lines.Count }
        $lines.Insert($insertAt, $NewLine)
    } else {
        if ($lines.Count -gt 0 -and $lines[$lines.Count - 1].Trim().Length -ne 0) { $lines.Add('') }
        $lines.Add('[' + $SectionName + ']')
        $lines.Add($NewLine)
    }
    return ($lines -join "`r`n")
}

function Set-TomlValue([string]$Text, [string]$Key, [string]$Value) {
    $line = $Key + ' = ' + $Value
    $pattern = '(?m)^[ \t]*' + [regex]::Escape($Key) + '[ \t]*=[^\r\n]*'
    if ([regex]::IsMatch($Text, $pattern)) {
        $evaluator = [System.Text.RegularExpressions.MatchEvaluator]{ param($m) $line }
        return [regex]::Replace($Text, $pattern, $evaluator)
    }
    return $Text.TrimEnd() + "`r`n" + $line + "`r`n"
}

function ConvertTo-TomlString([string]$Value) {
    return '"' + $Value.Replace('\', '\\').Replace('"', '\"') + '"'
}

function Set-TomlSectionValue([string]$Text, [string]$Section, [string]$Key, [string]$Value) {
    $line = $Key + ' = ' + $Value
    $lines = New-Object System.Collections.Generic.List[string]
    foreach ($l in ($Text -split "`r?`n")) { $lines.Add($l) }
    $start = -1
    $end = $lines.Count
    for ($i = 0; $i -lt $lines.Count; $i++) {
        $trim = $lines[$i].Trim()
        if ($trim.StartsWith('[') -and $trim.EndsWith(']')) {
            if ($start -ge 0) { $end = $i; break }
            if ($trim -ieq ('[' + $Section + ']')) { $start = $i }
        }
    }
    if ($start -lt 0) {
        while ($lines.Count -gt 0 -and $lines[$lines.Count - 1].Trim().Length -eq 0) { $lines.RemoveAt($lines.Count - 1) }
        if ($lines.Count -gt 0) { $lines.Add('') }
        $lines.Add('[' + $Section + ']')
        $start = $lines.Count - 1
        $end = $lines.Count
    }
    $found = $false
    for ($i = $start + 1; $i -lt $end; $i++) {
        if ($lines[$i] -match ('^\s*' + [regex]::Escape($Key) + '\s*=')) {
            if (-not $found) { $lines[$i] = $line; $found = $true }
        }
    }
    if (-not $found) {
        $insert = $end
        while ($insert -gt $start + 1 -and $lines[$insert - 1].Trim().Length -eq 0) { $insert-- }
        $lines.Insert($insert, $line)
    }
    return ($lines -join "`r`n")
}

function Get-Ps2BiosFile([string]$BiosDir) {
    if (-not (Test-Path -LiteralPath $BiosDir -PathType Container)) { return $null }
    $bins = @(Get-ChildItem -LiteralPath $BiosDir -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -ieq '.bin' })
    $exact = @($bins | Where-Object { $_.Length -eq 4194304 })
    if ($exact.Count -eq 0) { return $null }
    $named = @($exact | Where-Object { $_.Name -match '(?i)scph|bios' } | Sort-Object Name)
    if ($named.Count -gt 0) { return $named[0] }
    return $exact[0]
}

function Get-Pcsx2KeyboardBindings {
    return [ordered]@{
        'Up' = @('Keyboard/Up')
        'Down' = @('Keyboard/Down')
        'Left' = @('Keyboard/Left')
        'Right' = @('Keyboard/Right')
        'Triangle' = @('Keyboard/I')
        'Circle' = @('Keyboard/L')
        'Cross' = @('Keyboard/K')
        'Square' = @('Keyboard/J')
        'Select' = @('Keyboard/Backspace')
        'Start' = @('Keyboard/Return')
        'L1' = @('Keyboard/Q')
        'L2' = @('Keyboard/1')
        'R1' = @('Keyboard/E', 'Pointer-0/LeftButton')
        'R2' = @('Keyboard/3', 'Pointer-0/RightButton')
        'L3' = @('Keyboard/2')
        'R3' = @('Keyboard/4')
        'LUp' = @('Keyboard/W')
        'LDown' = @('Keyboard/S')
        'LLeft' = @('Keyboard/A')
        'LRight' = @('Keyboard/D')
        'RUp' = @('Keyboard/T', 'Pointer-0/Y-')
        'RDown' = @('Keyboard/G', 'Pointer-0/Y+')
        'RLeft' = @('Keyboard/F', 'Pointer-0/X-')
        'RRight' = @('Keyboard/H', 'Pointer-0/X+')
    }
}

function Add-Pcsx2KeyboardBindings([string]$Text, [bool]$Enabled = $true) {
    $bindings = Get-Pcsx2KeyboardBindings
    $names = ($bindings.Keys | ForEach-Object { [regex]::Escape($_) }) -join '|'
    $existingPattern = '^\s*(' + $names + ')\s*=\s*(Keyboard/|Pointer-)'
    # Keyboard mode: keep the user's keyboard/mouse bindings when they are already there.
    if ($Enabled -and ($Text -match ('(?m)' + $existingPattern))) { return $Text }
    $lines = New-Object System.Collections.Generic.List[string]
    foreach ($l in ($Text -split "`r?`n")) { $lines.Add($l) }
    $start = -1
    $end = $lines.Count
    for ($i = 0; $i -lt $lines.Count; $i++) {
        $trim = $lines[$i].Trim()
        if ($trim.StartsWith('[') -and $trim.EndsWith(']')) {
            if ($start -ge 0) { $end = $i; break }
            if ($trim -ieq '[Pad1]') { $start = $i }
        }
    }
    if ($start -lt 0) {
        while ($lines.Count -gt 0 -and $lines[$lines.Count - 1].Trim().Length -eq 0) { $lines.RemoveAt($lines.Count - 1) }
        $lines.Add('')
        $lines.Add('[Pad1]')
        $lines.Add('Type = DualShock2')
        $start = $lines.Count - 2
        $end = $lines.Count
    }
    for ($i = $end - 1; $i -gt $start; $i--) {
        if ($lines[$i] -match $existingPattern) { $lines.RemoveAt($i) }
    }
    if (-not $Enabled) { return ($lines -join "`r`n") }
    $end = $lines.Count
    for ($i = $start + 1; $i -lt $lines.Count; $i++) {
        $trim = $lines[$i].Trim()
        if ($trim.StartsWith('[') -and $trim.EndsWith(']')) { $end = $i; break }
    }
    $insert = $end
    while ($insert -gt $start + 1 -and $lines[$insert - 1].Trim().Length -eq 0) { $insert-- }
    foreach ($name in $bindings.Keys) {
        foreach ($value in $bindings[$name]) {
            $lines.Insert($insert, ($name + ' = ' + $value))
            $insert++
        }
    }
    return ($lines -join "`r`n")
}

function Set-Pcsx2Config([string]$EmuDir, [string]$RomsDir, [bool]$KeyboardMouse = $false) {
    $iniDir = Join-Path $EmuDir 'inis'
    $biosDir = Join-Path $EmuDir 'bios'
    Ensure-Dir $iniDir
    Ensure-Dir $biosDir
    foreach ($d in @('cache', 'cheats', 'logs', 'memcards', 'patches', 'snapshots', 'sstates', 'textures', 'videos', 'inputprofiles')) {
        Ensure-Dir (Join-Path $EmuDir $d)
    }
    Write-Text (Join-Path $EmuDir 'portable.txt') '' $script:Utf8NoBom
    $iniPath = Join-Path $iniDir 'PCSX2.ini'
    $biosFile = Get-Ps2BiosFile $biosDir
    if (Test-Path -LiteralPath $iniPath -PathType Leaf) {
        $text = [IO.File]::ReadAllText($iniPath)
        $text = Set-IniValue $text 'GameList' 'RecursivePaths' ('RecursivePaths = ' + $RomsDir) -Single
        if (-not $biosFile -and ($text -match '(?m)^\s*BIOS\s*=\s*(.+?)\s*$')) {
            $current = $Matches[1].Trim()
            if ($current -and (Test-Path -LiteralPath (Join-Path $biosDir $current) -PathType Leaf)) {
                $biosFile = Get-Item -LiteralPath (Join-Path $biosDir $current)
            }
        }
    } else {
        $text = Render-ConfigTemplate 'PCSX2.ini.template' @{ '{{ROMS_PS2}}' = $RomsDir }
    }
    if ($biosFile) { $text = Set-IniValue $text 'Filenames' 'BIOS' ('BIOS = ' + $biosFile.Name) }
    $text = Add-Pcsx2KeyboardBindings $text $KeyboardMouse
    Write-WithBackup $iniPath $text 'Emulators\PCSX2\inis\PCSX2.ini' $script:Utf8NoBom | Out-Null
}

function Set-Pcsx2BiosPath([string]$EmuDir, [string]$BiosName) {
    $iniPath = Join-Path (Join-Path $EmuDir 'inis') 'PCSX2.ini'
    if (-not (Test-Path -LiteralPath $iniPath -PathType Leaf)) { return }
    $text = [IO.File]::ReadAllText($iniPath)
    $text = Set-IniValue $text 'Filenames' 'BIOS' ('BIOS = ' + $BiosName)
    Write-WithBackup $iniPath $text 'Emulators\PCSX2\inis\PCSX2.ini' $script:Utf8NoBom | Out-Null
}

function Set-NRageKeyboardControls([string]$Text, [bool]$Enabled = $true) {
    $buttonLines = @(
        'Button=0 0 CD 0 5',
        'Button=0 1 CB 0 5',
        'Button=0 2 D0 0 5',
        'Button=0 3 C8 0 5',
        'Button=0 4 1C 0 5',
        'Button=0 5 39 0 5',
        'Button=0 6 2E 0 5',
        'Button=0 7 2D 0 5',
        'Button=0 8 26 0 5',
        'Button=0 9 24 0 5',
        'Button=0 10 25 0 5',
        'Button=0 11 17 0 5',
        'Button=0 12 12 0 5',
        'Button=0 13 10 0 5',
        'Button=0 14 20 0 5',
        'Button=0 15 1E 0 5',
        'Button=0 16 1F 0 5',
        'Button=0 17 11 0 5'
    )
    # Keyboard mode: keep the user's keyboard bindings when they are already there.
    if ($Enabled -and ($Text -match '(?m)^\s*Button\s*=\s*0\s')) { return $Text }
    $lines = New-Object System.Collections.Generic.List[string]
    foreach ($l in ($Text -split "`r?`n")) { $lines.Add($l) }
    $start = -1
    $end = $lines.Count
    for ($i = 0; $i -lt $lines.Count; $i++) {
        $trim = $lines[$i].Trim()
        if ($trim.StartsWith('[') -and $trim.EndsWith(']')) {
            if ($start -ge 0) { $end = $i; break }
            if ($trim -ieq '[Controls]') { $start = $i }
        }
    }
    if ($start -lt 0) {
        while ($lines.Count -gt 0 -and $lines[$lines.Count - 1].Trim().Length -eq 0) { $lines.RemoveAt($lines.Count - 1) }
        $lines.Add('')
        $lines.Add('[Controls]')
        $lines.Add('# Button format: controlnum buttonID bOffset bAxisID bBtnType')
        $start = $lines.Count - 2
        $end = $lines.Count
    }
    for ($i = $end - 1; $i -gt $start; $i--) {
        if ($lines[$i] -match '^\s*Button\s*=\s*0\s') { $lines.RemoveAt($i) }
    }
    if (-not $Enabled) { return ($lines -join "`r`n") }
    $end = $lines.Count
    for ($i = $start + 1; $i -lt $lines.Count; $i++) {
        $trim = $lines[$i].Trim()
        if ($trim.StartsWith('[') -and $trim.EndsWith(']')) { $end = $i; break }
    }
    $insert = $end
    while ($insert -gt $start + 1 -and $lines[$insert - 1].Trim().Length -eq 0) { $insert-- }
    foreach ($line in $buttonLines) {
        $lines.Insert($insert, $line)
        $insert++
    }
    return ($lines -join "`r`n")
}

function Set-Project64Config([string]$EmuDir, [string]$RomsDir, [bool]$KeyboardMouse = $false) {
    $configDir = Join-Path $EmuDir 'Config'
    Ensure-Dir $configDir
    Ensure-Dir (Join-Path $EmuDir 'Save\MemPaks')
    $memPak = Join-Path $EmuDir 'Save\MemPaks\Mempak1.mpk'

    $cfgPath = Join-Path $configDir 'Project64.cfg'
    if (Test-Path -LiteralPath $cfgPath -PathType Leaf) {
        $text = [IO.File]::ReadAllText($cfgPath)
        $text = Set-IniValue $text 'Game Directory' 'Directory' ('Directory=' + $RomsDir)
        $text = Set-IniValue $text 'Recent Dir' 'Recent Dir 0' ('Recent Dir 0=' + $RomsDir + '\')
        $text = Set-IniValue $text 'Recent File' 'Recent Rom 0' 'Recent Rom 0='
        Write-WithBackup $cfgPath $text 'Emulators\Project64\Config\Project64.cfg' $script:Utf8NoBom | Out-Null
    } else {
        $text = Render-ConfigTemplate 'Project64.cfg.template' @{ '{{ROMS_N64}}' = $RomsDir }
        Write-WithBackup $cfgPath $text 'Emulators\Project64\Config\Project64.cfg' $script:Utf8NoBom | Out-Null
    }

    $nragePath = Join-Path $configDir 'NRage.ini'
    if (Test-Path -LiteralPath $nragePath -PathType Leaf) {
        $text = [IO.File]::ReadAllText($nragePath)
        $text = Set-IniValue $text 'Controller 1' 'MemPakFile' ('MemPakFile=' + $memPak)
    } else {
        $text = Render-ConfigTemplate 'NRage.ini.template' @{ '{{MEMPAK}}' = $memPak }
    }
    if ($KeyboardMouse) {
        $text = Set-IniValue $text 'Controller 1' 'xInput' 'xInput=0'
    } else {
        $text = Set-IniValue $text 'Controller 1' 'xInput' 'xInput=1'
    }
    $text = Set-NRageKeyboardControls $text $KeyboardMouse
    Write-WithBackup $nragePath $text 'Emulators\Project64\Config\NRage.ini' $script:Utf8NoBom | Out-Null

    $xccSrc = Join-Path (Join-Path $script:Here 'config') 'XInput Controller 1 Config.xcc'
    $xccDst = Join-Path $configDir 'XInput Controller 1 Config.xcc'
    if (-not (Test-Path -LiteralPath $xccDst -PathType Leaf)) {
        Copy-WithBackup $xccSrc $xccDst 'Emulators\Project64\Config\XInput Controller 1 Config.xcc' | Out-Null
    }

    $glideDir = Join-Path $EmuDir 'Plugin\GFX\GLideN64'
    foreach ($d in @('cache', 'hires_texture', 'texture_dump')) { Ensure-Dir (Join-Path $glideDir $d) }
    $glidePath = Join-Path $glideDir 'GLideN64.ini'
    $glideSlash = $glideDir.Replace('\', '/')
    if (Test-Path -LiteralPath $glidePath -PathType Leaf) {
        $text = [IO.File]::ReadAllText($glidePath)
        $text = Set-IniValue $text 'User' ([regex]::Escape('textureFilter\txCachePath')) ('textureFilter\txCachePath=' + $glideSlash + '/cache')
        $text = Set-IniValue $text 'User' ([regex]::Escape('textureFilter\txPath')) ('textureFilter\txPath=' + $glideSlash + '/hires_texture')
        $text = Set-IniValue $text 'User' ([regex]::Escape('textureFilter\txDumpPath')) ('textureFilter\txDumpPath=' + $glideSlash + '/texture_dump')
        Write-WithBackup $glidePath $text 'Emulators\Project64\Plugin\GFX\GLideN64\GLideN64.ini' $script:Utf8NoBom | Out-Null
    } else {
        $text = Render-ConfigTemplate 'GLideN64.ini.template' @{ '{{GLIDE_DIR}}' = $glideSlash }
        Write-WithBackup $glidePath $text 'Emulators\Project64\Plugin\GFX\GLideN64\GLideN64.ini' $script:Utf8NoBom | Out-Null
    }
}

function Set-XemuConfig([string]$EmuDir, [string]$RomsDir, [bool]$KeyboardMouse = $false) {
    $biosDir = Join-Path $EmuDir 'bios'
    $hddDir = Join-Path $EmuDir 'hdd'
    Ensure-Dir $biosDir
    Ensure-Dir $hddDir

    $boot = Join-Path $biosDir 'mcpx_1.0.bin'
    if (-not (Test-Path -LiteralPath $boot -PathType Leaf)) {
        $found = @(Get-ChildItem -LiteralPath $biosDir -File -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'mcpx' } | Select-Object -First 1)
        if ($found.Count -gt 0) { $boot = $found[0].FullName }
    }
    $flash = Join-Path $biosDir 'bios_retail_4627.bin'
    if (-not (Test-Path -LiteralPath $flash -PathType Leaf)) {
        $found = @(Get-ChildItem -LiteralPath $biosDir -File -ErrorAction SilentlyContinue | Where-Object { $_.Name -notmatch 'mcpx' -and $_.Extension -ieq '.bin' } | Select-Object -First 1)
        if ($found.Count -gt 0) { $flash = $found[0].FullName }
    }
    $hdd = Join-Path $hddDir 'xbox_harddisk.qcow2'
    if (-not (Test-Path -LiteralPath $hdd -PathType Leaf)) {
        $found = @(Get-ChildItem -LiteralPath $hddDir -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -ieq '.qcow2' -or $_.Extension -ieq '.img' } | Sort-Object @{Expression={ if ($_.Extension -ieq '.qcow2') { 0 } else { 1 } }}, Name | Select-Object -First 1)
        if ($found.Count -gt 0) { $hdd = $found[0].FullName }
    }
    $eeprom = Join-Path $EmuDir 'eeprom.bin'
    $port1 = ''
    if ($KeyboardMouse) { $port1 = 'keyboard' }
    $tomlPath = Join-Path $EmuDir 'xemu.toml'
    if (Test-Path -LiteralPath $tomlPath -PathType Leaf) {
        $text = [IO.File]::ReadAllText($tomlPath)
        $text = Set-TomlValue $text 'games_dir' (ConvertTo-TomlString $RomsDir)
        $text = Set-TomlValue $text 'bootrom_path' (ConvertTo-TomlString $boot)
        $text = Set-TomlValue $text 'flashrom_path' (ConvertTo-TomlString $flash)
        $text = Set-TomlValue $text 'eeprom_path' (ConvertTo-TomlString $eeprom)
        $text = Set-TomlValue $text 'hdd_path' (ConvertTo-TomlString $hdd)
    } else {
        $tokens = @{
            '{{ROMS_XBOX}}' = (ConvertTo-TomlString $RomsDir)
            '{{BOOTROM}}' = (ConvertTo-TomlString $boot)
            '{{FLASHROM}}' = (ConvertTo-TomlString $flash)
            '{{EEPROM}}' = (ConvertTo-TomlString $eeprom)
            '{{HDD}}' = (ConvertTo-TomlString $hdd)
            '{{PORT1}}' = $port1
        }
        $text = Render-ConfigTemplate 'xemu.toml.template' $tokens
    }
    $text = Set-TomlSectionValue $text 'input' 'background_input_capture' 'true'
    $text = Set-TomlSectionValue $text 'input.bindings' 'port1_driver' "'usb-xbox-gamepad'"
    $text = Set-TomlSectionValue $text 'input.bindings' 'port1' ("'" + $port1 + "'")
    Write-WithBackup $tomlPath $text 'Emulators\Xemu\xemu.toml' $script:Utf8NoBom | Out-Null
}

function Set-DolphinControllerConfig {
    $appData = [Environment]::GetFolderPath([Environment+SpecialFolder]::ApplicationData)
    if ([string]::IsNullOrWhiteSpace($appData)) { $appData = $env:APPDATA }
    if ([string]::IsNullOrWhiteSpace($appData)) { return @() }
    $configDir = Join-Path $appData 'Dolphin Emulator\Config'
    $copied = @()
    foreach ($name in @('GCPadNew.ini', 'WiimoteNew.ini')) {
        $src = Join-Path (Join-Path $script:Here 'config') $name
        if (-not (Test-Path -LiteralPath $src -PathType Leaf)) { Fail ('Missing Dolphin controller config: {0}' -f $src) }
        $dst = Join-Path $configDir $name
        # Keep the user's controller settings when the file is already there.
        if (Test-Path -LiteralPath $dst -PathType Leaf) { continue }
        if (Copy-WithBackup $src $dst ('Dolphin\Config\' + $name)) { $copied += $name }
    }
    return $copied
}

function Set-DolphinConfig {
    $appData = [Environment]::GetFolderPath([Environment+SpecialFolder]::ApplicationData)
    if ([string]::IsNullOrWhiteSpace($appData)) { $appData = $env:APPDATA }
    if ([string]::IsNullOrWhiteSpace($appData)) { return $false }
    $configDir = Join-Path $appData 'Dolphin Emulator\Config'
    Ensure-Dir $configDir
    $changed = $false
    $dolphinPath = Join-Path $configDir 'Dolphin.ini'
    if (Test-Path -LiteralPath $dolphinPath -PathType Leaf) {
        $text = [IO.File]::ReadAllText($dolphinPath)
    } else {
        $text = Render-ConfigTemplate 'Dolphin.ini.template' @{}
    }
    $iniValues = @(
        @('Analytics', 'PermissionAsked', 'True'),
        @('Core', 'WiimoteContinuousScanning', 'True'),
        @('Core', 'WiimoteControllerInterface', 'False'),
        @('Core', 'WiimoteEnableSpeaker', 'False'),
        @('Core', 'RushFramePresentation', 'True'),
        @('Core', 'SmoothEarlyPresentation', 'True'),
        @('Display', 'Fullscreen', 'False'),
        @('Display', 'RenderWindowWidth', '2560'),
        @('Display', 'RenderWindowHeight', '1440'),
        @('Display', 'RenderWindowAutoSize', 'False'),
        @('DSP', 'DSPThread', 'True'),
        @('General', 'HotkeysRequireFocus', 'False'),
        @('General', 'UseDiscordPresence', 'False'),
        @('General', 'UseGameCovers', 'True'),
        @('Input', 'BackgroundInput', 'True'),
        @('Interface', 'ConfirmStop', 'False'),
        @('NetPlay', 'TraversalChoice', 'direct'),
        @('BluetoothPassthrough', 'Enabled', 'False')
    )
    foreach ($v in $iniValues) {
        $key = [string]$v[1]
        $text = Set-IniValue $text ([string]$v[0]) ([regex]::Escape($key)) ($key + ' = ' + [string]$v[2])
    }
    if (Write-WithBackup $dolphinPath $text 'Dolphin\Config\Dolphin.ini' $script:Utf8NoBom) { $changed = $true }
    $gfxPath = Join-Path $configDir 'GFX.ini'
    if (Test-Path -LiteralPath $gfxPath -PathType Leaf) {
        $gfxText = [IO.File]::ReadAllText($gfxPath)
    } else {
        $gfxText = Render-ConfigTemplate 'GFX.ini.template' @{}
    }
    $gfxValues = @(
        @('Hardware', 'VSync', 'True'),
        @('Settings', 'InternalResolution', '3'),
        @('Hacks', 'ImmediateXFBEnable', 'True')
    )
    foreach ($v in $gfxValues) {
        $key = [string]$v[1]
        $gfxText = Set-IniValue $gfxText ([string]$v[0]) ([regex]::Escape($key)) ($key + ' = ' + [string]$v[2])
    }
    if (Write-WithBackup $gfxPath $gfxText 'Dolphin\Config\GFX.ini' $script:Utf8NoBom) { $changed = $true }
    return $changed
}

# ------------------------------------------------------------------ guided help

function Write-Chapter([int]$Number, [int]$Total, [string]$Title) {
    Write-Step ('Step {0} of {1}: {2}' -f $Number, $Total, $Title)
}

function Open-External([string]$Target) {
    try { Start-Process $Target | Out-Null } catch { Write-Host ('Could not open {0}: {1}' -f $Target, $_.Exception.Message) -ForegroundColor Yellow }
}

function Open-Folder([string]$Folder) {
    try { Start-Process explorer.exe -ArgumentList ('"' + $Folder + '"') | Out-Null } catch { }
}

function Get-ArcadeKeyInfo([string]$Name) {
    $n = ([string]$Name).Trim()
    if ([string]::IsNullOrWhiteSpace($n)) { $n = 'F7' }
    $map = @{}
    for ($i = 1; $i -le 12; $i++) { $map['F' + $i] = 0x6F + $i }
    for ($c = 65; $c -le 90; $c++) { $map[[string][char]$c] = $c }
    for ($d = 0; $d -le 9; $d++) { $map[[string]$d] = 0x30 + $d }
    $map['PAUSE'] = 0x13; $map['SCROLLLOCK'] = 0x91; $map['SCROLL'] = 0x91
    $map['HOME'] = 0x24; $map['END'] = 0x23; $map['INSERT'] = 0x2D; $map['DELETE'] = 0x2E
    $map['PAGEUP'] = 0x21; $map['PAGEDOWN'] = 0x22
    $key = $n.ToUpperInvariant().Replace(' ', '').Replace('-', '').Replace('_', '')
    if (-not $map.ContainsKey($key)) {
        Fail ('"{0}" is not a usable key. Use F7, F11, F12, Pause or ScrollLock (or another function key).' -f $Name)
    }
    $display = $n.ToUpperInvariant()
    if ($display -match '^F\d+$') { $display = $display.ToLowerInvariant() -replace '^f', 'F' }
    if ($display -eq 'PAUSE') { $display = 'Pause' }
    if ($display -eq 'SCROLLLOCK' -or $display -eq 'SCROLL') { $display = 'ScrollLock' }
    return [pscustomobject]@{ Name = $display; Vk = [int]$map[$key] }
}

function Get-XboxFiles([string]$EmuDir) {
    $biosDir = Join-Path $EmuDir 'bios'
    $hddDir = Join-Path $EmuDir 'hdd'
    $all = @(Get-ChildItem -LiteralPath $EmuDir -Recurse -File -ErrorAction SilentlyContinue)
    $bins = @($all | Where-Object { $_.Extension -ieq '.bin' })
    $bootCanon = Join-Path $biosDir 'mcpx_1.0.bin'
    $flashCanon = Join-Path $biosDir 'bios_retail_4627.bin'
    $mcpx = $null
    if ((Test-Path -LiteralPath $bootCanon -PathType Leaf) -and ((Get-Item -LiteralPath $bootCanon).Length -eq 512)) { $mcpx = Get-Item -LiteralPath $bootCanon }
    if (-not $mcpx) {
        $mcpx = @($bins | Where-Object { $_.Length -eq 512 } | Sort-Object @{Expression={ if ($_.Name -match '(?i)mcpx') {0} else {1} }}, Name | Select-Object -First 1)
        if ($mcpx.Count -gt 0) { $mcpx = $mcpx[0] } else { $mcpx = $null }
    }
    $flash = $null
    if ((Test-Path -LiteralPath $flashCanon -PathType Leaf) -and ((Get-Item -LiteralPath $flashCanon).Length -ge 524288) -and ((Get-Item -LiteralPath $flashCanon).Length -le 2097152)) { $flash = Get-Item -LiteralPath $flashCanon }
    if (-not $flash) {
        $flash = @($bins | Where-Object { $_.Length -ge 524288 -and $_.Length -le 2097152 -and $_.Name -notmatch '(?i)mcpx' } | Sort-Object @{Expression={ if ($_.Length -eq 1048576) {0} else {1} }}, @{Expression={ if ($_.Name -match '(?i)4627|retail|complex|bios') {0} else {1} }}, Name | Select-Object -First 1)
        if ($flash.Count -gt 0) { $flash = $flash[0] } else { $flash = $null }
    }
    $hdd = $null
    foreach ($ext in @('.qcow2', '.img')) {
        $canon = Join-Path $hddDir ('xbox_harddisk' + $ext)
        if ((Test-Path -LiteralPath $canon -PathType Leaf) -and ((Get-Item -LiteralPath $canon).Length -ge 8388608)) { $hdd = Get-Item -LiteralPath $canon; break }
    }
    if (-not $hdd) {
        $hdd = @($all | Where-Object { ($_.Extension -ieq '.qcow2' -or $_.Extension -ieq '.img') -and $_.Length -ge 8388608 } | Sort-Object @{Expression={ if ($_.Extension -ieq '.qcow2') {0} else {1} }}, @{Expression={ if ($_.DirectoryName -ieq $hddDir) {0} else {1} }}, Name | Select-Object -First 1)
        if ($hdd.Count -gt 0) { $hdd = $hdd[0] } else { $hdd = $null }
    }
    return [pscustomobject]@{ Mcpx = $mcpx; Flash = $flash; Hdd = $hdd }
}

function Sync-XboxFiles([string]$EmuDir) {
    $biosDir = Join-Path $EmuDir 'bios'
    $hddDir = Join-Path $EmuDir 'hdd'
    Ensure-Dir $biosDir
    Ensure-Dir $hddDir
    $set = Get-XboxFiles $EmuDir
    if ($set.Mcpx) {
        $dest = Join-Path $biosDir 'mcpx_1.0.bin'
        if ($set.Mcpx.FullName -ine $dest) {
            if (Test-Path -LiteralPath $dest -PathType Leaf) { Backup-File $dest 'Emulators\Xemu\bios\mcpx_1.0.bin' }
            Copy-Item -LiteralPath $set.Mcpx.FullName -Destination $dest -Force
        }
    }
    if ($set.Flash) {
        $dest = Join-Path $biosDir 'bios_retail_4627.bin'
        if ($set.Flash.FullName -ine $dest) {
            if (Test-Path -LiteralPath $dest -PathType Leaf) { Backup-File $dest 'Emulators\Xemu\bios\bios_retail_4627.bin' }
            Copy-Item -LiteralPath $set.Flash.FullName -Destination $dest -Force
        }
    }
    if ($set.Hdd) {
        $dest = Join-Path $hddDir ('xbox_harddisk' + $set.Hdd.Extension.ToLowerInvariant())
        if ($set.Hdd.FullName -ine $dest -and -not (Test-Path -LiteralPath $dest -PathType Leaf)) {
            Move-Item -LiteralPath $set.Hdd.FullName -Destination $dest -Force
        }
    }
    return Get-XboxFiles $EmuDir
}

function Get-XboxStatusText($Set) {
    $missing = @()
    if (-not $Set.Mcpx) { $missing += 'MCPX 1.0 boot ROM (.bin, 512 bytes)' }
    if (-not $Set.Flash) { $missing += 'Flash ROM BIOS (modded retail .bin, about 1 MB, e.g. COMPLEX 4627)' }
    if (-not $Set.Hdd) { $missing += 'Xbox hard disk image (.qcow2 or .img)' }
    return $missing
}

function Install-Ps2BiosAuto([string]$BiosDir) {
    $info = $script:Sources.ps2bios
    if (-not $info -or [string]::IsNullOrWhiteSpace([string]$info.url) -or [string]::IsNullOrWhiteSpace([string]$info.sha256)) { return $null }
    $stage = Join-Path $script:CacheDir 'stage-ps2bios'
    try {
        $archive = Get-DownloadedFile ([string]$info.url) ([string]$info.file) ([string]$info.sha256) ([string]$info.name)
        Write-Host '  Extracting a PS2 BIOS file...'
        Expand-AppArchive $archive $stage ([string]$info.name)
        $entryName = [string]$info.entry
        if ([string]::IsNullOrWhiteSpace($entryName)) { $entryName = 'scph39001.bin' }
        $entry = Get-ChildItem -LiteralPath $stage -File -Recurse -ErrorAction SilentlyContinue | Where-Object { $_.Name -ieq $entryName } | Select-Object -First 1
        if (-not $entry -or $entry.Length -ne 4194304) { throw ('The PS2 BIOS pack did not contain a 4 MB {0} file.' -f $entryName) }
        $wanted = ([string]$info.entry_sha256).ToLowerInvariant()
        if ($wanted) {
            $actual = Get-Sha256 $entry.FullName
            if ($actual -ne $wanted) { throw ('PS2 BIOS file hash mismatch. Expected {0}, got {1}.' -f $wanted, $actual) }
        }
        Ensure-Dir $BiosDir
        $dest = Join-Path $BiosDir $entryName
        if (Test-Path -LiteralPath $dest -PathType Leaf) { Backup-File $dest ('Emulators\PCSX2\bios\' + $entryName) }
        Copy-Item -LiteralPath $entry.FullName -Destination $dest -Force
        return (Get-Item -LiteralPath $dest)
    } catch {
        Write-Host ('  Automatic PS2 BIOS download failed: {0}' -f $_.Exception.Message) -ForegroundColor Yellow
        return $null
    } finally {
        if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue }
    }
}

function Invoke-Ps2BiosStep([string]$Pcsx2Dir, [string]$Ps2TvDir, [bool]$Ps2UseTv, [bool]$Auto) {
    Write-Step 'PS2 BIOS (needed by PCSX2)'
    $biosDir = Join-Path $Pcsx2Dir 'bios'
    Ensure-Dir $biosDir
    $url = 'https://sourceforge.net/projects/ps2-bios/'
    $manual = ('Ok you''ll have to add the BIOS file yourself later, to the ''{0}''.' -f $biosDir)
    $bios = Get-Ps2BiosFile $biosDir
    if (-not $bios) {
        Write-Host '  PCSX2 needs a PS2 BIOS dumped from a PlayStation 2 console you own.'
        if ($Auto) {
            Write-Host ('  ' + $manual) -ForegroundColor Yellow
            return $false
        }
        $owns = Read-Answer 'You DO own a PS2 and have the right to use the BIOS... right? (If not you''ll have to install this yourself later once you own the legal right, and the PS2 emulator won''t work until then) [Y/N]'
        Write-Divider
        if ($owns -notmatch '^(y|yes)$') {
            Write-Host ('  ' + $manual) -ForegroundColor Yellow
            return $false
        }
        Write-Host 'Press Y and I will download the PS2 bios that matches the PS2 you legally own, from:' -ForegroundColor Green
        Write-Host $url -ForegroundColor Yellow
        $download = Read-Answer ("or N if you would prefer to add this yourself to '{0}' [Y/N]" -f $biosDir)
        if ($download -match '^(y|yes)$') {
            Write-Host '  Starting the PS2 BIOS download now...'
            $bios = Install-Ps2BiosAuto $biosDir
            if (-not $bios) {
                Write-Host ('  ' + $manual) -ForegroundColor Yellow
                return $false
            }
        } else {
            do {
                $ready = Read-Answer ('  Install will pause while you copy your legally owned PS2 BIOS file into ''{0}'', Press Y to continue the install once you are finished:' -f $biosDir)
            } while ($ready -notmatch '^(y|yes)$')
            $bios = Get-Ps2BiosFile $biosDir
            if (-not $bios) {
                Write-Host ('  No 4 MB PS2 BIOS .bin file found in ''{0}'' yet.' -f $biosDir) -ForegroundColor Yellow
                Write-Host ('  ' + $manual) -ForegroundColor Yellow
                return $false
            }
        }
    }
    Set-Pcsx2BiosPath $Pcsx2Dir $bios.Name
    if ($Ps2UseTv) {
        $tvBiosDir = Join-Path $Ps2TvDir 'bios'
        Ensure-Dir $tvBiosDir
        Copy-Item -LiteralPath $bios.FullName -Destination (Join-Path $tvBiosDir $bios.Name) -Force
        Set-Pcsx2BiosPath $Ps2TvDir $bios.Name
    }
    Write-Host ('  PS2 BIOS ready: ' + $bios.Name) -ForegroundColor Green
    return $true
}

function Install-XboxFilesAuto([string]$XemuDir) {
    $info = $script:Sources.xboxfiles
    if (-not $info -or [string]::IsNullOrWhiteSpace([string]$info.url) -or [string]::IsNullOrWhiteSpace([string]$info.sha256)) { return $false }
    $stage = Join-Path $script:CacheDir 'stage-xboxfiles'
    try {
        $archive = Get-DownloadedFile ([string]$info.url) ([string]$info.file) ([string]$info.sha256) ([string]$info.name)
        Write-Host '  Extracting the Xbox files (about 1 GB, this can take a few minutes)...'
        Expand-AppArchive $archive $stage ([string]$info.name)
        $picks = @(
            @{ Key = 'mcpx'; Entry = 'mcpx/mcpx_1.0.bin'; Dest = (Join-Path $XemuDir 'bios\mcpx_1.0.bin'); Label = 'Emulators\Xemu\bios\mcpx_1.0.bin'; Min = 512; Max = 512 },
            @{ Key = 'flash'; Entry = 'bios/Complex_4627.bin'; Dest = (Join-Path $XemuDir 'bios\bios_retail_4627.bin'); Label = 'Emulators\Xemu\bios\bios_retail_4627.bin'; Min = 524288; Max = 2097152 },
            @{ Key = 'hdd'; Entry = 'hdd/xbox_hdd.qcow2'; Dest = (Join-Path $XemuDir 'hdd\xbox_harddisk.qcow2'); Label = 'Emulators\Xemu\hdd\xbox_harddisk.qcow2'; Min = 8388608; Max = [long]::MaxValue }
        )
        $resolved = @()
        foreach ($p in $picks) {
            $entry = [string]$p.Entry
            $meta = $info.($p.Key)
            if ($meta -and $meta.entry) { $entry = [string]$meta.entry }
            $path = Join-Path $stage ($entry -replace '/', '\')
            $item = Get-Item -LiteralPath $path -ErrorAction SilentlyContinue
            if (-not $item -or $item.Length -lt $p.Min -or $item.Length -gt $p.Max) {
                throw ('The Xbox files pack did not contain the expected {0} file ({1}).' -f $p.Key, $entry)
            }
            $wanted = ''
            if ($meta -and $meta.sha256) { $wanted = ([string]$meta.sha256).ToLowerInvariant() }
            if ($wanted) {
                $actual = Get-Sha256 $item.FullName
                if ($actual -ne $wanted) { throw ('Xbox {0} file hash mismatch. Expected {1}, got {2}.' -f $p.Key, $wanted, $actual) }
            }
            $resolved += @{ Src = $item.FullName; Dest = $p.Dest; Label = $p.Label }
        }
        foreach ($r in $resolved) {
            Ensure-Dir (Split-Path -Parent $r.Dest)
            if (Test-Path -LiteralPath $r.Dest -PathType Leaf) { Backup-File $r.Dest $r.Label }
            Copy-Item -LiteralPath $r.Src -Destination $r.Dest -Force
        }
        if (Test-Path -LiteralPath $archive -PathType Leaf) { Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue }
        return $true
    } catch {
        Write-Host ('  Automatic Xbox files download failed: {0}' -f $_.Exception.Message) -ForegroundColor Yellow
        return $false
    } finally {
        if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue }
    }
}

function Invoke-XboxFilesStep([string]$XemuDir, [string]$RomsDir, [bool]$KeyboardMouse, [bool]$Auto) {
    Write-Step 'Xbox BIOS and files (needed by Xemu)'
    $biosDir = Join-Path $XemuDir 'bios'
    $hddDir = Join-Path $XemuDir 'hdd'
    Ensure-Dir $biosDir
    Ensure-Dir $hddDir
    $url = 'https://github.com/K3V1991/Xbox-Emulator-Files'
    $manual = ('Ok you''ll have to add the Xbox files yourself later, to the ''{0}'' (Flash ROM and MCPX) and ''{1}'' (hard disk image).' -f $biosDir, $hddDir)
    $set = Sync-XboxFiles $XemuDir
    $missing = @(Get-XboxStatusText $set)
    if ($missing.Count -eq 0) {
        Set-XemuConfig $XemuDir $RomsDir $KeyboardMouse
        Write-Host '  Found all three Xbox files.' -ForegroundColor Green
        return $true
    }
    Write-Host '  Xemu needs three files dumped from an Xbox console you own: a Flash ROM (BIOS), a 1.0 MCPX boot ROM and an Xbox hard disk image.'
    if ($Auto) {
        Write-Host ('  Missing Xbox files: ' + ($missing -join '; ')) -ForegroundColor Yellow
        Write-Host ('  ' + $manual) -ForegroundColor Yellow
        Set-XemuConfig $XemuDir $RomsDir $KeyboardMouse
        return $false
    }
    $owns = Read-Answer 'You DO own an Xbox and have the right to use the Xbox BIOS and hard disk files... right? (If not you''ll have to install these yourself later once you own the legal right, and the Xbox emulator won''t work until then) [Y/N]'
    Write-Divider
    if ($owns -notmatch '^(y|yes)$') {
        Write-Host ('  ' + $manual) -ForegroundColor Yellow
        Set-XemuConfig $XemuDir $RomsDir $KeyboardMouse
        return $false
    }
    Write-Host 'Press Y and I will download the Xbox BIOS and hard disk files that match the Xbox you legally own, from:' -ForegroundColor Green
    Write-Host $url -ForegroundColor Yellow
    $download = Read-Answer ("or N if you would prefer to add these yourself to '{0}' and '{1}' [Y/N]" -f $biosDir, $hddDir)
    if ($download -match '^(y|yes)$') {
        Write-Host '  Starting the Xbox files download now...'
        $ok = Install-XboxFilesAuto $XemuDir
        if (-not $ok) {
            Write-Host ('  ' + $manual) -ForegroundColor Yellow
            Set-XemuConfig $XemuDir $RomsDir $KeyboardMouse
            return $false
        }
    } else {
        do {
            $ready = Read-Answer ('  Install will pause while you copy your legally owned Xbox BIOS and hard disk files into ''{0}'' and ''{1}'', Press Y to continue the install once you are finished:' -f $biosDir, $hddDir)
        } while ($ready -notmatch '^(y|yes)$')
    }
    $set = Sync-XboxFiles $XemuDir
    $missing = @(Get-XboxStatusText $set)
    Set-XemuConfig $XemuDir $RomsDir $KeyboardMouse
    if ($missing.Count -gt 0) {
        Write-Host ('  No Xbox files found yet. Still missing: ' + ($missing -join '; ')) -ForegroundColor Yellow
        Write-Host ('  ' + $manual) -ForegroundColor Yellow
        return $false
    }
    Write-Host '  Found all three Xbox files.' -ForegroundColor Green
    return $true
}

# ------------------------------------------------------------------ ask for folders

Write-Host "Jason's Arcade setup" -ForegroundColor Magenta
Write-Host 'Follow the 11 steps in order. You can close Setup and run it again at any time; it keeps your games and settings.'

Write-Chapter 1 11 'Choose Vodka, Larp or a different compatibility layer and your folders'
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
                if ([string]::IsNullOrWhiteSpace($picked)) { Fail 'Setup cancelled.' }
            }
            $GameFolder = $picked
        }
        if ([string]::IsNullOrWhiteSpace($GameExe)) {
            $GameExe = Read-Answer "Other compatibility layer: Type the name of the .exe you use to run the game`n(for example victory.exe or somerandomcompatibilitylayer.exe):"
        }
        $found = Find-OtherGameInstall $GameFolder $GameExe
        if ($found) {
            $gameInfo = $found
        } else {
            Write-Host ('Could not find "{0}" in: {1}' -f $GameExe, $GameFolder) -ForegroundColor Yellow
            $folderExists = $false
            try { $folderExists = Test-Path -LiteralPath (Get-NormalizedPath $GameFolder) -PathType Container } catch { }
            if (-not $folderExists) {
                Write-Host 'That folder does not exist. Pick the folder again.' -ForegroundColor Yellow
                $GameFolder = ''
            }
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
    if ($chosenType -eq 'Vodka') {
        Write-Host '  Vodka: the folder that has vodka.exe (for example D:\Vodka)'
    } else {
        Write-Host '  Larp:  the folder that has bin\larp.exe (for example D:\Larp)'
    }
    $picked = Select-FolderDialog ("Pick your {0} folder" -f $chosenType) ''
    if (-not $picked) {
        $picked = Read-Answer ('Type the full path to your {0} folder (or press Enter to quit):' -f $chosenType)
        if ([string]::IsNullOrWhiteSpace($picked)) { Fail 'Setup cancelled.' }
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

$running = @(Get-RunningGameProcesses $gameInfo.ExeName)
while ($running.Count -gt 0 -and -not $SkipMods) {
    if ($Yes) { Fail ('Close {0} before running Setup, then run Setup again.' -f $gameInfo.ExeName) }
    Write-Host ('Please close {0} first.' -f $gameInfo.ExeName) -ForegroundColor Yellow
    Read-Answer 'Press Enter when the game is closed:' | Out-Null
    $running = @(Get-RunningGameProcesses $gameInfo.ExeName)
}

$gameRootFull = Get-NormalizedPath $gameInfo.Root
$defaultArcade = Get-DefaultArcadeFolder $gameRootFull
if (-not $Yes -and [string]::IsNullOrWhiteSpace($PSBoundParameters['ArcadeFolder'])) {
    Write-Host ''
    Write-Host "Jason's Arcade folder:" -ForegroundColor Yellow
    Write-Host ('  Default location: {0}' -f $defaultArcade) -ForegroundColor Green
    while ($true) {
        $locationAnswer = Read-Answer "Install Jason's Arcade to this location? [Y/N]"
        if ($locationAnswer -match '^(y|yes)$') {
            $ArcadeFolder = $defaultArcade
            break
        }
        if ($locationAnswer -match '^(n|no)$') {
            $startDir = Split-Path -Parent $defaultArcade
            $picked = Select-FolderDialog "Pick your Jason's Arcade folder" $startDir
            if (-not $picked) {
                $picked = Read-Answer "Type the full path to your Jason's Arcade folder (or press Enter to quit):"
                if ([string]::IsNullOrWhiteSpace($picked)) { Fail 'Setup cancelled.' }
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
} elseif ([string]::IsNullOrWhiteSpace($ArcadeFolder)) {
    $ArcadeFolder = $defaultArcade
}
$arcadeFull = Get-NormalizedPath $ArcadeFolder
$badArcade = (Test-PathInside $arcadeFull $gameRootFull) -or (Test-PathInside $gameRootFull $arcadeFull)
if ($badArcade) { Fail ('Jason''s Arcade data must be beside the game folder, not inside or above it: {0}' -f $arcadeFull) }

Write-Chapter 2 11 'Choose the emulators to install'
$emulatorChoices = @(
    @{ Key = 'GC'; Name = 'GameCube / Wii' },
    @{ Key = 'N64'; Name = 'N64' },
    @{ Key = 'XBOX'; Name = 'Xbox' },
    @{ Key = 'PS2'; Name = 'PS2' }
)
$requested = @()
if ($PSBoundParameters.ContainsKey('Emulators')) {
    $requested = @($Emulators | ForEach-Object { ([string]$_) -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if ($requested.Count -eq 0) { Fail 'Use -Emulators with at least one of PS2, Xbox, N64, or GC.' }
}
$wanted = @()
if ($requested.Count -gt 0 -or $Yes) {
    if ($requested.Count -eq 0) { $requested = @('PS2', 'Xbox', 'N64', 'GC') }
    foreach ($name in $requested) {
        switch ($name.ToUpperInvariant()) {
            'PS2' { $wanted += 'PS2' }
            'XBOX' { $wanted += 'XBOX' }
            'N64' { $wanted += 'N64' }
            'GC' { $wanted += 'GC' }
            'DOLPHIN' { $wanted += 'GC' }
            'GAMECUBE' { $wanted += 'GC' }
            'WII' { $wanted += 'GC' }
            default { Fail ('Unknown emulator "{0}". Use PS2, Xbox, N64, GC/GameCube/Wii, or a comma list such as PS2,N64.' -f $name) }
        }
    }
    $wanted = @($wanted | Select-Object -Unique)
    $planEmulators = @($wanted | ForEach-Object { if ($_ -eq 'GC') { 'GameCube / Wii' } elseif ($_ -eq 'XBOX') { 'Xbox' } else { $_ } })
    Write-Host ('  Selected emulators: {0}' -f ($planEmulators -join ', '))
} else {
    while ($true) {
        Write-Host ''
        Write-Host 'Available emulators:' -ForegroundColor Yellow
        foreach ($choice in $emulatorChoices) { Write-Host ('  {0}' -f $choice.Name) }
        Write-Host 'Type Y to install an emulator or N to skip it. Press Enter to use the default (Y).'
        $picked = @()
        foreach ($choice in $emulatorChoices) {
            while ($true) {
                $choiceAnswer = Read-Answer ('  {0} [Y/N]:' -f $choice.Name)
                if ([string]::IsNullOrWhiteSpace($choiceAnswer) -or $choiceAnswer -match '^(y|yes)$') { $picked += $choice.Key; break }
                if ($choiceAnswer -match '^(n|no)$') { break }
                Write-Host '  Please type Y or N.' -ForegroundColor Yellow
            }
        }
        if ($picked.Count -gt 0) { $wanted = $picked; break }
        Write-Host '  Choose at least one emulator to install.' -ForegroundColor Yellow
    }
}

Write-Chapter 3 11 'Basic package and play options'

$useKeyboardMouse = [bool]$KeyboardMouse
if (-not $Yes -and -not $PSBoundParameters.ContainsKey('KeyboardMouse')) {
    Write-Host ''
    Write-Host 'Play options:' -ForegroundColor Yellow
    Write-Host '  Controller mode (default): use an Xbox-layout controller.'
    Write-Host '  Keyboard and mouse mode: optional keyboard bindings for the emulators (PCSX2 adds mouse buttons and pointer aim).'
    Write-Host "  In game, start Jason's PS5, then press the X button on your controller, or use a keyboard key."
    $kmAnswer = Read-Answer 'Use keyboard and mouse for the emulators instead of a controller? [Y/N]'
    if ($kmAnswer -match '^(y|yes)$') { $useKeyboardMouse = $true }
}

$arcadeKeyInfo = $null
if ($Yes -or $PSBoundParameters.ContainsKey('ArcadeKey')) {
    $arcadeKeyInfo = Get-ArcadeKeyInfo $ArcadeKey
} elseif (-not $useKeyboardMouse) {
    $arcadeKeyInfo = Get-ArcadeKeyInfo 'F7'
} else {
    Write-Host ''
    Write-Host 'Choose a keyboard key to use in game.' -ForegroundColor Yellow
    Write-Host 'Safe choices that the emulators and game do not use: F7 (default), F11, F12, Pause, ScrollLock.'
    while (-not $arcadeKeyInfo) {
        $keyAnswer = Read-Answer 'Keyboard key [F7]:'
        if ([string]::IsNullOrWhiteSpace($keyAnswer)) { $keyAnswer = 'F7' }
        try {
            $arcadeKeyInfo = Get-ArcadeKeyInfo $keyAnswer
            if ($arcadeKeyInfo.Vk -lt 0x70 -or $arcadeKeyInfo.Vk -gt 0x7B) {
                if ($arcadeKeyInfo.Name -notin @('Pause', 'ScrollLock')) {
                    $confirm = Read-Answer ('{0} may be used by the game or emulators. Use it anyway? [Y/N]' -f $arcadeKeyInfo.Name)
                    if ($confirm -notmatch '^(y|yes)$') { $arcadeKeyInfo = $null }
                }
            }
        } catch {
            Write-Host $_.Exception.Message -ForegroundColor Yellow
            $arcadeKeyInfo = $null
        }
    }
}

Write-Host ''
Write-Host 'Setup plan:' -ForegroundColor Yellow
$gameDisplay = $gameInfo.Root
if ($gameInfo.Type -eq 'Other') { $gameDisplay = $gameInfo.ExePath }
if ($gameInfo.Type -eq 'Other') { Write-Host ('  Game:         {0}' -f $gameDisplay) }
else { Write-Host ('  Game:         {0} {1}' -f $gameInfo.Type, $gameDisplay) }
Write-Host ("  Arcade data:  {0}" -f $arcadeFull)
$planEmulators = @($wanted | ForEach-Object { if ($_ -eq 'GC') { 'GameCube / Wii' } elseif ($_ -eq 'XBOX') { 'Xbox' } else { $_ } })
Write-Host ('  Emulators:    {0}' -f ($planEmulators -join ', '))
$controlType = if ($useKeyboardMouse) { 'Keyboard' } else { 'Controller' }
Write-Host ('  Control Type: {0}' -f $controlType)
if ($useKeyboardMouse) { $consolePress = ('{0} on your keyboard' -f $arcadeKeyInfo.Name) }
else { $consolePress = 'X button on your controller' }
if (-not $Yes) {
    $answer = Read-Answer 'Continue? [Y/N]'
    if ($answer -match '^(n|no)$') {
        Write-Host 'Setup cancelled.'
        return
    }
}

# ------------------------------------------------------------------ folders

$script:ArcadeRoot = $arcadeFull
$script:CacheDir = Join-Path $arcadeFull 'cache'
$emuRoot = Join-Path $arcadeFull 'Emulators'
$pcsx2Dir = Join-Path $emuRoot 'PCSX2'
$ps2tvDir = Join-Path $emuRoot 'PS2TV'
$p64Dir = Join-Path $emuRoot 'Project64'
$xemuDir = Join-Path $emuRoot 'Xemu'
$dolphinDir = Join-Path $emuRoot 'Dolphin'
$romsRoot = Join-Path $arcadeFull 'ROMS'
$romsPs2 = Join-Path $romsRoot 'PS2'
$romsXbox = Join-Path $romsRoot 'Xbox'
$romsN64 = Join-Path $romsRoot 'N64'
$romsGc = Join-Path $romsRoot 'GameCube'
$coversRoot = Join-Path $arcadeFull 'Covers'
$coversPs2 = Join-Path $coversRoot 'PS2'
$coversXbox = Join-Path $coversRoot 'Xbox'
$coversN64 = Join-Path $coversRoot 'N64'
$coversGc = Join-Path $coversRoot 'GameCube'
$runtimeDir = Join-Path $arcadeFull 'runtime'

if (-not $SkipMods) {
    $arcadeDir = Join-Path $gameInfo.PS2VIDir 'Arcade'
    foreach ($d in @($gameInfo.ModDir, $gameInfo.ModsDir, $gameInfo.PS2VIDir, $arcadeDir)) {
        if (-not (Test-WritableDirectoryPath $d)) { Fail ('Setup cannot write to {0}. Move the game to a writable folder or run Setup as administrator.' -f $d) }
    }
    foreach ($f in @(
        (Join-Path $gameInfo.ModDir 'xinput1_4.dll'),
        (Join-Path $gameInfo.ModDir 'bbc_mods.dll'),
        (Join-Path $gameInfo.ModsDir 'custom_radio.dll'),
        (Join-Path $arcadeDir 'emulators.json'),
        (Join-Path $gameInfo.PS2VIDir 'Start-Arcade.cmd'),
        (Join-Path $gameInfo.PS2VIDir 'Start-Arcade.vbs'),
        (Join-Path $gameInfo.PS2VIDir 'TV-App.txt')
    )) {
        if (-not (Test-WritableFilePath $f)) { Fail ('Setup cannot write to {0}. Move the game to a writable folder or run Setup as administrator.' -f $f) }
    }
}
if (-not (Test-WritableDirectoryPath $arcadeFull)) { Fail ('Setup cannot write to {0}. Pick a folder you can write to.' -f $arcadeFull) }

foreach ($d in @($arcadeFull, $emuRoot, $romsRoot, $romsPs2, $romsXbox, $romsN64, $romsGc, $coversRoot, $coversPs2, $coversXbox, $coversN64, $coversGc, $script:CacheDir, $runtimeDir)) {
    Ensure-Dir $d
}

$sourcesPath = Join-Path $script:Here 'sources.json'
if (-not (Test-Path -LiteralPath $sourcesPath -PathType Leaf)) { Fail 'sources.json is missing from the setup folder.' }
$script:Sources = [IO.File]::ReadAllText($sourcesPath) | ConvertFrom-Json

# ------------------------------------------------------------------ basic package

$arcadeSourceDir = Join-Path $script:Here 'arcade'
$arcadeDestDir = Join-Path $gameInfo.PS2VIDir 'Arcade'
$arcadeScript = Join-Path $arcadeDestDir 'tv_arcade.py'
$cmdPath = Join-Path $gameInfo.PS2VIDir 'Start-Arcade.cmd'
if (-not $SkipMods) {
    Write-Host 'Installing the arcade, TV mod and launchers...'
    Ensure-Dir $arcadeDestDir
    Ensure-Dir (Join-Path $arcadeDestDir 'autosaves')
    foreach ($file in @(Get-ChildItem -LiteralPath $arcadeSourceDir -File -ErrorAction SilentlyContinue)) {
        if ($file.Name -in @('emulators.json', 'settings.json', 'arcade.log') -or $file.Extension -ieq '.pyc') { continue }
        $dest = Join-Path $arcadeDestDir $file.Name
        $rel = 'Game\PS2VI\Arcade\' + $file.Name
        Copy-WithBackup $file.FullName $dest $rel | Out-Null
    }
    $settingsJson = ([ordered]@{
        keyboard_mouse = $useKeyboardMouse
        arcade_key = $arcadeKeyInfo.Name
        arcade_key_vk = $arcadeKeyInfo.Vk
        game_type = $gameInfo.Type
        game_exe = $gameInfo.ExeName
        game_root = $gameInfo.Root
    } | ConvertTo-Json)
    Write-WithBackup (Join-Path $arcadeDestDir 'settings.json') $settingsJson 'Game\PS2VI\Arcade\settings.json' $script:Utf8NoBom | Out-Null
    $keyText = "# Jason's Arcade keyboard key. Windows virtual-key code (decimal).`r`n# $($arcadeKeyInfo.Name)`r`n$($arcadeKeyInfo.Vk)`r`n"
    Write-WithBackup (Join-Path $gameInfo.PS2VIDir 'Arcade-Key.txt') $keyText 'Game\PS2VI\Arcade-Key.txt' $script:Utf8NoBom | Out-Null

    $loaderDir = $gameInfo.ModDir
    Ensure-Dir $loaderDir
    Ensure-Dir $gameInfo.ModsDir
    $modPairs = @(
        @{ Src = (Join-Path $script:Here 'modfiles\xinput1_4.dll'); Dst = (Join-Path $loaderDir 'xinput1_4.dll'); Rel = 'Game\xinput1_4.dll' },
        @{ Src = (Join-Path $script:Here 'modfiles\bbc_mods.dll'); Dst = (Join-Path $loaderDir 'bbc_mods.dll'); Rel = 'Game\bbc_mods.dll' },
        @{ Src = (Join-Path $script:Here 'modfiles\mods\custom_radio.dll'); Dst = (Join-Path $gameInfo.ModsDir 'custom_radio.dll'); Rel = 'Game\mods\custom_radio.dll' }
    )
    foreach ($pair in $modPairs) {
        if (-not (Test-Path -LiteralPath $pair.Src -PathType Leaf)) { Fail ('Missing mod file: {0}' -f $pair.Src) }
        Copy-WithBackup $pair.Src $pair.Dst $pair.Rel | Out-Null
    }
    Write-Host ('  Arcade and TV mod files installed in {0}' -f $gameInfo.Type)
} else {
    Write-Host '  Skipping the game folder changes (-SkipMods).'
}

# ------------------------------------------------------------------ python

Write-Chapter 4 11 'Check Python (the Arcade needs it)'
$pythonExe = $null
$bundledPython = Join-Path (Join-Path $runtimeDir 'python') 'python.exe'
if (-not $ForcePython) {
    if (Test-PythonRuntime $bundledPython) {
        $pythonExe = $bundledPython
        Write-Host ('  Using bundled Python: {0}' -f $pythonExe)
    } else {
        $systemPy = Find-SystemPython
        if ($systemPy) {
            $pythonExe = $systemPy
            Write-Host ('  Using Python with the arcade packages: {0}' -f $pythonExe)
        }
    }
}
if (-not $pythonExe) {
    Write-Host '  Python with the arcade packages was not found. Installing the portable runtime...'
    $pythonExe = Install-BundledPython
    Write-Host ('  Installed bundled Python: {0}' -f $pythonExe)
}
$pythonw = Join-Path (Split-Path -Parent $pythonExe) 'pythonw.exe'
if (-not (Test-Path -LiteralPath $pythonw -PathType Leaf)) { $pythonw = $pythonExe }

if (-not $SkipMods) {
    $vbsPath = Join-Path $gameInfo.PS2VIDir 'Start-Arcade.vbs'
    $markerPath = Join-Path $gameInfo.PS2VIDir 'arcade-running.on'
    $vbsTemplate = @'
' Starts Jason's Arcade with no console window.
Dim shell, fso, marker
Set fso = CreateObject("Scripting.FileSystemObject")
Set marker = fso.CreateTextFile("{2}", True)
marker.Write Now
marker.Close
Set shell = CreateObject("WScript.Shell")
shell.Run Chr(34) & "{0}" & Chr(34) & " " & Chr(34) & "{1}" & Chr(34), 0, False
'@
    $vbs = ($vbsTemplate -replace "`r?`n", "`r`n").Replace('{0}', $pythonw).Replace('{1}', $arcadeScript).Replace('{2}', $markerPath) + "`r`n"
    Write-WithBackup $vbsPath $vbs 'Game\PS2VI\Start-Arcade.vbs' $script:Unicode | Out-Null

    $cmdText = "@echo off`r`nstart `"`" wscript.exe `"%~dp0Start-Arcade.vbs`"`r`nexit /b 0`r`n"
    Write-WithBackup $cmdPath $cmdText 'Game\PS2VI\Start-Arcade.cmd' $script:Utf8NoBom | Out-Null

    $tvAppPath = Join-Path $gameInfo.PS2VIDir 'TV-App.txt'
    $tvAppText = @"
# The program that X on the first TV page starts.
# Managed by Jason's Arcade setup.
$cmdPath
"@
    $tvAppText = ($tvAppText -replace "`r?`n", "`r`n") + "`r`n"
    Write-WithBackup $tvAppPath $tvAppText 'Game\PS2VI\TV-App.txt' $script:Utf8NoBom | Out-Null
    Write-Host ('  Start-Arcade launcher ready at {0}' -f $cmdPath)
}

# ------------------------------------------------------------------ emulators

Write-Chapter 5 11 'Download the selected emulators'
$siteLinks = [ordered]@{}
if ($wanted -contains 'PS2') { $siteLinks['PCSX2 (PS2)'] = 'https://pcsx2.net/downloads/' }
if ($wanted -contains 'XBOX') { $siteLinks['Xemu (Xbox)'] = 'https://xemu.app/' }
if ($wanted -contains 'N64') { $siteLinks['Project64 (Nintendo 64)'] = 'https://www.pj64-emu.com/' }
if ($wanted -contains 'GC') { $siteLinks['Dolphin (GameCube / Wii)'] = 'https://dolphin-emu.org/download/' }
Write-Host 'Official emulator websites:'
foreach ($siteName in $siteLinks.Keys) {
    Write-Host ('  {0,-26} {1}' -f $siteName, $siteLinks[$siteName]) -ForegroundColor Yellow
}
Write-Host 'Setup downloads the official release for you, checks its SHA-256 hash, and unpacks it into your Jasons Arcade folder.'
Write-Host 'You do not need to download an installer yourself, but you can open the websites to see the emulators.'
if (-not $Yes) {
    $openAnswer = Read-Answer 'Press Enter to download now, or type O to open the emulator websites in your browser first:'
    if ($openAnswer -match '^(o|open)$') {
        foreach ($url in $siteLinks.Values) { Open-External $url }
        Read-Answer 'Press Enter when you are ready for Setup to download the emulators:' | Out-Null
    }
}
$installed = @{}
if ($wanted -contains 'PS2') {
    Install-EmulatorPackage 'ps2' $pcsx2Dir
    $installed['PS2'] = $true
}
if ($wanted -contains 'XBOX') {
    Install-EmulatorPackage 'xbox' $xemuDir
    $installed['Xbox'] = $true
}
if ($wanted -contains 'N64') {
    Install-EmulatorPackage 'n64' $p64Dir
    $installed['N64'] = $true
}
if ($wanted -contains 'GC') {
    Install-EmulatorPackage 'dolphin' $dolphinDir
    $installed['GC'] = $true
}

if (-not $SkipMods) {
    Write-Host '  Installing ViceTube tools (yt-dlp and ffmpeg)...'
    Install-YoutubeTools $arcadeDestDir
}

# The TV patches are applied at the end of Setup, after the PS2 BIOS and Xbox files.
$ps2tvExe = Join-Path $ps2tvDir 'pcsx2-qt.exe'
$ps2UseTv = ($installed.ContainsKey('PS2') -and (Test-EmulatorPatchAvailable 'ps2'))
if ($ps2UseTv) { Write-Host '  The PS2TV patch will be applied at the end of Setup; PS2 will use in-TV mode.' }

# ------------------------------------------------------------------ emulator configs

Write-Chapter 6 11 'Apply settings to the selected emulators'
if ($installed.ContainsKey('PS2')) {
    if ($ps2UseTv) {
        $srcBios = Get-Ps2BiosFile (Join-Path $pcsx2Dir 'bios')
        if ($srcBios) {
            Ensure-Dir (Join-Path $ps2tvDir 'bios')
            Copy-Item -LiteralPath $srcBios.FullName -Destination (Join-Path (Join-Path $ps2tvDir 'bios') $srcBios.Name) -Force
        }
    }
    Set-Pcsx2Config $pcsx2Dir $romsPs2 $useKeyboardMouse
    Write-Host '  PCSX2 settings ready (portable inis\PCSX2.ini).'
    if ($ps2UseTv) {
        Set-Pcsx2Config $ps2tvDir $romsPs2 $useKeyboardMouse
        Write-Host '  PS2TV build settings ready (portable.txt and inis\PCSX2.ini).'
    }
}
if ($installed.ContainsKey('XBOX')) {
    Set-XemuConfig $xemuDir $romsXbox $useKeyboardMouse
    Write-Host '  Xemu settings ready (portable xemu.toml).'
}
if ($installed.ContainsKey('N64')) {
    Set-Project64Config $p64Dir $romsN64 $useKeyboardMouse
    Write-Host '  Project64 settings ready (portable Config folder).'
}
if ($installed.ContainsKey('GC')) {
    $dolphinCopied = @(Set-DolphinControllerConfig)
    if ($dolphinCopied.Count -gt 0) {
        Write-Host ('  Dolphin controller files copied to %APPDATA%\Dolphin Emulator\Config: {0}.' -f ($dolphinCopied -join ', '))
    } else {
        Write-Host '  Dolphin controller files are already there; kept them.'
    }
    $dolphinConfigChanged = Set-DolphinConfig
    if ($dolphinConfigChanged) {
        Write-Host '  Dolphin settings updated (1080p internal, 2560x1440 window, background input, exit confirmation off).'
    } else {
        Write-Host '  Dolphin settings are already up to date.'
    }
    Write-Host '  Dolphin TV mode ready (the Dolphin TV patch is applied at the end of Setup).'
}
Write-Host ('  Control Type: {0}' -f $controlType)
Write-Host '  Resolution: the Arcade checks your game resolution (1080p, 1440p, 4K) each time a game starts and updates the emulator settings.'

# ------------------------------------------------------------------ emulators.json

$emulatorList = New-Object System.Collections.ArrayList
if ($installed.ContainsKey('PS2')) {
    $ps2ExePath = Join-Path $pcsx2Dir 'pcsx2-qt.exe'
    $ps2Kind = 'window'
    if ($ps2UseTv) {
        $ps2ExePath = $ps2tvExe
        $ps2Kind = 'tv'
    }
    $entry = [ordered]@{
        name = 'PS2'
        exe = $ps2ExePath
        roms = $romsPs2
        covers = $coversPs2
        kind = $ps2Kind
        exts = @('.iso', '.chd', '.img', '.bin')
        cover_url = 'https://raw.githubusercontent.com/xlenore/ps2-covers/main/covers/3d/{serial}.png'
        icon = 'ps2-icon.png'
        sstates = @((Join-Path (Split-Path -Parent $ps2ExePath) 'sstates'))
    }
    if ($ps2Kind -eq 'window') {
        $entry['pcsx2'] = $true
        $entry['auto_crop'] = $false
    } else {
        $entry['pcsx2_exe'] = (Join-Path $pcsx2Dir 'pcsx2-qt.exe')
    }
    [void]$emulatorList.Add($entry)
}
if ($installed.ContainsKey('XBOX')) {
    $entry = [ordered]@{
        name = 'Xbox'
        exe = (Join-Path $xemuDir 'xemu.exe')
        roms = $romsXbox
        covers = $coversXbox
        kind = 'tv'
        start_fullscreen = $true
        exts = @('.iso', '.xiso')
        args = @('-dvd_path', '{game}')
        cover_url = 'https://raw.githubusercontent.com/libretro-thumbnails/Microsoft_-_Xbox/master/Named_Boxarts/{title}.png'
        cover_vgs = 'xbox'
        icon = 'xbox-icon.png'
    }
    [void]$emulatorList.Add($entry)
}
if ($installed.ContainsKey('N64')) {
    $entry = [ordered]@{
        name = 'Nintendo 64'
        exe = (Join-Path $p64Dir 'Project64.exe')
        roms = $romsN64
        covers = $coversN64
        kind = 'tv'
        exts = @('.z64', '.n64', '.v64')
        args = @('{game}')
        cover_url = 'https://raw.githubusercontent.com/HarryTheTurtle/RetroArch-Nintendo-64-USA-Box-Art/master/Nintendo - Nintendo 64/Named_Boxarts/{title}.png'
        icon = 'n64-icon.png'
        auto_crop = $true
    }
    [void]$emulatorList.Add($entry)
}
if ($installed.ContainsKey('GC')) {
    $entry = [ordered]@{
        name = 'GameCube / Wii'
        exe = (Join-Path $dolphinDir 'Dolphin.exe')
        roms = $romsGc
        covers = $coversGc
        kind = 'tv'
        exts = @('.iso', '.gcm', '.rvz', '.wia', '.wbfs', '.gcz', '.ciso')
        args = @('-b', '-e', '{game}')
        cover_url = 'https://art.gametdb.com/wii/cover3DB/{lang}/{serial}.png'
        icon = 'gc-wii-controller.png'
        capture_size = @(1920, 1080)
    }
    [void]$emulatorList.Add($entry)
}
$emulatorConfig = [ordered]@{ emulators = [object[]]$emulatorList.ToArray() }
$emulatorJson = $emulatorConfig | ConvertTo-Json -Depth 10
if (-not $SkipMods) {
    $emulatorsJsonPath = Join-Path $arcadeDestDir 'emulators.json'
    Write-WithBackup $emulatorsJsonPath $emulatorJson 'Game\PS2VI\Arcade\emulators.json' $script:Utf8NoBom | Out-Null
}

# ------------------------------------------------------------------ PS2 BIOS (Step 7)

Write-Chapter 7 11 'Get the PS2 BIOS (needed by PCSX2)'
$ps2BiosReady = $false
if ($wanted -contains 'PS2') {
    $ps2BiosReady = Invoke-Ps2BiosStep $pcsx2Dir $ps2tvDir $ps2UseTv $Yes
} else {
    Write-Host '  Skipped: PS2 was not selected.'
}

# ------------------------------------------------------------------ Xbox files (Step 8)

Write-Chapter 8 11 'Get the Xbox BIOS, MCPX boot ROM and hard disk (needed by Xemu)'
$xboxReady = $false
if ($wanted -contains 'XBOX') {
    $xboxReady = Invoke-XboxFilesStep $xemuDir $romsXbox $useKeyboardMouse $Yes
} else {
    Write-Host '  Skipped: Xbox was not selected.'
}

# ------------------------------------------------------------------ ROMs (Step 9)

Write-Chapter 9 11 'Get your games (ROMs)'
$romUrl = 'https://vimm.net/vault'
Write-Host "Jason's Arcade does not include games, BIOS files, or Xbox hard-drive images."
Write-Host ('  ROM website: ' + $romUrl) -ForegroundColor Yellow
Write-Host '  On that page, select the appropriate console on the left side (PlayStation 2, Xbox, N64, GameCube or Wii).'
Write-Host '  Choose a title using the alphabet at the top, or from the popular options below.'
Write-Host '  Choose the correct file type, and check the national flag next to the release name to make sure it is the correct region.'
Write-Host '  (For example, the US flag means the game is meant for North America and is playable in English.)'
Write-Host '  Download ONE game at a time. Only download games you legally own.'
Write-Host '  Put your game files directly in these folders:'
if ($wanted -contains 'PS2') { Write-Host ('    PS2:          ' + $romsPs2 + '  (.iso .chd .img .bin)') }
if ($wanted -contains 'XBOX') { Write-Host ('    Xbox:         ' + $romsXbox + '  (XISO files only: .xiso or .xiso.iso; not raw .iso)') }
if ($wanted -contains 'N64') { Write-Host ('    Nintendo 64:  ' + $romsN64 + '  (.z64 .n64 .v64)') }
if ($wanted -contains 'GC') { Write-Host ('    GameCube/Wii: ' + $romsGc + '  (.iso .gcm .rvz .wia .wbfs .gcz .ciso)') }
if (-not $Yes) {
    $openRom = Read-Answer 'Open the ROM website in your browser now? [Y/N]'
    if ($openRom -notmatch '^(n|no)$') { Open-External $romUrl }
}

# ------------------------------------------------------------------ emulator patches (Step 10)

Write-Chapter 10 11 'Apply the emulator patches to the selected emulators'
Install-EmulatorPatches -Installed $installed -Ps2TvDir $ps2tvDir -DolphinDir $dolphinDir -XemuDir $xemuDir -Project64Dir $p64Dir -ArcadeRoot $arcadeFull

# ------------------------------------------------------------------ check

Write-Chapter 11 11 'Check and finish'
if ($installed.ContainsKey('GC')) {
    Set-DolphinConfig | Out-Null
    Set-DolphinControllerConfig | Out-Null
}
$arcadeCheck = $arcadeScript
if ($SkipMods -and -not (Test-Path -LiteralPath $arcadeCheck -PathType Leaf)) {
    $arcadeCheck = Join-Path $arcadeSourceDir 'tv_arcade.py'
}
if ($installed.ContainsKey('PS2')) {
    if (-not (Test-Path -LiteralPath (Join-Path $pcsx2Dir 'pcsx2-qt.exe') -PathType Leaf)) { Fail 'PCSX2 executable is missing after setup.' }
    if (-not (Test-Path -LiteralPath (Join-Path $pcsx2Dir 'inis\PCSX2.ini') -PathType Leaf)) { Fail 'PCSX2.ini is missing after setup.' }
    if ($ps2UseTv -and -not (Test-Path -LiteralPath (Join-Path $ps2tvDir 'pcsx2-qt.exe') -PathType Leaf)) { Fail 'PS2TV executable is missing after setup.' }
}
if ($installed.ContainsKey('GC')) {
    if (-not (Test-Path -LiteralPath (Join-Path $dolphinDir 'Dolphin.exe') -PathType Leaf)) { Fail 'Dolphin executable is missing after setup.' }
}
if ($installed.ContainsKey('XBOX')) {
    if (-not (Test-Path -LiteralPath (Join-Path $xemuDir 'xemu.exe') -PathType Leaf)) { Fail 'Xemu executable is missing after setup.' }
    if (-not (Test-Path -LiteralPath (Join-Path $xemuDir 'xemu.toml') -PathType Leaf)) { Fail 'xemu.toml is missing after setup.' }
}
if ($installed.ContainsKey('N64')) {
    if (-not (Test-Path -LiteralPath (Join-Path $p64Dir 'Project64.exe') -PathType Leaf)) { Fail 'Project64 executable is missing after setup.' }
    if (-not (Test-Path -LiteralPath (Join-Path $p64Dir 'Config\Project64.cfg') -PathType Leaf)) { Fail 'Project64.cfg is missing after setup.' }
    if (-not (Test-Path -LiteralPath (Join-Path $p64Dir 'Plugin\GFX\GLideN64\GLideN64.dll') -PathType Leaf)) { Fail 'GLideN64.dll is missing after setup.' }
}
if (-not $SkipMods) {
    if (-not (Test-Path -LiteralPath $arcadeCheck -PathType Leaf)) { Fail 'tv_arcade.py is missing after setup.' }
    if (-not (Test-Path -LiteralPath (Join-Path $gameInfo.PS2VIDir 'Arcade\emulators.json') -PathType Leaf)) { Fail 'emulators.json is missing after setup.' }
    if (-not (Test-Path -LiteralPath (Join-Path $gameInfo.PS2VIDir 'Start-Arcade.cmd') -PathType Leaf)) { Fail 'Start-Arcade.cmd is missing after setup.' }
    if (-not (Test-Path -LiteralPath (Join-Path $gameInfo.ModDir 'xinput1_4.dll') -PathType Leaf)) { Fail 'xinput1_4.dll is missing after setup.' }
    if (-not (Test-Path -LiteralPath (Join-Path $gameInfo.ModDir 'bbc_mods.dll') -PathType Leaf)) { Fail 'bbc_mods.dll is missing after setup.' }
    if (-not (Test-Path -LiteralPath (Join-Path $gameInfo.ModsDir 'custom_radio.dll') -PathType Leaf)) { Fail 'custom_radio.dll is missing after setup.' }
    $parsed = [IO.File]::ReadAllText((Join-Path $gameInfo.PS2VIDir 'Arcade\emulators.json')) | ConvertFrom-Json
    if (-not $parsed.emulators -or @($parsed.emulators).Count -eq 0) { Fail 'emulators.json has no emulators.' }
    $expectedRomsByEmu = @{ 'PS2' = $romsPs2; 'Xbox' = $romsXbox; 'Nintendo 64' = $romsN64; 'GameCube / Wii' = $romsGc }
    foreach ($e in @($parsed.emulators)) {
        if (-not (Test-Path -LiteralPath ([string]$e.exe) -PathType Leaf)) { Fail ('Configured emulator is missing: {0}' -f $e.exe) }
        if (-not (Test-Path -LiteralPath ([string]$e.roms) -PathType Container)) { Fail ('ROMS folder is missing: {0}' -f $e.roms) }
        $emuName = [string]$e.name
        if ($expectedRomsByEmu.ContainsKey($emuName)) {
            $wantRoms = Get-NormalizedPath $expectedRomsByEmu[$emuName]
            $gotRoms = ''
            try { $gotRoms = Get-NormalizedPath ([string]$e.roms) } catch { $gotRoms = [string]$e.roms }
            if ($gotRoms -ine $wantRoms) {
                Fail ('emulators.json points {0} to {1}, but this install uses {2}. Run Setup from the current install folder.' -f $emuName, $e.roms, $wantRoms)
            }
        }
    }
}
if ($installed.ContainsKey('PS2')) {
    $ps2IniPath = Join-Path $pcsx2Dir 'inis\PCSX2.ini'
    if ((Test-Path -LiteralPath $ps2IniPath -PathType Leaf) -and ([IO.File]::ReadAllText($ps2IniPath) -notmatch ('(?m)^\s*RecursivePaths\s*=\s*' + [regex]::Escape($romsPs2) + '\s*$'))) {
        Fail ('PCSX2.ini does not point to the ROMS folder: {0}' -f $romsPs2)
    }
}
if ($installed.ContainsKey('XBOX')) {
    $xemuTomlPath = Join-Path $xemuDir 'xemu.toml'
    $wantXemuLine = 'games_dir = ' + (ConvertTo-TomlString $romsXbox)
    if ((Test-Path -LiteralPath $xemuTomlPath -PathType Leaf) -and ([IO.File]::ReadAllText($xemuTomlPath) -notmatch ('(?m)^\s*' + [regex]::Escape($wantXemuLine) + '\s*$'))) {
        Fail ('xemu.toml does not point to the ROMS folder: {0}' -f $romsXbox)
    }
}
if ($installed.ContainsKey('N64')) {
    $p64CfgPath = Join-Path $p64Dir 'Config\Project64.cfg'
    $wantP64Line = 'Directory=' + $romsN64
    if ((Test-Path -LiteralPath $p64CfgPath -PathType Leaf) -and ([IO.File]::ReadAllText($p64CfgPath) -notmatch ('(?m)^\s*' + [regex]::Escape($wantP64Line) + '\s*$'))) {
        Fail ('Project64.cfg does not point to the ROMS folder: {0}' -f $romsN64)
    }
}
$badFiles = @()
$checkPaths = @()
if ($installed.ContainsKey('PS2')) { $checkPaths += (Join-Path $pcsx2Dir 'inis\PCSX2.ini') }
if ($installed.ContainsKey('N64')) { $checkPaths += @((Join-Path $p64Dir 'Config\Project64.cfg'), (Join-Path $p64Dir 'Config\NRage.ini'), (Join-Path $p64Dir 'Plugin\GFX\GLideN64\GLideN64.ini')) }
if ($installed.ContainsKey('XBOX')) { $checkPaths += (Join-Path $xemuDir 'xemu.toml') }
foreach ($p in $checkPaths) {
    if ((Test-Path -LiteralPath $p -PathType Leaf) -and ([IO.File]::ReadAllText($p) -match '\{\{')) { $badFiles += $p }
}
if ($badFiles.Count -gt 0) { Fail ('Some config files still have placeholders: {0}' -f ($badFiles -join ', ')) }

Write-Host ''
Write-Host "Jason's Arcade is ready." -ForegroundColor Green
if ($gameInfo.Type -eq 'Other') { Write-Host ('  Game:         {0}' -f $gameDisplay) }
else { Write-Host ('  Game:         {0} {1}' -f $gameInfo.Type, $gameDisplay) }
Write-Host ("  Arcade data:  {0}" -f $arcadeFull)
Write-Host ('  ROMS:         {0}' -f $romsRoot)
Write-Host ('  PS2 ROMS:     {0}' -f $romsPs2)
Write-Host ('  Xbox ROMS:    {0}' -f $romsXbox)
Write-Host ('  N64 ROMS:     {0}' -f $romsN64)
Write-Host ('  GC/Wii ROMS:  {0}' -f $romsGc)
if ($installed.ContainsKey('PS2')) {
    if ($ps2UseTv) { Write-Host '  PS2:          PS2TV build (in-TV shared memory); official PCSX2 is also installed' }
    else { Write-Host '  PS2:          PCSX2 (window capture)' }
    if ($ps2BiosReady) { Write-Host '  PS2 BIOS:     found and configured' -ForegroundColor Green }
    else { Write-Host ('  PS2 BIOS:     MISSING - add a PS2 BIOS .bin to ' + (Join-Path $pcsx2Dir 'bios') + ' and run Setup.cmd again.') -ForegroundColor Yellow }
}
if ($installed.ContainsKey('XBOX')) {
    Write-Host '  Xbox:         Xemu TV build (opens in full screen by default)'
    if ($xboxReady) { Write-Host '  Xbox files:   found and configured' -ForegroundColor Green }
    else { Write-Host ('  Xbox files:   MISSING - add the Flash ROM, MCPX boot ROM and hard disk to ' + (Join-Path $xemuDir 'bios') + ' and \hdd, then run Setup.cmd again.') -ForegroundColor Yellow }
}
if ($installed.ContainsKey('N64')) { Write-Host '  N64:          Project64 + GLideN64 TV build (no BIOS file needed)' }
if ($installed.ContainsKey('GC')) { Write-Host '  GameCube/Wii: Dolphin TV build (in-TV shared memory)' }
Write-Host ('  Control Type: {0}' -f $controlType)
Write-Divider -Before 2 -After 2
if (-not $SkipMods) {
    if ($useKeyboardMouse) {
        Write-Host '  Keyboard controls: arrows/WASD move, Enter/Space select, Backspace/Esc back, Shift+Enter fresh start.'
        Write-Host '  Controller mode can be re-enabled later by running Setup.cmd again without keyboard/mouse mode.'
    }
}
Write-Host 'Emulator resolution is set at boot to match the resolution of main game.'
if ($script:BackupRoot -and (Test-Path -LiteralPath $script:BackupRoot)) {
    Write-Host ('Old files that were replaced are backed up in {0}' -f $script:BackupRoot)
}
Write-Host ''
Write-Host 'Setup finished.'
Write-Host ''
if ($installed.ContainsKey('GC')) {
    Write-Host ''
    Write-Host 'Dolphin (GameCube / Wii): controller settings are already copied. Open Dolphin.exe by itself only if you want to change them.' -ForegroundColor Green
    Write-Host '  Controller guide for Xbox or similar controllers: ' -ForegroundColor Green -NoNewline
    Write-Host $script:DolphinControllerGuide -ForegroundColor Blue
}
Write-Host ''
Write-Host ('To get started, add your legally owned game files to the correct ROMS folders, boot up your main game using your Compatibility Layer .exe, go to your house in game, start Jason''s PS5, then press {0}.' -f $consolePress) -ForegroundColor Magenta
