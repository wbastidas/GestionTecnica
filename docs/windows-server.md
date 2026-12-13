# Instalación nativa en Windows Server

Esta guía cubre la instalación sin Docker en Windows Server 2016, 2019, 2022 o 2025. Es la forma prevista para el piloto en CNEL. La instalación con docker compose (Linux) sigue disponible: ver el [README](../README.md).

## 1. Qué se instala

```
            Usuarios (PC, tablet, teléfono) ── HTTPS 443 ──┐
                                                           ▼
┌─────────────────────────── Windows Server ───────────────────────────────────┐
│ gt-proxy (Caddy + Coraza WAF con OWASP CRS + límites por IP + TLS)          │
│     │ balanceo least_conn, reintento si una instancia se reinicia            │
│     ▼                                                                         │
│ gt-api-1 … gt-api-N  (uvicorn, 127.0.0.1:8001…800N; una por núcleo, máx. 16) │
│     │                                                                         │
│     ├── datos\gestion.db   SQLite en WAL (o servidor de BD: base-de-datos.md)│
│     ├── datos\sesiones.db  sesiones, límites y antifuerza bruta compartidos  │
│     ├── datos\archivos\    fotos y documentos (escritura atómica)            │
│     └── Microsoft Defender (MpCmdRun) analiza cada archivo subido            │
│ gt-programador (APScheduler, instancia única con bloqueo de archivo)         │
│ gt-lector-whatsapp (opcional, -ConLector)                                    │
└──────────────┬────────────────────────────────────────────────────────────────┘
               └── solo lectura ──► SIG: ArcGIS sobre Oracle 11gR2 (sig-oracle.md), OT, ADMS, Hunter
```

Cada servicio corre con una cuenta virtual (`NT SERVICE\gt-api-1`, etc.): no hay contraseñas de servicio que administrar, y cada cuenta solo puede escribir en `datos\` y `logs\`. Los servicios se crean con WinSW 2.12 y se reinician solos si fallan.

| Carpeta (`C:\GestionTecnica`) | Contenido |
| --- | --- |
| `app\` | Código del backend (se reemplaza en cada actualización) |
| `web\` | PWA compilada (la sirve Caddy) |
| `python\` | Entorno de Python (venv) |
| `config\gestion.env` | Configuración y claves. Solo la leen los Administradores y las cuentas de servicio. |
| `config\tls\` | Certificado y clave TLS |
| `datos\` | Base, sesiones, archivos y cuarentena del antivirus |
| `logs\` | Registros de servicios, de la API (JSON), de auditoría del WAF y de respaldos |
| `respaldos\` | `bd\` (diario, conserva 30), `bd-horario\` (cada hora, conserva 48), `archivos\` y `config\` |
| `proxy\` | Caddyfile, exclusiones del WAF y `sitios\*.caddy` opcionales |

## 2. Requisitos previos

- **Hardware recomendado:** 4 vCPU, 8 GB de RAM y 50 GB de disco para hasta unos 400 usuarios simultáneos (ver la capacidad medida en [base-de-datos.md](base-de-datos.md)). Use un disco SSD: SQLite escribe en cada transacción.
- **Python 3.12 o 3.13** de python.org, instalado "para todos los usuarios" con el lanzador `py`.
- **Paquete de la versión:** este repositorio con `frontend\dist\` compilado (`npm ci && npm run build`).
- **Binarios** en `bin\` del paquete:
  - `caddy.exe`, compilado con `infra\windows\compilar-caddy.ps1`. Incluye Coraza (WAF) y límites de peticiones; la versión oficial de Caddy no trae esos módulos.
  - `WinSW-x64.exe` (WinSW 2.12).
- **Certificado TLS** en PEM (cadena completa y clave), emitido por la CA corporativa para el nombre del servidor.
- **Microsoft Defender** activo (viene con Windows Server). Si CNEL usa otro antivirus, ver la sección 8.
- **Para leer el SIG:** Oracle Instant Client 19 (ver [sig-oracle.md](sig-oracle.md)).
- **Servidor sin Internet:** prepare antes una carpeta `wheels` en un equipo con Internet, con la misma versión de Python y Windows x64:

  ```powershell
  py -3.12 -m pip download -d wheels ".\backend[sig]"
  ```

## 3. Instalación

En PowerShell como Administrador:

```powershell
cd D:\gestion-tecnica-1.2.0\infra\windows
.\instalar.ps1 -Paquete D:\gestion-tecnica-1.2.0 -Dominio gestion.cnel.local -Instancias 4 `
    -Certificado D:\tls\servidor.crt -Clave D:\tls\servidor.key  [-Wheels D:\wheels] [-ConLector]
```

El instalador es idempotente: se puede volver a ejecutar y nunca borra datos ni sobrescribe `gestion.env`. Hace lo siguiente:

1. Crea las carpetas, copia el código y crea el entorno de Python.
2. Genera `config\gestion.env` a partir de `infra\windows\config\gestion.env.ejemplo`, con claves aleatorias.
3. Aplica las migraciones y crea los roles y catálogos base.
4. Crea los servicios, los permisos (icacls), el firewall (80 y 443) y las tareas de respaldo.
5. Arranca los servicios y comprueba `/api/salud`.

Después de instalar:

1. Edite `config\gestion.env`: identidad (OIDC o AD FS), conectores y `GT_ADMIN_INICIAL`.
2. Reinicie los servicios:

   ```powershell
   Get-Service gt-* | Restart-Service
   ```

## 4. Configuración

Todas las variables están explicadas en `backend/app/config.py`. Las de Windows son:

