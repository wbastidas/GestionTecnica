<#
.SYNOPSIS
  Actualiza Gestión Técnica a una versión nueva sin cortar el servicio (instancia por instancia).
.DESCRIPTION
  1. Respaldo previo (respaldo.ps1).
  2. Copia el código nuevo y la PWA; instala dependencias nuevas.
  3. Detiene el programador y aplica las migraciones de base de datos.
  4. Reinicia las instancias de la API una por una: Caddy envía el tráfico a las demás mientras tanto.
  Si una migración falla no se reinicia nada: restaure el respaldo (docs/windows-server.md, sección 9).
.EXAMPLE
  .\actualizar.ps1 -Paquete D:\gestion-tecnica-1.3.0
#>
param(
    [Parameter(Mandatory)] [string] $Paquete,
    [string] $Dir = "C:\GestionTecnica",
    [string] $Wheels
)
$ErrorActionPreference = "Stop"
$py = Join-Path $Dir "python\Scripts\python.exe"
$env:GT_ARCHIVO_ENV = Join-Path $Dir "config\gestion.env"

Write-Host "==> Respaldo previo"
& (Join-Path $Dir "bin\respaldo.ps1") -Dir $Dir
if ($LASTEXITCODE -ne 0) { throw "El respaldo previo falló: no se actualiza." }

Write-Host "==> Código y PWA"
robocopy (Join-Path $Paquete "backend") (Join-Path $Dir "app") /MIR /XD __pycache__ tests .pytest_cache datos-locales /XF .env *.pyc /NFL /NDL /NJH /NJS | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy falló ($LASTEXITCODE)" }
$pip = @("-m", "pip", "install", "--disable-pip-version-check", "--no-input")
if ($Wheels) { $pip += @("--no-index", "--find-links", $Wheels) }
& $py @pip --editable "$Dir\app[sig]"
if ($LASTEXITCODE -ne 0) { throw "pip falló" }

Write-Host "==> Migraciones"
Stop-Service gt-programador
Push-Location (Join-Path $Dir "app")
try {
    & $py -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "La migración falló: restaure el respaldo antes de reiniciar." }
    & $py -m app.seed.base
} finally { Pop-Location }

Write-Host "==> Reinicio escalonado de la API"
$apis = Get-Service -Name "gt-api-*" | Sort-Object Name
foreach ($s in $apis) {
    Restart-Service $s.Name
    $puerto = 8000 + [int]($s.Name -replace "gt-api-", "")
    $ok = $false
    foreach ($i in 1..30) {
        Start-Sleep -Seconds 2
        try { if ((Invoke-RestMethod "http://127.0.0.1:$puerto/api/salud" -TimeoutSec 5).estado -eq "ok") { $ok = $true; break } } catch {}
    }
    if (-not $ok) { throw "$($s.Name) no volvió a responder: revise $Dir\logs\$($s.Name).err.log" }
    Write-Host "    $($s.Name) ok"
}
# La PWA se cambia al final: los navegadores reciben la versión nueva cuando la API ya la atiende
robocopy (Join-Path $Paquete "frontend\dist") (Join-Path $Dir "web") /MIR /NFL /NDL /NJH /NJS | Out-Null
Copy-Item (Join-Path $Paquete "infra\windows\caddy\Caddyfile") (Join-Path $Dir "proxy\Caddyfile") -Force
Copy-Item (Join-Path $Paquete "infra\windows\caddy\exclusiones-crs.conf") (Join-Path $Dir "proxy\exclusiones-crs.conf") -Force
& (Join-Path $Dir "bin\caddy.exe") reload --config (Join-Path $Dir "proxy\Caddyfile") --adapter caddyfile --envfile (Join-Path $Dir "config\proxy.env")
Start-Service gt-programador
Write-Host "==> Actualización completa"
