# ADR 0003: SIG en Oracle 11gR2 con python-oracledb thick e Instant Client 19

**Estado:** aceptada.

## Contexto

La geodatabase de ArcGIS de CNEL está en Oracle 11gR2, con `ST_GEOMETRY` de Esri.

- El modo thin de python-oracledb solo habla con Oracle 12.1 o posterior.
- Las funciones `sde.st_*` necesitan extproc (ST_SHAPELIB) configurado en el listener, y no siempre lo está.

## Decisión

- **Conexión:** modo thick con Oracle Instant Client 19, que conecta con servidores 11.2 y es el mínimo que aceptan las versiones actuales de python-oracledb.
- **Lectura:** solo lectura, de las vistas `_EVW`, con `SET TRANSACTION READ ONLY` y `ROLLBACK`.
- **Geometría:** modo `auto`. Primero intenta WKT con `sde.st_astext`; si falta extproc, lee los atributos `SHAPE.MINX`/`MINY` del objeto, suficientes para capas de puntos.
- **Prueba de punta a punta:** contra un Oracle XE 11.2 real.

## Alternativas consideradas

- **Servicios REST de ArcGIS Server (FeatureServer):** no siempre están publicados todos los atributos, hay límites de registros por consulta y depende de otro servidor. Sigue siendo una opción si CNEL publica las capas.
- **Cliente Oracle 11.2:** obliga a fijar python-oracledb 3.4.x, una versión sin soporte futuro.

## Consecuencias

- Hay que instalar Instant Client 19 y Visual C++ en el servidor.
- Para capas de líneas o polígonos sin extproc, solo se obtiene la caja envolvente. Hoy no se usan.
- Cuando CNEL actualice Oracle a 19c o posterior, se puede pasar a modo thin quitando `GT_ORACLE_CLIENTE_DIR`.
