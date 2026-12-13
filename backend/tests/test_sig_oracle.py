"""Conector del SIG sobre Oracle 11gR2 con ST_GEOMETRY: SQL generado y paso automático a MINX/MINY sin extproc.

Las pruebas contra un Oracle real están en infra/pruebas/sig_oracle11g.py (requieren el contenedor Oracle XE 11g)."""
from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import DBAPIError

from app.connectors.reales.sig_geodatabase import MAPEO_POR_DEFECTO, SigGeodatabase, _ident


def _conector(dialecto="oracle", **mapeo):
    c = object.__new__(SigGeodatabase)
    c.dialecto = dialecto
    c.mapeo = {**MAPEO_POR_DEFECTO, **mapeo}
    c._modo_geom = c.mapeo["geometria_modo"]
    return c


def test_sql_oracle_wkt_y_incremental():
    sql, params = _conector()._sql("postes", datetime(2026, 1, 1, 5, tzinfo=UTC), "wkt")
    assert "sde.st_astext(t.SHAPE) AS geometria_wkt" in sql
    assert sql.endswith("WHERE t.LAST_EDITED_DATE > :desde")
    assert params["desde"] == datetime(2026, 1, 1, 5)  # UTC sin zona


def test_sql_oracle_sin_extproc_lee_atributos_del_objeto():
    sql, _ = _conector()._sql("transformadores", None, "minxy")
    assert "t.SHAPE.MINX AS geom_x" in sql and "t.SHAPE.MINY AS geom_y" in sql
    assert "st_astext" not in sql


def test_muestra_usa_rownum_en_oracle_11g_y_top_en_sql_server():
    sql, _ = _conector()._sql("postes", datetime(2026, 1, 1, tzinfo=UTC), "wkt", muestra=5)
    assert "FETCH FIRST" not in sql and "ROWNUM <= 5" in sql and " AND " in sql
    sql, _ = _conector("mssql")._sql("postes", None, "wkt", muestra=5)
    assert sql.startswith("SELECT TOP 5 ") and "t.SHAPE.STAsText()" in sql


def test_fechas_en_hora_local_del_sig():
    c = _conector(fechas_utc=False)
    _, params = c._sql("postes", datetime(2026, 1, 1, 12, tzinfo=UTC), "wkt")
    assert params["desde"] == datetime(2026, 1, 1, 7)  # Guayaquil UTC-5
    f = c._fecha(datetime(2026, 1, 1, 7))
    assert f.astimezone(UTC) == datetime(2026, 1, 1, 12, tzinfo=UTC)


class _ErrorOracle(Exception):
    pass


def test_auto_pasa_a_minxy_si_oracle_no_tiene_extproc(monkeypatch, caplog):
    c = _conector()
    llamadas = []

    def ejecutar(sql, params):
        llamadas.append(sql)
        if "st_astext" in sql:
            raise DBAPIError(sql, params, _ErrorOracle("ORA-28575: unable to open RPC connection to external "
                                                       "procedure agent"))
        return [{"codigo_sig": "G1", "codigo": "P-1", "alimentador_codigo_sig": "A1", "direccion": None,
                 "sector": None, "ciudad": None, "fecha_edicion": None, "geom_x": 650123.5, "geom_y": 9763210.25}]

    monkeypatch.setattr(c, "_ejecutar", ejecutar)
    postes = c.postes()
    assert postes[0].geometria_wkt == "POINT (650123.5 9763210.25)"
    assert c._modo_geom == "minxy"
    assert "extproc" in caplog.text
    # Las siguientes consultas ya no intentan st_astext
    c.postes()
    assert sum("st_astext" in s for s in llamadas) == 1


def test_otros_errores_de_oracle_no_se_ocultan(monkeypatch):
    c = _conector()

    def ejecutar(sql, params):
        raise DBAPIError(sql, params, _ErrorOracle("ORA-00942: table or view does not exist"))

    monkeypatch.setattr(c, "_ejecutar", ejecutar)
    with pytest.raises(DBAPIError):
        c.postes()


def test_modo_wkt_fijo_no_cae_a_minxy(monkeypatch):
    c = _conector(geometria_modo="wkt")

    def ejecutar(sql, params):
        raise DBAPIError(sql, params, _ErrorOracle("ORA-28575"))

    monkeypatch.setattr(c, "_ejecutar", ejecutar)
    with pytest.raises(DBAPIError):
        c.postes()


@pytest.mark.parametrize("malo", ["SIG.POSTE; DROP TABLE X", "a b", "x--", "1abc", "SIG.POSTE.EVW.X", "t.SHAPE)"])
def test_identificadores_del_mapeo_en_lista_blanca(malo):
    with pytest.raises(ValueError):
        _ident(malo)


def test_mapeo_malicioso_no_llega_al_sql():
    c = _conector(vistas={"postes": {"vista": "SIG.POSTE_EVW", "campos": {"codigo": "X FROM DUAL--"}}})
    with pytest.raises(ValueError):
        c._sql("postes", None, "wkt")


def test_enmascarado_de_datos_personales_en_diagnostico():
    from app.herramientas.probar_sig import _enmascarar

    f = _enmascarar({"cedula": "0912345678", "telefono": "0991234567", "nombre": "Cliente Ficticio", "kva": 50})
    assert f == {"cedula": "09…", "telefono": "09…", "nombre": "Cl…", "kva": 50}
