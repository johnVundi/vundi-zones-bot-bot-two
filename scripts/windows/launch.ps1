<#
.SYNOPSIS
  ADR 0005: start the Vundi Zones supervisors ('run' and 'shadow'), hidden. Run at log on by the
  Startup-folder shortcut (install-autostart.ps1) and by start-bot.ps1. Safe to run twice.
#>
foreach ($name in 'run', 'shadow') {
    Start-Process powershell.exe -WindowStyle Hidden -WorkingDirectory (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) -ArgumentList @(
        '-NoProfile', '-WindowStyle', 'Hidden', '-ExecutionPolicy', 'Bypass',
        '-File', "`"$(Join-Path $PSScriptRoot 'supervise.ps1')`"", '-Name', $name
    )
}
