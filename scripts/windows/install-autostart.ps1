<#
.SYNOPSIS
  ADR 0005: run Vundi Zones (order engine + shadow) automatically in the background at log on,
  kept alive by supervisors. A shortcut in the Startup folder, like Bot 1. Run once from the repo:

    powershell -ExecutionPolicy Bypass -File scripts\windows\install-autostart.ps1
    powershell -ExecutionPolicy Bypass -File scripts\windows\install-autostart.ps1 -Uninstall
#>
param([switch]$Uninstall)

$ErrorActionPreference = 'Stop'
$Repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$State = Join-Path $Repo '.artifacts\vzn-demo'
$Shortcut = Join-Path ([Environment]::GetFolderPath('Startup')) 'Vundi Zones bot.lnk'

if ($Uninstall) {
    & (Join-Path $PSScriptRoot 'stop-bot.ps1')
    Remove-Item $Shortcut -ErrorAction SilentlyContinue
    Write-Host 'Autostart removed.'
    return
}

$supervisors = Get-CimInstance Win32_Process -Filter "Name = 'powershell.exe' OR Name = 'pwsh.exe'" |
    Where-Object { $_.CommandLine -match 'supervise\.ps1' -and $_.CommandLine -match [regex]::Escape($Repo) }
if ($supervisors) {
    Write-Host 'Vundi Zones is already running in the background. Nothing to do.' -ForegroundColor Green
    Write-Host 'Watch:  powershell -File scripts\windows\watch-bot.ps1        (shadow: add  shadow)'
    Write-Host 'Restart: run stop-bot.ps1, then start-bot.ps1'
    return
}
$running = Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'uv.exe'" |
    Where-Object { $_.CommandLine -match 'vundi_zones\.app|vundi-zones' }
if ($running) {
    Write-Host 'Vundi Zones is still running in a PowerShell window (run or shadow). Press Ctrl+C there first, then run this again.' -ForegroundColor Yellow
    return
}
if (-not (Test-Path (Join-Path $Repo '.venv\Scripts\python.exe'))) {
    Write-Host 'No .venv yet. Run: uv sync --extra mt5   then run this again.' -ForegroundColor Yellow
    return
}
if (-not (Test-Path (Join-Path $Repo 'config\bot.toml'))) {
    Write-Host 'config\bot.toml is missing.' -ForegroundColor Yellow
    return
}
New-Item -ItemType Directory -Force -Path $State | Out-Null
Remove-Item (Join-Path $State 'supervisor.stop') -ErrorAction SilentlyContinue
$launcher = Join-Path $PSScriptRoot 'launch.ps1'
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($Shortcut)
$link.TargetPath = 'powershell.exe'
$link.Arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$launcher`""
$link.WorkingDirectory = $Repo
$link.WindowStyle = 7
$link.Description = 'Vundi Zones demo bot (ADR 0005)'
$link.Save()
Write-Host "Startup shortcut: $Shortcut"
& $launcher
Write-Host 'Started in the background: order engine + shadow (hidden, restarted if they stop).'
Write-Host ''
Write-Host 'Watch:  powershell -File scripts\windows\watch-bot.ps1        (shadow: add  shadow)'
Write-Host 'Stop:   powershell -File scripts\windows\stop-bot.ps1'
