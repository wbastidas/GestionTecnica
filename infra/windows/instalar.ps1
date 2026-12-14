<#
.SYNOPSIS
  Instala (o reinstala sin perder datos) Gestión Técnica en Windows Server 2016/2019/2022/2025, sin Docker.

.DESCRIPTION
  Crea la estructura de carpetas, el entorno de Python, la configuración con claves aleatorias, la base de datos
  (migraciones), los servicios de Windows (WinSW), los permisos (cuentas virtuales de servicio, sin contraseñas),
  las reglas de firewall y la tarea de respaldo diario. Es idempotente: se puede volver a ejecutar; nunca borra
  datos ni sobrescribe la configuración existente.

  Requisitos previos (ver docs/windows-server.md, sección 2):
    - Python 3.12 o 3.13 de python.org (para todos los usuarios), con el lanzador "py".
    - Paquete de la versión: carpeta con backend\, frontend\dist\, infra\ (este repositorio con el frontend compilado).
    - bin\caddy.exe (infra\windows\compilar-caddy.ps1) y bin\WinSW-x64.exe (WinSW 2.12) en la carpeta del paquete.
    - Certificado TLS en PEM (servidor.crt con la cadena y servidor.key) emitido por la CA corporativa.
    - Opcional, servidor sin Internet: carpeta "wheels" con los paquetes de Python (pip download, ver la guía).

.EXAMPLE
  .\instalar.ps1 -Paquete D:\gestion-tecnica-1.2.0 -Dominio gestion.cnel.local -Instancias 4 `
      -Certificado D:\tls\servidor.crt -Clave D:\tls\servidor.key
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string] $Paquete,
    [Parameter(Mandatory)] [string] $Dominio,
    [string] $Dir = "C:\GestionTecnica",
    [ValidateRange(1, 16)] [int] $Instancias = [Math]::Min(4, [Environment]::ProcessorCount),
    [string] $Certificado,
    [string] $Clave,
    [string] $Python = "3.12",
    [string] $Wheels,
    [switch] $ConLector,
    [switch] $SinIniciar
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

function Paso($texto) { Write-Host "`n==> $texto" -ForegroundColor Cyan }
function Aviso($texto) { Write-Host "    ! $texto" -ForegroundColor Yellow }

# --- 0. Comprobaciones ------------------------------------------------------------------------------------------
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Ejecute PowerShell como Administrador."
}
foreach ($ruta in @("backend\app", "backend\alembic", "frontend\dist\index.html", "infra\windows\caddy\Caddyfile",
                    "bin\caddy.exe", "bin\WinSW-x64.exe")) {
    if (-not (Test-Path (Join-Path $Paquete $ruta))) { throw "Falta $ruta en el paquete $Paquete" }
}
$py = (Get-Command py -ErrorAction SilentlyContinue)
if (-not $py) { throw "No se encontró el lanzador 'py' de Python. Instale Python $Python de python.org para todos los usuarios." }
& py "-$Python" -c "import sys, sqlite3; assert sys.version_info >= (3, 12); assert sqlite3.sqlite_version_info >= (3, 35)"
if ($LASTEXITCODE -ne 0) { throw "Se requiere Python $Python (3.12+) con SQLite 3.35+." }

# --- 1. Carpetas ------------------------------------------------------------------------------------------------
Paso "Carpetas en $Dir"
$carpetas = "app", "web", "proxy", "proxy\sitios", "config", "config\tls", "config\secretos", "datos", "datos\archivos",
            "datos\cuarentena", "logs", "bin", "servicios", "respaldos"
foreach ($c in $carpetas) { New-Item -ItemType Directory -Force -Path (Join-Path $Dir $c) | Out-Null }

