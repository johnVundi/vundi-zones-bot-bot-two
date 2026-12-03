<#
.SYNOPSIS
  ADR 0005 supervisor: keeps one Vundi Zones process ('run' = order engine, 'shadow' = paper
  signals) running in the background. Same design as Bot 1's ADR 0068 supervisor.

.DESCRIPTION
  * Started hidden by launch.ps1 (Startup-folder shortcut from install-autostart.ps1).
  * One supervisor per name: a second copy exits at once.
  * Restarts the process if it exits or crashes: 30 s, doubling to 15 min; reset after 30 min up.
  * Starts Bot 2's own MT5 (C:\MT5\VundiZones, portable) if it is not running. Bot 1's terminal
    is never started, stopped or touched.
  * Never restarts after stop-bot.ps1 (it writes .artifacts\vzn-demo\supervisor.stop).
  * Output goes to .artifacts\vzn-demo\logs\<name>-<timestamp>.log (14 days kept).
  It changes no trading rule or limit.
#>
param([Parameter(Mandatory)][ValidateSet('run', 'shadow')][string]$Name)

$ErrorActionPreference = 'Stop'
$Repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$State = Join-Path $Repo '.artifacts\vzn-demo'
$Logs = Join-Path $State 'logs'
$StopFile = Join-Path $State 'supervisor.stop'
$Mt5 = 'C:\MT5\VundiZones\terminal64.exe'
New-Item -ItemType Directory -Force -Path $Logs | Out-Null
Set-Location $Repo
$env:PYTHONUNBUFFERED = '1'
$env:PYTHONUTF8 = '1'

$Python = Join-Path $Repo '.venv\Scripts\python.exe'
$Commands = @{
    run    = @('-m', 'vundi_zones.app', 'run')
    shadow = @('-m', 'vundi_zones.app', 'shadow')
}

function Write-Supervisor([string]$Text) {
    $line = '{0:u} [{1}] {2}' -f (Get-Date).ToUniversalTime(), $Name, $Text
    foreach ($try in 1..20) {
        try {
            Add-Content -Path (Join-Path $Logs 'supervisor.log') -Value $line -Encoding utf8 -ErrorAction Stop
            return
        } catch { Start-Sleep -Milliseconds (50 * $try) }
    }
}

function Start-Mt5IfNeeded {
    $mine = Get-Process -Name terminal64 -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $Mt5 }
    if ($mine) { return }
    if (-not (Test-Path $Mt5)) { Write-Supervisor "Bot 2 MT5 not found at $Mt5"; return }
    Write-Supervisor "starting Bot 2 MT5: $Mt5 /portable"
    Start-Process -FilePath $Mt5 -ArgumentList '/portable' | Out-Null
    Start-Sleep -Seconds 60  # let it log in
}

function Remove-OldLogs {
    Get-ChildItem $Logs -Filter "$Name-*.log*" -ErrorAction SilentlyContinue |
        Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-14) } |
        Remove-Item -ErrorAction SilentlyContinue
}

if ($Name -eq 'shadow') { Start-Sleep -Seconds 20 }  # after MT5 and the order engine
$mutex = New-Object System.Threading.Mutex($false, "VundiZones-Supervisor-$Name")
try { $owned = $mutex.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $owned = $true }
if (-not $owned) { Write-Supervisor 'another supervisor is already running; exiting'; exit 0 }

$delay = 30
Write-Supervisor "supervisor started (repo $Repo)"
while ($true) {
    try {
        if (Test-Path $StopFile) { Write-Supervisor 'stop file present; supervisor exiting'; break }
        Start-Mt5IfNeeded
        Remove-OldLogs
        $stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMdd-HHmmss')
        $out = Join-Path $Logs "$Name-$stamp.log"
        $started = Get-Date
        Write-Supervisor "launch -> $out"
        $process = Start-Process -FilePath $Python -ArgumentList $Commands[$Name] -WorkingDirectory $Repo `
            -WindowStyle Hidden -PassThru -RedirectStandardOutput $out -RedirectStandardError "$out.err"
        $null = $process.Handle
        Write-Supervisor "running as process $($process.Id)"
        $process.WaitForExit()
        $code = $process.ExitCode
        $minutes = [math]::Round(((Get-Date) - $started).TotalMinutes, 1)
        Write-Supervisor "exited with code $code after $minutes min"
        if (Test-Path $StopFile) { Write-Supervisor 'stop requested; not restarting'; break }
        if ($minutes -ge 30) { $delay = 30 }
        Write-Supervisor "restarting in $delay s"
        Start-Sleep -Seconds $delay
        $delay = [math]::Min($delay * 2, 900)
    } catch {
        Write-Supervisor "SUPERVISOR ERROR: $($_.Exception.Message) at line $($_.InvocationInfo.ScriptLineNumber); retrying in 60 s"
        Start-Sleep -Seconds 60
    }
}
$mutex.ReleaseMutex()
