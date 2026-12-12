# Conectores

Cada integración tiene una interfaz común y dos implementaciones. Se elige con variables de entorno:

| Variable | Sistema | `simulado` | `real` |
| --- | --- | --- | --- |
| `GT_CONECTOR_SIG` | Geodatabase del SIG (ArcGIS) | Red ficticia de ~1 150 postes y 380 transformadores | Lectura SQL de solo lectura (Oracle o SQL Server) |
| `GT_CONECTOR_OT` | Sistema de órdenes de trabajo | OT ficticias por cuadrilla | Servicio web REST |
| `GT_CONECTOR_ADMS` | ADMS/SCADA | Eventos y mediciones horarias ficticias | Servicio web REST |
| `GT_CONECTOR_HUNTER` | GPS de vehículos | Recorridos ficticios coherentes con las OT | Servicio web REST |
| `GT_CONECTOR_COMERCIAL` | Sistema comercial y clima | Consumos y temperaturas ficticias | Servicio web REST |

Todas las lecturas son de **solo lectura**. Cada ejecución queda registrada (registros leídos, duración, errores) y se ve en *Administración → Conectores*, donde también se puede ejecutar una lectura bajo demanda.

## SIG (geodatabase)

- `GT_SIG_DATABASE_URL`: cadena de SQLAlchemy, por ejemplo `oracle+oracledb://usuario:clave@servidor:1521/?service_name=SIG` o `mssql+pyodbc://...`. Use un usuario de solo lectura.
- Construya la imagen con los controladores: `docker compose build --build-arg CON_SIG=true api worker beat`. SQL Server requiere además el controlador ODBC de Microsoft en la imagen.
- `GT_SIG_EPSG_ORIGEN`: proyección del SIG (predeterminado 32717, UTM 17S). Las geometrías se convierten a WGS84.
- `GT_SIG_MAPEO_ARCHIVO`: JSON con los nombres reales de vistas y campos. El mapeo predeterminado está en `backend/app/connectors/reales/sig_geodatabase.py` (`MAPEO_POR_DEFECTO`); copie esa estructura y ajústela con el Área SIG. Los identificadores se validan contra una lista blanca para evitar inyección SQL.
- Se recomiendan las vistas versionadas (`_EVW`) y el campo de última edición para la lectura incremental.

## Servicios web (OT, ADMS, Hunter, comercial)

Variables `GT_OT_API_URL`, `GT_OT_API_TOKEN`, `GT_ADMS_API_URL`, `GT_ADMS_API_TOKEN`, `GT_HUNTER_API_URL`, `GT_HUNTER_API_TOKEN`, `GT_COMERCIAL_API_URL` y `GT_COMERCIAL_API_TOKEN` (token Bearer).

Las rutas y campos esperados son **provisionales** hasta que CNEL documente sus servicios (`backend/app/connectors/reales/servicios_web.py`):

| Servicio | Ruta | Respuesta (lista JSON) |
| --- | --- | --- |
| OT | `GET /ordenes?desde&hasta&cuadrilla` | `id, tipo, area, estado, descripcion, cuadrilla, fecha_asignacion, fecha_inicio, fecha_fin, poste, codigo_unico, direccion, latitud, longitud` |
| ADMS | `GET /eventos?desde&hasta`, `GET /eventos/activos` | `id, tipo, alimentador, inicio, fin, descripcion, operador, acciones, clientes_afectados` |
| ADMS | mediciones horarias de cabecera y de transformadores con medición | potencia activa y reactiva por hora |
| Hunter | `GET /recorrido?placa&desde&hasta` | `fecha_hora, lat, lon, velocidad, evento` |
| Comercial | `GET /consumos?periodo`, `GET /clima/temperatura-horaria` | `codigo_unico, kwh` · temperaturas horarias |

Si un servicio de CNEL tiene otra forma, solo se adapta la clase del conector: el resto del sistema no cambia.
