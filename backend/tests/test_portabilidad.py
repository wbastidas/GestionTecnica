"""Garantías de la base de datos que no dependen del motor: solo agregar, historial y concurrencia en SQLite."""
from __future__ import annotations

import threading
import time
from datetime import UTC, datetime

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DatabaseError

from app.db import SessionLocal, get_engine
from app.models import Transformador

ES_SQLITE = get_engine().dialect.name == "sqlite"


def test_tablas_solo_agregar_rechazan_cambios(bd):
    with get_engine().connect() as c:
        ident = c.execute(text("SELECT MIN(id) FROM auditoria")).scalar()
        assert ident is not None
        for sql in ("UPDATE auditoria SET accion = 'X' WHERE id = :i", "DELETE FROM auditoria WHERE id = :i"):
            with pytest.raises(DatabaseError, match="append-only"):
                c.execute(text(sql), {"i": ident})
            c.rollback()


@pytest.mark.skipif(not ES_SQLITE, reason="MariaDB usa versionado por sistema propio")
def test_sqlite_pragmas_de_concurrencia(bd):
    with get_engine().connect() as c:
        assert c.execute(text("PRAGMA journal_mode")).scalar().lower() == "wal"
        assert c.execute(text("PRAGMA busy_timeout")).scalar() >= 1000
        assert c.execute(text("PRAGMA foreign_keys")).scalar() == 1


@pytest.mark.skipif(not ES_SQLITE, reason="MariaDB usa versionado por sistema propio")
def test_sqlite_historial_a_fecha(bd, como):
    from app.core import esquema_sqlite

    with SessionLocal() as s:
        t = s.scalars(select(Transformador).order_by(Transformador.id)).first()
        original = t.placa
        antes = datetime.now(UTC)
        time.sleep(0.01)
        t.placa = "PLACA-HISTORIA-1"
        s.commit()
        try:
            v = esquema_sqlite.version_a_fecha(s.connection(), "transformador", t.id, antes.replace(tzinfo=None))
            assert v is not None and v["placa"] == original
            # A través de la API (el director ve toda la unidad)
            r = como("director").get(f"/api/transformadores/{t.id}/a-fecha", params={"fecha": antes.isoformat()})
            assert r.status_code == 200, r.text
            assert r.json()["placa"] == original
            r = como("director").get(f"/api/transformadores/{t.id}/a-fecha",
                                         params={"fecha": datetime.now(UTC).isoformat()})
            assert r.json()["placa"] == "PLACA-HISTORIA-1"
        finally:
            t.placa = original
            s.commit()
        # El historial también es de solo agregar
        with pytest.raises(DatabaseError, match="append-only"):
            s.execute(text("DELETE FROM historial_fila"))
        s.rollback()


@pytest.mark.skipif(not ES_SQLITE, reason="prueba del bloqueo de escritura de SQLite")
def test_sqlite_escrituras_concurrentes_no_fallan(bd):
    """30 hilos escriben a la vez: busy_timeout los pone en fila en lugar de fallar con 'database is locked'."""
    errores: list[str] = []

    def escribir(n: int):
        try:
            with SessionLocal() as s:
                s.execute(text("INSERT INTO historial_fila (tabla, fila_id, operacion, datos, vigente_hasta) "
                               "VALUES ('prueba', :n, 'UPDATE', '{}', '2000-01-01')"), {"n": n})
                s.commit()
        except Exception as e:  # noqa: BLE001
            errores.append(repr(e))

    hilos = [threading.Thread(target=escribir, args=(i,)) for i in range(30)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert errores == []


@pytest.mark.skipif(not ES_SQLITE, reason="copia desde el piloto SQLite")
def test_migrar_bd_copia_y_verifica(bd, tmp_path):
    from app.config import get_settings
    from app.db import configurar_engine
    from app.herramientas import migrar_bd

    url_origen = get_settings().database_url
    try:
        r = migrar_bd.migrar(url_origen, f"sqlite:///{tmp_path}/destino.db")
    finally:
        configurar_engine(url_origen)
    assert r["correcto"], r
    assert r["auditoria"]["revisados"] > 0
    # Nunca sobrescribe un destino con datos
    try:
        with pytest.raises(SystemExit, match="ya tiene datos"):
            migrar_bd.migrar(url_origen, f"sqlite:///{tmp_path}/destino.db")
    finally:
        configurar_engine(url_origen)
