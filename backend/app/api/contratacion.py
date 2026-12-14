"""Contratación pública: control de estado y avance documental hasta la adjudicación."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.util import fila
from app.core.utilidades import no_encontrado
from app.db import get_db
from app.models import ProcesoContratacion, ProcesoDocumento, Usuario
from app.schemas.contratacion import (
    Cierre,
    Cronograma,
    DocumentoCarga,
    DocumentoRevision,
    NoAplica,
    ProcesoCambio,
    ProcesoIn,
    Reclamo,
)
from app.security.deps import Contexto, requiere
from app.services import contratacion as srv
from app.services import contratacion_catalogo as cat

router = APIRouter(prefix="/contratacion", tags=["Contratación pública"])
VER = requiere("contratos.ver", "contratos.gestionar", "contratos.revisar")
GESTIONAR = requiere("contratos.gestionar")
REVISAR = requiere("contratos.revisar")


def _proceso(db: Session, proceso_id: int, bloquear: bool = False) -> ProcesoContratacion:
    q = select(ProcesoContratacion).where(ProcesoContratacion.id == proceso_id)
    p = db.execute(q.with_for_update() if bloquear else q).scalar_one_or_none()
    if p is None:
        raise no_encontrado("Proceso de contratación")
    return p


@router.get("/catalogo", summary="Procedimientos vigentes con sus etapas y documentos")
def catalogo(ctx: Contexto = Depends(VER)):
    return {"procedimientos": cat.como_dict(), "tipos_objeto": cat.TIPOS_OBJETO,
            "categorias_especial": cat.CATEGORIAS_ESPECIAL,
            "umbrales": {"infima": cat.UMBRAL_INFIMA, "comision": cat.UMBRAL_COMISION,
                         "directores": cat.UMBRAL_DIRECTORES}}


@router.get("/sugerencia", summary="Procedimiento que corresponde por objeto y monto (orientativo)")
def sugerencia(tipo_objeto: str, presupuesto: float | None = None, en_catalogo: bool = False,
               ctx: Contexto = Depends(VER)):
    if tipo_objeto not in cat.TIPOS_OBJETO:
        return []
    return [{"codigo": c, "nombre": cat.PROCEDIMIENTOS[c].nombre} for c in cat.sugerir(tipo_objeto, presupuesto, en_catalogo)]


@router.get("/responsables", summary="Usuarios que pueden gestionar procesos")
def responsables(ctx: Contexto = Depends(GESTIONAR), db: Session = Depends(get_db)):
    from app.core.utilidades import usuarios_con_rol

    ids = usuarios_con_rol(db, "CONTRATACION")
    return [{"id": u.id, "nombre": u.nombre, "username": u.username}
            for u in db.scalars(select(Usuario).where(Usuario.id.in_(ids)).order_by(Usuario.nombre))]


@router.get("/procesos", summary="Procesos con su avance (List Report)")
def procesos(estado: str | None = None, procedimiento: str | None = None, anio: int | None = None,
             q: str | None = None, mios: bool = False, solo_vencidos: bool = False, pagina: int = 1, tam: int = 50,
             ctx: Contexto = Depends(VER), db: Session = Depends(get_db)):
    consulta = select(ProcesoContratacion)
    if estado == "ABIERTOS":
        consulta = consulta.where(ProcesoContratacion.estado.in_(srv.ABIERTOS))
    elif estado and estado != "TODOS":
        consulta = consulta.where(ProcesoContratacion.estado == estado)
    if procedimiento:
        consulta = consulta.where(ProcesoContratacion.procedimiento == procedimiento)
    if anio:
        consulta = consulta.where(ProcesoContratacion.anio == anio)
    if q:
        patron = f"%{q.strip()[:80]}%"
        consulta = consulta.where(or_(ProcesoContratacion.objeto.ilike(patron), ProcesoContratacion.codigo.ilike(patron),
                                      ProcesoContratacion.codigo_portal.ilike(patron), ProcesoContratacion.cpc.ilike(patron)))
    if mios:
        consulta = consulta.where(ProcesoContratacion.responsable_id == ctx.usuario.id)
    consulta = consulta.order_by(ProcesoContratacion.creado_en.desc())
    tam = max(1, min(tam, 200))
    filas = list(db.scalars(consulta))
    resumen = srv.resumen_lista(db, filas)
    if solo_vencidos:
        filas = [p for p in filas if resumen[p.id]["vencida"]]
    total = len(filas)
    filas = filas[(max(pagina, 1) - 1) * tam:max(pagina, 1) * tam]
    nombres = {u.id: u.nombre for u in db.scalars(select(Usuario).where(
        Usuario.id.in_({p.responsable_id for p in filas} or {0})))}
    items = []
    for p in filas:
        d = fila(p, excluir={"client_uuid", "reclamo_detalle", "motivo_cierre"})
        d.update(resumen[p.id], procedimiento_nombre=cat.PROCEDIMIENTOS[p.procedimiento].nombre,
                 responsable=nombres.get(p.responsable_id))
        items.append(d)
    return {"total": total, "pagina": pagina, "tam": tam, "items": items}


@router.get("/tablero", summary="Indicadores de contratación")
def tablero(anio: int | None = None, ctx: Contexto = Depends(VER), db: Session = Depends(get_db)):
    anio = anio or srv.hoy().year
    base = select(ProcesoContratacion).where(ProcesoContratacion.anio == anio)
    procesos_ = list(db.scalars(base))
    resumen = srv.resumen_lista(db, procesos_)
    por_estado: dict[str, int] = {}
    por_procedimiento: dict[str, dict] = {}
    for p in procesos_:
        por_estado[p.estado] = por_estado.get(p.estado, 0) + 1
        x = por_procedimiento.setdefault(p.procedimiento, {"nombre": cat.PROCEDIMIENTOS[p.procedimiento].nombre,
                                                           "cantidad": 0, "presupuesto": 0.0})
        x["cantidad"] += 1
        x["presupuesto"] += float(p.presupuesto_referencial or 0)
    abiertos = [p for p in procesos_ if p.estado in srv.ABIERTOS]
    return {
        "anio": anio, "total": len(procesos_), "por_estado": por_estado, "por_procedimiento": por_procedimiento,
        "abiertos": len(abiertos), "vencidos": sum(resumen[p.id]["vencida"] for p in abiertos),
        "por_revisar": db.scalar(select(func.count()).select_from(ProcesoDocumento).join(
            ProcesoContratacion, ProcesoContratacion.id == ProcesoDocumento.proceso_id).where(
            ProcesoDocumento.estado == "CARGADO", ProcesoContratacion.anio == anio)),
        "presupuesto_en_curso": round(sum(float(p.presupuesto_referencial or 0) for p in abiertos), 2),
        "monto_adjudicado": round(sum(float(p.monto_adjudicado or 0) for p in procesos_ if p.estado == "ADJUDICADO"), 2),
        "avance_promedio": round(sum(resumen[p.id]["avance"] for p in abiertos) / len(abiertos), 1) if abiertos else None,
    }


@router.post("/procesos", summary="Crear un proceso (copia las etapas y documentos del procedimiento)")
def crear(datos: ProcesoIn, ctx: Contexto = Depends(GESTIONAR), db: Session = Depends(get_db)):
    p = srv.crear(db, ctx, datos.model_dump())
    db.commit()
    return srv.detalle(db, p)


@router.get("/procesos/{proceso_id}", summary="Ficha del proceso con etapas, documentos, avance y alertas")
def detalle(proceso_id: int, ctx: Contexto = Depends(VER), db: Session = Depends(get_db)):
    return srv.detalle(db, _proceso(db, proceso_id))


@router.patch("/procesos/{proceso_id}", summary="Editar datos generales")
def editar(proceso_id: int, datos: ProcesoCambio, ctx: Contexto = Depends(GESTIONAR), db: Session = Depends(get_db)):
    p = _proceso(db, proceso_id, bloquear=True)
    srv.actualizar(db, ctx, p, datos.model_dump(exclude_unset=True))
    db.commit()
    return srv.detalle(db, p)


@router.put("/procesos/{proceso_id}/cronograma", summary="Fechas límite de las etapas")
def cronograma(proceso_id: int, datos: Cronograma, ctx: Contexto = Depends(GESTIONAR), db: Session = Depends(get_db)):
    p = _proceso(db, proceso_id, bloquear=True)
    srv.fijar_fechas(db, ctx, p, datos.fechas)
    db.commit()
    return srv.detalle(db, p)


@router.post("/procesos/{proceso_id}/documentos/{doc_id}", summary="Cargar un documento")
def cargar(proceso_id: int, doc_id: int, datos: DocumentoCarga, ctx: Contexto = Depends(GESTIONAR),
           db: Session = Depends(get_db)):
    p = _proceso(db, proceso_id, bloquear=True)
    srv.cargar_documento(db, ctx, p, doc_id, datos.archivo_id, datos.referencia, datos.fecha_documento,
                         datos.observacion)
    db.commit()
    return srv.detalle(db, p)


@router.post("/procesos/{proceso_id}/documentos/{doc_id}/revision", summary="Aprobar u observar un documento")
def revisar(proceso_id: int, doc_id: int, datos: DocumentoRevision, ctx: Contexto = Depends(REVISAR),
            db: Session = Depends(get_db)):
    p = _proceso(db, proceso_id, bloquear=True)
    srv.revisar_documento(db, ctx, p, doc_id, datos.decision, datos.comentario)
    db.commit()
    return srv.detalle(db, p)


@router.post("/procesos/{proceso_id}/documentos/{doc_id}/no-aplica", summary="Marcar un documento opcional como no aplicable")
def no_aplica(proceso_id: int, doc_id: int, datos: NoAplica, ctx: Contexto = Depends(GESTIONAR),
              db: Session = Depends(get_db)):
    p = _proceso(db, proceso_id, bloquear=True)
    srv.no_aplica(db, ctx, p, doc_id, datos.motivo)
    db.commit()
    return srv.detalle(db, p)


@router.post("/procesos/{proceso_id}/avanzar", summary="Completar la etapa actual y pasar a la siguiente")
def avanzar(proceso_id: int, ctx: Contexto = Depends(GESTIONAR), db: Session = Depends(get_db)):
    p = _proceso(db, proceso_id, bloquear=True)
    srv.avanzar(db, ctx, p)
    db.commit()
    return srv.detalle(db, p)


@router.post("/procesos/{proceso_id}/reclamo", summary="Registrar o levantar un reclamo o supervisión del SERCOP")
def reclamo(proceso_id: int, datos: Reclamo, ctx: Contexto = Depends(GESTIONAR), db: Session = Depends(get_db)):
    p = _proceso(db, proceso_id, bloquear=True)
    srv.reclamo(db, ctx, p, datos.activo, datos.detalle)
    db.commit()
    return srv.detalle(db, p)


@router.post("/procesos/{proceso_id}/cierre", summary="Adjudicar, declarar desierto, cancelar o archivar")
def cerrar(proceso_id: int, datos: Cierre, ctx: Contexto = Depends(GESTIONAR), db: Session = Depends(get_db)):
    p = _proceso(db, proceso_id, bloquear=True)
    srv.cerrar(db, ctx, p, datos.model_dump())
    db.commit()
    return srv.detalle(db, p)
