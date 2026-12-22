<#
.SYNOPSIS
  Watches the computer's load while a Claude coordinator works, so a freeze can be reproduced safely (cenk-base 0.7.1).

.DESCRIPTION
  Start it in its own PowerShell window BEFORE the step that froze the computer (for example nudging the
  coordinator). Every few seconds it writes one CSV line: free memory, free commit (what Task Manager needs to start),
  CPU, the total handle count and how many claude, node, python, sh/bash, git, conhost, chrome and java processes run.
  The file is in %TEMP%, named cenk-load-watch-<time>.csv, and is kept after a freeze for the next look.

  With -Brake it also stops the known heavy test runs (tests/parallel.py, tests/run.sh, tests/commands.py) with their
  whole process tree when free commit falls under -MinFreeCommitPct or the short-lived processes (python, sh, bash,
  git, conhost) pass -MaxShortLived. It stops nothing else: no Claude session, no Chrome, no app of the person's.
  Without -Brake it only writes the log.

  It runs at above-normal priority so it keeps writing while the rest of the computer is busy. It ends by itself after
  -Minutes, or with Ctrl+C.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File load-watch.ps1 -Brake
  powershell -ExecutionPolicy Bypass -File load-watch.ps1 -IntervalSeconds 2 -Minutes 30
#>
param(
  [int]$IntervalSeconds = 5,
  [int]$Minutes = 90,
  [switch]$Brake,
  [int]$MaxShortLived = 150,
  [int]$MinFreeCommitPct = 10
)

$ErrorActionPreference = 'Continue'
try { (Get-Process -Id $PID).PriorityClass = 'AboveNormal' } catch { }

$log = Join-Path $env:TEMP ("cenk-load-watch-{0}.csv" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
$names = 'claude', 'node', 'python', 'sh', 'bash', 'git', 'conhost', 'chrome', 'java'
$shortLived = 'python', 'sh', 'bash', 'git', 'conhost'
$heavy = 'parallel\.py|tests[\\/]+run\.sh|commands\.py'
"time,free_mem_mb,free_commit_mb,commit_limit_mb,free_commit_pct,cpu_pct,handles," + ($names -join ',') + ",brake" |
  Out-File -FilePath $log -Encoding utf8
Write-Host "load-watch: writing $log every $IntervalSeconds s for $Minutes min$(if ($Brake) { ', brake on' } else { '' })"

$end = (Get-Date).AddMinutes($Minutes)
$lastBrake = [datetime]::MinValue
while ((Get-Date) -lt $end) {
  $brakeNote = ''
  try {
    $os = Get-CimInstance Win32_OperatingSystem
    $freeMem = [math]::Round($os.FreePhysicalMemory / 1KB)
    $freeCommit = [math]::Round($os.FreeVirtualMemory / 1KB)
    $limit = [math]::Round($os.TotalVirtualMemorySize / 1KB)
    $pct = if ($limit -gt 0) { [math]::Round(100 * $freeCommit / $limit) } else { 0 }
    $cpu = (Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average
    $procs = Get-Process
    $handles = ($procs | Measure-Object -Property HandleCount -Sum).Sum
    $counts = foreach ($n in $names) { @($procs | Where-Object { $_.ProcessName -ieq $n }).Count }
    $short = @($procs | Where-Object { $shortLived -contains $_.ProcessName.ToLower() }).Count

    if ($Brake -and (($pct -lt $MinFreeCommitPct) -or ($short -gt $MaxShortLived)) -and
        ((Get-Date) - $lastBrake).TotalSeconds -gt 30) {
      $lastBrake = Get-Date
      $targets = Get-CimInstance Win32_Process |
        Where-Object { $_.CommandLine -and $_.CommandLine -match $heavy -and $_.ProcessId -ne $PID }
      $stopped = @()
      foreach ($t in $targets) {
        & taskkill.exe /T /F /PID $t.ProcessId *> $null
        $stopped += $t.ProcessId
      }
      $why = if ($pct -lt $MinFreeCommitPct) { "free commit $pct%" } else { "$short short-lived processes" }
      $brakeNote = "brake: $why; stopped $($stopped.Count) heavy test process tree(s)"
      Write-Host "load-watch: $brakeNote"
    }
    $line = @((Get-Date -Format 'HH:mm:ss'), $freeMem, $freeCommit, $limit, $pct, $cpu, $handles) + $counts + @($brakeNote)
    ($line -join ',') | Out-File -FilePath $log -Append -Encoding utf8
  } catch {
    ("{0},error: {1}" -f (Get-Date -Format 'HH:mm:ss'), $_.Exception.Message) | Out-File -FilePath $log -Append -Encoding utf8
  }
  Start-Sleep -Seconds $IntervalSeconds
}
Write-Host "load-watch: done, log in $log"
