# Base de datos: SQLite en el piloto y paso a un servidor

El sistema funciona sobre **SQLite** (piloto, un solo servidor Windows) y sobre **MariaDB 11.4** (instalación con Docker o servidor de BD). Las pruebas automáticas corren en los dos motores. El cambio de motor es un cambio de configuración (`GT_DATABASE_URL`) más una copia de datos verificada con `app.herramientas.migrar_bd`.

## 1. Capacidad medida del piloto con SQLite

La prueba de carga (`infra/pruebas/carga.py`) se corrió así:

- Pila nativa: 4 instancias de la API, programador y Caddy con el WAF.
- Equipo: un servidor de **4 vCPU**, compartido además con el generador de carga, así que los números reales serán mejores.
- Usuarios: 400 simultáneos, cada uno con su sesión, mezclando jefes, operadores, guardias y dirección.
- Escrituras: los guardias envían reportes de incidentes por el formulario.

| Ritmo de cada usuario | Peticiones/s | Reportes escritos/s | p95 lecturas | p95 escritura | Errores |
| --- | --- | --- | --- | --- | --- |
| una acción cada ~5 s | 83 | ~6 | < 60 ms | 86 ms | 0 |
| una acción cada ~2,5 s | 163 | ~12 | < 250 ms | 232 ms | 0 |
| una acción cada ~1 s (saturación de CPU) | 166 | ~8 | ~2 s | 16 s | 0,35 % de 503 «ocupado», ningún 500 |

Para comparar: una persona real hace una acción cada 5 a 30 segundos. Con 400 usuarios reales eso da unas 15 a 80 peticiones por segundo, lejos del límite.

**Cuándo pasar a un servidor de base de datos.** Conviene hacerlo antes de llegar a cualquiera de estos puntos:

- más de **10 escrituras por segundo sostenidas**;
- más de **2 servidores de aplicación**, porque SQLite no se comparte por red: nunca ponga `gestion.db` en una carpeta compartida (SMB);
- cuando se requiera alta disponibilidad con réplica.

### Qué limita a SQLite y cómo se maneja

- **Un solo escritor a la vez.** Las lecturas no esperan (modo WAL). Las escrituras hacen fila hasta `GT_SQLITE_ESPERA_S` (15 s).
  - Si la espera se agota, la API responde **503 «ocupado»** con `Retry-After`; nunca un 500.
  - Los formularios de campo (reporte diario, incidentes, eventos de transformador y fotos) tratan el 503 y el 429 como «sin conexión». Guardan el envío en la bandeja de salida del teléfono y lo reintentan solos (`frontend/src/lib/api.ts`, `esTransitorio`).
  - El servidor es idempotente por `client_uuid` o por la huella del mensaje, así que el reintento no duplica nada.
- **Ajustes por conexión** (`app/db.py`, `preparar_sqlite`): `journal_mode=WAL`, `busy_timeout`, `synchronous=NORMAL`, `foreign_keys=ON` y `temp_store=MEMORY`.
- **Estadísticas del planificador:** la tarea nocturna `bd-mantenimiento` (04:20) ejecuta `PRAGMA optimize`.

## 2. Reglas para quien programe (importante)

Estas reglas salen de fallas reales encontradas con la prueba de carga. Cada una tiene una prueba automática.

1. **Lea primero y escriba al final de la transacción.**
   - SQLite toma el bloqueo de escritura en el primer `INSERT`, `UPDATE` o `flush()`, y lo suelta en el `commit()`.
   - Haga las consultas pesadas (búsquedas, interpretación de texto, cálculos) **antes** del primer `flush()`.
   - Ejemplo: `services/incidentes.py:recibir` interpreta el mensaje y ubica el punto contra la copia del SIG, y recién después inserta.
2. **Para «leer el último valor y escribir el siguiente», use `with_for_update()`.**
   - Casos típicos: secuencias, cadena de auditoría, cambios de estado con verificación previa.
   - En MariaDB y PostgreSQL bloquea la fila. En SQLite, `app/db.py` (`_bloqueo_para_actualizar_sqlite`) abre la transacción con `BEGIN IMMEDIATE`.
   - Sin esto, dos peticiones simultáneas leen el mismo valor. Así se observó una bifurcación de la cadena de auditoría con 400 inicios de sesión (prueba `test_for_update_serializa_auditoria_y_secuencias`).
   - Use siempre `app.core.utilidades.siguiente()` para numerar y `app.core.auditoria.registrar()` para auditar.
