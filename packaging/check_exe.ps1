# Checks the built Windows program: run by the release workflow after PyInstaller.
#
#   powershell -File packaging/check_exe.ps1 -Exe dist/trs398.exe -Version 1.4.0
#
# 1. The program carries the package data (the JSON tables and the output lab page) and the app's modules.
# 2. It starts and opens the desktop app's window, whose title names the version. A program that fails to start
#    shows an "Unhandled exception" message box instead, which this check reports.

param(
    [Parameter(Mandatory)] [string] $Exe,
    [Parameter(Mandatory)] [string] $Version,
    [int] $TimeoutSeconds = 90
)
$ErrorActionPreference = "Stop"
$Exe = (Resolve-Path $Exe).Path

$listing = & pyi-archive_viewer --recursive --brief $Exe | ForEach-Object { $_.Trim() -replace "\\", "/" }
if ($LASTEXITCODE -ne 0) { throw "pyi-archive_viewer failed on $Exe" }
$required = @("trs398/web/output_lab.html", "trs398/data/photon_kq_rev1.json", "trs398/data/electron_kq_rev1.json",
              "trs398/data/recombination_rev1.json", "trs398.gui", "trs398.lab", "trs398.pdf")
$missing = $required | Where-Object { $listing -notcontains $_ }
if ($missing) { throw "missing from ${Exe}: $($missing -join ', ')" }
Write-Host "Contents: the $($required.Count) files and modules checked are there."

$started = Start-Process -FilePath $Exe -PassThru

function Get-ProgramProcesses {
    # The one-file program runs as two processes: the one started, which unpacks it, and the app, its child.
    $ids = @($started.Id) + @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($started.Id)" |
        ForEach-Object { $_.ProcessId })
    $ids | ForEach-Object { Get-Process -Id $_ -ErrorAction SilentlyContinue }
}

$title = "*trs398 $Version"
$found = $null
try {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while (-not $found -and (Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 1
        $windows = Get-ProgramProcesses | Where-Object { $_.MainWindowTitle }
        $failed = $windows | Where-Object { $_.MainWindowTitle -match "exception|error" } | Select-Object -First 1
        if ($failed) { throw "the program failed to start: a window titled '$($failed.MainWindowTitle)' opened" }
        $found = $windows | Where-Object { $_.MainWindowTitle -like $title } | Select-Object -First 1
        if (-not $found -and $started.HasExited) { throw "the program exited with code $($started.ExitCode)" }
    }
    if (-not $found) { throw "no window titled '$title' after $TimeoutSeconds s" }
    Write-Host "Started: '$($found.MainWindowTitle)'."
}
finally {
    Get-ProgramProcesses | Stop-Process -Force -ErrorAction SilentlyContinue
}
