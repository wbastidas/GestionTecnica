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


def test_for_update_serializa_auditoria_y_secuencias(bd):
    """Regresión: con 400 inicios de sesión simultáneos la cadena de auditoría se bifurcaba en SQLite porque
    SELECT ... FOR UPDATE no bloqueaba nada. Muchos hilos auditan y piden números de secuencia a la vez: la
    cadena debe seguir íntegra y los números no deben repetirse (app/db.py, _bloqueo_para_actualizar_sqlite)."""
    from app.core import auditoria
    from app.core.utilidades import siguiente

    clave = f"prueba-concurrencia-{time.time_ns()}"
    numeros: list[int] = []
    errores: list[str] = []
    salida = threading.Barrier(24)

    def trabajar(n: int):
        try:
            salida.wait()
            for _ in range(5):
                with SessionLocal() as s:
                    auditoria.registrar(s, "PRUEBA_CONCURRENCIA", detalle={"hilo": n})
                    numeros.append(siguiente(s, clave))
                    s.commit()
        except Exception as e:  # noqa: BLE001
            errores.append(repr(e))

    hilos = [threading.Thread(target=trabajar, args=(i,)) for i in range(24)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert errores == []
    assert sorted(numeros) == list(range(1, 121))
    with SessionLocal() as s:
        assert auditoria.verificar_cadena(s)["integra"]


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


@pytest.mark.skipif(not ES_SQLITE, reason="plan de consulta de SQLite")
def test_consultas_frecuentes_usan_indices(bd):
    """Regresión de la prueba de carga: «Mis reportes» y la agrupación de repetidos no deben recorrer tablas."""
    from app.tasks import tareas

    assert tareas.mantener_base() == "optimizado"
    with get_engine().connect() as c:
        def plan(sql: str) -> str:
            return " | ".join(r[-1] for r in c.exec_driver_sql("EXPLAIN QUERY PLAN " + sql))

        assert "ix_mensaje_crudo_usuario" in plan(
            "SELECT * FROM mensaje_crudo WHERE usuario_id = 5 ORDER BY id DESC LIMIT 50")
        assert "ix_incidente_cliente" in plan(
            "SELECT * FROM incidente WHERE estado IN ('NUEVO','ASIGNADO') AND ultimo_reporte_en >= '2026-01-01' "
            "AND cliente_id = 5 LIMIT 1")
        assert "ix_incidente_alimentador_estado" in plan(
            "SELECT count(*) FROM incidente WHERE alimentador_id = 3 AND estado IN ('NUEVO','ASIGNADO') "
            "AND ultimo_reporte_en >= '2026-01-01'")


@pytest.mark.skipif(not ES_SQLITE, reason="bloqueo de escritura de SQLite")
def test_for_update_con_escritor_ocupado_da_error_de_sqlalchemy(bd):
    """Si otro proceso retiene la escritura más que la espera configurada, FOR UPDATE falla con
    sqlalchemy.exc.OperationalError (que app/main.py convierte en 503 «ocupado»), no con el error crudo del
    controlador, que terminaba en 500 (visto en la prueba de carga extrema)."""
    import sqlite3

    from sqlalchemy.exc import OperationalError

    from app.config import get_settings
    from app.core import auditoria

    bloqueo = sqlite3.connect(get_settings().database_url.split("///", 1)[1], timeout=1)
    bloqueo.execute("BEGIN IMMEDIATE")
    try:
        with SessionLocal() as s:
            crudo = s.connection().connection.driver_connection
            crudo.execute("PRAGMA busy_timeout=100")
            try:
                with pytest.raises(OperationalError, match="locked"):
                    auditoria.registrar(s, "PRUEBA_OCUPADO")
            finally:
                crudo.execute(f"PRAGMA busy_timeout={int(get_settings().sqlite_espera_s * 1000)}")
    finally:
        bloqueo.rollback()
        bloqueo.close()
