"""Módulo 5 — API de horas extras técnicas."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.util import fila, paginar
from app.core.utilidades import ErrorNegocio
from app.db import get_db
from app.models import Aprobacion, Cuadrilla, Persona, RecorridoGps, SolicitudHE, Usuario
from app.security.deps import Contexto, contexto, requiere
from app.services import horas_extras as srv

router = APIRouter(prefix="/horas-extras", tags=["Módulo 5 — Horas extras"])


def _sol(db: Session, s: SolicitudHE, detalle: bool = False) -> dict:
    d = fila(s)
    p = db.get(Persona, s.persona_id)
    d["persona"] = {"id": p.id, "nombres": p.nombres, "cargo": p.cargo, "area": p.area, "regimen": p.regimen_laboral}
    if detalle:
        d["evidencias"] = [fila(e) for e in s.evidencias]
        d["aprobaciones"] = []
        for a in db.scalars(select(Aprobacion).where(Aprobacion.entidad == "solicitud_he", Aprobacion.entidad_id == s.id)):
            x = fila(a)
            x["usuario"] = db.get(Usuario, a.usuario_id).nombre
            d["aprobaciones"].append(x)
    return d


@router.get("", summary="Solicitudes propias o del ámbito (worklist de aprobación)")
def listar(estado: str | None = None, propias: bool = False, desde: date | None = None, hasta: date | None = None,
           pagina: int = 1, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    q = select(SolicitudHE)
    if propias or not (ctx.tiene("he.ver") or ctx.tiene("he.aprobar_jefe")):
        q = q.where(SolicitudHE.persona_id == (ctx.usuario.persona_id or -1))
    else:
        filtro = ctx.ambito.filtro(SolicitudHE.zona_id)
        if filtro is not None:
            q = q.where(filtro)
    if estado:
        q = q.where(SolicitudHE.estado.in_(estado.split(",")))
    if desde:
        q = q.where(SolicitudHE.fecha >= desde)
    if hasta:
        q = q.where(SolicitudHE.fecha <= hasta)
    return paginar(db, q.order_by(SolicitudHE.fecha.desc(), SolicitudHE.id.desc()), pagina, 50, lambda s: _sol(db, s))


class Generar(BaseModel):
    persona_id: int | None = None
    inicio: datetime
    fin: datetime
    motivo: str | None = Field(default=None, max_length=2000)


@router.post("", summary="Generar la solicitud con la evidencia del día")
def generar(datos: Generar, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    pid = datos.persona_id or ctx.usuario.persona_id
    if not pid:
        raise ErrorNegocio("Su usuario no está vinculado a una persona del personal técnico")
    s = srv.generar(db, ctx, pid, datos.inicio, datos.fin, datos.motivo)
    db.commit()
    return _sol(db, s, True)


@router.get("/{solicitud_id}")
def obtener(solicitud_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    return _sol(db, srv.obtener(db, ctx, solicitud_id), True)


@router.get("/{solicitud_id}/recorrido", summary="Recorrido GPS (Hunter) del vehículo en el horario solicitado")
def recorrido(solicitud_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    s = srv.obtener(db, ctx, solicitud_id)
    p = db.get(Persona, s.persona_id)
    if not p.cuadrilla_id:
        return []
    placa = db.get(Cuadrilla, p.cuadrilla_id).vehiculo_placa
    pts = db.scalars(select(RecorridoGps).where(RecorridoGps.placa == placa, RecorridoGps.fecha_hora.between(
        s.inicio - timedelta(hours=1), s.fin + timedelta(hours=1))).order_by(RecorridoGps.fecha_hora))
    return [{"t": x.fecha_hora, "lat": float(x.lat), "lon": float(x.lon), "v": float(x.velocidad_kmh),
             "evento": x.evento} for x in pts]


class Confirmacion(BaseModel):
    motivo: str | None = Field(default=None, max_length=2000)


@router.post("/{solicitud_id}/confirmar")
def confirmar(solicitud_id: int, datos: Confirmacion, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    s = srv.confirmar(db, ctx, solicitud_id, datos.motivo)
    db.commit()
    return _sol(db, s, True)


@router.post("/{solicitud_id}/reevaluar", summary="Volver a buscar evidencia (p. ej. tras sincronizar OT o GPS)")
def reevaluar(solicitud_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    s = srv.reevaluar(db, ctx, solicitud_id)
    db.commit()
    return _sol(db, s, True)


class DecisionHE(BaseModel):
    decision: str = Field(pattern="^(APROBADO|RECHAZADO)$")
    comentario: str | None = Field(default=None, max_length=2000)


@router.post("/{solicitud_id}/decision")
def decidir(solicitud_id: int, datos: DecisionHE, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    s = srv.decidir(db, ctx, solicitud_id, datos.decision, datos.comentario)
    db.commit()
    return _sol(db, s, True)


class Exportar(BaseModel):
    ids: list[int] | None = None


@router.post("/exportar", summary="Exportar aprobadas a Talento Humano (Excel)")
def exportar(datos: Exportar, ctx: Contexto = Depends(requiere("he.exportar")), db: Session = Depends(get_db)):
    contenido, n = srv.exportar(db, ctx, datos.ids)
    db.commit()
    return Response(contenido, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="horas-extras-aprobadas.xlsx"',
                             "X-Registros": str(n)})
