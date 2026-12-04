# Invoked by the native launcher after a clean desktop exit. Runs as the current user.
param([string]$Distribution, [switch]$TestMode)
$ErrorActionPreference = 'Stop'

function Get-ReclaimRegistration([string]$Name) {
    $matchesByName = @(Get-ChildItem -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss' |
        Where-Object { $_.GetValue('DistributionName') -ceq $Name })
    if ($matchesByName.Count -ne 1) { throw 'Windows could not uniquely identify this distribution for your account.' }
    $key = $matchesByName[0]
    return @{
        Name = $key.GetValue('DistributionName')
        Id = $key.PSChildName
        Version = $key.GetValue('Version')
        BasePath = $key.GetValue('BasePath')
        VhdFileName = $key.GetValue('VhdFileName')
    }
}

function Resolve-ReclaimDisk($Registration, [string]$Name) {
    if (-not $Name -or $Registration.Name -cne $Name -or $Registration.Version -ne 2 -or -not $Registration.Id) {
        throw 'A matching WSL 2 registration is required.'
    }
    $base = [string]$Registration.BasePath
    if ($base.StartsWith('\\?\')) { $base = $base.Substring(4) }
    if ($base -notmatch '^[a-zA-Z]:\\' -or $base.Substring(2) -match '[:/]|(?:^|\\)\.{1,2}(?:$|\\)') {
        throw 'The registered storage folder must be an absolute local Windows path.'
    }
    $leaf = [string]$Registration.VhdFileName
    if (-not $leaf) { $leaf = 'ext4.vhdx' }
    if ($leaf.IndexOfAny([IO.Path]::GetInvalidFileNameChars()) -ge 0 -or [IO.Path]::GetExtension($leaf) -ine '.vhdx') {
        throw 'The registered virtual disk name is invalid.'
    }
    $file = Get-Item -LiteralPath ([IO.Path]::Combine($base, $leaf)) -Force
    if ($file -isnot [IO.FileInfo]) { throw 'The registered virtual disk file could not be found.' }
    $item = $file
    while ($item) {
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'This disk uses a redirected path. Ask IT to verify the backing volume.'
        }
        if ($item -is [IO.FileInfo]) { $item = $item.Directory } else { $item = $item.Parent }
    }
    return @{ Id=$Registration.Id; Path=$file.FullName; Name=$Name }
}

function Get-ReclaimSpace($Disk) {
    # Redirected paths and mounted folders have already been excluded.
    $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($Disk.Path))
    return ('{0:N2} GiB free on {1}  |  Virtual disk file {2:N2} GiB' -f (
        $drive.AvailableFreeSpace / 1GB), $drive.Name, ((Get-Item -LiteralPath $Disk.Path -Force).Length / 1GB))
}

function Confirm-ReclaimOffline($Disk) {
    $current = Resolve-ReclaimDisk (Get-ReclaimRegistration $Disk.Name) $Disk.Name
    if ($current.Id -cne $Disk.Id -or $current.Path -ine $Disk.Path) {
        throw 'The registered disk changed. Close this window and request a new check in Bactologix.'
    }
    # Capture is the native launcher's bounded, Unicode-aware WSL probe. Listing does not start a distribution.
    $running = Capture @('--list','--running','--quiet') -Unicode
    if (@($running -split '\r?\n' | ForEach-Object { $_.Trim() }) -contains $Disk.Name) {
        throw "$($Disk.Name) is still running. Save other work in that distribution, close its windows, then choose Check again."
    }
}