3. **Toda consulta frecuente necesita un índice.**
   - Revise el plan con `EXPLAIN QUERY PLAN` (SQLite) o `EXPLAIN` (MariaDB).
   - Los índices nuevos van en el modelo **y** en una migración de Alembic que compruebe si ya existen (ver `0004_indices_concurrencia.py`).
   - La prueba `test_consultas_frecuentes_usan_indices` verifica los planes de las consultas críticas.
4. **No cargue tablas enteras en Python.**
   - Para tableros y totales use `func.count()`, `group_by` o columnas puntuales, y ponga `limit()` a las listas.
   - El tablero de incidentes cargaba todos los incidentes del día. Al corregirlo, la capacidad pasó de 100 a 163 peticiones/s y los errores de 123 a 0.
5. **Nada de SQL propio de un motor fuera de `app/core/esquema_*.py`.** Si es inevitable, consulte `es_sqlite(db)` o `es_mariadb(db)` y escriba las dos ramas, con prueba.
6. **Fechas siempre en UTC** (`UTCDateTime`, `app.db.ahora()`). La pantalla convierte a la hora de Ecuador.

## 3. Lo que da cada motor

| Función | MariaDB 11.4 | SQLite (piloto) |
| --- | --- | --- |
| Historial «tal como estaba en una fecha» | `WITH SYSTEM VERSIONING` | Disparadores que guardan la fila anterior en `historial_fila` (JSON) |
| Tablas de solo agregar | Disparadores `SIGNAL` | Disparadores `RAISE(ABORT)` |
| Bloqueo de fila (`FOR UPDATE`) | Nativo | `BEGIN IMMEDIATE` (bloqueo de toda la base, por poco tiempo) |
| Datos espaciales | `POINT SRID 4326` con índice espacial | Lat/lon con índice compuesto y filtro por caja |
| Respaldo | `infra/respaldo.sh` (binlogs cifrados) | `app.herramientas.respaldo_sqlite` (en caliente, cada hora) |

El código de cada motor está en `app/core/esquema_mariadb.py` y `app/core/esquema_sqlite.py`. Los dos se aplican desde la migración inicial y de forma idempotente.

## 4. Pasar de SQLite a MariaDB, PostgreSQL o SQL Server

1. Cree la base vacía y un usuario con permisos de DDL en el servidor de destino.
2. Detenga los servicios de la API y el programador. Caddy puede quedar arriba con una página de mantenimiento.
3. Copie y verifique:

   ```powershell
   cd C:\GestionTecnica\app
   ..\python\Scripts\python.exe -m app.herramientas.migrar_bd `
       --origen sqlite:///C:/GestionTecnica/datos/gestion.db `
       --destino "mysql+pymysql://gestion:CLAVE@servidor-bd:3306/gestion?charset=utf8mb4"
   ```

   La herramienta hace lo siguiente:

   - Rechaza un destino que ya tenga datos.
   - Crea el esquema con las migraciones de Alembic, que incluyen el versionado por sistema en MariaDB.
   - Copia las 71 tablas en orden de dependencias y por lotes.
   - Compara cada tabla con una huella SHA-256 y verifica la cadena de auditoría.

   Termina con `"correcto": true`. Si no, el destino se descarta y nada cambió en el origen.
4. Cambie `GT_DATABASE_URL` en `config\gestion.env` y arranque los servicios.
5. Conserve `gestion.db` como respaldo durante el período de estabilización.

La copia probada (SQLite → MariaDB 11.4) dio 71 tablas sin diferencias y la cadena de auditoría íntegra. Las pantallas principales respondieron correctamente sobre la base migrada.

Para PostgreSQL instale `psycopg[binary]`; para SQL Server, `pyodbc` y el controlador ODBC de Microsoft. Los ajustes de secuencias e `IDENTITY_INSERT` ya están en `migrar_bd`.

## 5. Migraciones (cambios de esquema)

- Una migración nueva por cambio, en `backend/alembic/versions/NNNN_descripcion.py`, con `upgrade` y `downgrade`.
- La migración `0001` crea las tablas desde los modelos actuales. Por eso las migraciones posteriores deben ser **idempotentes**: comprobar si la tabla, columna o índice ya existe.
- Las tablas nuevas que necesiten historial o ser de solo agregar se agregan a `TABLAS_VERSIONADAS` o `TABLAS_SOLO_AGREGAR` en `app/models/__init__.py` (las usan los dos motores). La migración llama a `esquema_mariadb.aplicar(conn)`.
- Pruebe la migración en los dos motores:

  ```bash
  pytest                                      # SQLite
  GT_PRUEBAS_DATABASE_URL=mysql+pymysql://… pytest
  ```
