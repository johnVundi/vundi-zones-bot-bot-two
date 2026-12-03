<#
.SYNOPSIS
  ADR 0005: stop Vundi Zones (order engine + shadow) and keep it stopped until start-bot.ps1.
  Open positions keep their server-side stop and target; the 20:00 UTC time exit needs the engine.
  To stop only NEW orders while it keeps running, create .artifacts\vzn-demo\STOP instead.
#>
$ErrorActionPreference = 'Stop'
$Repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$State = Join-Path $Repo '.artifacts\vzn-demo'
New-Item -ItemType Directory -Force -Path $State | Out-Null
Set-Content (Join-Path $State 'supervisor.stop') -Value (Get-Date).ToUniversalTime().ToString('u')
Get-CimInstance Win32_Process -Filter "Name = 'powershell.exe'" |
    Where-Object { $_.CommandLine -match 'vundi-zones-bot-bot-two' -and $_.CommandLine -match 'supervise\.ps1' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'uv.exe'" |
    Where-Object { $_.CommandLine -match 'vundi_zones\.app|vundi-zones' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Write-Host 'Vundi Zones stopped. Bot 1 and both MT5 terminals were not touched. Restart: start-bot.ps1'