# --- 2. Archivos de la versión (código, PWA, proxy) ------------------------------------------------------------
Paso "Copiando la aplicación"
robocopy (Join-Path $Paquete "backend") (Join-Path $Dir "app") /MIR /XD __pycache__ tests .pytest_cache datos-locales /XF .env *.pyc /NFL /NDL /NJH /NJS | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy falló copiando el backend ($LASTEXITCODE)" }
robocopy (Join-Path $Paquete "frontend\dist") (Join-Path $Dir "web") /MIR /NFL /NDL /NJH /NJS | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy falló copiando la PWA ($LASTEXITCODE)" }
Copy-Item (Join-Path $Paquete "infra\windows\caddy\Caddyfile") (Join-Path $Dir "proxy\Caddyfile") -Force
Copy-Item (Join-Path $Paquete "infra\windows\caddy\exclusiones-crs.conf") (Join-Path $Dir "proxy\exclusiones-crs.conf") -Force
Copy-Item (Join-Path $Paquete "infra\windows\caddy\sitios\*") (Join-Path $Dir "proxy\sitios") -Force
Copy-Item (Join-Path $Paquete "bin\caddy.exe") (Join-Path $Dir "bin\caddy.exe") -Force
Copy-Item (Join-Path $Paquete "infra\windows\*.ps1") (Join-Path $Dir "bin") -Force

# --- 3. Python --------------------------------------------------------------------------------------------------
Paso "Entorno de Python"
$venv = Join-Path $Dir "python"
if (-not (Test-Path "$venv\Scripts\python.exe")) { & py "-$Python" -m venv $venv }
$pip = @("-m", "pip", "install", "--disable-pip-version-check", "--no-input")
if ($Wheels) { $pip += @("--no-index", "--find-links", $Wheels) }
& "$venv\Scripts\python.exe" @pip --upgrade pip
# Instalación editable: el código vive en $Dir\app (los servicios lo ejecutan desde allí) y pip solo trae dependencias
& "$venv\Scripts\python.exe" @pip --editable "$Dir\app[sig]"
if ($LASTEXITCODE -ne 0) { throw "pip no pudo instalar las dependencias" }

# --- 4. Configuración (solo la primera vez) -----------------------------------------------------------------------
Paso "Configuración"
function ClaveAleatoria([int] $bytes = 48) {
    $b = New-Object byte[] $bytes
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    $s = [Convert]::ToBase64String($b) -replace '[+/=]', ''
    return $s.Substring(0, [Math]::Min(48, $s.Length))
}
$envApp = Join-Path $Dir "config\gestion.env"
if (-not (Test-Path $envApp)) {
    $txt = Get-Content (Join-Path $Paquete "infra\windows\config\gestion.env.ejemplo") -Raw -Encoding UTF8
    $txt = $txt -replace "C:/GestionTecnica", ($Dir -replace "\\", "/")
    $txt = $txt -replace "gestion\.cnel\.local", $Dominio
    $txt = $txt -replace "GT_SECRET_KEY=GENERAR", "GT_SECRET_KEY=$(ClaveAleatoria 48)"
    $txt = $txt -replace "GT_WHATSAPP_HMAC_SECRET=GENERAR", "GT_WHATSAPP_HMAC_SECRET=$(ClaveAleatoria 48)"
    [IO.File]::WriteAllText($envApp, $txt, (New-Object Text.UTF8Encoding $false))
    Aviso "Revise $envApp (identidad OIDC, conectores) antes de abrir el sistema a los usuarios."
} else { Write-Host "    $envApp ya existe: se conserva." }

$envProxy = Join-Path $Dir "config\proxy.env"
$upstreams = (1..$Instancias | ForEach-Object { "127.0.0.1:$(8000 + $_)" }) -join " "
if (-not (Test-Path $envProxy)) {
    $txt = Get-Content (Join-Path $Paquete "infra\windows\config\proxy.env.ejemplo") -Raw -Encoding UTF8
    $txt = $txt -replace "C:/GestionTecnica", ($Dir -replace "\\", "/")
    $txt = $txt -replace "gestion\.cnel\.local", $Dominio
    [IO.File]::WriteAllText($envProxy, $txt, (New-Object Text.UTF8Encoding $false))
}
# La lista de instancias siempre refleja -Instancias
$lineas = Get-Content $envProxy -Encoding UTF8 | ForEach-Object { if ($_ -match '^GT_API_UPSTREAMS=') { "GT_API_UPSTREAMS=$upstreams" } else { $_ } }
[IO.File]::WriteAllLines($envProxy, $lineas, (New-Object Text.UTF8Encoding $false))

