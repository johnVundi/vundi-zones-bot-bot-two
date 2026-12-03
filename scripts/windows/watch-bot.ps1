<#
.SYNOPSIS
  ADR 0005: follow the newest Vundi Zones log. Ctrl+C here only stops watching.

    powershell -File scripts\windows\watch-bot.ps1             # order engine
    powershell -File scripts\windows\watch-bot.ps1 shadow      # paper signals
    powershell -File scripts\windows\watch-bot.ps1 supervisor  # restarts and exits
#>
param([ValidateSet('run', 'shadow', 'supervisor')][string]$Name = 'run')
$Repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Logs = Join-Path $Repo '.artifacts\vzn-demo\logs'
$file = if ($Name -eq 'supervisor') { Get-Item (Join-Path $Logs 'supervisor.log') -ErrorAction SilentlyContinue }
        else { Get-ChildItem $Logs -Filter "$Name-*.log" -ErrorAction SilentlyContinue |
               Sort-Object LastWriteTime -Descending | Select-Object -First 1 }
if (-not $file) { Write-Host "No $Name log yet in $Logs"; return }
Write-Host "Following $($file.FullName)  (Ctrl+C stops watching only)" -ForegroundColor Cyan
Get-Content $file.FullName -Tail 30 -Wait
