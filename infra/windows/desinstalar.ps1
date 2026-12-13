<#
.SYNOPSIS
  Quita los servicios, reglas de firewall y la tarea de respaldo. NO borra datos, configuración ni respaldos:
  para eliminarlos, borre la carpeta a mano después de copiar lo que deba conservarse.
#>
param([string] $Dir = "C:\GestionTecnica")
$ErrorActionPreference = "Continue"
foreach ($s in Get-Service -Name "gt-*" -ErrorAction SilentlyContinue) {
    Stop-Service $s.Name -Force
    $exe = Join-Path $Dir "servicios\$($s.Name).exe"
    if (Test-Path $exe) { & $exe uninstall } else { & sc.exe delete $s.Name }
}
Get-NetFirewallRule -DisplayName "Gestion Tecnica*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
Unregister-ScheduledTask -TaskName "GestionTecnica-Respaldo" -Confirm:$false -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName "GestionTecnica-RespaldoHorario" -Confirm:$false -ErrorAction SilentlyContinue
Write-Host "Servicios quitados. Los datos siguen en $Dir\datos y los respaldos en $Dir\respaldos."
