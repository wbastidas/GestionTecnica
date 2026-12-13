"""Equivalentes en SQLite de las funciones de MariaDB (modo piloto).

MariaDB da tres garantías que el sistema usa y que SQLite no trae de fábrica:

1. Tablas de solo agregar: aquí, disparadores BEFORE UPDATE/DELETE con RAISE(ABORT).
2. Versionado por sistema (FOR SYSTEM_TIME AS OF): aquí, disparadores AFTER UPDATE/DELETE que guardan la fila
   anterior completa (JSON) en ``historial_fila`` con la marca ``vigente_hasta`` (UTC). La consulta "a fecha"
   toma la primera versión cuyo ``vigente_hasta`` es posterior a la fecha pedida; si no hay, la fila actual.
3. Columnas espaciales: no se replican; las búsquedas por cercanía usan el índice (lat, lon) y la distancia se
   calcula en Python (ver app/api/red.py), igual que en MariaDB cuando no hay índice espacial.

Todo es idempotente (IF NOT EXISTS / DROP + CREATE) y se aplica desde las migraciones y desde las pruebas.
Para cambiar a MariaDB, PostgreSQL u otro motor ver docs/base-de-datos.md.
"""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.models import TABLAS_SOLO_AGREGAR, TABLAS_VERSIONADAS

TABLA_HISTORIAL = "historial_fila"


def _columnas(conn: Connection, tabla: str) -> list[str]:
    # PRAGMA no admite parámetros; `tabla` viene de las listas fijas del modelo, nunca del usuario
    return [r[1] for r in conn.execute(text(f'PRAGMA table_info("{tabla}")'))]


def _crear_historial(conn: Connection) -> None:
    conn.execute(text(
        f"CREATE TABLE IF NOT EXISTS {TABLA_HISTORIAL} ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, tabla VARCHAR(64) NOT NULL, fila_id INTEGER, "
        "operacion VARCHAR(6) NOT NULL, datos TEXT NOT NULL, vigente_hasta VARCHAR(26) NOT NULL)"))
    conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{TABLA_HISTORIAL}_busqueda "
                      f"ON {TABLA_HISTORIAL} (tabla, fila_id, vigente_hasta)"))


def _solo_agregar(conn: Connection, tabla: str) -> None:
    for op in ("UPDATE", "DELETE"):
        nombre = f"trg_{tabla}_no_{op.lower()}"
        conn.execute(text(f'DROP TRIGGER IF EXISTS "{nombre}"'))
        conn.execute(text(
            f'CREATE TRIGGER "{nombre}" BEFORE {op} ON "{tabla}" '
            f"BEGIN SELECT RAISE(ABORT, 'Tabla de solo agregar (append-only): {tabla}'); END"))


def _versionar(conn: Connection, tabla: str) -> None:
    cols = _columnas(conn, tabla)
    if not cols:
        return  # la tabla aún no existe (migración parcial)
    # json_object admite hasta ~1000 argumentos; las tablas versionadas tienen menos de 60 columnas
    pares = ", ".join(f"'{c}', OLD.\"{c}\"" for c in cols)
    fila_id = 'OLD."id"' if "id" in cols else "NULL"
    for op in ("UPDATE", "DELETE"):
        nombre = f"trg_{tabla}_hist_{op.lower()}"
        conn.execute(text(f'DROP TRIGGER IF EXISTS "{nombre}"'))
        conn.execute(text(  # nosec B608 - tabla y operación salen de listas fijas del código, no del usuario
            f'CREATE TRIGGER "{nombre}" AFTER {op} ON "{tabla}" BEGIN '  # nosec B608
            f"INSERT INTO {TABLA_HISTORIAL} (tabla, fila_id, operacion, datos, vigente_hasta) VALUES "
            f"('{tabla}', {fila_id}, '{op}', json_object({pares}), strftime('%Y-%m-%d %H:%M:%f', 'now')); END"))


def aplicar(conn: Connection) -> None:
    if conn.dialect.name != "sqlite":
        return
    _crear_historial(conn)
    for t in TABLAS_VERSIONADAS:
        _versionar(conn, t)
    for t in [*TABLAS_SOLO_AGREGAR, TABLA_HISTORIAL]:
        if _columnas(conn, t):
            _solo_agregar(conn, t)


def version_a_fecha(conn: Connection, tabla: str, fila_id: int, fecha_utc_naive) -> dict | None:
    """Fila tal como estaba en la fecha (UTC sin zona). None si no hay versión guardada posterior a la fecha."""
    import json

    f = fecha_utc_naive.strftime("%Y-%m-%d %H:%M:%S.%f")[:23]
    r = conn.execute(text(  # nosec B608 - nombre de tabla constante; los valores van como parámetros
        f"SELECT datos FROM {TABLA_HISTORIAL} WHERE tabla = :t AND fila_id = :i AND vigente_hasta > :f "  # nosec B608
        "ORDER BY vigente_hasta, id LIMIT 1"), {"t": tabla, "i": fila_id, "f": f}).scalar()
    return json.loads(r) if r else None
