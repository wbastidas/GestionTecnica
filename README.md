# Gestión Técnica — CNEL EP UN Milagro

Plataforma web para la gestión de activos y operaciones de distribución: trazabilidad de transformadores, sincronización con el SIG, cargabilidad, riesgo de falla, reporte diario de cuadrillas (con uso sin conexión), horas extras con evidencia y centro de incidentes (formulario de guardias y lector de WhatsApp de solo lectura).

> **Datos de demostración:** todos los nombres, cédulas, teléfonos, direcciones, códigos y series que carga el modo demo son **ficticios**, generados al azar. No corresponden a personas, clientes ni equipos reales.

## Instalación en Windows Server (piloto)

Instalación nativa, sin Docker:

- 4 instancias de la API detrás de Caddy, con WAF OWASP CRS y TLS;
- base SQLite con respaldo cada hora;
- Microsoft Defender para los archivos subidos;
- identidad por AD FS u otro proveedor OIDC con doble factor;
- lectura del SIG en ArcGIS sobre Oracle 11gR2.

```powershell
.\infra\windows\instalar.ps1 -Paquete D:\gestion-tecnica-1.2.0 -Dominio gestion.cnel.local -Certificado servidor.crt -Clave servidor.key
```

Guía completa: [docs/windows-server.md](docs/windows-server.md). Para pasar después a MariaDB, PostgreSQL o SQL Server: [docs/base-de-datos.md](docs/base-de-datos.md).

## Arranque rápido (docker compose)

Requisitos: Docker 24 o superior con Compose v2, y 6 GB de RAM libres.

```bash
./infra/generar-env.sh          # crea .env y las claves de cifrado (una sola vez; después solo agrega variables nuevas)
docker compose up -d --build    # construye y levanta todos los servicios
```

| Dirección | Qué es |
| --- | --- |
| https://localhost | Aplicación (PWA). El certificado es autofirmado en desarrollo. |
| https://localhost/auth/admin | Consola de Keycloak (usuario `KC_ADMIN` de `.env`) |
| https://localhost:9443 | Descarga de fotos y documentos por URL firmada (MinIO) |

El primer arranque tarda unos minutos: aplica las migraciones y carga los datos de demostración (`GT_CARGAR_DEMO=true`).

### Iniciar sesión

- **Modo desarrollo** (`GT_AUTH_MODE=dev`, el predeterminado de `.env.example`): la pantalla de ingreso muestra la lista de usuarios de prueba. Por ejemplo `jefe.milagro` (jefe de zona), `operador1` (centro de incidentes), `c01.jefe` (cuadrilla), `bodega1`, `guardia.alfa3`, `th1` (Talento Humano), `compras1` y `compras2` (contratación pública), `admin` y `auditor1`. Este modo no está disponible en producción.
- **Keycloak con doble factor** (`GT_AUTH_MODE=oidc`): los mismos usuarios existen en Keycloak con la contraseña `GT_KC_CLAVE_DEMO`. En el primer ingreso Keycloak obliga a configurar un código TOTP (Google Authenticator, Microsoft Authenticator, FreeOTP) y después pide el código. La API rechaza cualquier sesión sin segundo factor (claim `amr`).

Para cambiar de modo, edite `.env` y ejecute `docker compose up -d api`.

## Servicios

| Servicio | Imagen | Función |
| --- | --- | --- |
| `nginx` | OWASP ModSecurity CRS (Nginx) + PWA compilada | TLS, cortafuegos de aplicación (WAF), límites de peticiones, CSP y cabeceras de seguridad |
| `api` | Python 3.12 + FastAPI | API REST; aplica migraciones al iniciar |
| `worker`, `beat` | misma imagen | Tareas programadas (Celery): verificación SIG, OT, ADMS, cálculos mensuales, horas extras, vigilancia del lector |
| `mariadb` | MariaDB 11.4 | Base de datos con historial de versiones (system versioning), datos espaciales y tablas de solo agregar |
| `minio` | MinIO (`MINIO_IMAGE`) | Fotos y documentos; los buckets de evidencia usan bloqueo de objetos |
| `redis` | Redis 7 | Sesiones, límites y cola de tareas |
| `keycloak` | Keycloak 26 | Identidad, doble factor obligatorio, federación con el Directorio Activo |
| `whatsapp-reader` | Playwright (Chromium) | Lector de grupos de WhatsApp, solo lectura (modo simulado por defecto) |
| `clamav` | ClamAV (perfil `antivirus`) | Antivirus de archivos subidos; obligatorio en producción |
| `prometheus`, `grafana` | perfil `monitoreo` | Métricas, alertas y tablero de operación (solo en 127.0.0.1) |

MariaDB y MinIO cifran los datos en reposo. Las bases solo son accesibles desde la API, las tareas y Keycloak, y el lector de WhatsApp solo ve a la API (ver [Arquitectura](docs/arquitectura.md)).

**Respaldos:** `infra/respaldo.sh completo | incremental | minio | probar` (cifrados; incremental horario para un RPO de 1 hora). Detalle y cron en [Operación](docs/operacion.md).

## Módulos y pantallas

