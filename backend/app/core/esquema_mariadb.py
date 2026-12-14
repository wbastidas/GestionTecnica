"""Funciones propias de MariaDB 11.4: versionado de sistema, tablas de solo agregar y columnas espaciales.

`aplicar` es el punto único que llaman las migraciones y las pruebas: en SQLite delega en app/core/esquema_sqlite.py,
en otros motores no hace nada (ver docs/base-de-datos.md para portar estas garantías a PostgreSQL o SQL Server)."""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.models import TABLAS_SOLO_AGREGAR, TABLAS_VERSIONADAS

# Tablas con ubicación: columna POINT (SRID 4326) mantenida por disparadores + índice espacial
TABLAS_ESPACIALES = ["poste", "punto_instalacion", "incidente"]


def _existe_columna(conn: Connection, tabla: str, columna: str) -> bool:
    return bool(conn.execute(text(
        "SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = DATABASE() "
        "AND table_name = :t AND column_name = :c"), {"t": tabla, "c": columna}).scalar())


def _versionada(conn: Connection, tabla: str) -> bool:
    return bool(conn.execute(text(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE() "
        "AND table_name = :t AND table_type = 'SYSTEM VERSIONED'"), {"t": tabla}).scalar())


def aplicar(conn: Connection) -> None:
    if conn.dialect.name == "sqlite":
        from app.core import esquema_sqlite

        esquema_sqlite.aplicar(conn)
        return
    if conn.dialect.name not in ("mysql", "mariadb"):
        return
    # 1. Columna espacial (antes del versionado: luego ALTER queda restringido) para consultas por cercanía (ST_Distance_Sphere, MBRContains)
    for t in TABLAS_ESPACIALES:
        if not _existe_columna(conn, t, "geom"):
            conn.execute(text(f"ALTER TABLE `{t}` ADD COLUMN geom POINT REF_SYSTEM_ID=4326 NULL"))
        for op in ("INSERT", "UPDATE"):
            nombre = f"trg_{t}_geom_{op.lower()}"
            conn.execute(text(f"DROP TRIGGER IF EXISTS `{nombre}`"))
            conn.execute(text(
                f"CREATE TRIGGER `{nombre}` BEFORE {op} ON `{t}` FOR EACH ROW "
                f"SET NEW.geom = IF(NEW.lat IS NULL OR NEW.lon IS NULL, NULL, "
                f"ST_PointFromText(CONCAT('POINT(', NEW.lon, ' ', NEW.lat, ')'), 4326))"))
        # `t` sale de la lista fija TABLAS_ESPACIALES, nunca de datos del usuario
        conn.execute(text(f"UPDATE `{t}` SET geom = ST_PointFromText(CONCAT('POINT(', lon, ' ', lat, ')'), 4326) "  # nosec B608
                          f"WHERE lat IS NOT NULL AND geom IS NULL"))
        existe_idx = conn.execute(text(
            "SELECT COUNT(*) FROM information_schema.statistics WHERE table_schema = DATABASE() "
            "AND table_name = :t AND index_name = :i"), {"t": t, "i": f"ix_{t}_latlon"}).scalar()
        if not existe_idx:
            conn.execute(text(f"CREATE INDEX `ix_{t}_latlon` ON `{t}` (lat, lon)"))
    # 2. Historia completa (consultable con FOR SYSTEM_TIME AS OF) de catálogos, red y fichas
    for t in TABLAS_VERSIONADAS:
        if not _versionada(conn, t):
            conn.execute(text(f"ALTER TABLE `{t}` ADD SYSTEM VERSIONING"))
    # 3. Solo agregar: la base de datos rechaza UPDATE y DELETE aunque la aplicación lo intente
    for t in TABLAS_SOLO_AGREGAR:
        for op in ("UPDATE", "DELETE"):
            nombre = f"trg_{t}_no_{op.lower()}"
            conn.execute(text(f"DROP TRIGGER IF EXISTS `{nombre}`"))
            conn.execute(text(
                f"CREATE TRIGGER `{nombre}` BEFORE {op} ON `{t}` FOR EACH ROW "
                f"SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Tabla de solo agregar (append-only): {t}'"))
