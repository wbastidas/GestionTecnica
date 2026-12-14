"""Módulo 4 — OT, cuadrillas, reporte diario y seguridad industrial."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.util import fila, paginar
from app.core import archivos, auditoria
from app.core.utilidades import fin_dia_local, inicio_dia_local, no_encontrado, prohibido
from app.db import ahora, get_db
from app.models import (
    OT,
    Archivo,
    CatalogoActividad,
    CatalogoMaterial,
    Cuadrilla,
    InspeccionSeguridad,
    Persona,
    ReporteDiario,
    Transformador,
    Usuario,
)
from app.schemas.operaciones import DecisionReporte, InspeccionIn, ReporteIn
from app.security.deps import Contexto, contexto, requiere
from app.services import ingesta
from app.services import reporte_diario as srv

router = APIRouter(tags=["Módulo 4 — Reporte diario y OT"])


@router.get("/cuadrillas")
def cuadrillas(ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    res = []
    for c in db.scalars(select(Cuadrilla).where(Cuadrilla.activa.is_(True)).order_by(Cuadrilla.codigo)):
        d = fila(c)
        d["integrantes"] = [{"id": p.id, "nombres": p.nombres, "cargo": p.cargo}
                            for p in db.scalars(select(Persona).where(Persona.cuadrilla_id == c.id, Persona.activo.is_(True)))]
        res.append(d)
    return res


@router.get("/personas")
def personas(q: str | None = None, ctx: Contexto = Depends(requiere("he.aprobar_jefe", "he.ver", "seg.registrar",
                                                                     "termografia.registrar", "admin.usuarios")),
             db: Session = Depends(get_db)):
    consulta = select(Persona).where(Persona.activo.is_(True)).order_by(Persona.nombres)
    if q:
        consulta = consulta.where(Persona.nombres.like(f"%{q}%"))
    ver = ctx.tiene("datos_personales.ver")
    return [fila(p, ver_personales=ver) for p in db.scalars(consulta.limit(300))]


@router.get("/mis-ot", summary="OT asignadas a la cuadrilla del usuario para el día")
def mis_ot(fecha: date | None = None, ctx: Contexto = Depends(requiere("ot.ver")), db: Session = Depends(get_db)):
    p = srv.persona_de(db, ctx)
    if p is None or p.cuadrilla_id is None:
        return {"cuadrilla": None, "ots": []}
    f = fecha or ahora().astimezone().date()
    cuad = db.get(Cuadrilla, p.cuadrilla_id)
    q = select(OT).where(OT.cuadrilla_id == p.cuadrilla_id,
                         or_(OT.fecha_asignacion.between(inicio_dia_local(f), fin_dia_local(f)),
                             OT.estado.in_(["ASIGNADA", "EN_EJECUCION"])))
    return {"cuadrilla": fila(cuad), "integrantes": [fila(x) for x in db.scalars(select(Persona).where(
        Persona.cuadrilla_id == cuad.id))], "ots": [fila(o) for o in db.scalars(q.order_by(OT.fecha_asignacion))]}


@router.get("/ot", summary="OT (copia local del sistema propio de CNEL)")
def ots(cuadrilla_id: int | None = None, desde: date | None = None, hasta: date | None = None, estado: str | None = None,
        area: str | None = None, q: str | None = None, pagina: int = 1,
        ctx: Contexto = Depends(requiere("ot.ver")), db: Session = Depends(get_db)):
    consulta = select(OT)
    filtro = ctx.ambito.filtro(OT.zona_id, OT.alimentador_id, permitir_sin_ubicacion=False)
    if filtro is not None:
        consulta = consulta.where(filtro)
    if cuadrilla_id:
        consulta = consulta.where(OT.cuadrilla_id == cuadrilla_id)
    if desde:
        consulta = consulta.where(OT.fecha_asignacion >= inicio_dia_local(desde))
    if hasta:
        consulta = consulta.where(OT.fecha_asignacion < fin_dia_local(hasta))
    if estado:
        consulta = consulta.where(OT.estado == estado)
    if area:
        consulta = consulta.where(OT.area == area)
    if q:
        consulta = consulta.where(or_(OT.id_origen.like(f"%{q}%"), OT.descripcion.like(f"%{q}%")))
    return paginar(db, consulta.order_by(OT.fecha_asignacion.desc()), pagina, 50)


class SincOT(BaseModel):
    dias: int = 1


@router.post("/ot/sincronizar", summary="Leer OT del sistema propio de CNEL")
def sincronizar(datos: SincOT, ctx: Contexto = Depends(requiere("reporte.aprobar", "admin.conectores", "reporte.registrar")),
                db: Session = Depends(get_db)):
    p = srv.persona_de(db, ctx)
    cuad = db.get(Cuadrilla, p.cuadrilla_id).codigo if p and p.cuadrilla_id and not ctx.tiene("admin.conectores") else None
    n = ingesta.sincronizar_ot(db, ahora() - timedelta(days=min(datos.dias, 31)), ahora() + timedelta(hours=12), cuad)
    return {"leidas": n}


def _reporte(db: Session, r: ReporteDiario) -> dict:
    d = fila(r)
    d["cuadrilla"] = fila(db.get(Cuadrilla, r.cuadrilla_id))
    d["integrantes"] = []
    for c in r.confirmaciones:
        p = db.get(Persona, c.persona_id)
        d["integrantes"].append({"persona_id": p.id, "nombres": p.nombres, "rol": c.rol_en_cuadrilla,
                                 "confirmado_en": c.confirmado_en})
    d["actividades"] = []
    for a in r.actividades:
        x = fila(a)
        act = db.get(CatalogoActividad, a.actividad_id)
        x["actividad"] = {"codigo": act.codigo, "descripcion": act.descripcion,
                          "evento_transformador": act.evento_transformador}
        x["ot"] = fila(db.get(OT, a.ot_id)) if a.ot_id else None
        x["materiales"] = []
        for m in a.materiales:
            mat = db.get(CatalogoMaterial, m.material_id)
            x["materiales"].append({"material_codigo": mat.codigo, "descripcion": mat.descripcion, "unidad": mat.unidad,
                                    "tipo": m.tipo, "cantidad": float(m.cantidad),
                                    "transformador_serie": m.transformador_serie})
        d["actividades"].append(x)
    d["creado_por_nombre"] = db.get(Usuario, r.creado_por).nombre
    firma = db.get(Archivo, r.firma_archivo_id) if r.firma_archivo_id else None
    d["firma_url"] = archivos.url_firmada(firma) if firma and not firma.anulado else None
    return d


@router.get("/reportes", summary="Reportes diarios (worklist del jefe o de la cuadrilla)")
def reportes(estado: str | None = None, fecha: date | None = None, cuadrilla_id: int | None = None, pagina: int = 1,
             ctx: Contexto = Depends(requiere("reporte.ver", "reporte.registrar")), db: Session = Depends(get_db)):
    q = select(ReporteDiario)
    p = srv.persona_de(db, ctx)
    if not ctx.tiene("reporte.aprobar") and p and p.cuadrilla_id:
        q = q.where(ReporteDiario.cuadrilla_id == p.cuadrilla_id)
    else:
        filtro = ctx.ambito.filtro(ReporteDiario.zona_id)
        if filtro is not None:
            q = q.where(filtro)
    if estado:
        q = q.where(ReporteDiario.estado.in_(estado.split(",")))
    if fecha:
        q = q.where(ReporteDiario.fecha == fecha)
    if cuadrilla_id:
        q = q.where(ReporteDiario.cuadrilla_id == cuadrilla_id)

    def conv(r):
        d = fila(r)
        d["cuadrilla"] = db.get(Cuadrilla, r.cuadrilla_id).codigo
        d["num_actividades"] = len(r.actividades)
        return d

    return paginar(db, q.order_by(ReporteDiario.fecha.desc(), ReporteDiario.id.desc()), pagina, 50, conv)


@router.get("/reportes/{reporte_id}")
def reporte(reporte_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    r = db.get(ReporteDiario, reporte_id)
    if r is None:
        raise no_encontrado("Reporte")
    srv._verificar_acceso(db, ctx, r)
    d = _reporte(db, r)
    d["validaciones"] = srv.validar(db, r) if r.estado in srv.EDITABLES else []
    return d


@router.post("/reportes", summary="Crear o actualizar (idempotente por client_uuid) el borrador")
def crear(datos: ReporteIn, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    r = srv.guardar(db, ctx, datos)
    db.commit()
    return _reporte(db, r)


@router.put("/reportes/{reporte_id}")
def actualizar(reporte_id: int, datos: ReporteIn, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    r = srv.guardar(db, ctx, datos, reporte_id)
    db.commit()
    return _reporte(db, r)


@router.post("/reportes/{reporte_id}/enviar")
def enviar(reporte_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    r = srv.enviar(db, ctx, reporte_id)
    db.commit()
    return _reporte(db, r)


@router.post("/reportes/{reporte_id}/confirmar", summary="Confirmación del integrante de la cuadrilla")
def confirmar(reporte_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    srv.confirmar(db, ctx, reporte_id)
    db.commit()
    return {"ok": True}


@router.post("/reportes/{reporte_id}/decision")
def decision(reporte_id: int, d: DecisionReporte, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    r = srv.decidir(db, ctx, reporte_id, d)
    db.commit()
    return _reporte(db, r)


@router.get("/reportes/{reporte_id}/pdf", summary="PDF con el diseño del formato actual")
def pdf(reporte_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    r = db.get(ReporteDiario, reporte_id)
    if r is None:
        raise no_encontrado("Reporte")
    srv._verificar_acceso(db, ctx, r)
    auditoria.registrar(db, "REPORTE_EXPORTAR_PDF", usuario=ctx.usuario, entidad="reporte_diario", entidad_id=r.id,
                        ip=ctx.ip)
    db.commit()
    return Response(srv.pdf(db, r), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="reporte-{r.hoja_numero or r.id}.pdf"'})


@router.get("/inventario/disponibles", summary="Transformadores reservados/disponibles para la cuadrilla")
def disponibles(ctx: Contexto = Depends(requiere("trafo.ver")), db: Session = Depends(get_db)):
    return [fila(t) for t in db.scalars(select(Transformador).where(
        Transformador.estado.in_(["DISPONIBLE", "RESERVADO"])).order_by(Transformador.serie).limit(500))]


# ---------------- Seguridad industrial ----------------
@router.post("/seguridad/inspecciones")
def inspeccion(datos: InspeccionIn, ctx: Contexto = Depends(requiere("seg.registrar")), db: Session = Depends(get_db)):
    i = InspeccionSeguridad(**datos.model_dump(), registrado_por=ctx.usuario.id)
    db.add(i)
    db.flush()
    auditoria.registrar(db, "SEGURIDAD_INSPECCION", usuario=ctx.usuario, entidad="inspeccion_seguridad",
                        entidad_id=i.id, ip=ctx.ip)
    db.commit()
    return fila(i)


@router.get("/seguridad/inspecciones")
def inspecciones(ctx: Contexto = Depends(requiere("seg.registrar", "seg.aprobar")), db: Session = Depends(get_db)):
    return [fila(i) for i in db.scalars(select(InspeccionSeguridad).order_by(InspeccionSeguridad.fecha_inicio.desc())
                                        .limit(200))]


@router.post("/seguridad/inspecciones/{inspeccion_id}/aprobar")
def aprobar_inspeccion(inspeccion_id: int, ctx: Contexto = Depends(requiere("seg.aprobar")), db: Session = Depends(get_db)):
    i = db.get(InspeccionSeguridad, inspeccion_id)
    if i is None:
        raise no_encontrado("Inspección")
    if i.registrado_por == ctx.usuario.id:
        raise prohibido("Segregación de funciones: no puede aprobar su propio informe")
    i.estado = "APROBADA"
    auditoria.registrar(db, "SEGURIDAD_APROBAR", usuario=ctx.usuario, entidad="inspeccion_seguridad", entidad_id=i.id)
    db.commit()
    return fila(i)


_ = datetime  # noqa