| Variable | Valor en Windows | Por qué |
| --- | --- | --- |
| `GT_DATABASE_URL` | `sqlite:///C:/GestionTecnica/datos/gestion.db` | Piloto; para pasar a un servidor ver [base-de-datos.md](base-de-datos.md) |
| `GT_ALMACEN_SESIONES` | `archivo` | Sesiones compartidas entre las N instancias sin Redis |
| `GT_ANTIVIRUS` | `defender` | Obligatorio en producción |
| `GT_PROXIES_CONFIABLES` | `127.0.0.1/32,::1/128` | Solo se cree la IP que envía Caddy (cabecera `X-Real-IP`) |
| `GT_HILOS_POR_PROCESO` | `40` | Peticiones simultáneas por instancia |
| `GT_LIMITE_IP_AUTH`, `GT_LIMITE_IP_GENERAL` | `60`, `1200` por minuto | Antifuerza bruta e inundaciones (también en Caddy) |
| `GT_OIDC_PROVEEDOR` | `descubrimiento` | AD FS de Windows Server, Entra ID o Keycloak por `.well-known` |

Los límites de Caddy (`GT_LIMITE_AUTH_MIN`, `GT_LIMITE_API_MIN`) se definen en `servicios\gt-proxy.xml`.

## 5. Operación diaria

```powershell
Get-Service gt-*                                # estado de los servicios
Get-Content C:\GestionTecnica\logs\gt-api-1.err.log -Tail 50
Invoke-WebRequest https://gestion.cnel.local/healthz -UseBasicParsing
& C:\GestionTecnica\python\Scripts\python.exe -m app.tasks.programador --listar   # tareas y próxima ejecución
```

- **Errores 500:** la respuesta trae una referencia de 12 caracteres. Búsquela en `logs\gt-api-*.err.log` para ver el detalle.
- **Respaldo fallido:** genera el evento 9001 en el Visor de eventos (Aplicación, origen `GestionTecnica`). Configure la vigilancia del servidor para alertar con ese evento.
- **Petición legítima bloqueada por el WAF (403 `waf`):** revise `logs\waf-auditoria.log`. Agregue una exclusión puntual en `proxy\exclusiones-crs.conf`, solo para el parámetro y la ruta afectados, nunca desactivando reglas completas. Después reinicie `gt-proxy`.

## 6. Actualizar a una versión nueva

```powershell
.\actualizar.ps1 -Paquete D:\gestion-tecnica-1.3.0 [-Wheels D:\wheels]
```

El script hace, en orden:

1. Respaldo previo.
2. Copia del código y la PWA.
3. Instalación de las dependencias nuevas.
4. Migraciones, con el programador detenido.
5. Reinicio de las instancias de la API una por una: Caddy envía el tráfico a las demás, así que los usuarios no pierden el servicio.

Si una migración falla, no se reinicia nada: restaure el respaldo (sección 9).

## 7. Respaldos

| Tarea programada | Cuándo | Qué |
| --- | --- | --- |
| `GestionTecnica-RespaldoHorario` | cada hora | Solo la base, en `respaldos\bd-horario`, conserva 48. Cumple la pérdida máxima de datos (RPO) de 1 hora. |
| `GestionTecnica-Respaldo` | 01:30 | Base (conserva 30), adjuntos (robocopy /MIR) y configuración |

La copia de la base es en caliente: usa la API de respaldo de SQLite, sin detener servicios. Cada copia se verifica con `integrity_check`, se comprime y lleva al lado su huella SHA-256. En la prueba de carga con 200 usuarios escribiendo, cada copia tardó menos de 1 segundo y la API no tuvo errores.

> **Importante:** copie `respaldos\` a otro servidor o a cinta. Un respaldo en el mismo disco no protege de una falla de ese disco. No copie `gestion.db` con el Explorador ni con robocopy mientras los servicios corren, porque el archivo `-wal` quedaría fuera de la copia.

## 8. Antivirus distinto de Defender

`GT_ANTIVIRUS=clamav` usa un servidor clamd (`GT_CLAMAV_HOST`). Para otro producto, agregue un `_escanear_<producto>` en `backend/app/core/archivos.py` siguiendo el patrón de `_escanear_defender`:

- ejecutar el binario fijo, sin shell y con los argumentos en lista;
- interpretar el código de salida;
- ante cualquier duda, rechazar el archivo.

Las rutas de la carpeta `datos\` deben estar excluidas del análisis en tiempo real. Si no, el antivirus puede bloquear `gestion.db` mientras se escribe.

## 9. Restaurar

Con los servicios detenidos:

```powershell
Get-Service gt-* | Stop-Service
cd C:\GestionTecnica\app
$env:GT_ARCHIVO_ENV = "C:\GestionTecnica\config\gestion.env"
..\python\Scripts\python.exe -m app.herramientas.respaldo_sqlite --restaurar C:\GestionTecnica\respaldos\bd-horario\gestion-AAAAMMDD-HHMMSS.db.gz
robocopy C:\GestionTecnica\respaldos\archivos C:\GestionTecnica\datos\archivos /E   # si se perdieron adjuntos
Get-Service gt-* | Start-Service
```

La base anterior queda renombrada como `gestion.antes-de-restaurar-*`, no se borra. Después de restaurar, verifique la cadena de auditoría desde Administración → Auditoría → Verificar integridad.

## 10. Desinstalar

`.\desinstalar.ps1` quita los servicios, las reglas de firewall y las tareas programadas. Deja intactas `datos\`, `config\` y `respaldos\`.
