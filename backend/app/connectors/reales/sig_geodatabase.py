"""Lectura directa de solo lectura de la geodatabase empresarial del SIG (Oracle o SQL Server).

Requisitos (sección 5):
- usuario de base de datos exclusivo, de solo lectura, limitado a las vistas necesarias;
- si las clases están versionadas, leer las VISTAS VERSIONADAS (o la versión DEFAULT conciliada);
- geometrías como WKT (la conversión de proyección se hace en el servicio de sincronización);
- lectura incremental por fecha de edición cuando el SIG la registra (editor tracking).

El mapeo de vistas y campos se define en un JSON (GT_SIG_MAPEO_ARCHIVO) cuando el Área SIG confirme
los nombres reales. Los identificadores se validan contra una lista blanca para evitar inyección.

ArcGIS sobre Oracle 11gR2 con ST_GEOMETRY (Esri), el caso de CNEL (ver docs/sig-oracle.md):
- python-oracledb en modo "thin" solo habla con Oracle 12.1+; para 11gR2 se usa el modo "thick" con Oracle
  Instant Client (GT_ORACLE_CLIENTE_DIR). Se inicializa una sola vez por proceso.
- sde.st_astext() necesita la biblioteca ST_SHAPELIB configurada en el listener (extproc). Si no está, Oracle
  responde ORA-28575/ORA-20xxx: con "geometria_modo": "auto" (por defecto) el conector pasa solo a leer las
  coordenadas de los atributos del objeto ST_GEOMETRY (t.SHAPE.MINX / MINY), que no requieren extproc y sirven
  para capas de puntos (postes, transformadores, clientes, subestaciones).
- Oracle 11g no tiene FETCH FIRST: las muestras usan ROWNUM.
- Las CLOB se reciben como texto (fetch_lobs = False) y las filas en lotes (arraysize).
- Clases versionadas: vistas _EVW; opcionalmente se fija la versión con "version_sde" (p. ej. SDE.DEFAULT).
- Fechas de edición: ArcGIS puede guardarlas en UTC o en hora local; "fechas_utc" lo indica."""
from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from zoneinfo import ZoneInfo
from typing import Any

from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import DBAPIError

from app.config import get_settings
from app.connectors.base import (
    SigAlimentador,
    SigClienteReg,
    SigEstructura,
    SigPoste,
    SigSubestacion,
    SigTransformadorReg,
)

log = logging.getLogger("conector.sig")
# Errores de Oracle que indican que las funciones ST_* no pueden ejecutarse (extproc o ST_SHAPELIB sin configurar)
ERRORES_SIN_EXTPROC = ("ORA-28575", "ORA-28576", "ORA-28595", "ORA-06520", "ORA-06521", "ORA-20000", "ORA-29516")
_cliente_oracle_iniciado = False
_MOTORES: dict[tuple[str, str], Any] = {}
_MODO_GEOM: dict[tuple[str, str], str] = {}  # recuerda que el SIG no tiene extproc (no reintenta en cada consulta)

IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]*(\.[A-Za-z_][A-Za-z0-9_$]*)?$")

