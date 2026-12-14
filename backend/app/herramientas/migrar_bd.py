"""Copia toda la base de datos de un motor a otro (p. ej. del piloto SQLite a MariaDB, PostgreSQL o SQL Server).

Uso (con la API y el programador DETENIDOS, para que nadie escriba durante la copia):

    python -m app.herramientas.migrar_bd --origen sqlite:///C:/GestionTecnica/datos/gestion.db ^
        --destino "mysql+pymysql://gestion:CLAVE@servidor-bd:3306/gestion?charset=utf8mb4"

Pasos que hace:
1. Verifica que el destino esté vacío (sin tablas del sistema con filas). Nunca sobrescribe datos.
2. Crea el esquema en el destino con las migraciones de Alembic (mismo esquema que una instalación nueva) y aplica
   las garantías del motor (versionado y solo agregar en MariaDB; disparadores en SQLite).
3. Copia las tablas en orden de dependencias (claves foráneas), por lotes, conservando los identificadores.
4. Ajusta los contadores de identificadores (PostgreSQL: secuencias; SQL Server: IDENTITY_INSERT).
5. Verifica: mismo número de filas por tabla, misma huella SHA-256 de cada tabla y cadena de auditoría íntegra.

El historial de versiones del piloto (tabla historial_fila de SQLite) se copia como tabla de consulta en el destino.
En MariaDB, el versionado por sistema empieza a registrar desde el momento de la migración.
Ver docs/base-de-datos.md.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Column, Integer, MetaData, String, Table, Text, create_engine, func, inspect, select, text

log = logging.getLogger("migrar_bd")
LOTE = 2000


def _tabla_historial(meta: MetaData) -> Table:
    return Table("historial_fila", meta, Column("id", Integer, primary_key=True), Column("tabla", String(64)),
                 Column("fila_id", Integer), Column("operacion", String(6)), Column("datos", Text),
                 Column("vigente_hasta", String(26)))


def _normal(v):
    """Valor comparable entre motores (las fechas y decimales vuelven con tipos distintos según el controlador)."""
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.replace(tzinfo=None).isoformat(timespec="seconds")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, Decimal | float):
        return f"{float(v):.6f}"
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, dict | list):
        return json.dumps(v, sort_keys=True, ensure_ascii=False)
    if isinstance(v, bytes):
        return hashlib.sha256(v).hexdigest()
    return str(v)


def huella_tabla(conn, tabla: Table) -> tuple[int, str]:
    h = hashlib.sha256()
    n = 0
    orden = list(tabla.primary_key.columns) or list(tabla.columns)
    cols = [c for c in tabla.columns if c.name != "geom"]
    for fila in conn.execute(select(*cols).order_by(*orden)).yield_per(LOTE):
        h.update(json.dumps([_normal(v) for v in fila], ensure_ascii=False).encode())
        n += 1
    return n, h.hexdigest()


def _crear_esquema(url_destino: str) -> None:
    from alembic.config import Config

    from alembic import command
    from app.db import configurar_engine

    configurar_engine(url_destino)
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")


def migrar(url_origen: str, url_destino: str, verificar_solo: bool = False) -> dict:
    from app import models  # noqa: F401  registra las tablas
    from app.db import Base

    origen = create_engine(url_origen)
    destino = create_engine(url_destino)
    tablas = [t for t in Base.metadata.sorted_tables]

    if not verificar_solo:
        nombres_destino = set(inspect(destino).get_table_names())
        with destino.connect() as c:
            ocupadas = [t.name for t in tablas if t.name in nombres_destino
                        and c.execute(select(func.count()).select_from(t)).scalar()]
        if ocupadas:
            raise SystemExit(f"El destino ya tiene datos en: {', '.join(ocupadas[:10])}. Use una base vacía.")
        _crear_esquema(url_destino)
        dialecto = destino.dialect.name
        with origen.connect() as co, destino.begin() as cd:
            if dialecto in ("mysql", "mariadb"):
                cd.execute(text("SET FOREIGN_KEY_CHECKS=0"))
            for t in tablas:
                cols = [c for c in t.columns if c.name != "geom"]  # geom lo calculan los disparadores de MariaDB
                ins = t.insert()
                identidad = dialecto == "mssql" and any(c.autoincrement is True or c.primary_key for c in t.columns)
                if identidad:
                    cd.execute(text(f"SET IDENTITY_INSERT [{t.name}] ON"))
                total = 0
                lote: list[dict] = []
                for fila in co.execute(select(*cols)).mappings().yield_per(LOTE):
                    lote.append(dict(fila))
                    if len(lote) >= LOTE:
                        cd.execute(ins, lote)
                        total += len(lote)
                        lote = []
                if lote:
                    cd.execute(ins, lote)
                    total += len(lote)
                if identidad:
                    cd.execute(text(f"SET IDENTITY_INSERT [{t.name}] OFF"))
                if dialecto == "postgresql" and "id" in t.columns and total:
                    # nombre de tabla tomado de los modelos, no del usuario
                    cd.execute(text(f"SELECT setval(pg_get_serial_sequence('\"{t.name}\"', 'id'), "  # nosec B608
                                    f"(SELECT MAX(id) FROM \"{t.name}\"))"))
                log.info("%-32s %8d filas", t.name, total)
            if dialecto in ("mysql", "mariadb"):
                cd.execute(text("SET FOREIGN_KEY_CHECKS=1"))
            # Historial del piloto SQLite (si existe) como tabla de consulta
            if "historial_fila" in inspect(origen).get_table_names():
                m = MetaData()
                h = _tabla_historial(m)
                if dialecto != "sqlite":
                    m.create_all(cd, checkfirst=True)
                filas = [dict(r) for r in co.execute(select(h)).mappings()]
                if filas:
                    cd.execute(h.insert(), filas)
                log.info("%-32s %8d filas", "historial_fila", len(filas))

    # Verificación
    diferencias = []
    with origen.connect() as co, destino.connect() as cd:
        for t in tablas:
            a, b = huella_tabla(co, t), huella_tabla(cd, t)
            if a != b:
                diferencias.append({"tabla": t.name, "origen_filas": a[0], "destino_filas": b[0]})
    from sqlalchemy.orm import Session

    from app.core.auditoria import verificar_cadena

    with Session(destino) as s:
        cadena = verificar_cadena(s, limite=10**9)
    resultado = {"tablas": len(tablas), "diferencias": diferencias, "auditoria": cadena,
                 "correcto": not diferencias and cadena["integra"]}
    return resultado


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--origen", required=True, help="URL SQLAlchemy de la base actual")
    p.add_argument("--destino", required=True, help="URL SQLAlchemy de la base nueva (vacía)")
    p.add_argument("--solo-verificar", action="store_true", help="No copia: compara origen y destino")
    a = p.parse_args(argv)
    r = migrar(a.origen, a.destino, verificar_solo=a.solo_verificar)
    print(json.dumps(r, ensure_ascii=False, indent=2))
    return 0 if r["correcto"] else 1


if __name__ == "__main__":
    sys.exit(main())