if ($Certificado) { Copy-Item $Certificado (Join-Path $Dir "config\tls\servidor.crt") -Force }
if ($Clave) { Copy-Item $Clave (Join-Path $Dir "config\tls\servidor.key") -Force }
if (-not (Test-Path (Join-Path $Dir "config\tls\servidor.key"))) {
    Aviso "No hay certificado en config\tls\: el proxy no arrancará hasta copiar servidor.crt y servidor.key."
}

# --- 5. Base de datos ----------------------------------------------------------------------------------------------
Paso "Base de datos (migraciones y datos base)"
$env:GT_ARCHIVO_ENV = $envApp
Push-Location (Join-Path $Dir "app")
try {
    & "$venv\Scripts\python.exe" -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Las migraciones fallaron" }
    & "$venv\Scripts\python.exe" -m app.seed.base
    if ($LASTEXITCODE -ne 0) { throw "La carga de datos base falló" }
} finally { Pop-Location }

# --- 6. Servicios ----------------------------------------------------------------------------------------------------
Paso "Servicios de Windows"
$winsw = Join-Path $Paquete "bin\WinSW-x64.exe"
function InstalarServicio([string] $id, [string] $plantilla, [hashtable] $valores) {
    $xml = Get-Content (Join-Path $Paquete "infra\windows\servicios\$plantilla") -Raw -Encoding UTF8
    foreach ($k in $valores.Keys) { $xml = $xml.Replace("@$k@", $valores[$k]) }
    $exe = Join-Path $Dir "servicios\$id.exe"
    $existe = Get-Service -Name $id -ErrorAction SilentlyContinue
    if ($existe) { Stop-Service $id -Force -ErrorAction SilentlyContinue; & $exe uninstall | Out-Null }
    Copy-Item $winsw $exe -Force
    [IO.File]::WriteAllText((Join-Path $Dir "servicios\$id.xml"), $xml, (New-Object Text.UTF8Encoding $false))
    & $exe install | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "No se pudo instalar el servicio $id" }
    # Cuenta virtual propia (NT SERVICE\<id>): sin contraseña, sin inicio de sesión interactivo, permisos mínimos
    & sc.exe config $id obj= "NT SERVICE\$id" password= "" | Out-Null
    return "NT SERVICE\$id"
}
$cuentas = @()
$cuentas += InstalarServicio "gt-programador" "gt-programador.xml.plantilla" @{ DIR = $Dir }
foreach ($n in 1..$Instancias) {
    $cuentas += InstalarServicio "gt-api-$n" "gt-api.xml.plantilla" @{ DIR = $Dir; N = "$n"; PUERTO = "$(8000 + $n)" }
}
# Instancias sobrantes de una instalación anterior con más instancias
foreach ($n in ($Instancias + 1)..16) {
    if (Get-Service -Name "gt-api-$n" -ErrorAction SilentlyContinue) {
        Stop-Service "gt-api-$n" -Force; & (Join-Path $Dir "servicios\gt-api-$n.exe") uninstall | Out-Null
    }
}
$cuentaProxy = InstalarServicio "gt-proxy" "gt-proxy.xml.plantilla" @{ DIR = $Dir }
if ($ConLector) {
    Aviso "Lector de WhatsApp: prepare $Dir\lector (docs/windows-server.md, sección 7) y vincule el número con el QR."
    $cuentas += InstalarServicio "gt-lector-whatsapp" "gt-lector-whatsapp.xml.plantilla" @{ DIR = $Dir }
}

