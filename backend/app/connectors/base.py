"""Contratos de los conectores (todos de solo lectura).

Cada sistema externo tiene una interfaz; hay una implementación simulada (datos ficticios para
desarrollo y pruebas) y una real (configurable cuando TI de CNEL entregue accesos)."""
from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal, ahora
from app.models import ConectorEjecucion

log = logging.getLogger("conectores")


# ---------------- Registros que devuelven los conectores ----------------
@dataclass
class SigSubestacion:
    codigo_sig: str
    nombre: str
    zona_codigo: str
    geometria_wkt: str | None


@dataclass
class SigAlimentador:
    codigo_sig: str
    nombre: str
    subestacion_codigo_sig: str
    tension_kv: float | None


@dataclass
class SigPoste:
    codigo_sig: str
    codigo: str
    alimentador_codigo_sig: str | None
    geometria_wkt: str
    direccion: str | None = None
    sector: str | None = None
    ciudad: str | None = None
    fecha_edicion: datetime | None = None


@dataclass
class SigEstructura:
    codigo_sig: str
    poste_codigo_sig: str
    codigo_estructura: str
    fecha_edicion: datetime | None = None


@dataclass
class SigTransformadorReg:
    codigo_sig: str
    serie: str | None
    potencia_kva: float | None
    fases: int | None
    poste_codigo_sig: str | None
    alimentador_codigo_sig: str | None
    estructura_codigo: str | None
    geometria_wkt: str | None
    estado: str | None = "EN_SERVICIO"
    fecha_edicion: datetime | None = None
    datos: dict[str, Any] = field(default_factory=dict)  # fabricante, año, tipo, etc.


@dataclass
class SigClienteReg:
    codigo_unico: str
    nombre: str
    categoria: str
    transformador_codigo_sig: str | None
    geometria_wkt: str | None
    cedula: str | None = None
    telefono: str | None = None
    direccion: str | None = None
    sector: str | None = None
    ciudad: str | None = None
    sensible: bool = False
    tipo_sensible: str | None = None
    fecha_edicion: datetime | None = None


@dataclass
class OTReg:
    id_origen: str
    tipo: str
    area: str
    estado: str
    descripcion: str | None
    cuadrilla_codigo: str | None
    fecha_asignacion: datetime | None
    fecha_inicio: datetime | None
    fecha_fin: datetime | None
    poste_codigo: str | None = None
    cliente_codigo: str | None = None
    direccion: str | None = None
    lat: float | None = None
    lon: float | None = None
    datos: dict[str, Any] = field(default_factory=dict)


@dataclass
class EventoAdmsReg:
    id_origen: str
    tipo: str
    alimentador_codigo_sig: str | None
    inicio: datetime
    fin: datetime | None
    descripcion: str | None
    operador_username: str | None
    acciones: list[dict[str, Any]] = field(default_factory=list)
    clientes_afectados: int | None = None


@dataclass
class MedicionHoraria:
    fecha_hora: datetime
    p_kw: float
    q_kvar: float


@dataclass
class PuntoGps:
    fecha_hora: datetime
    lat: float
    lon: float
    velocidad_kmh: float
    evento: str | None = None


# ---------------- Interfaces ----------------
class ConectorSig(Protocol):
    nombre: str

    def subestaciones(self) -> list[SigSubestacion]: ...
    def alimentadores(self) -> list[SigAlimentador]: ...
    def postes(self, desde: datetime | None = None) -> list[SigPoste]: ...
    def estructuras(self, desde: datetime | None = None) -> list[SigEstructura]: ...
    def transformadores(self, desde: datetime | None = None) -> list[SigTransformadorReg]: ...
    def clientes(self, desde: datetime | None = None) -> list[SigClienteReg]: ...
    def soporta_incremental(self) -> bool: ...


class ConectorOT(Protocol):
    nombre: str

    def ots(self, desde: datetime, hasta: datetime, cuadrilla_codigo: str | None = None) -> list[OTReg]: ...
    def ot(self, id_origen: str) -> OTReg | None: ...


class ConectorAdms(Protocol):
    nombre: str

    def medicion_cabecera(self, alimentador_codigo_sig: str, desde: datetime, hasta: datetime) -> list[MedicionHoraria]: ...
    def eventos(self, desde: datetime, hasta: datetime) -> list[EventoAdmsReg]: ...
    def salidas_activas(self) -> list[EventoAdmsReg]: ...


class ConectorHunter(Protocol):
    nombre: str

    def recorrido(self, placa: str, desde: datetime, hasta: datetime) -> list[PuntoGps]: ...


class ConectorComercial(Protocol):
    nombre: str

    def consumos(self, periodo: str) -> list[tuple[str, float]]: ...
    def temperaturas(self, estacion: str, desde: datetime, hasta: datetime) -> list[tuple[datetime, float]]: ...


# ---------------- Registro de ejecuciones ----------------
@contextlib.contextmanager
def registrar_ejecucion(conector: str, operacion: str) -> Iterator[ConectorEjecucion]:
    """Registra en una transacción propia cuándo se leyó, cuántos registros y si falló.

    En SQLite (solo pruebas) no hay escrituras concurrentes: se registra únicamente en el log."""
    ej = ConectorEjecucion(conector=conector, operacion=operacion[:80], inicio=ahora(), registros=0)
    persistir = not get_settings().database_url.startswith("sqlite")
    db: Session | None = SessionLocal() if persistir else None
    if db is not None:
        db.add(ej)
        db.commit()
    try:
        yield ej
        ej.ok = True
    except Exception as e:  # se registra y se propaga
        ej.ok = False
        ej.error = f"{type(e).__name__}: {e}"[:2000]
        log.exception("Fallo del conector %s (%s)", conector, operacion)
        raise
    finally:
        ej.fin = ahora()
        log.info("Conector %s %s: %s registros, ok=%s", conector, operacion, ej.registros, ej.ok)
        if db is not None:
            db.merge(ej)
            db.commit()
            db.close()


def leer(conector: str, operacion: str, fn, *args, **kwargs):
    with registrar_ejecucion(conector, operacion) as ej:
        res = fn(*args, **kwargs)
        ej.registros = len(res) if hasattr(res, "__len__") else 0
        return res
