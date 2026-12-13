# Guía para quien mantenga y mejore el sistema

Esta guía explica dónde está cada cosa, cómo agregar una función sin romper la seguridad ni la concurrencia, y qué hay que probar antes de entregar. Las decisiones de fondo y sus motivos están en [decisiones/](decisiones/README.md).

## 1. Mapa del código

```
backend/app/
  main.py            Aplicación FastAPI: middlewares (límites por IP, cabeceras), manejadores de error, rutas
  config.py          TODA la configuración (variables GT_*), con su explicación y las comprobaciones de producción
  db.py              Motor, sesión, ajustes de SQLite y FOR UPDATE en SQLite (leer antes de tocar transacciones)
  models/            Tablas (SQLAlchemy 2). TABLAS_VERSIONADAS y TABLAS_SOLO_AGREGAR en __init__.py
  api/               Rutas REST por módulo; validan con Pydantic, comprueban permiso y ámbito, llaman a services/
  services/          Reglas de negocio (sin HTTP): máquinas de estado, cálculos, intérprete de mensajes
  core/              Auditoría encadenada, archivos y antivirus, parámetros, esquema por motor, métricas, utilidades
  security/          Sesiones (memoria | archivo | redis), OIDC, permisos y roles, límites, CSRF, dependencias
  connectors/        Interfaz común (base.py) + simulado/ (datos ficticios) + reales/ (SIG, OT, ADMS…)
  tasks/             calendario.py (horario ÚNICO), tareas.py (funciones), programador.py (Windows), celery_app.py
  herramientas/      Línea de comandos: migrar_bd, respaldo_sqlite, probar_sig
  seed/              base.py (roles, catálogos, parámetros) y demo.py (datos ficticios)
backend/alembic/     Migraciones (idempotentes, ver base-de-datos.md §5)
backend/tests/       Pruebas (pytest); conftest.py da los clientes con sesión: como("jefe.milagro")
frontend/src/
  App.tsx            Rutas y permiso que exige cada pantalla
  componentes/       Marco (menú, notificaciones, bandeja), tablas, formularios, fotos, firma, fechas
  lib/api.ts         Llamadas a la API, errores y esTransitorio()
  lib/bandeja.ts     Bandeja de salida sin conexión (IndexedDB)
  paginas/<módulo>/  Pantallas
infra/windows/       Instalación nativa (PowerShell, WinSW, Caddy + WAF)
infra/pruebas/       Pruebas contra el sistema levantado: integral, carga, ataques, Oracle 11g
```

## 2. Agregar una función (receta)

Ejemplo: un registro nuevo dentro de un módulo existente.

1. **Modelo.** Cree la clase en `app/models/<módulo>.py`.
   - Use `UTCDateTime` para las fechas.
   - Agregue índices para los filtros frecuentes.
   - Si debe tener historial o ser inalterable, agréguela a `TABLAS_VERSIONADAS` o `TABLAS_SOLO_AGREGAR`.
2. **Migración.** Cree `alembic/versions/NNNN_….py`. Debe ser idempotente y tener `downgrade`. Revise que funcione en SQLite y MariaDB.
3. **Permiso.** Si hace falta uno nuevo, agréguelo en `app/security/permisos.py`: el código en `PERMISOS` y los roles que lo tienen en `ROLES`.
   - Para una instalación existente, agréguelo también en `ACTUALIZACIONES_ROLES`. Así `seed.base` lo aplica al actualizar sin pisar los cambios hechos a mano.
4. **Servicio.** La regla de negocio va en `app/services/`: funciones que reciben la sesión `db` y el contexto, sin HTTP.
   - Lance `ErrorNegocio("mensaje claro")` para los errores del usuario.
   - Registre la auditoría con `auditoria.registrar(...)` **en la misma transacción** que el cambio.
5. **Ruta.** En `app/api/<módulo>.py`:
   - use `Depends(requiere("permiso"))`;
   - filtre por ámbito (zona, subestación o alimentador del usuario);
   - termine con `db.commit()`.
   - Si la ruta es nueva, regístrela en `main.py`.
6. **Pantalla.** Cree `frontend/src/paginas/<módulo>/…tsx`, agregue la ruta con su permiso en `App.tsx` y la entrada del menú en `componentes/Marco.tsx` (`MENU`).
   - Use los componentes comunes: `Tabla`, `Seccion`, `FechaHora`, `Fotos`. Así queda bien en teléfono, tablet y PC.
