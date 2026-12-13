<#
.SYNOPSIS
  Respaldo diario de Gestión Técnica en Windows (lo ejecuta la tarea "GestionTecnica-Respaldo" a las 01:30).
.DESCRIPTION
  1. Base SQLite: copia en caliente y verificada (app.herramientas.respaldo_sqlite), sin detener servicios.
     Si la base es un servidor (MariaDB, PostgreSQL, SQL Server), respalde con la herramienta de ese motor.
  2. Archivos adjuntos (fotos, documentos): robocopy /MIR hacia la carpeta de respaldo (solo copia lo nuevo).
  3. Configuración (sin el certificado privado): copia de config\*.env.
  Copie $Destino a otro servidor o cinta: un respaldo en el mismo disco no protege de una falla del disco.
#>
param(
    [string] $Dir = "C:\GestionTecnica",
    [string] $Destino = "C:\GestionTecnica\respaldos",
    [int] $Conservar = 30
)
$ErrorActionPreference = "Stop"
$env:GT_ARCHIVO_ENV = Join-Path $Dir "config\gestion.env"
$registro = Join-Path $Dir "logs\respaldo.log"
function Log($t) { "$(Get-Date -Format s) $t" | Out-File -Append -Encoding utf8 $registro }

try {
    Push-Location (Join-Path $Dir "app")
    $salida = & (Join-Path $Dir "python\Scripts\python.exe") -m app.herramientas.respaldo_sqlite --destino (Join-Path $Destino "bd") --conservar $Conservar 2>&1
    $codigo = $LASTEXITCODE
    Pop-Location
    Log "bd: codigo=$codigo $salida"
    if ($codigo -eq 1) { throw "El respaldo de la base falló" }

    robocopy (Join-Path $Dir "datos\archivos") (Join-Path $Destino "archivos") /MIR /R:2 /W:5 /NP /NFL /NDL /LOG+:"$registro" | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy falló copiando los archivos ($LASTEXITCODE)" }

    $cfg = Join-Path $Destino "config"
    New-Item -ItemType Directory -Force -Path $cfg | Out-Null
    Copy-Item (Join-Path $Dir "config\*.env") $cfg -Force
    Log "respaldo completo"
} catch {
    Log "ERROR: $_"
    # Visible en el Visor de eventos (Aplicación), para la vigilancia del servidor
    if (-not [Diagnostics.EventLog]::SourceExists("GestionTecnica")) { New-EventLog -LogName Application -Source "GestionTecnica" }
    Write-EventLog -LogName Application -Source "GestionTecnica" -EventId 9001 -EntryType Error -Message "Respaldo fallido: $_"
    exit 1
}
