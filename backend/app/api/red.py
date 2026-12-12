"""Consulta de la red (copia local del SIG), mapa y catálogos."""
from __future__ import annotations

import math

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.api.util import fila
from app.core.utilidades import ErrorNegocio, caja, distancia_m, no_encontrado
from app.db import get_db
from app.models import (
    Alimentador,
    CatalogoActividad,
    CatalogoEstructura,
    CatalogoMaterial,
    CatalogoPerdidas,
    Cliente,
    ClienteTransformador,
    IndiceRiesgo,
    Poste,
    PuntoInstalacion,
    ResultadoCargabilidad,
    Subestacion,
    TipoIncidente,
    Transformador,
    Zona,
)
from app.security.deps import Contexto, contexto, requiere

router = APIRouter(tags=["Red y catálogos"])


@router.get("/red/zonas")
def zonas(ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    return [fila(z) for z in db.scalars(select(Zona).order_by(Zona.codigo))]


@router.get("/red/subestaciones")
def subestaciones(ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    return [fila(s) for s in db.scalars(select(Subestacion).order_by(Subestacion.nombre))]


@router.get("/red/alimentadores")
def alimentadores(zona_id: int | None = None, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    q = select(Alimentador).order_by(Alimentador.nombre)
    if zona_id:
        q = q.where(Alimentador.zona_id == zona_id)
    return [fila(a) for a in db.scalars(q)]


@router.get("/red/postes", summary="Búsqueda de postes por código o cercanía (GPS)")
def postes(q: str | None = None, lat: float | None = None, lon: float | None = None, radio_m: float = 150,
           ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    if (lat is None) != (lon is None):
        raise ErrorNegocio("Indique latitud y longitud juntas")
    if lat is not None and not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
        raise ErrorNegocio("Coordenadas fuera de rango")
    if not math.isfinite(radio_m) or radio_m <= 0:
        raise ErrorNegocio("Radio inválido")
    consulta = select(Poste)
    if q:
        consulta = consulta.where(or_(Poste.codigo.like(f"{q[:60]}%"), Poste.codigo_sig == q[:60]))
    if lat is not None and lon is not None:
        a, b, c, d = caja(lat, lon, min(radio_m, 2000))
        consulta = consulta.where(Poste.lat.between(a, b), Poste.lon.between(c, d))
    if not q and lat is None:
        return []
    res = []
    for p in db.scalars(consulta.limit(200)):
        d = fila(p)
        if lat is not None:
            d["distancia_m"] = round(distancia_m(lat, lon, p.lat, p.lon), 1)
        punto = db.scalar(select(PuntoInstalacion).where(PuntoInstalacion.poste_id == p.id))
        if punto:
            d["punto_instalacion_id"] = punto.id
            d["transformadores"] = [{"id": t.id, "serie": t.serie, "potencia_kva": float(t.potencia_kva)} for t in
                                    db.scalars(select(Transformador).where(Transformador.punto_instalacion_id == punto.id,
                                                                           Transformador.estado == "INSTALADO"))]
        res.append(d)
    if lat is not None:
        res.sort(key=lambda x: x["distancia_m"])
    return res[:50]


@router.get("/red/clientes/{codigo_unico}")
def cliente(codigo_unico: str, ctx: Contexto = Depends(requiere("inc.gestionar", "trafo.ver")),
            db: Session = Depends(get_db)):
    c = db.scalar(select(Cliente).where(Cliente.codigo_unico == codigo_unico))
    if c is None:
        raise no_encontrado("Cliente")
    d = fila(c, ver_personales=False)
    v = db.scalar(select(ClienteTransformador).where(ClienteTransformador.cliente_id == c.id))
    d["transformador_codigo_sig"] = v.transformador_codigo_sig if v else None
    return d


@router.get("/red/mapa", summary="Transformadores dentro de la vista del mapa con banda de carga y riesgo")
def mapa(lat_min: float = Query(...), lat_max: float = Query(...), lon_min: float = Query(...),
         lon_max: float = Query(...), ctx: Contexto = Depends(requiere("trafo.ver")), db: Session = Depends(get_db)):
    periodo_c = db.scalar(select(func.max(ResultadoCargabilidad.periodo)))
    periodo_r = db.scalar(select(func.max(IndiceRiesgo.periodo)))
    q = (select(Transformador.id, Transformador.serie, Transformador.potencia_kva, Transformador.estado,
                PuntoInstalacion.lat, PuntoInstalacion.lon, PuntoInstalacion.alimentador_id,
                ResultadoCargabilidad.banda, ResultadoCargabilidad.fu_max, IndiceRiesgo.banda.label("riesgo"))
         .join(PuntoInstalacion, PuntoInstalacion.id == Transformador.punto_instalacion_id)
         .outerjoin(ResultadoCargabilidad, and_(ResultadoCargabilidad.transformador_id == Transformador.id,
                                                ResultadoCargabilidad.periodo == periodo_c))
         .outerjoin(IndiceRiesgo, and_(IndiceRiesgo.transformador_id == Transformador.id,
                                       IndiceRiesgo.periodo == periodo_r))
         .where(PuntoInstalacion.lat.between(lat_min, lat_max), PuntoInstalacion.lon.between(lon_min, lon_max)))
    filtro = ctx.ambito.filtro(PuntoInstalacion.zona_id, PuntoInstalacion.alimentador_id)
    if filtro is not None:
        q = q.where(filtro)
    return [{"id": r.id, "serie": r.serie, "kva": float(r.potencia_kva), "estado": r.estado, "lat": float(r.lat),
             "lon": float(r.lon), "alimentador_id": r.alimentador_id, "banda": r.banda,
             "fu_max": float(r.fu_max) if r.fu_max is not None else None, "riesgo": r.riesgo}
            for r in db.execute(q.limit(5000))]


CATALOGOS = {"estructuras": CatalogoEstructura, "materiales": CatalogoMaterial, "actividades": CatalogoActividad,
             "tipos-incidente": TipoIncidente, "perdidas-inen": CatalogoPerdidas}


@router.get("/catalogos/{tipo}")
def catalogo(tipo: str, solo_vigentes: bool = True, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    modelo = CATALOGOS.get(tipo)
    if modelo is None:
        raise no_encontrado("Catálogo")
    q = select(modelo).order_by(modelo.codigo)
    if solo_vigentes:
        q = q.where(or_(modelo.vigente_hasta.is_(None), modelo.vigente_hasta >= func.current_date()))
    return [fila(x) for x in db.scalars(q)]