# Mapeo por defecto: PLACEHOLDER hasta confirmar con el Área SIG (pregunta abierta de la sección 16)
MAPEO_POR_DEFECTO: dict[str, Any] = {
    "geometria_sql": {"oracle": "sde.st_astext({col})", "mssql": "{col}.STAsText()"},
    # auto: WKT con sde.st_astext y, si Oracle no tiene extproc, coordenadas MINX/MINY del objeto (puntos)
    # wkt: solo st_astext; minxy: solo atributos del objeto (sin extproc)
    "geometria_modo": "auto",
    "fechas_utc": True,
    "version_sde": "",
    "vistas": {
        "subestaciones": {"vista": "SIG.SUBESTACION_EVW", "geom": "SHAPE",
                          "campos": {"codigo_sig": "CODIGO", "nombre": "NOMBRE", "zona_codigo": "ZONA"}},
        "alimentadores": {"vista": "SIG.ALIMENTADOR_EVW",
                          "campos": {"codigo_sig": "CODIGO", "nombre": "NOMBRE",
                                     "subestacion_codigo_sig": "COD_SUBESTACION", "tension_kv": "TENSION_KV"}},
        "postes": {"vista": "SIG.POSTE_EVW", "geom": "SHAPE", "fecha_edicion": "LAST_EDITED_DATE",
                   "campos": {"codigo_sig": "GLOBALID", "codigo": "CODIGO_POSTE",
                              "alimentador_codigo_sig": "COD_ALIMENTADOR", "direccion": "DIRECCION",
                              "sector": "SECTOR", "ciudad": "CIUDAD"}},
        "estructuras": {"vista": "SIG.ESTRUCTURA_EVW", "fecha_edicion": "LAST_EDITED_DATE",
                        "campos": {"codigo_sig": "GLOBALID", "poste_codigo_sig": "POSTE_GLOBALID",
                                   "codigo_estructura": "COD_ESTRUCTURA"}},
        "transformadores": {"vista": "SIG.TRANSFORMADOR_EVW", "geom": "SHAPE", "fecha_edicion": "LAST_EDITED_DATE",
                            "campos": {"codigo_sig": "CODIGO", "serie": "NUM_SERIE", "potencia_kva": "KVA",
                                       "fases": "FASES", "poste_codigo_sig": "POSTE_GLOBALID",
                                       "alimentador_codigo_sig": "COD_ALIMENTADOR",
                                       "estructura_codigo": "COD_ESTRUCTURA", "estado": "ESTADO"},
                            "extra": {"fabricante": "MARCA", "anio_fabricacion": "ANIO", "tipo": "TIPO"}},
        "clientes": {"vista": "SIG.CLIENTE_EVW", "geom": "SHAPE", "fecha_edicion": "LAST_EDITED_DATE",
                     "campos": {"codigo_unico": "CODIGO_UNICO", "nombre": "NOMBRE", "categoria": "TARIFA",
                                "transformador_codigo_sig": "COD_TRANSFORMADOR", "direccion": "DIRECCION",
                                "sector": "SECTOR", "ciudad": "CIUDAD", "cedula": "CEDULA", "telefono": "TELEFONO"}},
    },
    "categorias": {"RESIDENCIAL": ["R", "RES", "RESIDENCIAL"], "COMERCIAL": ["C", "COM", "COMERCIAL"],
                   "INDUSTRIAL": ["I", "IND", "INDUSTRIAL"], "ALUMBRADO": ["AP", "ALUMBRADO"]},
}


def preparar_cliente_oracle(lib_dir: str) -> None:
    """Modo thick de python-oracledb (necesario para Oracle 11gR2). Debe ocurrir antes de la primera conexión."""
    global _cliente_oracle_iniciado
    import oracledb

    oracledb.defaults.fetch_lobs = False  # CLOB (WKT) como texto
    oracledb.defaults.arraysize = 2000
    if lib_dir and not _cliente_oracle_iniciado:
        oracledb.init_oracle_client(lib_dir=lib_dir)
        _cliente_oracle_iniciado = True


def _ident(nombre: str) -> str:
    if not IDENT.match(nombre):
        raise ValueError(f"Identificador SIG no permitido: {nombre!r}")
    return nombre


