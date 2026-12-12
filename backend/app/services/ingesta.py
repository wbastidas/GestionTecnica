"""Lecturas periódicas de los sistemas externos y copia local (OT, ADMS, Hunter, comercial, clima)."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import connectors
from app.connectors.base import leer
from app.core import parametros
from app.core.utilidades import distancia_m
from app.db import ahora
from app.models import (
    OT,
    Alimentador,
    Cliente,
    ConsumoClienteMensual,
    Cuadrilla,
    EventoAdms,
    MedicionCabeceraHoraria,
    MedicionTransformadorHoraria,
    Poste,
    PuntoInstalacion,
    RecorridoGps,
    TemperaturaHoraria,
    Transformador,
    Zona,
)
from app.services.cargabilidad import horas_periodo


def sincronizar_ot(db: Session, desde: datetime, hasta: datetime, cuadrilla_codigo: str | None = None) -> int:
    """Consulta las OT del sistema propio de CNEL y guarda una copia (historia aunque el origen cambie)."""
    regs = leer("ot", f"ots {desde:%Y-%m-%d}..{hasta:%Y-%m-%d}", connectors.ot().ots, desde, hasta, cuadrilla_codigo)
    cuadrillas = {c.codigo: c for c in db.scalars(select(Cuadrilla))}
    n = 0
    for r in regs:
        ot = db.scalar(select(OT).where(OT.sistema_origen == "OT_CNEL", OT.id_origen == r.id_origen))
        if ot is None:
            ot = OT(sistema_origen="OT_CNEL", id_origen=r.id_origen)
            db.add(ot)
        c = cuadrillas.get(r.cuadrilla_codigo or "")
        ot.tipo, ot.area, ot.estado, ot.descripcion = r.tipo, r.area, r.estado, r.descripcion
        ot.cuadrilla_id = c.id if c else None
        ot.fecha_asignacion, ot.fecha_inicio, ot.fecha_fin = r.fecha_asignacion, r.fecha_inicio, r.fecha_fin
        ot.poste_codigo, ot.cliente_codigo, ot.direccion = r.poste_codigo, r.cliente_codigo, r.direccion
        ot.lat, ot.lon, ot.datos_origen, ot.leida_en = r.lat, r.lon, r.datos, ahora()
        if r.poste_codigo:
            poste = db.scalar(select(Poste).where(Poste.codigo == r.poste_codigo))
            if poste and poste.alimentador_id:
                al = db.get(Alimentador, poste.alimentador_id)
                ot.alimentador_id, ot.zona_id = al.id, al.zona_id
        if ot.zona_id is None and c:
            ot.zona_id = c.zona_id
        n += 1
    db.commit()
    return n


def sincronizar_adms(db: Session, desde: datetime, hasta: datetime) -> int:
    regs = leer("adms", "eventos", connectors.adms().eventos, desde, hasta)
    alims = {a.codigo_sig: a.id for a in db.scalars(select(Alimentador))}
    for r in regs:
        e = db.scalar(select(EventoAdms).where(EventoAdms.id_origen == r.id_origen)) or EventoAdms(id_origen=r.id_origen)
        e.tipo, e.alimentador_id, e.inicio, e.fin = r.tipo, alims.get(r.alimentador_codigo_sig or ""), r.inicio, r.fin
        e.descripcion, e.operador_username, e.acciones = r.descripcion, r.operador_username, r.acciones
        e.clientes_afectados, e.leido_en = r.clientes_afectados, ahora()
        if e.id is None:
            db.add(e)
    db.commit()
    return len(regs)


def salidas_activas(db: Session) -> list[EventoAdms]:
    regs = leer("adms", "salidas_activas", connectors.adms().salidas_activas)
    alims = {a.codigo_sig: a.id for a in db.scalars(select(Alimentador))}
    res = []
    for r in regs:
        e = db.scalar(select(EventoAdms).where(EventoAdms.id_origen == r.id_origen))
        if e is None:
            e = EventoAdms(id_origen=r.id_origen, tipo=r.tipo, alimentador_id=alims.get(r.alimentador_codigo_sig or ""),
                           inicio=r.inicio, fin=r.fin, descripcion=r.descripcion,
                           operador_username=r.operador_username, acciones=r.acciones,
                           clientes_afectados=r.clientes_afectados)
            db.add(e)
            db.flush()
        res.append(e)
    db.commit()
    return res


def recorrido(db: Session, placa: str, desde: datetime, hasta: datetime) -> list[RecorridoGps]:
    """Consulta Hunter por placa y rango de horas y guarda una copia como evidencia."""
    existentes = list(db.scalars(select(RecorridoGps).where(RecorridoGps.placa == placa,
                                                            RecorridoGps.fecha_hora.between(desde, hasta))
                                 .order_by(RecorridoGps.fecha_hora)))
    if existentes and hasta < ahora() - timedelta(hours=2):
        return existentes
    regs = leer("hunter", f"recorrido {placa}", connectors.hunter().recorrido, placa, desde, hasta)
    vistos = {e.fecha_hora for e in existentes}
    for p in regs:
        if p.fecha_hora not in vistos:
            db.add(RecorridoGps(placa=placa, fecha_hora=p.fecha_hora, lat=p.lat, lon=p.lon,
                                velocidad_kmh=p.velocidad_kmh, evento=p.evento))
            vistos.add(p.fecha_hora)
    db.commit()
    return list(db.scalars(select(RecorridoGps).where(RecorridoGps.placa == placa,
                                                      RecorridoGps.fecha_hora.between(desde, hasta))
                           .order_by(RecorridoGps.fecha_hora)))


def paradas(puntos: list[RecorridoGps], minimo_min: int) -> list[dict]:
    """Agrupa puntos detenidos (velocidad ~0) en paradas de al menos `minimo_min` minutos."""
    res, actual = [], None
    for p in puntos:
        if float(p.velocidad_kmh) < 3:
            if actual and distancia_m(actual["lat"], actual["lon"], p.lat, p.lon) < 80:
                actual["fin"] = p.fecha_hora
            else:
                if actual:
                    res.append(actual)
                actual = {"inicio": p.fecha_hora, "fin": p.fecha_hora, "lat": float(p.lat), "lon": float(p.lon)}
        elif actual:
            res.append(actual)
            actual = None
    if actual:
        res.append(actual)
    return [p for p in res if (p["fin"] - p["inicio"]).total_seconds() >= minimo_min * 60]


def km_recorridos(puntos: list[RecorridoGps]) -> float:
    return sum(distancia_m(a.lat, a.lon, b.lat, b.lon) for a, b in zip(puntos, puntos[1:])) / 1000


def cargar_datos_carga(db: Session, periodo: str) -> dict:
    """Trae consumos comerciales, medición de cabecera, mediciones de transformadores y temperatura."""
    horas = horas_periodo(periodo)
    desde, hasta = horas[0], horas[-1] + timedelta(minutes=59)
    com, adms = connectors.comercial(), connectors.adms()
    clientes = {c.codigo_unico: c.id for c in db.scalars(select(Cliente))}
    existentes = {c.cliente_id: c for c in db.scalars(select(ConsumoClienteMensual)
                                                      .where(ConsumoClienteMensual.periodo == periodo))}
    n_cons = 0
    for cod, kwh in leer("comercial", f"consumos {periodo}", com.consumos, periodo):
        cid = clientes.get(cod)
        if cid is None:
            continue
        c = existentes.get(cid)
        if c is None:
            db.add(ConsumoClienteMensual(cliente_id=cid, periodo=periodo, energia_kwh=kwh))
        else:
            c.energia_kwh = kwh
        n_cons += 1
    db.flush()
    n_cab = 0
    for al in db.scalars(select(Alimentador)):
        previos = {m.fecha_hora for m in db.scalars(select(MedicionCabeceraHoraria).where(
            MedicionCabeceraHoraria.alimentador_id == al.id,
            MedicionCabeceraHoraria.fecha_hora.between(desde, hasta)))}
        for m in leer("adms", f"cabecera {al.codigo_sig} {periodo}", adms.medicion_cabecera, al.codigo_sig, desde, hasta):
            if m.fecha_hora not in previos:
                db.add(MedicionCabeceraHoraria(alimentador_id=al.id, fecha_hora=m.fecha_hora, p_kw=m.p_kw,
                                               q_kvar=m.q_kvar))
                n_cab += 1
    db.flush()
    n_med = 0
    if hasattr(adms, "medicion_transformador"):
        for t in db.scalars(select(Transformador).where(Transformador.tiene_medicion.is_not(None),
                                                        Transformador.estado == "INSTALADO")):
            if not t.codigo_sig:
                continue
            previos = {m.fecha_hora for m in db.scalars(select(MedicionTransformadorHoraria).where(
                MedicionTransformadorHoraria.transformador_id == t.id,
                MedicionTransformadorHoraria.fecha_hora.between(desde, hasta)))}
            for m in leer("adms", f"medicion {t.codigo_sig}", adms.medicion_transformador, t.codigo_sig, desde, hasta):
                if m.fecha_hora not in previos:
                    db.add(MedicionTransformadorHoraria(transformador_id=t.id, fecha_hora=m.fecha_hora,
                                                        p_kw=m.p_kw, q_kvar=m.q_kvar))
                    n_med += 1
    estacion = parametros.obtener(db, "carga.estacion_temperatura")
    previos = {t.fecha_hora for t in db.scalars(select(TemperaturaHoraria).where(
        TemperaturaHoraria.estacion == estacion, TemperaturaHoraria.fecha_hora.between(desde, hasta)))}
    n_temp = 0
    for fh, tc in leer("comercial", f"temperatura {periodo}", com.temperaturas, estacion, desde, hasta):
        if fh not in previos:
            db.add(TemperaturaHoraria(estacion=estacion, fecha_hora=fh, temp_c=tc))
            n_temp += 1
    db.commit()
    return {"consumos": n_cons, "cabecera": n_cab, "mediciones_transformador": n_med, "temperaturas": n_temp}
