# Arquitectura

```
Internet / red CNEL
        │ HTTPS (443)                          HTTPS (9443, solo GET)
        ▼                                              ▼
┌──────────────────────────────────────────────────────────────┐
│ nginx: TLS · ModSecurity + OWASP CRS · límites · CSP · PWA     │
└──────┬───────────────────────┬─────────────────────┬─────────┘
       │ /api                  │ /auth                │ URL firmadas
       ▼                       ▼                      ▼
┌──────────────┐        ┌────────────┐          ┌──────────┐
│ api (FastAPI)│◄──────►│ keycloak   │          │ minio    │
│ worker, beat │  OIDC  │ (2FA, AD)  │          │ (objetos)│
└──┬────┬───┬──┘        └─────┬──────┘          └──────────┘
   │    │   │                 │
   │    │   └──► redis (sesiones, cola)
   │    └──────► mariadb 11.4 (gestion, keycloak)
   │
   └──► conectores: SIG (geodatabase), OT, ADMS, Hunter, comercial  [simulado | real]

whatsapp-reader ──HMAC──► api /api/internal/whatsapp (red interna, nunca expuesto por Nginx)
Meta (WhatsApp Business) ──firma X-Hub-Signature-256──► nginx ► api /api/whatsapp-business/webhook (opcional)
```

**Windows Server (piloto).** Sin Docker, la misma aplicación corre así:

- Caddy con Coraza (OWASP CRS) en lugar de Nginx;
- N instancias de la API como servicios de Windows;
- APScheduler en lugar de Celery;
- SQLite en lugar de MariaDB;
- sesiones en un archivo en lugar de Redis;
- disco local con Defender en lugar de MinIO con ClamAV.

Diagrama y operación en [windows-server.md](windows-server.md); motivos en [decisiones/](decisiones/README.md).

**Redes.** Solo Nginx publica puertos. `interna` (Nginx, API, Keycloak, MinIO, antivirus, Prometheus), `datos` (MariaDB, Redis y MinIO, solo para la API, las tareas y Keycloak) y `lector` (lector ↔ API) no tienen salida a Internet. La API, las tareas y Keycloak salen por `publica` hacia los sistemas de CNEL; el lector sale por su propia red `salida-lector`, así que no ve ningún otro servicio.

## Backend (`backend/`)

- `app/api/`: rutas REST por módulo (`transformadores`, `sig`, `analitica`, `operaciones`, `horas_extras`, `incidentes`, `contratacion`, `whatsapp_business`, `admin`, `inicio`, `archivos`, `auth`).
- `app/services/`: reglas de negocio (máquina de estados del transformador, verificación SIG, cálculo térmico, índice de riesgo, intérprete de mensajes, armado de horas extras…).
- `app/connectors/`: interfaz común con dos implementaciones, `simulado/` (datos ficticios y deterministas) y `reales/` (geodatabase y servicios web). Se elige por conector con `GT_CONECTOR_*`.
- `app/security/`: sesiones del lado del servidor (BFF), OIDC con PKCE, permisos y ámbito de datos, CSRF.
- `app/core/`: auditoría encadenada, archivos (MinIO o disco local, con cifrado SSE), parámetros, esquema específico de MariaDB, métricas de Prometheus (peticiones, duración y estado de conectores, lector, alarmas e incidentes).
- `app/tasks/`: horario único en `calendario.py` y funciones en `tareas.py`. Las ejecuta Celery beat (Linux) o `programador.py` (Windows), en hora de Guayaquil.
- `app/herramientas/`: `migrar_bd` (copia verificada entre motores), `respaldo_sqlite` y `probar_sig`.
- `alembic/`: migraciones. La migración inicial crea las tablas y aplica las funciones propias de MariaDB.

### Base de datos (MariaDB 11.4; SQLite en el piloto)

SQLite reproduce estas funciones con disparadores. Las diferencias y las reglas de programación por concurrencia están en [base-de-datos.md](base-de-datos.md).

| Función | Cómo se implementa |
| --- | --- |
| Historial de cambios | `WITH SYSTEM VERSIONING` en red, transformadores, puntos de instalación, catálogos, usuarios, roles, parámetros y personal. Se consulta con `FOR SYSTEM_TIME AS OF` (ficha “tal como estaba en” una fecha). |
| Registros inalterables | Disparadores `BEFORE UPDATE/DELETE` que rechazan cambios en `auditoria`, `evento_transformador`, `mensaje_crudo`, `aprobacion`, `historial_estado`, `alarma_historial` y `evento_foto`. Las correcciones se hacen con un evento de anulación, nunca editando. |
| Datos espaciales | Columna `geom POINT SRID 4326` mantenida por disparadores en `poste`, `punto_instalacion` e `incidente`, con índice espacial. |
| Auditoría | Cada registro guarda la huella SHA-256 del anterior; `/api/admin/auditoria/verificar` recorre la cadena. |

