"""Módulo 1 — API de trazabilidad del transformador."""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, or_, select, text
from sqlalchemy.orm import Session

from app.api.util import fila, paginar
from app.core import archivos
from app.core.utilidades import ErrorNegocio, no_encontrado
from app.db import es_mariadb, es_sqlite, get_db
from app.models import (
    OT,
    AlarmaSig,
    Alimentador,
    Aprobacion,
    Archivo,
    Cuadrilla,
    EventoFoto,
    EventoTransformador,
    Incidente,
    IndiceRiesgo,
    Poste,
    PruebaTaller,
    PuntoInstalacion,
    ResultadoCargabilidad,
    SolicitudBaja,
    Subestacion,
    Termografia,
    Transformador,
    Usuario,
    Zona,
)
from app.schemas.comun import Decision
from app.schemas.transformadores import (
    AnulacionIn,
    EventoIn,
    FichaParcial,
    IngresoBodegaIn,
    PruebaTallerIn,
    SolicitudBajaIn,
)
from app.security.deps import Contexto, contexto, requiere
from app.services import transformadores as srv

router = APIRouter(prefix="/transformadores", tags=["Módulo 1 — Trazabilidad"])


@router.get("/diagrama", summary="Estados del ciclo de vida y transiciones permitidas")
def diagrama(ctx: Contexto = Depends(requiere("trafo.ver"))):
    return srv.diagrama()


@router.get("", summary="List Report de transformadores")
def listar(q: str | None = None, estado: str | None = None, zona_id: int | None = None,
           alimentador_id: int | None = None, fases: int | None = None, pagina: int = 1, tam: int = 50,
           ctx: Contexto = Depends(requiere("trafo.ver")), db: Session = Depends(get_db)):
    consulta = (select(Transformador, PuntoInstalacion)
                .outerjoin(PuntoInstalacion, PuntoInstalacion.id == Transformador.punto_instalacion_id))
    filtro = ctx.ambito.filtro(PuntoInstalacion.zona_id, PuntoInstalacion.alimentador_id, permitir_sin_ubicacion=True)
    if filtro is not None:
        consulta = consulta.where(filtro)
    if q:
        consulta = consulta.where(or_(Transformador.serie.like(f"%{q}%"), Transformador.codigo_sig.like(f"{q}%"),
                                      Transformador.codigo_patrimonial.like(f"{q}%"),
                                      Transformador.placa.like(f"{q}%")))
    if estado:
        consulta = consulta.where(Transformador.estado.in_(estado.split(",")))
    if zona_id:
        consulta = consulta.where(PuntoInstalacion.zona_id == zona_id)
    if alimentador_id:
        consulta = consulta.where(PuntoInstalacion.alimentador_id == alimentador_id)
    if fases:
        consulta = consulta.where(Transformador.fases == fases)

    def conv(t, p):
        d = fila(t)
        d["punto"] = {"codigo": p.codigo, "lat": float(p.lat), "lon": float(p.lon), "zona_id": p.zona_id,
                      "alimentador_id": p.alimentador_id} if p else None
        return d

    return paginar(db, consulta.order_by(Transformador.serie), pagina, tam, conv)


@router.get("/movimientos-pendientes", summary="Worklist: movimientos por revisar del jefe")
def pendientes(ctx: Contexto = Depends(requiere("trafo.aprobar_movimiento")), db: Session = Depends(get_db)):
    revisados = select(Aprobacion.entidad_id).where(Aprobacion.entidad == "evento_transformador")
    anulados = select(EventoTransformador.anula_evento_id).where(EventoTransformador.anula_evento_id.is_not(None))
    q = (select(EventoTransformador, Transformador).join(Transformador, Transformador.id == EventoTransformador.transformador_id)
         .where(EventoTransformador.tipo.in_(srv.EVENTOS_REVISABLES), EventoTransformador.id.notin_(revisados),
                EventoTransformador.id.notin_(anulados), EventoTransformador.registrado_por != ctx.usuario.id))
    filtro = ctx.ambito.filtro(EventoTransformador.zona_id, EventoTransformador.alimentador_id, permitir_sin_ubicacion=True)
    if filtro is not None:
        q = q.where(filtro)
    res = []
    for ev, t in db.execute(q.order_by(EventoTransformador.fecha.desc()).limit(200)):
        d = fila(ev)
        d["serie"] = t.serie
        d["registrado_por_nombre"] = db.get(Usuario, ev.registrado_por).nombre
        res.append(d)
    return res