7. **Pruebas.** Agregue pruebas en `backend/tests/`:
   - **el caso feliz**;
   - **el permiso negado (403)**;
   - **el dato de otra zona (403 o 404)**;
   - **la entrada inválida (422 o 400, nunca 500)**.

   `tests/test_inversas.py` recorre automáticamente todas las rutas sin sesión y con entradas maliciosas: una ruta nueva queda cubierta sin hacer nada.

## 3. Reglas que no se negocian

| Regla | Dónde se cumple | Qué pasa si se rompe |
| --- | --- | --- |
| Todo cambio queda auditado, en la misma transacción | `core/auditoria.py` | Cambios sin rastro; la cadena de huellas lo delata |
| «Leer el último y escribir el siguiente» con `with_for_update()` | `core/utilidades.siguiente`, auditoría, estados | Números repetidos o cadena de auditoría bifurcada con varios usuarios |
| Consultas pesadas antes del primer `flush()` | `services/incidentes.recibir` | Con SQLite los demás escritores hacen fila: 503 «ocupado» |
| Filtro por ámbito en el servidor, nunca solo en la pantalla | `api/*` con `ctx.ambito` | Un jefe de zona ve datos de otra zona |
| Segregación de funciones (quien registra no aprueba) | `services/*` | Observación de control interno |
| SQL con parámetros; identificadores de configuración contra lista blanca | `connectors/reales/*` | Inyección SQL |
| Conectores externos de solo lectura | `SET TRANSACTION READ ONLY`, usuario de lectura | Escritura accidental en el SIG o el comercial |
| Datos de prueba y demo siempre ficticios | `seed/demo.py`, `infra/pruebas/*` | Exposición de datos personales (LOPDP) |
| Ningún secreto en el repositorio | `.gitignore`, `config\gestion.env` fuera del código | Filtración de claves |

## 4. Probar antes de entregar

```bash
cd backend
ruff check .                     # estilo y errores comunes
bandit -q -r app -ll             # seguridad (las excepciones llevan # nosec con su motivo)
pytest                           # ~130 pruebas en SQLite (2 min)
GT_PRUEBAS_DATABASE_URL='mysql+pymysql://…' pytest     # las mismas en MariaDB
cd ../frontend && npx tsc --noEmit && npm run build
```

Contra una instalación de prueba (nunca contra producción):

```bash
python infra/pruebas/prueba_integral.py https://servidor-pruebas
GT_DATABASE_URL=… python infra/pruebas/usuarios_carga.py 400   # usuarios ficticios carga.*, solo en bases de prueba
python infra/pruebas/carga.py --base https://servidor-pruebas --usuarios 400 --pausa 5
python infra/pruebas/ataques.py --base https://servidor-pruebas   # fuerza bruta, inundación, WAF, slowloris
```

La prueba de carga necesita límites por IP altos mientras corre, porque todos los usuarios virtuales salen de una IP (ver su encabezado). La de ataques usa los límites normales.

## 5. Problemas conocidos y cómo se resolvieron

Están aquí para no repetirlos.

- **«database is locked» en las sesiones.** El contador de límites por usuario escribía en cada petición. Ahora se cuenta en memoria por proceso, salvo con Redis; las escrituras del almacén usan `BEGIN IMMEDIATE`.
- **Cadena de auditoría bifurcada con SQLite.** `FOR UPDATE` no existe en SQLite y la sesión usa `autoflush=False`. Se corrigió en `db.py`.
- **Error 500 en lugar de 503 al agotar la espera de escritura.** El error salía directo del controlador. `BEGIN IMMEDIATE` ahora se ejecuta por SQLAlchemy.
- **Tablero lento con muchos incidentes.** Cargaba filas completas. Ahora lee solo las columnas de tiempo y limita las fallas mayores a 50.
- **Respaldo de SQLite que podía no terminar y archivos abiertos en Windows.**
  - Copiar por tramos reinicia la copia con cada escritura; ahora se copia en un solo paso.
  - `with sqlite3.connect()` no cierra la conexión; ahora se usa `closing()`.
- **XXE.** La API no interpreta XML, pero el WAF aceptaba `application/xml`. Ahora solo se admiten JSON, multipart y formularios URL (regla 900220).
