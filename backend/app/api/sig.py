"""Módulo 1B — API de sincronización SIG, alarmas y solicitudes al Área SIG."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.api.util import fila, paginar
from app.core import auditoria
from app.core.utilidades import ErrorNegocio, no_encontrado
from app.db import ahora, get_db
from app.models import AlarmaHistorial, AlarmaSig, SolicitudSig, SyncDiferencia, SyncEjecucion, Transformador, Usuario
from app.security.deps import Contexto, requiere
from app.services import sig_sync

router = APIRouter(prefix="/sig", tags=["Módulo 1B — SIG y alarmas"])


@router.get("/ejecuciones", summary="Resumen de cada ejecución (auditoría de la sincronización)")
def ejecuciones(pagina: int = 1, ctx: Contexto = Depends(requiere("sig.ver")), db: Session = Depends(get_db)):
    return paginar(db, select(SyncEjecucion).order_by(SyncEjecucion.id.desc()), pagina, 30)


@router.post("/ejecuciones", summary="Verificación bajo demanda (con límite de frecuencia)")
def ejecutar(ctx: Contexto = Depends(requiere("sig.sincronizar")), db: Session = Depends(get_db)):
    ej = sig_sync.ejecutar(db, "DEMANDA", ctx.usuario)
    return fila(ej)


@router.post("/carga-inicial", summary="Carga inicial completa (una sola vez)")
def carga_inicial(ctx: Contexto = Depends(requiere("admin.conectores")), db: Session = Depends(get_db)):
    return fila(sig_sync.ejecutar(db, "INICIAL", ctx.usuario))


@router.get("/alarmas", summary="Worklist de alarmas SIG")
def alarmas(estado: str | None = None, severidad: str | None = None, tipo: str | None = None,
            zona_id: int | None = None, solo_mias: bool = False, vencidas: bool = False, pagina: int = 1, tam: int = 50,
            ctx: Contexto = Depends(requiere("sig.ver")), db: Session = Depends(get_db)):
    q = select(AlarmaSig)
    if not ctx.tiene("sig.solicitudes"):
        filtro = ctx.ambito.filtro(AlarmaSig.zona_id, AlarmaSig.alimentador_id, permitir_sin_ubicacion=True)
        if filtro is not None:
            q = q.where(filtro)
    if estado:
        q = q.where(AlarmaSig.estado.in_(estado.split(",")))
    if severidad:
        q = q.where(AlarmaSig.severidad.in_(severidad.split(",")))
    if tipo:
        q = q.where(AlarmaSig.tipo == tipo)
    if zona_id:
        q = q.where(AlarmaSig.zona_id == zona_id)
    if solo_mias:
        q = q.where(AlarmaSig.responsable_id == ctx.usuario.id)
    if vencidas:
        q = q.where(AlarmaSig.plazo < ahora(), AlarmaSig.estado != "CERRADA")
    orden = case((AlarmaSig.severidad == "ALTA", 0), (AlarmaSig.severidad == "MEDIA", 1), else_=2)

    def conv(a):
        d = fila(a)
        d["vencida"] = a.estado != "CERRADA" and a.plazo < ahora()
        d["titulo"] = sig_sync.TIPOS[a.tipo][2]
        return d

    return paginar(db, q.order_by(orden, AlarmaSig.plazo), pagina, tam, conv)


@router.get("/alarmas/resumen")
def resumen(ctx: Contexto = Depends(requiere("sig.ver")), db: Session = Depends(get_db)):
    filas = db.execute(select(AlarmaSig.tipo, AlarmaSig.severidad, AlarmaSig.estado, func.count())
                       .group_by(AlarmaSig.tipo, AlarmaSig.severidad, AlarmaSig.estado)).all()
    return [{"tipo": t, "severidad": s, "estado": e, "cantidad": n} for t, s, e, n in filas]


@router.get("/alarmas/{alarma_id}")
def alarma(alarma_id: int, ctx: Contexto = Depends(requiere("sig.ver")), db: Session = Depends(get_db)):
    a = db.get(AlarmaSig, alarma_id)
    if a is None:
        raise no_encontrado("Alarma")
    if not ctx.tiene("sig.solicitudes") and (a.zona_id or a.alimentador_id):
        ctx.exige_ambito(zona_id=a.zona_id, alimentador_id=a.alimentador_id)
    d = fila(a)
    d["titulo"] = sig_sync.TIPOS[a.tipo][2]
    d["vencida"] = a.estado != "CERRADA" and a.plazo < ahora()
    d["transiciones"] = sorted(sig_sync.TRANSICIONES_ALARMA.get(a.estado, set()))
    d["responsable"] = db.get(Usuario, a.responsable_id).nombre if a.responsable_id else None
    d["transformador"] = fila(db.get(Transformador, a.transformador_id)) if a.transformador_id else None
    d["historial"] = []
    for h in db.scalars(select(AlarmaHistorial).where(AlarmaHistorial.alarma_id == a.id).order_by(AlarmaHistorial.id)):
        x = fila(h)
        x["usuario"] = db.get(Usuario, h.usuario_id).nombre if h.usuario_id else "Sistema"
        d["historial"].append(x)
    d["diferencias"] = [fila(x) for x in db.scalars(select(SyncDiferencia).where(SyncDiferencia.alarma_id == a.id)
                                                     .order_by(SyncDiferencia.id.desc()).limit(20))]
    d["solicitudes_sig"] = [fila(x) for x in db.scalars(select(SolicitudSig).where(SolicitudSig.alarma_id == a.id))]
    return d


class CambioEstado(BaseModel):
    estado: str = Field(pattern="^(EN_ANALISIS|CORREGIDA_SISTEMA|CORREGIDA_SIG|JUSTIFICADA|CERRADA)$")
    comentario: str | None = Field(default=None, max_length=4000)
    evidencia_archivo_id: int | None = None


@router.post("/alarmas/{alarma_id}/estado")
def cambiar(alarma_id: int, datos: CambioEstado, ctx: Contexto = Depends(requiere("sig.gestionar", "sig.cerrar")),
            db: Session = Depends(get_db)):
    a = sig_sync.cambiar_estado_alarma(db, ctx, alarma_id, datos.estado, datos.comentario, datos.evidencia_archivo_id)
    db.commit()
    return fila(a)


@router.get("/solicitudes", summary="Bandeja de solicitudes de corrección para el Área SIG")
def solicitudes(estado: str = "PENDIENTE", ctx: Contexto = Depends(requiere("sig.ver")), db: Session = Depends(get_db)):
    q = select(SolicitudSig).where(SolicitudSig.estado.in_(estado.split(","))).order_by(SolicitudSig.id.desc())
    return [fila(s) for s in db.scalars(q.limit(500))]


class Atencion(BaseModel):
    estado: str = Field(pattern="^(ATENDIDA|RECHAZADA)$")
    comentario: str = Field(min_length=5, max_length=2000)


@router.post("/solicitudes/{solicitud_id}/atender")
def atender(solicitud_id: int, datos: Atencion, ctx: Contexto = Depends(requiere("sig.solicitudes")),
            db: Session = Depends(get_db)):
    s = db.get(SolicitudSig, solicitud_id)
    if s is None:
        raise no_encontrado("Solicitud SIG")
    if s.estado != "PENDIENTE":
        raise ErrorNegocio("La solicitud ya fue atendida")
    s.estado, s.comentario, s.atendida_por, s.atendida_en = datos.estado, datos.comentario, ctx.usuario.id, ahora()
    auditoria.registrar(db, "SIG_SOLICITUD_ATENDIDA", usuario=ctx.usuario, entidad="solicitud_sig", entidad_id=s.id,
                        detalle={"estado": datos.estado}, ip=ctx.ip)
    db.commit()
    return fila(s)