| Módulo | Pantallas |
| --- | --- |
| 1. Trazabilidad de transformadores | Inventario, ficha con línea de tiempo, historial de ubicaciones (consulta “tal como estaba en” una fecha) y pérdidas frente a NTE INEN 2114/2115; asistentes de ingreso, instalación, retiro, mediciones y baja (también sin conexión); movimientos por revisar; bajas con doble aprobación |
| 1B. Sincronización SIG | Alarmas con plazos y escalamiento, solicitudes al Área SIG, ejecuciones de la verificación |
| 2. Cargabilidad | Bandas de carga por transformador, curvas horarias y evaluación térmica (IEEE C57.91) |
| 3. Riesgo de falla | Matriz 5×5, factores, tendencia; termografías (NETA) |
| 4. Reporte diario | Formulario móvil sin conexión, con GPS, fotos, lectura del código del poste con la cámara y firma del jefe de guardia; revisión y aprobación; PDF; OT; seguridad industrial |
| 5. Horas extras | Solicitud armada con OT, reporte diario, GPS Hunter y ADMS; alertas; aprobación jefe/director; exportación a Talento Humano |
| 6. Centro de incidentes | Formulario de guardias (sin conexión), bandeja única con mapa, tablero, estado del lector de WhatsApp; WhatsApp de solo lectura por el lector de grupos, por WhatsApp Business (webhook oficial) o por ambos (`GT_WHATSAPP_MODO`) |
| Contratación pública | Procesos con avance documental por etapa (preparatoria y precontractual hasta la adjudicación) para los procedimientos vigentes de la LOSNCP; carga y revisión de documentos por otra persona, cronograma, reclamos, alertas de vencimiento y de posible subdivisión, tablero y guía de procedimientos |
| Administración | Usuarios, roles y ámbito; parámetros con doble aprobación; catálogos con vigencia (importación Excel); conectores; auditoría con verificación de integridad |

## Desarrollo local sin Docker

```bash
# Backend (necesita MariaDB 11.4; SQLite sirve para las pruebas)
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
export GT_DATABASE_URL='mysql+pymysql://gestion:gestion@127.0.0.1:3306/gestion?charset=utf8mb4' GT_COOKIE_SECURE=false
alembic upgrade head && python -m app.seed.demo
uvicorn app.main:app --reload --port 8000

# Frontend (otra terminal; usa el proxy /api → localhost:8000)
cd frontend && npm install && npm run dev
```

## Pruebas

```bash
cd backend && pytest                                   # unitarias y de flujo (SQLite temporal)
GT_PRUEBAS_DATABASE_URL='mysql+pymysql://…' pytest      # las mismas pruebas sobre MariaDB 11.4 real
python infra/pruebas/prueba_integral.py https://localhost   # contra el sistema levantado (pasa por Nginx y el WAF)
```

Las pruebas incluyen las inversas (`tests/test_inversas.py`: toda ruta sin sesión da 401, cada rol recibe 403 en lo que no le corresponde, sin cruce de zonas y sin errores 500 ante entradas maliciosas). Los resultados de fuerza bruta, inversas y de funcionamiento están en [docs/informe-pruebas.md](docs/informe-pruebas.md).

La integración continua (`.github/workflows/ci.yml`) corre además Ruff, Bandit, pip-audit, npm audit, Semgrep y Trivy.

Contra una instalación de prueba (nunca producción): `infra/pruebas/carga.py` (usuarios concurrentes) y `infra/pruebas/ataques.py` (fuerza bruta, inundación, WAF, conexiones lentas). Con 400 usuarios simultáneos sobre SQLite y 4 vCPU no hubo errores hasta 163 peticiones/s.

La prueba integral comprueba TLS y cabeceras, el bloqueo de inyección SQL y XSS por el WAF, CSRF, la carga y descarga de fotos por URL firmada, el ciclo de atención de incidentes con segregación de funciones, el reporte diario, la aprobación de horas extras, la doble aprobación de parámetros, la importación de catálogos y la integridad de la auditoría.

## Documentación

- [Guía para quien mantenga y mejore el sistema](docs/guia-desarrollo.md) (empiece aquí si va a programar)
- [Decisiones de arquitectura (ADR)](docs/decisiones/README.md)
- [Instalación nativa en Windows Server](docs/windows-server.md)
- [Base de datos: SQLite en el piloto, capacidad medida y paso a un servidor](docs/base-de-datos.md)
- [SIG: ArcGIS sobre Oracle 11gR2](docs/sig-oracle.md)
- [Arquitectura y datos](docs/arquitectura.md)
- [Seguridad](docs/seguridad.md)
- [Conectores (SIG, OT, ADMS, Hunter, comercial)](docs/conectores.md)
- [WhatsApp: lector de grupos y WhatsApp Business](docs/lector-whatsapp.md)
- [Puesta en producción y operación](docs/operacion.md)
- [Supuestos y preguntas abiertas](docs/preguntas-abiertas.md)
- [Matriz de cumplimiento de los requerimientos](docs/cumplimiento.md)
- [Informe de pruebas: fuerza bruta, inversas, funcionamiento, carga y ataques masivos](docs/informe-pruebas.md)