function Initialize-ReclaimNative {
    if ('BactologixVirtualDisk' -as [type]) { return }
    # Modern VHDX open contract (version 2, access mask NONE). The provider opens
    # the backing store read/write for maintenance only after explicit confirmation.
    Add-Type -TypeDefinition @'
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using Microsoft.Win32.SafeHandles;
[assembly: DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
public static class BactologixVirtualDisk {
    [StructLayout(LayoutKind.Sequential)]
    struct StorageType { public uint Device; public Guid Vendor; }
    [StructLayout(LayoutKind.Sequential)]
    struct OpenParameters { public uint Version, InfoOnly, ReadOnly; public Guid Resiliency; }
    [StructLayout(LayoutKind.Explicit, Size=32)]
    struct DiskInfo {
        [FieldOffset(0)] public uint Version;
        // The native union includes ULONGLONG and starts at offset 8 on x86 and x64.
        [FieldOffset(8)] public uint Value;
    }
    [DllImport("virtdisk.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
    static extern int OpenVirtualDisk(ref StorageType type, string path, uint access, uint flags,
                                      ref OpenParameters parameters, out SafeFileHandle handle);
    [DllImport("virtdisk.dll", ExactSpelling=true)]
    static extern int GetVirtualDiskInformation(SafeFileHandle handle, ref uint size, ref DiskInfo info, IntPtr used);
    [DllImport("virtdisk.dll", ExactSpelling=true)]
    static extern int CompactVirtualDisk(SafeFileHandle handle, uint flags, IntPtr parameters, IntPtr overlapped);
    static void Check(int status) { if (status != 0) throw new Win32Exception(status); }
    static uint Query(SafeFileHandle handle, uint version) {
        var info = new DiskInfo { Version = version };
        uint size = (uint)Marshal.SizeOf(typeof(DiskInfo));
        Check(GetVirtualDiskInformation(handle, ref size, ref info, IntPtr.Zero));
        return info.Value;
    }
    static void Compact(string path) {
        var type = new StorageType { Device = 3, Vendor = new Guid("ec984aec-a0f9-47e9-901f-71415a66345b") };
        var parameters = new OpenParameters { Version = 2 };
        SafeFileHandle disk;
        Check(OpenVirtualDisk(ref type, path, 0, 0, ref parameters, out disk));
        using (disk) {
            if (Query(disk, 13) != 0) throw new InvalidOperationException("Windows still has this disk attached. Close its users and check again.");
            if (Query(disk, 7) != 3) throw new InvalidOperationException("Only a dynamically expanding virtual disk can be compacted here.");
            Check(CompactVirtualDisk(disk, 0, IntPtr.Zero, IntPtr.Zero));
        }
    }
    public static Task Start(string path) {
        return Task.Run(() => Compact(path));
    }
}
'@
}

function Get-ReclaimItNote($Disk, [string]$Name, [string]$Status) {
    $location = 'Windows could not verify the registered virtual disk path.'
    if ($Disk) { $location = "Verified disk: $($Disk.Path)" }
    return "Please help return unused Bactologix workspace space to Windows on $env:COMPUTERNAME.`r`nWSL 2 distribution: $Name`r`n$location`r`nStatus: $Status`r`nPlease verify the registered disk and that the distribution and its disk are offline, compact the expanding virtual disk using your approved Windows procedure, and check free space on its host volume."
}

function Show-ReclaimDialog([string]$Name) {
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    $form = [Windows.Forms.Form]::new()
    $form.Text = 'Bactologix | Reclaim Windows space'
    $form.StartPosition = 'CenterScreen'
    $form.Font = [Drawing.Font]::new('Segoe UI', 10)
    $form.AutoScaleMode = 'Dpi'
    $form.ClientSize = [Drawing.Size]::new(710, 440)
    $form.MinimumSize = [Drawing.Size]::new(590, 465)
    $panel = [Windows.Forms.TableLayoutPanel]::new()
    $panel.Dock = 'Fill'; $panel.Padding = [Windows.Forms.Padding]::new(20)
    $panel.ColumnCount = 1; $panel.RowCount = 6
    foreach ($mode in @('AutoSize','AutoSize','AutoSize','Percent','AutoSize','AutoSize')) {
        $row = [Windows.Forms.RowStyle]::new(); $row.SizeType = $mode
        if ($mode -eq 'Percent') { $row.Height = 100 }
        $panel.RowStyles.Add($row) | Out-Null
    }
    $form.Controls.Add($panel)
    $heading = [Windows.Forms.Label]::new()
    $heading.AutoSize = $true; $heading.Font = [Drawing.Font]::new('Segoe UI', 18, [Drawing.FontStyle]::Bold)
    $heading.Text = 'Reclaim Windows space'
    $panel.Controls.Add($heading, 0, 0)
    $intro = [Windows.Forms.Label]::new(); $intro.AutoSize = $true; $intro.Dock = 'Fill'
    $intro.Margin = [Windows.Forms.Padding]::new(3,8,3,10)
    $intro.Text = "Windows can shrink the disk file for $Name after cleanup. Keep the distribution closed until the operation finishes."
    $panel.Controls.Add($intro, 0, 1)
    $location = [Windows.Forms.TextBox]::new(); $location.ReadOnly = $true; $location.Dock = 'Fill'
    $location.AccessibleName = 'Registered virtual disk'
    $panel.Controls.Add($location, 0, 2)
    $status = [Windows.Forms.TextBox]::new()
    $status.Multiline = $true; $status.ReadOnly = $true; $status.Dock = 'Fill'
    $status.ScrollBars = 'Vertical'; $status.AccessibleName = 'Reclamation status'
    $panel.Controls.Add($status, 0, 3)
    $bar = [Windows.Forms.ProgressBar]::new(); $bar.Dock = 'Fill'; $bar.Visible = $false
    $bar.Style = 'Marquee'; $panel.Controls.Add($bar, 0, 4)
    $buttons = [Windows.Forms.FlowLayoutPanel]::new(); $buttons.AutoSize = $true; $buttons.Dock = 'Fill'
    $panel.Controls.Add($buttons, 0, 5)
    $reclaim, $refresh, $copy, $close = foreach ($caption in @('Reclaim space','Check again','Copy IT details','Close')) {
        $button = [Windows.Forms.Button]::new(); $button.Text = $caption; $button.AutoSize = $true
        $buttons.Controls.Add($button); $button
    }
    $state = @{ Disk=$null; Busy=$false; Complete=$false }
    $check = {
        $state.Busy = $true; $refresh.Enabled = $false; $reclaim.Enabled = $false
        try {
            if (-not $state.Disk) { $state.Disk = Resolve-ReclaimDisk (Get-ReclaimRegistration $Name) $Name }
            $location.Text = $state.Disk.Path
            Confirm-ReclaimOffline $state.Disk
            $status.Text = "$(Get-ReclaimSpace $state.Disk)`r`n`r`nReady. Choose Reclaim space to compact this disk. The amount Windows can reclaim depends on which blocks it can release."
            $reclaim.Enabled = $true
        } catch { $status.Text = $_.Exception.Message }
        finally { $state.Busy = $false; $refresh.Enabled = $true }
    }
    $refresh.Add_Click($check); $form.Add_Shown($check)
    $reclaim.Add_Click({
        if ($state.Busy -or $state.Complete -or -not $state.Disk) { return }
        $state.Busy=$true; $bar.Visible=$true; $reclaim.Enabled=$false; $refresh.Enabled=$false
        try {
            Confirm-ReclaimOffline $state.Disk
            $before = Get-ReclaimSpace $state.Disk
            $message = "Windows is compacting the disk for $Name. Keep this window open. Large disks can take a long time."
            $status.Text = "$message`r`n`r`nBefore: $before"
            $form.Refresh()
            Initialize-ReclaimNative
            $task = [BactologixVirtualDisk]::Start($state.Disk.Path)
            $timer = [Diagnostics.Stopwatch]::StartNew()
            $lastSecond = -1
            while (-not $task.IsCompleted) {
                $second = [int][Math]::Floor($timer.Elapsed.TotalSeconds)
                if ($second -ne $lastSecond) {
                    $lastSecond = $second
                    $status.Text = "$message`r`nElapsed: $([TimeSpan]::FromSeconds($second))`r`n`r`nBefore: $before"
                }
                [Windows.Forms.Application]::DoEvents()
                Start-Sleep -Milliseconds 160
            }
            $task.GetAwaiter().GetResult()
            $state.Complete = $true
            try { $after = Get-ReclaimSpace $state.Disk }
            catch { $after = 'Windows could not read the final free space.' }
            $status.Text = "Compaction finished. Reopen Bactologix and recheck storage.`r`n`r`nBefore: $before`r`nAfter: $after"
        } catch {
            $status.Text = $_.Exception.GetBaseException().Message + "`r`n`r`nChoose Check again to retry, or Copy IT details for your administrator."
        } finally {
            $state.Busy=$false; $bar.Visible=$false; $refresh.Enabled=-not $state.Complete
        }
    })
    $copy.Add_Click({
        $note = Get-ReclaimItNote $state.Disk $Name $status.Text
        try {
            [Windows.Forms.Clipboard]::SetText($note)
            [Windows.Forms.MessageBox]::Show($form, 'The storage details are ready to paste into your IT request.', 'Copied') | Out-Null
        } catch { $status.Text = $note }
    })
    $close.Add_Click({ $form.Close() })
    $form.Add_FormClosing({ param($sender,$eventArgs) if ($state.Busy) { $eventArgs.Cancel=$true } })
    try { $form.ShowDialog() | Out-Null } finally { $form.Dispose() }
}

if (-not $TestMode) { Show-ReclaimDialog $Distribution }