# --- 7. Permisos (NTFS) ------------------------------------------------------------------------------------------
Paso "Permisos de carpetas"
# Solo Administradores y SYSTEM por defecto; cada cuenta de servicio recibe lo mínimo que necesita
foreach ($c in "config", "datos", "logs", "respaldos") {
    $ruta = Join-Path $Dir $c
    & icacls $ruta /inheritance:r /grant:r "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" | Out-Null
}
foreach ($cta in $cuentas) {
    & icacls (Join-Path $Dir "config") /grant "${cta}:(OI)(CI)RX" | Out-Null
    & icacls (Join-Path $Dir "datos") /grant "${cta}:(OI)(CI)M" | Out-Null
    & icacls (Join-Path $Dir "logs") /grant "${cta}:(OI)(CI)M" | Out-Null
}
& icacls (Join-Path $Dir "config") /grant "${cuentaProxy}:(OI)(CI)RX" | Out-Null
& icacls (Join-Path $Dir "logs") /grant "${cuentaProxy}:(OI)(CI)M" | Out-Null
# El proxy guarda su estado (OCSP, certificados) en %AppData% de su cuenta: no necesita más

# --- 8. Firewall ---------------------------------------------------------------------------------------------------
Paso "Firewall"
foreach ($regla in @(@{N = "Gestion Tecnica HTTPS"; P = 443 }, @{N = "Gestion Tecnica HTTP (redireccion)"; P = 80 })) {
    if (-not (Get-NetFirewallRule -DisplayName $regla.N -ErrorAction SilentlyContinue)) {
        New-NetFirewallRule -DisplayName $regla.N -Direction Inbound -Protocol TCP -LocalPort $regla.P -Action Allow -Profile Domain, Private | Out-Null
    }
}
# Las instancias de la API (8001+) escuchan solo en 127.0.0.1: no necesitan reglas

# --- 9. Respaldo diario ------------------------------------------------------------------------------------------------
Paso "Tareas programadas de respaldo (01:30 completo y cada hora la base)"
$accion = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$Dir\bin\respaldo.ps1`" -Dir `"$Dir`""
$disparo = New-ScheduledTaskTrigger -Daily -At "01:30"
Register-ScheduledTask -TaskName "GestionTecnica-Respaldo" -Action $accion -Trigger $disparo -User "SYSTEM" -RunLevel Highest -Force | Out-Null
# Solo la base, cada hora (RPO de 1 hora). Empieza a las 00:05 y se repite indefinidamente.
$accionHora = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$Dir\bin\respaldo.ps1`" -Dir `"$Dir`" -SoloBase"
$disparoHora = New-ScheduledTaskTrigger -Once -At "00:05" -RepetitionInterval (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName "GestionTecnica-RespaldoHorario" -Action $accionHora -Trigger $disparoHora -User "SYSTEM" -RunLevel Highest -Force | Out-Null

# --- 10. Arranque y verificación ------------------------------------------------------------------------------------
if (-not $SinIniciar) {
    Paso "Iniciando servicios"
    Start-Service gt-programador
    foreach ($n in 1..$Instancias) { Start-Service "gt-api-$n" }
    if (Test-Path (Join-Path $Dir "config\tls\servidor.key")) { Start-Service gt-proxy }
    if ($ConLector) { Start-Service gt-lector-whatsapp -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 8
    foreach ($n in 1..$Instancias) {
        try {
            $r = Invoke-RestMethod -Uri "http://127.0.0.1:$(8000 + $n)/api/salud" -TimeoutSec 10
            Write-Host "    API $n : $($r.estado)"
        } catch { Aviso "La API $n no responde todavía: revise $Dir\logs\gt-api-$n.err.log" }
    }
}
Paso "Listo. Siguientes pasos: docs/windows-server.md, sección 5 (verificación) y sección 6 (identidad)."
