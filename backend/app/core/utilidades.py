"""Utilidades transversales: errores, geografía, horas, correlativos, enmascarado, notificaciones."""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Notificacion, Secuencia, Usuario, UsuarioRol, Rol


class ErrorNegocio(HTTPException):
    """Regla de negocio incumplida (HTTP 422 con mensaje claro en español)."""

    def __init__(self, mensaje: str, codigo: str = "regla_negocio", status: int = 422):
        super().__init__(status_code=status, detail={"codigo": codigo, "mensaje": mensaje})


def no_encontrado(que: str) -> HTTPException:
    return HTTPException(404, detail={"codigo": "no_encontrado", "mensaje": f"{que} no encontrado"})


def prohibido(mensaje: str = "No tiene permiso para esta acción") -> HTTPException:
    return HTTPException(403, detail={"codigo": "prohibido", "mensaje": mensaje})


# ---------- Geografía ----------
R_TIERRA_M = 6371008.8


def distancia_m(lat1, lon1, lat2, lon2) -> float:
    lat1, lon1, lat2, lon2 = map(float, (lat1, lon1, lat2, lon2))
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_TIERRA_M * math.asin(math.sqrt(a))


def caja(lat: float, lon: float, radio_m: float) -> tuple[float, float, float, float]:
    """Caja envolvente (lat_min, lat_max, lon_min, lon_max) para prefiltrar por índice."""
    dlat = radio_m / 111_320.0
    dlon = radio_m / (111_320.0 * max(math.cos(math.radians(float(lat))), 1e-6))
    return lat - dlat, lat + dlat, lon - dlon, lon + dlon


def punto_en_poligono(lat: float, lon: float, poligono: list[list[float]]) -> bool:
    dentro = False
    n = len(poligono)
    j = n - 1
    for i in range(n):
        yi, xi = poligono[i]
        yj, xj = poligono[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
            dentro = not dentro
        j = i
    return dentro


# ---------- Tiempo ----------
def tz_local() -> ZoneInfo:
    return ZoneInfo(get_settings().zona_horaria)


def a_local(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz_local())


def inicio_dia_local(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=tz_local()).astimezone(timezone.utc)


def fin_dia_local(d: date) -> datetime:
    return inicio_dia_local(d) + timedelta(days=1)


def solapamiento(a_ini: datetime, a_fin: datetime, b_ini: datetime, b_fin: datetime) -> float:
    """Horas de solapamiento entre dos intervalos."""
    ini, fin = max(a_ini, b_ini), min(a_fin, b_fin)
    return max(0.0, (fin - ini).total_seconds() / 3600)


def union_intervalos(intervalos: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    res: list[tuple[datetime, datetime]] = []
    for ini, fin in sorted(intervalos):
        if res and ini <= res[-1][1]:
            res[-1] = (res[-1][0], max(res[-1][1], fin))
        else:
            res.append((ini, fin))
    return res


# ---------- Correlativos ----------
def siguiente(db: Session, clave: str) -> int:
    sec = db.execute(select(Secuencia).where(Secuencia.clave == clave).with_for_update()).scalar_one_or_none()
    if sec is None:
        sec = Secuencia(clave=clave, valor=0)
        db.add(sec)
        db.flush()
    sec.valor += 1
    db.flush()
    return sec.valor


# ---------- Datos personales ----------
def enmascarar(valor: str | None, visibles: int = 3) -> str | None:
    if not valor:
        return valor
    v = str(valor)
    if len(v) <= visibles + 2:
        return "*" * len(v)
    return v[:2] + "*" * (len(v) - 2 - visibles) + v[-visibles:]


# ---------- Notificaciones ----------
def notificar(db: Session, usuario_ids, titulo: str, mensaje: str, enlace: str | None = None,
              severidad: str = "INFO") -> None:
    for uid in {u for u in usuario_ids if u}:
        db.add(Notificacion(usuario_id=uid, titulo=titulo, mensaje=mensaje, enlace=enlace, severidad=severidad))


def usuarios_con_rol(db: Session, rol: str, zona_id: int | None = None) -> list[int]:
    """Usuarios activos con un rol, opcionalmente con ámbito sobre una zona."""
    from app.security.ambito import resolver_ambito

    ids = list(db.scalars(
        select(Usuario.id).join(UsuarioRol, UsuarioRol.usuario_id == Usuario.id)
        .join(Rol, Rol.id == UsuarioRol.rol_id).where(Rol.codigo == rol, Usuario.activo.is_(True))
    ))
    if zona_id is None:
        return ids
    return [u for u in ids if resolver_ambito(db, u).permite(zona_id=zona_id)]
