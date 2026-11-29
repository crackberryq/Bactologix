$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
. (Join-Path $repo 'scripts/windows/Compact-WorkspaceDisk.ps1') -TestMode
function Assert-Reclaim($Value, [string]$Message) { if (-not $Value) { throw $Message } }
function Assert-ReclaimFailure([scriptblock]$Action, [string]$Pattern) {
    $message = ''
    try { & $Action | Out-Null } catch { $message = $_.Exception.GetBaseException().Message }
    Assert-Reclaim ($message -match $Pattern) "Expected '$Pattern' but received '$message'."
}

$fixtureDir = Join-Path ([IO.Path]::GetTempPath()) ('bactologix-vhdx-test-' + [Guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $fixtureDir
try {
    $reg = @{ Name='Distro Test'; Version=2; BasePath=$fixtureDir; Id='fixture'; VhdFileName=$null }
    function Get-ReclaimRegistration { return $reg }
    $diskFile = Join-Path $fixtureDir 'ext4.vhdx'
    [IO.File]::WriteAllText($diskFile, 'fixture')
    $disk = Resolve-ReclaimDisk $reg 'Distro Test'
    Assert-Reclaim ($disk.Path -eq $diskFile) 'Wrong default disk.'
    [IO.File]::WriteAllText((Join-Path $fixtureDir 'custom name.vhdx'), 'fixture')
    $reg.VhdFileName = 'custom name.vhdx'
    $custom = Resolve-ReclaimDisk $reg 'Distro Test'
    Assert-Reclaim ($custom.Path -eq (Join-Path $fixtureDir 'custom name.vhdx')) 'Ignored WSL-registered filename.'
    $reg.BasePath = '\\?\' + $fixtureDir
    Assert-Reclaim ((Resolve-ReclaimDisk $reg 'Distro Test').Path -eq $custom.Path) 'Win32 local prefix was misread.'
    $reg.BasePath = $fixtureDir
    # Even when several alternatives are present, never infer a target by globbing or size.
    $reg.VhdFileName = $null
    $moved = Join-Path $fixtureDir 'second custom disk.vhdx'
    Move-Item -LiteralPath $diskFile -Destination $moved
    Assert-ReclaimFailure { Resolve-ReclaimDisk $reg 'Distro Test' } '.'
    Move-Item -LiteralPath $moved -Destination $diskFile
    Assert-ReclaimFailure { Resolve-ReclaimDisk $reg 'Wrong distro' } 'matching WSL 2'
    $reg.Version = 1
    Assert-ReclaimFailure { Resolve-ReclaimDisk $reg 'Distro Test' } 'matching WSL 2'
    $reg.Version = 2
    foreach ($badName in @('..\elsewhere.vhdx','\\server\share\ext4.vhdx','x:vhd.vhdx','disk.vhd','missing.vhdx')) {
        $reg.VhdFileName = $badName
        Assert-ReclaimFailure { Resolve-ReclaimDisk $reg 'Distro Test' } '.'
    }
    $reg.VhdFileName = $null
    $runningDistros = "Other-Distro`r`nDistro Test"
    function Capture([string[]]$Arguments, [switch]$Unicode) {
        Assert-Reclaim ($Unicode -and ($Arguments -join ',') -eq '--list,--running,--quiet') 'Unsafe WSL command.'
        return $runningDistros
    }
    Assert-ReclaimFailure { Confirm-ReclaimOffline $disk } 'still running'
    $runningDistros = 'Other-Distro'
    Confirm-ReclaimOffline $disk
    $reg.Id = 'registered-again'
    Assert-ReclaimFailure { Confirm-ReclaimOffline $disk } 'registered disk changed'
    $reg.Id = 'fixture'
    $reg.VhdFileName = 'custom name.vhdx'
    Assert-ReclaimFailure { Confirm-ReclaimOffline $disk } 'registered disk changed'
    $reg.VhdFileName = $null
    function Capture { throw 'WSL status unavailable' }
    Assert-ReclaimFailure { Confirm-ReclaimOffline $disk } 'WSL status unavailable'
    $note = Get-ReclaimItNote $disk 'Distro Test' 'Access denied'
    Assert-Reclaim ($note.Contains($diskFile) -and $note.Contains('Access denied')) 'IT note lacked the verified disk or error.'
    Assert-Reclaim ((Get-ReclaimSpace $disk).Contains('GiB')) 'Missing host capacity.'
    Initialize-ReclaimNative
    Assert-ReclaimFailure { [BactologixVirtualDisk]::Start($diskFile).GetAwaiter().GetResult() } '.'
    $principal = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltinRole]::Administrator)) {
        Write-Warning 'SKIPPED native expandable/fixed/attached VHDX checks: this test process cannot create test virtual disks.'
        return
    }
    # Disposable, empty disk files only. Never use a registered distribution for this test.
    $dynamicFile = Join-Path $fixtureDir 'dynamic.vhdx'
    $fixedFile = Join-Path $fixtureDir 'fixed.vhdx'
    $inputFile = Join-Path $fixtureDir 'fixture.diskpart.txt'
    $commands = @("create vdisk file=`"$dynamicFile`" maximum=32 type=expandable",
                  "create vdisk file=`"$fixedFile`" maximum=32 type=fixed", 'exit')
    # DiskPart reads its script using the Windows system code page. A UTF-16
    # BOM makes it print command help instead of creating the fixtures.
    [IO.File]::WriteAllLines($inputFile, $commands, [Text.Encoding]::Default)
    $output = & (Join-Path ([Environment]::SystemDirectory) 'diskpart.exe') /s $inputFile
    Assert-Reclaim ($LASTEXITCODE -eq 0 -and [IO.File]::Exists($dynamicFile) -and [IO.File]::Exists($fixedFile)) (
        "Could not create temporary test disks: " + ($output -join ' '))
    [BactologixVirtualDisk]::Start($dynamicFile).GetAwaiter().GetResult()
    Assert-ReclaimFailure { [BactologixVirtualDisk]::Start($fixedFile).GetAwaiter().GetResult() } 'dynamically expanding'
    $mounted = Mount-DiskImage -ImagePath $dynamicFile -NoDriveLetter -Access ReadOnly -PassThru -ErrorAction Stop
    try {
        Assert-Reclaim $mounted.Attached 'The fixture did not attach.'
        Assert-ReclaimFailure { [BactologixVirtualDisk]::Start($dynamicFile).GetAwaiter().GetResult() } '.'
    } finally { Dismount-DiskImage -ImagePath $dynamicFile -ErrorAction Stop | Out-Null }
    Write-Output 'Windows reclaim safeguards and native virtual disk smoke tests passed.'
} finally { Remove-Item -LiteralPath $fixtureDir -Force -Recurse }
