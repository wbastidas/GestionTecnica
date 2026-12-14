# SIG: lectura de ArcGIS sobre Oracle 11gR2 (ST_GEOMETRY)

Cuando el sistema necesita datos del SIG (red, postes, transformadores, clientes), los lee **solo lectura** de la geodatabase empresarial de ArcGIS. En CNEL esa geodatabase está en Oracle 11gR2, con geometrías Esri `ST_GEOMETRY`. El código está en `backend/app/connectors/reales/sig_geodatabase.py`.

## 1. Cliente de Oracle (lo más importante)

python-oracledb tiene dos modos:

- **thin:** sin cliente de Oracle. Solo habla con Oracle 12.1 o posterior; contra 11g falla con `DPY-3010`.
- **thick:** usa Oracle Instant Client. Es el modo obligatorio para 11gR2.

| Componente | Versión | Por qué |
| --- | --- | --- |
| Oracle Instant Client (Basic o Basic Light) | **19** (64 bits) | Se conecta a servidores 11.2 y es el mínimo que acepta python-oracledb 2.x y posteriores |
| python-oracledb | la de `pyproject.toml` (`[sig]`) | Con un cliente 11.2 solo funcionaría la versión 3.4.x; no lo use en producción |
| Visual C++ Redistributable 2017 o posterior | 64 bits | Lo requiere Instant Client 19 en Windows |

Instalación en Windows:

1. Descomprima Instant Client en `C:\oracle\instantclient_19_xx`.
2. En `config\gestion.env`:

   ```ini
   GT_CONECTOR_SIG=real
   GT_SIG_DATABASE_URL=oracle+oracledb://lector_sig:CLAVE@servidor-sig:1521/?service_name=SIGPROD
   GT_ORACLE_CLIENTE_DIR=C:/oracle/instantclient_19_xx
   GT_SIG_MAPEO_ARCHIVO=C:/GestionTecnica/config/sig-mapeo.json
   ```

3. Reinicie los servicios y pruebe la conexión (sección 4).

El cliente se inicializa una vez por proceso (`preparar_cliente_oracle`). El tiempo máximo por llamada (`call_timeout`, `GT_SIG_TIEMPO_MAX_S`) requiere cliente 18 o posterior; con un cliente más viejo solo se registra una advertencia.

## 2. Usuario de solo lectura

El Área SIG o el DBA crea un usuario exclusivo con los permisos mínimos. Ejemplo (ajuste dueños y vistas):

```sql
CREATE USER lector_sig IDENTIFIED BY "…";
GRANT CREATE SESSION TO lector_sig;
GRANT SELECT ON sig.subestacion_evw TO lector_sig;     -- y las demás vistas del mapeo
GRANT EXECUTE ON sde.st_geometry TO lector_sig;        -- para leer las columnas SHAPE
GRANT EXECUTE ON sde.st_astext TO lector_sig;          -- opcional: geometría como texto (requiere extproc)
```

Además del permiso, cada consulta abre `SET TRANSACTION READ ONLY` y termina en `ROLLBACK`: aunque alguien diera más permisos por error, el sistema no escribe en el SIG.

## 3. Vistas versionadas y geometría

- **Clases versionadas:** se leen las vistas `_EVW` (versión DEFAULT o la indicada en `"version_sde"`, p. ej. `"SDE.DEFAULT"`, que se fija con `sde.version_util.set_current_version`).
- **Geometría** (`"geometria_modo"` en el mapeo):
  - `auto` (predeterminado): intenta `sde.st_astext(SHAPE)` (WKT). Si Oracle responde que falta extproc (`ORA-28575` y similares, porque la biblioteca ST_SHAPELIB no está configurada en el listener), pasa a leer `t.SHAPE.MINX` y `t.SHAPE.MINY`. Esos atributos no necesitan extproc y alcanzan para capas de puntos: postes, transformadores, clientes y subestaciones. El modo elegido se recuerda en el proceso para no reintentar.
  - `wkt`: solo `st_astext`.
  - `minxy`: solo los atributos del objeto.
- **Fechas de edición** (editor tracking): ArcGIS puede guardarlas en UTC o en hora local. Use `"fechas_utc": true/false` según lo confirme el Área SIG.
- **Proyección:** `GT_SIG_EPSG_ORIGEN` (predeterminado 32717, UTM 17S); se convierte a WGS84.
- **11g no tiene `FETCH FIRST`:** las muestras usan `ROWNUM`. Las CLOB llegan como texto y las filas en lotes de 2000.

## 4. Probar la conexión

```powershell
cd C:\GestionTecnica\app
$env:GT_ARCHIVO_ENV = "C:\GestionTecnica\config\gestion.env"
..\python\Scripts\python.exe -m app.herramientas.probar_sig --filas 3
```

Informa:

- las versiones del cliente (y si está en modo thick) y del servidor;
- si `ST_GEOMETRY` funciona con WKT o hay que leer MINX/MINY;
- por cada vista del mapeo: si existe, cuántas filas tiene, qué columnas faltan y unas filas de muestra. En la vista de clientes, cédula, teléfono y nombre salen enmascarados.

Úsela al instalar, al cambiar el mapeo y cuando falle la verificación nocturna (02:00).

## 5. Mapeo de vistas y campos

El mapeo predeterminado (`MAPEO_POR_DEFECTO` en `sig_geodatabase.py`) es un ejemplo hasta que el Área SIG confirme los nombres reales. Copie esa estructura a `config\sig-mapeo.json` y ajústela.

Todos los identificadores (vistas y columnas) se validan contra una expresión de lista blanca antes de armar el SQL. Los valores van siempre como parámetros.

## 6. Cómo se probó

`infra/pruebas/sig_oracle11g.py` corre contra un Oracle XE 11.2 real, con un esquema que imita ArcGIS: tipo `SDE.ST_GEOMETRY`, `st_astext`, vistas `_EVW` y 250 postes y 50 transformadores ficticios (`infra/pruebas/oracle11g/esquema_sig.sql`). Resultado: **9/9**.

- Modo thick contra 11.2.
- El usuario no puede escribir.
- Carga inicial completa con WKT.
- Verificación sin cambios: 0 alarmas.
- Paso automático a MINX/MINY al desactivar extproc.
- Alarma por un transformador movido en el SIG sin respaldo en el sistema.

Las pruebas unitarias del conector están en `backend/tests/test_sig_oracle.py`.