@router.get("/bajas", summary="Solicitudes de baja")
def bajas(estado: str | None = None, ctx: Contexto = Depends(requiere("trafo.ver")), db: Session = Depends(get_db)):
    q = select(SolicitudBaja, Transformador).join(Transformador, Transformador.id == SolicitudBaja.transformador_id)
    if estado:
        q = q.where(SolicitudBaja.estado.in_(estado.split(",")))
    res = []
    for s, t in db.execute(q.order_by(SolicitudBaja.id.desc())):
        d = fila(s)
        d["serie"], d["potencia_kva"] = t.serie, float(t.potencia_kva)
        d["aprobaciones"] = [fila(a) for a in db.scalars(select(Aprobacion).where(
            Aprobacion.entidad == "solicitud_baja", Aprobacion.entidad_id == s.id))]
        res.append(d)
    return res


@router.post("/bajas/{solicitud_id}/decision")
def decidir_baja(solicitud_id: int, d: Decision, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    s = srv.resolver_baja(db, ctx, solicitud_id, d.decision, d.comentario)
    db.commit()
    return fila(s)


@router.post("/eventos/{evento_id}/revision", summary="Revisión del jefe de un movimiento")
def revisar(evento_id: int, d: Decision, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    ap = srv.revisar_evento(db, ctx, evento_id, d.decision, d.comentario)
    db.commit()
    return fila(ap)


@router.post("/ingreso", summary="Wizard de ingreso a bodega")
def ingreso(datos: IngresoBodegaIn, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    t = srv.ingreso_bodega(db, ctx, datos)
    db.commit()
    return fila(t)


def _ficha(db: Session, t: Transformador) -> dict:
    d = fila(t)
    if t.punto_instalacion_id:
        p = db.get(PuntoInstalacion, t.punto_instalacion_id)
        d["punto"] = fila(p)
        d["poste"] = fila(db.get(Poste, p.poste_id))
        d["alimentador"] = fila(db.get(Alimentador, p.alimentador_id)) if p.alimentador_id else None
        d["subestacion"] = fila(db.get(Subestacion, p.subestacion_id)) if p.subestacion_id else None
        d["zona"] = fila(db.get(Zona, p.zona_id)) if p.zona_id else None
    carga = db.scalar(select(ResultadoCargabilidad).where(ResultadoCargabilidad.transformador_id == t.id)
                      .order_by(ResultadoCargabilidad.periodo.desc()).limit(1))
    d["cargabilidad"] = fila(carga)
    riesgo = db.scalar(select(IndiceRiesgo).where(IndiceRiesgo.transformador_id == t.id)
                       .order_by(IndiceRiesgo.periodo.desc()).limit(1))
    d["riesgo"] = fila(riesgo)
    d["alarmas_abiertas"] = db.query(AlarmaSig).filter(AlarmaSig.transformador_id == t.id,
                                                       AlarmaSig.estado != "CERRADA").count()
    d["transiciones_posibles"] = [ev for ev, (orig, _, _) in srv.TRANSICIONES.items() if t.estado in orig]
    baja = db.scalar(select(SolicitudBaja).where(SolicitudBaja.transformador_id == t.id)
                     .order_by(SolicitudBaja.id.desc()).limit(1))
    d["solicitud_baja"] = fila(baja)
    d["perdidas_norma"] = srv.comparar_perdidas(db, t)
    return d


@router.get("/{transformador_id}", summary="Object Page: ficha técnica y ubicación actual")
def obtener(transformador_id: int, ctx: Contexto = Depends(requiere("trafo.ver")), db: Session = Depends(get_db)):
    return _ficha(db, srv.obtener(db, ctx, transformador_id))


@router.get("/serie/{serie}")
def por_serie(serie: str, ctx: Contexto = Depends(requiere("trafo.ver")), db: Session = Depends(get_db)):
    t = db.scalar(select(Transformador).where(Transformador.serie == serie))
    if t is None:
        raise no_encontrado("Transformador")
    srv.verificar_ambito(db, ctx, t)
    return _ficha(db, t)


@router.get("/{transformador_id}/linea-tiempo", summary="Línea de tiempo completa (eventos, fotos, OT, pruebas, alarmas)")
def linea_tiempo(transformador_id: int, ctx: Contexto = Depends(requiere("trafo.ver")), db: Session = Depends(get_db)):
    t = srv.obtener(db, ctx, transformador_id)
    anulados = {e.anula_evento_id: e for e in db.scalars(select(EventoTransformador).where(
        EventoTransformador.transformador_id == t.id, EventoTransformador.anula_evento_id.is_not(None)))}
    items = []
    for ev in db.scalars(select(EventoTransformador).where(EventoTransformador.transformador_id == t.id)
                         .order_by(EventoTransformador.fecha, EventoTransformador.id)):
        d = fila(ev)
        d["clase"] = "EVENTO"
        d["registrado_por_nombre"] = db.get(Usuario, ev.registrado_por).nombre
        d["anulado"] = ev.id in anulados
        d["anulado_por_evento"] = anulados[ev.id].id if ev.id in anulados else None
        fotos = []
        for f, a in db.execute(select(EventoFoto, Archivo).join(Archivo, Archivo.id == EventoFoto.archivo_id)
                               .where(EventoFoto.evento_id == ev.id)):
            fotos.append({"archivo_id": a.id, "tipo": f.tipo_foto, "sha256": a.sha256, "anulado": a.anulado,
                          "motivo_anulacion": a.motivo_anulacion, "lat": a.lat and float(a.lat),
                          "lon": a.lon and float(a.lon), "fecha_captura": a.fecha_captura,
                          "url": None if a.anulado else archivos.url_firmada(a)})
        d["fotos"] = fotos
        d["ot"] = fila(db.get(OT, ev.ot_id)) if ev.ot_id else None
        d["cuadrilla"] = db.get(Cuadrilla, ev.cuadrilla_id).codigo if ev.cuadrilla_id else None
        d["revision"] = fila(db.scalar(select(Aprobacion).where(Aprobacion.entidad == "evento_transformador",
                                                                Aprobacion.entidad_id == ev.id)))
        items.append(d)
    for p in db.scalars(select(PruebaTaller).where(PruebaTaller.transformador_id == t.id)):
        d = fila(p)
        d["clase"], d["fecha"] = "PRUEBA_TALLER", p.fecha
        items.append(d)
    for a in db.scalars(select(AlarmaSig).where(AlarmaSig.transformador_id == t.id)):
        d = fila(a)
        d["clase"], d["fecha"] = "ALARMA_SIG", a.creada_en
        items.append(d)
    for tg in db.scalars(select(Termografia).where(Termografia.transformador_id == t.id)):
        d = fila(tg)
        d["clase"] = "TERMOGRAFIA"
        items.append(d)
    for i in db.scalars(select(Incidente).where(Incidente.transformador_id == t.id)):
        d = fila(i, excluir={"telefono", "reclamante_nombre"})
        d["clase"], d["fecha"] = "INCIDENTE", i.creado_en
        items.append(d)
    items.sort(key=lambda x: (x["fecha"], x.get("id", 0)))
    return items


@router.get("/{transformador_id}/a-fecha", summary="Ficha tal como estaba en una fecha (versionado por sistema)")
def a_fecha(transformador_id: int, fecha: datetime, ctx: Contexto = Depends(requiere("trafo.ver")),
            db: Session = Depends(get_db)):
    actual = srv.obtener(db, ctx, transformador_id)
    # Las marcas de versión se guardan en UTC (MariaDB en la zona del servidor, UTC en el contenedor)
    f = fecha.astimezone(UTC).replace(tzinfo=None) if fecha.tzinfo else fecha
    if es_sqlite(db):
        from app.core import esquema_sqlite

        creado = getattr(actual, "creado_en", None)
        if creado and creado.replace(tzinfo=None) > f:
            raise no_encontrado("Versión del transformador en esa fecha")
        previa = esquema_sqlite.version_a_fecha(db.connection(), "transformador", transformador_id, f)
        if previa is not None:
            return previa
        r = db.execute(text("SELECT * FROM transformador WHERE id = :id"), {"id": transformador_id}).mappings().first()
        return {k: (float(v) if isinstance(v, Decimal) else v) for k, v in r.items()}
    if not es_mariadb(db):
        raise HTTPException(501, detail={"codigo": "no_soportado",
                                         "mensaje": "La consulta histórica requiere MariaDB o SQLite con historial"})
    r = db.execute(text("SELECT * FROM transformador FOR SYSTEM_TIME AS OF TIMESTAMP :f WHERE id = :id"),
                   {"f": f, "id": transformador_id}).mappings().first()
    if r is None:
        raise no_encontrado("Versión del transformador en esa fecha")
    return {k: (float(v) if isinstance(v, Decimal) else v) for k, v in r.items()}


@router.get("/{transformador_id}/puntos", summary="Por qué puntos (postes) pasó el transformador")
def puntos_del_transformador(transformador_id: int, ctx: Contexto = Depends(requiere("trafo.ver")),
                             db: Session = Depends(get_db)):
    t = srv.obtener(db, ctx, transformador_id)
    res = []
    for ev in db.scalars(select(EventoTransformador).where(
            EventoTransformador.transformador_id == t.id, EventoTransformador.punto_instalacion_id.is_not(None),
            EventoTransformador.tipo.in_(["INSTALACION", "RETIRO", "CARGA_INICIAL_SIG", "HURTO", "SINIESTRO"]))
            .order_by(EventoTransformador.fecha)):
        p = db.get(PuntoInstalacion, ev.punto_instalacion_id)
        res.append({"fecha": ev.fecha, "tipo": ev.tipo, "punto": p.codigo, "punto_id": p.id,
                    "lat": float(p.lat), "lon": float(p.lon), "estructura": ev.estructura_codigo})
    return res


@router.get("/puntos/{punto_id}/historia", summary="Qué transformadores pasaron por un punto")
def historia_punto(punto_id: int, ctx: Contexto = Depends(requiere("trafo.ver")), db: Session = Depends(get_db)):
    p = db.get(PuntoInstalacion, punto_id)
    if p is None:
        raise no_encontrado("Punto de instalación")
    ctx.exige_ambito(zona_id=p.zona_id, alimentador_id=p.alimentador_id)
    res = []
    for ev, t in db.execute(select(EventoTransformador, Transformador)
                            .join(Transformador, Transformador.id == EventoTransformador.transformador_id)
                            .where(EventoTransformador.punto_instalacion_id == p.id)
                            .order_by(EventoTransformador.fecha)):
        res.append({"fecha": ev.fecha, "tipo": ev.tipo, "transformador_id": t.id, "serie": t.serie,
                    "potencia_kva": float(t.potencia_kva), "estructura": ev.estructura_codigo})
    return {"punto": fila(p), "historia": res}


@router.post("/{transformador_id}/eventos", summary="Registrar un evento del ciclo de vida")
def evento(transformador_id: int, datos: EventoIn, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    ev = srv.registrar_evento(db, ctx, transformador_id, datos)
    db.commit()
    return fila(ev)


@router.post("/{transformador_id}/anulaciones", summary="Anular un evento (crea un evento nuevo que lo anula)")
def anular(transformador_id: int, datos: AnulacionIn, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    ev = srv.anular_evento(db, ctx, transformador_id, datos)
    db.commit()
    return fila(ev)


@router.post("/{transformador_id}/pruebas", summary="Registrar pruebas de taller")
def prueba(transformador_id: int, datos: PruebaTallerIn, ctx: Contexto = Depends(contexto),
           db: Session = Depends(get_db)):
    p = srv.registrar_prueba(db, ctx, transformador_id, datos)
    db.commit()
    return fila(p)


@router.post("/{transformador_id}/baja", summary="Solicitar la baja")
def baja(transformador_id: int, datos: SolicitudBajaIn, ctx: Contexto = Depends(contexto),
         db: Session = Depends(get_db)):
    s = srv.solicitar_baja(db, ctx, transformador_id, datos)
    db.commit()
    return fila(s)


@router.patch("/{transformador_id}/ficha", summary="Corregir datos técnicos (queda registrado)")
def ficha(transformador_id: int, datos: FichaParcial, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    t = srv.editar_ficha(db, ctx, transformador_id, datos)
    db.commit()
    return _ficha(db, t)


_ = (and_, ErrorNegocio)  # noqa
