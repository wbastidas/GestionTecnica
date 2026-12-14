"""Launchpad: indicadores por rol y notificaciones."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.util import fila
from app.db import ahora, get_db
from app.models import (
    AlarmaSig,
    Aprobacion,
    EventoTransformador,
    Incidente,
    IndiceRiesgo,
    Notificacion,
    PuntoInstalacion,
    ReporteDiario,
    ResultadoCargabilidad,
    SolicitudBaja,
    SolicitudHE,
    SolicitudSig,
    Transformador,
)
from app.security.deps import Contexto, contexto
from app.services import incidentes as srv_inc
from app.services import transformadores as srv_trafo

router = APIRouter(tags=["Inicio"])


def _contar(db: Session, q) -> int:
    return db.scalar(select(func.count()).select_from(q.subquery())) or 0


@router.get("/inicio", summary="Mosaicos del launchpad según los permisos del usuario")
def inicio(ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    m: dict[str, dict] = {}
    amb = ctx.ambito
    if ctx.tiene("trafo.ver"):
        q = select(Transformador.estado, func.count()).outerjoin(
            PuntoInstalacion, PuntoInstalacion.id == Transformador.punto_instalacion_id).group_by(Transformador.estado)
        f = amb.filtro(PuntoInstalacion.zona_id, PuntoInstalacion.alimentador_id, permitir_sin_ubicacion=True)
        if f is not None:
            q = q.where(f)
        por_estado = dict(db.execute(q).all())
        m["transformadores"] = {"total": sum(por_estado.values()), "por_estado": por_estado}
        if ctx.tiene("trafo.aprobar_movimiento"):
            revisados = select(Aprobacion.entidad_id).where(Aprobacion.entidad == "evento_transformador")
            anulados = select(EventoTransformador.anula_evento_id).where(EventoTransformador.anula_evento_id.is_not(None))
            m["movimientos_pendientes"] = {"n": _contar(db, select(EventoTransformador.id).where(
                EventoTransformador.tipo.in_(srv_trafo.EVENTOS_REVISABLES), EventoTransformador.id.notin_(revisados),
                EventoTransformador.id.notin_(anulados), EventoTransformador.registrado_por != ctx.usuario.id))}
        if ctx.tiene("trafo.baja_jefe") or ctx.tiene("trafo.baja_director"):
            m["bajas_pendientes"] = {"n": _contar(db, select(SolicitudBaja.id).where(
                SolicitudBaja.estado.in_(["PENDIENTE_JEFE", "PENDIENTE_DIRECTOR"])))}
    if ctx.tiene("sig.ver"):
        q = select(AlarmaSig.severidad, func.count()).where(AlarmaSig.estado.not_in(["CERRADA", "CORREGIDA"])) \
            .group_by(AlarmaSig.severidad)
        f = amb.filtro(AlarmaSig.zona_id, permitir_sin_ubicacion=True)
        if f is not None:
            q = q.where(f)
        sev = dict(db.execute(q).all())
        vencidas = _contar(db, select(AlarmaSig.id).where(AlarmaSig.estado.not_in(["CERRADA", "CORREGIDA"]),
                                                           AlarmaSig.plazo < ahora()))
        m["alarmas_sig"] = {"abiertas": sum(sev.values()), "por_severidad": sev, "vencidas": vencidas}
        m["solicitudes_sig"] = {"pendientes": _contar(db, select(SolicitudSig.id).where(
            SolicitudSig.estado == "PENDIENTE"))}
    if ctx.tiene("carga.ver"):
        periodo = db.scalar(select(func.max(ResultadoCargabilidad.periodo)))
        if periodo:
            bandas = dict(db.execute(select(ResultadoCargabilidad.banda, func.count()).where(
                ResultadoCargabilidad.periodo == periodo).group_by(ResultadoCargabilidad.banda)).all())
            medir = _contar(db, select(ResultadoCargabilidad.id).where(
                ResultadoCargabilidad.periodo == periodo, ResultadoCargabilidad.requiere_medicion_campo.is_(True)))
            m["cargabilidad"] = {"periodo": periodo, "por_banda": bandas, "requieren_medicion": medir}
    if ctx.tiene("riesgo.ver"):
        periodo = db.scalar(select(func.max(IndiceRiesgo.periodo)))
        if periodo:
            m["riesgo"] = {"periodo": periodo, "por_banda": dict(db.execute(
                select(IndiceRiesgo.banda, func.count()).where(IndiceRiesgo.periodo == periodo)
                .group_by(IndiceRiesgo.banda)).all())}
    if ctx.tiene("reporte.aprobar"):
        q = select(ReporteDiario.id).where(ReporteDiario.estado.in_(["ENVIADO", "REVISADO"]))
        f = amb.filtro(ReporteDiario.zona_id)
        if f is not None:
            q = q.where(f)
        m["reportes_por_aprobar"] = {"n": _contar(db, q)}
    if ctx.tiene("reporte.registrar"):
        m["mis_reportes_devueltos"] = {"n": _contar(db, select(ReporteDiario.id).where(
            ReporteDiario.creado_por == ctx.usuario.id, ReporteDiario.estado == "DEVUELTO"))}
    if ctx.tiene("he.aprobar_jefe") or ctx.tiene("he.aprobar_director") or ctx.tiene("he.exportar"):
        m["horas_extras"] = {"por_estado": dict(db.execute(select(SolicitudHE.estado, func.count()).where(
            SolicitudHE.estado.in_(["CONFIRMADA", "APROBADA_JEFE", "APROBADA"])).group_by(SolicitudHE.estado)).all())}
    if ctx.usuario.persona_id and ctx.tiene("he.solicitar"):
        m["mis_horas_extras"] = {"por_confirmar": _contar(db, select(SolicitudHE.id).where(
            SolicitudHE.persona_id == ctx.usuario.persona_id, SolicitudHE.estado == "GENERADA"))}
    if ctx.tiene("inc.ver"):
        q = select(Incidente.prioridad, func.count()).where(Incidente.estado.in_(srv_inc.ABIERTOS)) \
            .group_by(Incidente.prioridad)
        f = amb.filtro(Incidente.zona_id, Incidente.alimentador_id, permitir_sin_ubicacion=True)
        if f is not None:
            q = q.where(f)
        pr = dict(db.execute(q).all())
        m["incidentes"] = {"abiertos": sum(pr.values()), "por_prioridad": pr,
                           "ultimas_24h": _contar(db, select(Incidente.id).where(
                               Incidente.creado_en >= ahora() - timedelta(hours=24)))}
    if ctx.tiene("contratos.ver") or ctx.tiene("contratos.gestionar") or ctx.tiene("contratos.revisar"):
        from app.models import ProcesoContratacion, ProcesoDocumento
        from app.services import contratacion as srv_con

        abiertos = list(db.scalars(select(ProcesoContratacion).where(ProcesoContratacion.estado.in_(srv_con.ABIERTOS))))
        resumen = srv_con.resumen_lista(db, abiertos)
        m["contratacion"] = {
            "abiertos": len(abiertos), "vencidos": sum(r["vencida"] for r in resumen.values()),
            "por_revisar": _contar(db, select(ProcesoDocumento.id).join(
                ProcesoContratacion, ProcesoContratacion.id == ProcesoDocumento.proceso_id).where(
                ProcesoDocumento.estado == "CARGADO", ProcesoContratacion.estado.in_(srv_con.ABIERTOS)))}
    m["notificaciones"] = {"no_leidas": _contar(db, select(Notificacion.id).where(
        Notificacion.usuario_id == ctx.usuario.id, Notificacion.leida.is_(False)))}
    return m


@router.get("/notificaciones")
def notificaciones(solo_no_leidas: bool = False, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    q = select(Notificacion).where(Notificacion.usuario_id == ctx.usuario.id)
    if solo_no_leidas:
        q = q.where(Notificacion.leida.is_(False))
    return [fila(n) for n in db.scalars(q.order_by(Notificacion.id.desc()).limit(100))]


@router.post("/notificaciones/{notificacion_id}/leida")
def leida(notificacion_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    db.execute(update(Notificacion).where(Notificacion.id == notificacion_id, Notificacion.usuario_id == ctx.usuario.id)
               .values(leida=True))
    db.commit()
    return {"ok": True}


@router.post("/notificaciones/leidas")
def todas_leidas(ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    db.execute(update(Notificacion).where(Notificacion.usuario_id == ctx.usuario.id, Notificacion.leida.is_(False))
               .values(leida=True))
    db.commit()
    return {"ok": True}
