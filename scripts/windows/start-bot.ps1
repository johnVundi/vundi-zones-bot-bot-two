<#
.SYNOPSIS
  ADR 0005: clear a supervisor stop request and start Vundi Zones in the background now.
#>
$ErrorActionPreference = 'Stop'
$Repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Remove-Item (Join-Path $Repo '.artifacts\vzn-demo\supervisor.stop') -ErrorAction SilentlyContinue
& (Join-Path $PSScriptRoot 'launch.ps1')
Write-Host 'Vundi Zones started in the background (order engine + shadow).'
Write-Host 'Watch:  powershell -File scripts\windows\watch-bot.ps1        (or: watch-bot.ps1 shadow)'