Todas las fechas se guardan en UTC y se muestran en hora de Ecuador (America/Guayaquil).

### Ámbito de datos y roles

Cada usuario tiene roles (permisos) y un ámbito: toda la unidad de negocio, una zona, una subestación o un alimentador. Las consultas se filtran por ámbito en el servidor. Roles incluidos: ADMIN, DIRECTOR, JEFE, OPERADOR, BODEGUERO, TALLER, ANALISTA_SIG, COMERCIAL, SEGURIDAD, GUARDIA, CUADRILLA, AUDITOR, PLANIFICACION y TALENTO_HUMANO.

Segregación de funciones aplicada en el servidor:
- Quien ingresa un transformador a bodega no aprueba su recepción.
- Quien registra un movimiento o propone una baja no lo aprueba; la baja requiere jefe y director distintos.
- El trabajador no aprueba sus horas extras; jefe y director deben ser personas distintas.
- Quien resuelve un incidente no lo cierra.
- Un administrador no cambia sus propios roles; los parámetros los aprueba un administrador distinto del que los propone.

## Frontend (`frontend/`)

React 19 con UI5 Web Components (tema SAP Horizon), en español de Ecuador. Es una PWA instalable:
- Service worker (Workbox) con precarga de la aplicación y caché de catálogos para trabajar sin señal.
- Bandeja de salida en IndexedDB: el reporte diario (con la firma del jefe de guardia), los eventos de transformador, los incidentes del formulario de guardias y sus fotos se guardan en el teléfono y se envían al volver la conexión. Cada pendiente pertenece al usuario que lo creó. El servidor es idempotente por `client_uuid`.
- Cámara: fotos con GPS y lectura del código del poste (código de barras o QR) con ZXing.
- Asistentes (patrón Wizard de Fiori) para ingreso a bodega, instalación, retiro, mediciones y baja.
- Tema claro, oscuro o de alto contraste, a elección del usuario o según el dispositivo.
- Mapas con MapLibre GL; la fuente de teselas se configura con `GT_MAPA_TESELAS_URL` (puede ser un servidor propio de CNEL).
- Las fuentes tipográficas se sirven desde el propio servidor (sin CDN externos) para cumplir la CSP.

## Tareas programadas

| Tarea | Frecuencia (hora de Ecuador) |
| --- | --- |
| Verificación SIG ↔ sistema y alarmas | 02:00 diaria |
| Escalamiento de alarmas vencidas | cada hora |
| Sincronización de OT | cada 15 min |
| Eventos ADMS | cada 5 min |
| Cargabilidad y riesgo del mes anterior | día 2 a las 03:00 |
| Solicitudes de horas extras del día | 23:40 |
| Vigilancia del lector de WhatsApp (latido y mensajes recibidos en el día) | cada 5 min |
| Conservación de datos personales de incidentes cerrados | 03:30 diaria |
| Aviso de etapas de contratación vencidas (una vez al día por etapa) | 07:10 diaria |
| Mantenimiento de la base (estadísticas del planificador de SQLite) | 04:20 diaria |

El horario está en `backend/app/tasks/calendario.py`. En Windows, los respaldos son tareas programadas del sistema: la base cada hora y el respaldo completo a las 01:30.

## Contratación pública

Control de estado y avance documental de los procesos, desde la necesidad hasta la adjudicación (fases preparatoria y precontractual). El registro es manual: no se conecta al Portal del SERCOP.

- `app/services/contratacion_catalogo.py`: procedimientos vigentes (LOSNCP reformada, RO 140 de 2025, y RGLOSNCP D.E. 193) con sus etapas y documentos habilitantes; los documentos que dependen del objeto o del monto (comisión técnica desde USD 100 000) se eligen al crear el proceso.
- `app/services/contratacion.py`: reglas (procedimiento según objeto y monto, segregación carga/revisión, cronograma que no cambia después de las preguntas, sin adjudicación con reclamo en curso, cancelación solo antes de las ofertas, desierto y archivo) y alertas (vencimientos, posible subdivisión de ínfimas cuantías por CPC y año, certificación presupuestaria posterior a la resolución de inicio).
- Tablas `proceso_contratacion`, `proceso_etapa` y `proceso_documento`, con versionado por sistema (migración 0003). Los documentos se guardan en el bucket `documentos`.
- Rol `CONTRATACION` (gestiona y revisa); dirección, jefes y auditoría solo leen.