class SigGeodatabase:
    nombre = "sig"

    def __init__(self, variante: int = 0):
        s = get_settings()
        if not s.sig_database_url:
            raise RuntimeError("Falta GT_SIG_DATABASE_URL para el conector real del SIG")
        self.mapeo = dict(MAPEO_POR_DEFECTO)
        if s.sig_mapeo_archivo:
            with open(s.sig_mapeo_archivo, encoding="utf-8") as f:
                self.mapeo.update(json.load(f))
        kwargs: dict[str, Any] = {"pool_pre_ping": True, "pool_size": 2, "max_overflow": 0, "pool_recycle": 1800}
        if s.sig_database_url.startswith("oracle"):
            # Una vez iniciado el cliente thick, python-oracledb lo usa en todas las conexiones del proceso
            preparar_cliente_oracle(s.oracle_cliente_dir)
        clave = (s.sig_database_url, self.mapeo.get("version_sde") or "")
        nuevo = clave not in _MOTORES
        if nuevo:
            # Un solo motor (y su reserva de 2 conexiones) por proceso: cada sincronización crea un conector
            _MOTORES[clave] = create_engine(s.sig_database_url, **kwargs)
        self.engine = _MOTORES[clave]
        self.dialecto = "oracle" if self.engine.dialect.name == "oracle" else "mssql"
        self._modo_geom = _MODO_GEOM.get(clave, self.mapeo.get("geometria_modo", "auto"))
        self._clave = clave
        if self.dialecto == "oracle" and nuevo:
            version = _ident(self.mapeo["version_sde"]) if self.mapeo.get("version_sde") else None
            limite_ms = s.sig_tiempo_max_s * 1000

            @event.listens_for(self.engine, "connect")
            def _al_conectar(dbapi_conn, _):  # pragma: no cover - requiere Oracle
                try:
                    dbapi_conn.call_timeout = limite_ms  # una consulta colgada no bloquea al programador
                except Exception as e:  # noqa: BLE001 - requiere Oracle Client 18+; con uno anterior se sigue sin él
                    log.warning("Sin tiempo máximo por consulta al SIG (cliente Oracle antiguo): %s", e)
                if version:
                    cur = dbapi_conn.cursor()
                    cur.callproc("sde.version_util.set_current_version", [version])
                    cur.close()

    def soporta_incremental(self) -> bool:
        return all("fecha_edicion" in v for k, v in self.mapeo["vistas"].items() if k in ("transformadores",))

    def _sql(self, clave: str, desde: datetime | None, modo_geom: str, muestra: int | None = None):
        cfg = self.mapeo["vistas"][clave]
        cols = [f"t.{_ident(c)} AS {_ident(k)}" for k, c in cfg["campos"].items()]
        cols += [f"t.{_ident(c)} AS x_{_ident(k)}" for k, c in cfg.get("extra", {}).items()]
        if cfg.get("geom"):
            g = _ident(cfg["geom"])
            if self.dialecto == "oracle" and modo_geom == "minxy":
                # Atributos del tipo SDE.ST_GEOMETRY: no llaman a extproc. En puntos MINX = X y MINY = Y.
                cols += [f"t.{g}.MINX AS geom_x", f"t.{g}.MINY AS geom_y"]
            else:
                expr = self.mapeo["geometria_sql"][self.dialecto].format(col=f"t.{g}")
                cols.append(f"{expr} AS geometria_wkt")
        if cfg.get("fecha_edicion"):
            cols.append(f"t.{_ident(cfg['fecha_edicion'])} AS fecha_edicion")
        sql = f"SELECT {', '.join(cols)} FROM {_ident(cfg['vista'])} t"  # nosec B608 - identificadores en lista blanca
        condiciones, params = [], {}
        if desde is not None and cfg.get("fecha_edicion"):
            condiciones.append(f"t.{_ident(cfg['fecha_edicion'])} > :desde")
            d = desde.astimezone(UTC) if self.mapeo.get("fechas_utc", True) else desde.astimezone(self._zona())
            params["desde"] = d.replace(tzinfo=None)
        if muestra:
            if self.dialecto == "oracle":
                condiciones.append(f"ROWNUM <= {int(muestra)}")  # Oracle 11g no tiene FETCH FIRST
            else:
                sql = sql.replace("SELECT ", f"SELECT TOP {int(muestra)} ", 1)
        if condiciones:
            sql += " WHERE " + " AND ".join(condiciones)
        return sql, params

    @staticmethod
    def _zona():
        return ZoneInfo(get_settings().zona_horaria)

    def _ejecutar(self, sql: str, params: dict) -> list[dict[str, Any]]:
        with self.engine.connect() as c:
            if self.dialecto == "oracle":
                c.execute(text("SET TRANSACTION READ ONLY"))
            filas = []
            for r in c.execution_options(stream_results=True, yield_per=2000).execute(text(sql), params):
                filas.append(dict(r._mapping))
            c.rollback()  # cierra la transacción de solo lectura
            return filas

    def _consultar(self, clave: str, desde: datetime | None = None, muestra: int | None = None
                   ) -> list[dict[str, Any]]:
        modo = "wkt" if self._modo_geom == "auto" else self._modo_geom
        try:
            filas = self._ejecutar(*self._sql(clave, desde, modo, muestra))
        except DBAPIError as e:
            if not (self._modo_geom == "auto" and self.dialecto == "oracle"
                    and any(cod in str(e.orig) for cod in ERRORES_SIN_EXTPROC)):
                raise
            log.warning("Oracle no ejecuta sde.st_astext (extproc sin configurar: %s). Se leen las coordenadas "
                        "MINX/MINY del objeto ST_GEOMETRY.", str(e.orig).split("\n")[0][:120])
            self._modo_geom = "minxy"
            if hasattr(self, "_clave"):
                _MODO_GEOM[self._clave] = "minxy"
            filas = self._ejecutar(*self._sql(clave, desde, "minxy", muestra))
        for f in filas:
            if "geom_x" in f:
                x, y = f.pop("geom_x"), f.pop("geom_y")
                f["geometria_wkt"] = None if x is None or y is None else f"POINT ({float(x)!r} {float(y)!r})"
            elif "geometria_wkt" in f and f["geometria_wkt"] is not None and not isinstance(f["geometria_wkt"], str):
                f["geometria_wkt"] = f["geometria_wkt"].read()  # LOB si fetch_lobs no aplicó
        return filas

    def muestra(self, clave: str, n: int = 5) -> list[dict[str, Any]]:
        """Primeras filas de una vista (herramienta de prueba de conexión)."""
        return self._consultar(clave, muestra=n)

    def _fecha(self, v):
        if v is None:
            return None
        if v.tzinfo is not None:
            return v
        return v.replace(tzinfo=UTC) if self.mapeo.get("fechas_utc", True) else v.replace(tzinfo=self._zona())

    def _categoria(self, valor: Any) -> str:
        v = str(valor or "").strip().upper()
        for cat, codigos in self.mapeo["categorias"].items():
            if v in codigos:
                return cat
        return "RESIDENCIAL"

    def subestaciones(self):
        return [SigSubestacion(str(r["codigo_sig"]), r["nombre"], str(r["zona_codigo"]), r.get("geometria_wkt"))
                for r in self._consultar("subestaciones")]

    def alimentadores(self):
        return [SigAlimentador(str(r["codigo_sig"]), r["nombre"], str(r["subestacion_codigo_sig"]),
                               r.get("tension_kv")) for r in self._consultar("alimentadores")]

    def postes(self, desde=None):
        return [SigPoste(str(r["codigo_sig"]), str(r["codigo"]), r.get("alimentador_codigo_sig"),
                         r["geometria_wkt"], r.get("direccion"), r.get("sector"), r.get("ciudad"),
                         self._fecha(r.get("fecha_edicion"))) for r in self._consultar("postes", desde)]

    def estructuras(self, desde=None):
        return [SigEstructura(str(r["codigo_sig"]), str(r["poste_codigo_sig"]), str(r["codigo_estructura"]),
                              self._fecha(r.get("fecha_edicion"))) for r in self._consultar("estructuras", desde)]

    def transformadores(self, desde=None):
        res = []
        for r in self._consultar("transformadores", desde):
            extra = {k[2:]: v for k, v in r.items() if k.startswith("x_")}
            res.append(SigTransformadorReg(
                str(r["codigo_sig"]), r.get("serie"), float(r["potencia_kva"]) if r.get("potencia_kva") else None,
                int(r["fases"]) if r.get("fases") else None, r.get("poste_codigo_sig"),
                r.get("alimentador_codigo_sig"), r.get("estructura_codigo"), r.get("geometria_wkt"),
                r.get("estado"), self._fecha(r.get("fecha_edicion")), extra))
        return res

    def clientes(self, desde=None):
        return [SigClienteReg(str(r["codigo_unico"]), r["nombre"], self._categoria(r.get("categoria")),
                              r.get("transformador_codigo_sig"), r.get("geometria_wkt"), r.get("cedula"),
                              r.get("telefono"), r.get("direccion"), r.get("sector"), r.get("ciudad"),
                              fecha_edicion=self._fecha(r.get("fecha_edicion")))
                for r in self._consultar("clientes", desde)]
