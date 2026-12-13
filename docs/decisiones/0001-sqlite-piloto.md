# ADR 0001: SQLite en el piloto, con salida verificada a un servidor

**Estado:** aceptada (diciembre de 2026).

## Contexto

El piloto corre en un solo Windows Server de CNEL, sin un servidor de base de datos asignado todavía. Se pidió empezar con SQLite y poder cambiar después. El sistema necesita varios usuarios concurrentes, historial «tal como estaba en una fecha», tablas de solo agregar y una auditoría encadenada.

## Decisión

SQLite en modo WAL, con estas piezas:

- **Historial y solo agregar:** disparadores equivalentes a los de MariaDB (`app/core/esquema_sqlite.py`).
- **FOR UPDATE:** emulado con `BEGIN IMMEDIATE` (`app/db.py`).
- **Respaldo:** en caliente cada hora.
- **Salida:** la herramienta `migrar_bd`, que copia y verifica tabla por tabla hacia MariaDB, PostgreSQL o SQL Server.
- **Pruebas:** las mismas corren en SQLite y en MariaDB.

## Alternativas consideradas

- **MariaDB desde el primer día:** más capacidad, pero exige un servidor más que instalar y administrar en el piloto.
- **SQL Server Express:** límite de 10 GB y de recursos, y sin las funciones de versionado que ya usa el diseño en MariaDB.

## Consecuencias

- **Un solo escritor.** La capacidad medida en 4 vCPU es de unas 160 peticiones/s y unos 12 reportes escritos por segundo sin errores (detalle en `docs/base-de-datos.md`).
- **Disciplina de programación.** Hay que leer antes de escribir, usar `with_for_update()` y no cargar tablas enteras. Está documentada y tiene pruebas.
- **Un solo servidor de aplicación.** El archivo de base no se comparte por red.

## Cuándo revisarla

- Más de 10 escrituras por segundo sostenidas.
- Un segundo servidor de aplicación.
- Requisito de alta disponibilidad con réplica.
