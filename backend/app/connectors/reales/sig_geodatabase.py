"""Lectura directa de solo lectura de la geodatabase empresarial del SIG (Oracle o SQL Server).

Requisitos (sección 5):
- usuario de base de datos exclusivo, de solo lectura, limitado a las vistas necesarias;
- si las clases están versionadas, leer las VISTAS VERSIONADAS (o la versión DEFAULT conciliada);
- geometrías como WKT (la conversión de proyección se hace en el servicio de sincronización);
- lectura incremental por fecha de edición cuando el SIG la registra (editor tracking).

El mapeo de vistas y campos se define en un JSON (GT_SIG_MAPEO_ARCHIVO) cuando el Área SIG confirme
los nombres reales. Los identificadores se validan contra una lista blanca para evitar inyección."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import create_engine, text

from app.config import get_settings
from app.connectors.base import (
    SigAlimentador,
    SigClienteReg,
    SigEstructura,
    SigPoste,
    SigSubestacion,
    SigTransformadorReg,
)

IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]*(\.[A-Za-z_][A-Za-z0-9_$]*)?$")

# Mapeo por defecto: PLACEHOLDER hasta confirmar con el Área SIG (pregunta abierta de la sección 16)
MAPEO_POR_DEFECTO: dict[str, Any] = {
    "geometria_sql": {"oracle": "sde.st_astext({col})", "mssql": "{col}.STAsText()"},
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
        self.engine = create_engine(s.sig_database_url, pool_pre_ping=True, pool_size=2, max_overflow=0)
        self.dialecto = "oracle" if self.engine.dialect.name == "oracle" else "mssql"
        self.mapeo = MAPEO_POR_DEFECTO
        if s.sig_mapeo_archivo:
            with open(s.sig_mapeo_archivo, encoding="utf-8") as f:
                self.mapeo = json.load(f)

    def soporta_incremental(self) -> bool:
        return all("fecha_edicion" in v for k, v in self.mapeo["vistas"].items() if k in ("transformadores",))

    def _consultar(self, clave: str, desde: datetime | None = None) -> list[dict[str, Any]]:
        cfg = self.mapeo["vistas"][clave]
        cols = [f"{_ident(c)} AS {_ident(k)}" for k, c in cfg["campos"].items()]
        cols += [f"{_ident(c)} AS x_{_ident(k)}" for k, c in cfg.get("extra", {}).items()]
        if cfg.get("geom"):
            expr = self.mapeo["geometria_sql"][self.dialecto].format(col=_ident(cfg["geom"]))
            cols.append(f"{expr} AS geometria_wkt")
        if cfg.get("fecha_edicion"):
            cols.append(f"{_ident(cfg['fecha_edicion'])} AS fecha_edicion")
        sql = f"SELECT {', '.join(cols)} FROM {_ident(cfg['vista'])}"  # nosec B608 - identificadores en lista blanca
        params: dict[str, Any] = {}
        if desde is not None and cfg.get("fecha_edicion"):
            sql += f" WHERE {_ident(cfg['fecha_edicion'])} > :desde"
            params["desde"] = desde.astimezone(timezone.utc).replace(tzinfo=None)
        with self.engine.connect() as c:
            c.execute(text("SET TRANSACTION READ ONLY") if self.dialecto == "oracle" else text("SELECT 1"))
            return [dict(r._mapping) for r in c.execute(text(sql), params)]

    @staticmethod
    def _fecha(v):
        if v is None:
            return None
        return v.replace(tzinfo=timezone.utc) if v.tzinfo is None else v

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
