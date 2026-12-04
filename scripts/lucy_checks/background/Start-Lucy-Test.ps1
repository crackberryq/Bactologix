# Windows PowerShell 5.1. Each invocation owns one results folder.
[CmdletBinding()]
param(
    [ValidateSet('basic','local','both')][string]$Mode = 'basic',
    [ValidateRange(1,10)][int]$Rounds = 1,
    [string]$WorkerFolder
)

$ErrorActionPreference = 'Stop'
$utf8 = New-Object System.Text.UTF8Encoding($false)
$results = Join-Path $env:LOCALAPPDATA 'Lucy-Test-Results'
$record = Join-Path $env:LOCALAPPDATA 'Bactologix-Dev\installation.json'
$runner = Join-Path $PSScriptRoot 'run.py'

# Start-Process in Windows PowerShell joins ArgumentList with spaces. Quote
# each path explicitly. None of these arguments is a directory ending in \.
function Arg([string]$value) {
    if (-not $value -or $value -match '["\x00-\x1f]' -or $value.EndsWith('\')) {
        throw 'Unexpected or missing launcher argument.'
    }
    if ($value -match '\s') { return '"' + $value + '"' }
    return $value
}

function Wsl-Path([string]$windowsPath) {
    # Read the native UTF-8 bytes directly. This preserves non-ASCII Windows
    # account names on PowerShell 5.1 even when the console uses an OEM code page.
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $wsl
    $info.Arguments = '--distribution ' + (Arg $distro) + ' --exec wslpath -u ' + (Arg $windowsPath)
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.StandardOutputEncoding = $utf8
    $info.StandardErrorEncoding = $utf8
    $proc = [Diagnostics.Process]::Start($info)
    try {
        $errors = $proc.StandardError.ReadToEndAsync()
        $path = $proc.StandardOutput.ReadToEnd().TrimEnd([char[]]"`r`n")
        $proc.WaitForExit()
        $detail = $errors.GetAwaiter().GetResult()
        if ($proc.ExitCode -ne 0 -or -not $path.StartsWith('/') -or $path -match '[\r\n]') {
            throw "WSL could not map $windowsPath. Extract the entire test ZIP onto a local Windows drive. $detail"
        }
        return $path
    } finally {
        $proc.Dispose()
    }
}

function Set-LauncherStatus([string]$message) {
    $lines = @(
        ('Lucy test | ' + $Mode + ' | ' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss')),
        '',
        $message,
        '',
        'Open progress.txt for updates and report.html for the results once available.',
        'Review share.json before sharing it. Keep raw launcher logs private.',
        'To request a stop, double-click Stop-Test.cmd here. The current question may need time to finish.',
        'You may close Explorer. Leave the extracted test files in place until the test ends.'
    )
    [IO.File]::WriteAllLines((Join-Path $folder 'Launcher-status.txt'), [string[]]$lines, $utf8)
}

if (-not $WorkerFolder) {
    if (-not (Test-Path -LiteralPath $runner -PathType Leaf)) {
        throw 'Extract the complete Lucy test ZIP before opening a launcher. run.py is missing.'
    }
    if (-not (Test-Path -LiteralPath $record -PathType Leaf)) {
        throw "Could not find the Bactologix Dev desktop installation for this Windows account. Expected $record"
    }
    $id = (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + $Mode + '-' + [Guid]::NewGuid().ToString('N').Substring(0,8)
    $folder = Join-Path $results $id
    [void][IO.Directory]::CreateDirectory($folder)
    Set-LauncherStatus 'Starting the background test.'
    $stop = @(
        '@echo off',
        'setlocal DisableDelayedExpansion',
        '> "%~dp0STOP.txt" echo Stop requested',
        'if errorlevel 1 (echo Could not write STOP.txt. & pause & exit /b 1)',
        'echo Stop requested for this test only. Check Launcher-status.txt for completion.',
        'timeout /t 3 >nul'
    )
    [IO.File]::WriteAllLines((Join-Path $folder 'Stop-Test.cmd'), [string[]]$stop, [Text.Encoding]::ASCII)
    # A separate Windows process survives the double-click console closing.
    $worker = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File ' + (Arg $PSCommandPath) +
              ' -Mode ' + $Mode + ' -Rounds ' + $Rounds + ' -WorkerFolder ' + $id
    $process = Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -ArgumentList $worker `
        -WindowStyle Hidden -WorkingDirectory $env:LOCALAPPDATA -PassThru
    Write-Host "Lucy test results are in $folder"
    Invoke-Item -LiteralPath $folder
    # Detect a worker startup failure before closing the double-click console.
    # Do not redirect a detached worker through a pipe owned by this launcher.
    if ($process.WaitForExit(1200) -and $process.ExitCode -ne 0) {
        throw "The test ended early. Open Launcher-status.txt in $folder"
    }
    exit 0
}

if ($WorkerFolder -notmatch '^\d{8}-\d{6}-(basic|local|both)-[0-9a-f]{8}$') { throw 'Invalid results folder.' }
$folder = Join-Path $results $WorkerFolder
try {
    Set-LauncherStatus 'Finding the installed Bactologix Dev Python and starting WSL.'
    $install = [IO.File]::ReadAllText($record, $utf8) | ConvertFrom-Json
    $distro = [string]$install.distro
    $python = [string]$install.python
    if (-not $distro -or -not $python.StartsWith('/')) {
        throw 'The Bactologix Dev installation record is missing its distribution or Linux Python path.'
    }
    $wsl = Join-Path $env:WINDIR 'System32\wsl.exe'
    if ([Environment]::Is64BitOperatingSystem -and -not [Environment]::Is64BitProcess) {
        $wsl = Join-Path $env:WINDIR 'Sysnative\wsl.exe'
    }
    if (-not (Test-Path -LiteralPath $wsl -PathType Leaf)) { throw 'Windows could not find wsl.exe.' }
    $scriptPath = Wsl-Path $runner
    $outputPath = Wsl-Path $folder
    $arguments = '--distribution ' + (Arg $distro) + ' --exec ' + (Arg $python) +
                 ' -u ' + (Arg $scriptPath) + ' --mode ' + $Mode + ' --rounds ' + $Rounds + ' --output ' + (Arg $outputPath)
    Set-LauncherStatus 'Running. The first question can take a little longer while Lucy starts.'
    $task = Start-Process -FilePath $wsl -ArgumentList $arguments -WindowStyle Hidden -PassThru -Wait `
        -WorkingDirectory $folder -RedirectStandardOutput (Join-Path $folder 'console.log') `
        -RedirectStandardError (Join-Path $folder 'runner-errors.log')
    $code = $task.ExitCode
    if ($code -eq 0) {
        Set-LauncherStatus 'Finished. Check the report for individual answers and scores.'
    } elseif ($code -eq 3) {
        Set-LauncherStatus 'Stopped by request or paused for available resources. Check progress.txt for the reason.'
    } else {
        Set-LauncherStatus "Test ended early (exit $code). Check progress.txt, runner-errors.log and console.log."
    }
    exit $code
} catch {
    Set-LauncherStatus ('Could not start or finish the test. ' + $_.Exception.Message)
    exit 2
}
