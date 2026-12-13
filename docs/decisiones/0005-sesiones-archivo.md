# ADR 0005: sesiones en un archivo SQLite compartido sin Redis

**Estado:** aceptada.

## Contexto

Las sesiones son del lado del servidor (BFF): la cookie solo lleva un identificador. Varias instancias de la API deben ver las mismas sesiones, los mismos bloqueos por fuerza bruta y los mismos límites de inicio de sesión. En Windows no hay Redis.

## Decisión

Un almacén clave-valor en un archivo SQLite aparte (`GT_ALMACEN_SESIONES=archivo`):

- WAL, una conexión por hilo y `BEGIN IMMEDIATE` en las escrituras;
- la «última actividad» se actualiza como máximo cada 60 s;
- al rotar la sesión, el identificador anterior sigue valiendo 30 s como alias, por las peticiones en vuelo.

El límite de peticiones por usuario se cuenta en memoria de cada proceso. Los límites de seguridad (fuerza bruta e inicio de sesión) sí se comparten.

## Consecuencias

- Con 400 usuarios no hubo errores de bloqueo en el almacén. El primer diseño, que escribía el contador de límites en cada petición, sí los tenía.
- Con Redis (`GT_USAR_REDIS=true` o `GT_ALMACEN_SESIONES=redis`) todo pasa a Redis sin cambiar código.
