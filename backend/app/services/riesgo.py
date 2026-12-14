"""Módulo 3 — Analítica predictiva y riesgo (ISO 55000: riesgo = probabilidad × consecuencia).

Primera versión: reglas explicables con pesos configurables. Los modelos de aprendizaje automático
se habilitan cuando existan 12 a 24 meses de historia limpia (ver `historia_disponible`)."""
from __future__ import annotations

import math
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import parametros
from app.core.utilidades import a_local, notificar, usuarios_con_rol
from app.db import ahora
from app.models import (
    Cliente,
    ClienteTransformador,
    EventoTransformador,
    FactorRiesgo,
    Incidente,
    IndiceRiesgo,
    PruebaTaller,
    PuntoInstalacion,
    ResultadoCargabilidad,
    Termografia,
    Transformador,
)

FACTORES_P = ["edad", "envejecimiento_termico", "sobrecarga_reciente", "historial_fallas", "termografia", "reclamos",
              "aceite"]
FACTORES_C = ["clientes_afectados", "clientes_sensibles", "potencia"]
ORDEN_BANDAS = ["BAJO", "MEDIO", "ALTO", "CRITICO"]


def clasificar_neta(delta_t: float, comparacion: str = "SIMILAR") -> int:
    """NETA MTS tabla 100.18: 1 posible deficiencia … 4 deficiencia mayor (reparar de inmediato)."""
    if comparacion == "AMBIENTE":  # sobre la temperatura ambiente: 1–10, 11–20, 21–40, >40 °C
        for nivel, limite in ((1, 10), (2, 20), (3, 40)):
            if delta_t <= limite:
                return nivel
        return 4
    # entre componentes similares con carga similar: 1–3 posible, 4–15 probable, >15 discrepancia mayor
    if delta_t <= 3:
        return 1
    if delta_t <= 15:
        return 2
    return 4


def tdcg_condicion(dga: dict[str, float] | None) -> int | None:
    """Condición IEEE C57.104 por gases combustibles disueltos totales (ppm)."""
    if not dga:
        return None
    tdcg = sum(float(dga.get(g, 0)) for g in ("H2", "CH4", "C2H2", "C2H4", "C2H6", "CO"))
    for cond, limite in ((1, 720), (2, 1920), (3, 4630)):
        if tdcg <= limite:
            return cond
    return 4


def _nivel(puntaje: float) -> int:
    """Puntaje 0-100 a nivel 1-5 (escala sensible en la parte baja, donde están la mayoría de equipos)."""
    for nivel, limite in ((1, 10), (2, 25), (3, 45), (4, 70)):
        if puntaje < limite:
            return nivel
    return 5


def _banda(riesgo: float, umbrales: dict) -> str:
    if riesgo >= umbrales["CRITICO"]:
        return "CRITICO"
    if riesgo >= umbrales["ALTO"]:
        return "ALTO"
    if riesgo >= umbrales["MEDIO"]:
        return "MEDIO"
    return "BAJO"


def evaluar_factores(db: Session, t: Transformador) -> list[dict[str, Any]]:
    hoy = ahora()
    vida = parametros.obtener(db, "riesgo.vida_util_anios")
    f: list[dict[str, Any]] = []

    if t.anio_fabricacion:
        edad = a_local(hoy).year - t.anio_fabricacion
        f.append(dict(factor="edad", valor=edad, puntaje=min(100, edad / vida * 100),
                      explicacion=f"{edad} años de {vida} de vida útil de referencia"))
    else:
        f.append(dict(factor="edad", valor=None, puntaje=50, explicacion="Año de fabricación desconocido"))

    res = list(db.scalars(select(ResultadoCargabilidad).where(ResultadoCargabilidad.transformador_id == t.id)
                          .order_by(ResultadoCargabilidad.periodo.desc()).limit(12)))
    if res:
        feqa = sum(float(r.faa_equivalente or 0) for r in res) / len(res)
        s = max(0.0, min(100.0, (math.log10(max(feqa, 1e-3)) + 1) * 50))
        f.append(dict(factor="envejecimiento_termico", valor=round(feqa, 3), puntaje=s,
                      explicacion=f"Factor de envejecimiento equivalente promedio {feqa:.2f} en {len(res)} mes(es)"))
        horas = sum(r.horas_sobre_100 for r in res[:3])
        f.append(dict(factor="sobrecarga_reciente", valor=horas, puntaje=min(100, horas / 60 * 100),
                      explicacion=f"{horas} h sobre el 100 % en los últimos 90 días"))
    else:
        f.append(dict(factor="envejecimiento_termico", valor=None, puntaje=0, explicacion="Sin cálculo de cargabilidad"))
        f.append(dict(factor="sobrecarga_reciente", valor=None, puntaje=0, explicacion="Sin cálculo de cargabilidad"))

    hace5 = hoy - timedelta(days=5 * 365)
    retiros_dano = db.scalar(select(func.count()).select_from(EventoTransformador).where(
        EventoTransformador.transformador_id == t.id, EventoTransformador.tipo.in_(["RETIRO", "SINIESTRO"]),
        EventoTransformador.fecha >= hace5)) or 0
    pruebas_mal = db.scalar(select(func.count()).select_from(PruebaTaller).where(
        PruebaTaller.transformador_id == t.id, PruebaTaller.resultado != "APROBADO", PruebaTaller.fecha >= hace5)) or 0
    danos = db.scalar(select(func.count()).select_from(Incidente).where(
        Incidente.transformador_id == t.id, Incidente.tipo == "TRANSFORMADOR_DANADO", Incidente.creado_en >= hace5)) or 0
    n = retiros_dano + pruebas_mal + danos
    f.append(dict(factor="historial_fallas", valor=n, puntaje=min(100, n * 34),
                  explicacion=f"{retiros_dano} retiro(s)/siniestro(s), {pruebas_mal} prueba(s) de taller con "
                              f"observaciones y {danos} reporte(s) de daño en 5 años"))

    tg = db.scalar(select(Termografia).where(Termografia.transformador_id == t.id)
                   .order_by(Termografia.fecha.desc()).limit(1))
    if tg:
        s = {1: 15, 2: 40, 3: 70, 4: 100}[tg.clasificacion_neta]
        f.append(dict(factor="termografia", valor=tg.clasificacion_neta, puntaje=s,
                      explicacion=f"Última termografía {a_local(tg.fecha):%Y-%m-%d}: ΔT {float(tg.delta_t_c):.1f} °C, "
                                  f"clasificación NETA {tg.clasificacion_neta}"))
    else:
        f.append(dict(factor="termografia", valor=None, puntaje=0, explicacion="Sin termografía registrada"))

    dias = parametros.obtener(db, "inc.dias_recurrencia")
    rec = db.scalar(select(func.count()).select_from(Incidente).where(
        Incidente.transformador_id == t.id, Incidente.creado_en >= hoy - timedelta(days=max(90, dias)),
        Incidente.estado.notin_(["IMPROCEDENTE", "DUPLICADO"]))) or 0
    f.append(dict(factor="reclamos", valor=rec, puntaje=min(100, rec * 20),
                  explicacion=f"{rec} incidente(s) asociados en 90 días"))

    partes, puntajes = [], []
    if t.aceite_rigidez_kv is not None:
        rig = float(t.aceite_rigidez_kv)
        puntajes.append(0 if rig >= 30 else 40 if rig >= 26 else 70 if rig >= 22 else 100)
        partes.append(f"rigidez dieléctrica {rig:.0f} kV")
    cond = tdcg_condicion(t.aceite_dga)
    if cond:
        puntajes.append({1: 0, 2: 40, 3: 70, 4: 100}[cond])
        partes.append(f"gases disueltos condición {cond} (IEEE C57.104)")
    f.append(dict(factor="aceite", valor={"rigidez_kv": t.aceite_rigidez_kv and float(t.aceite_rigidez_kv),
                                         "condicion_dga": cond},
                  puntaje=max(puntajes) if puntajes else 30,
                  explicacion=", ".join(partes) if partes else "Sin análisis de aceite (se asume riesgo moderado)"))

    # Consecuencia
    n_cli, sens, tipos = 0, 0, set()
    if t.codigo_sig:
        for c in db.scalars(select(Cliente).join(ClienteTransformador, ClienteTransformador.cliente_id == Cliente.id)
                            .where(ClienteTransformador.transformador_codigo_sig == t.codigo_sig)):
            n_cli += 1
            if c.sensible:
                sens += 1
                tipos.add(c.tipo_sensible)
    f.append(dict(factor="clientes_afectados", valor=n_cli, puntaje=min(100, n_cli * 2),
                  explicacion=f"{n_cli} cliente(s) vinculados en el SIG"))
    s = 0 if sens == 0 else (100 if sens >= 2 or tipos & {"SALUD", "BOMBEO_AGUA"} else 70)
    f.append(dict(factor="clientes_sensibles", valor=sens, puntaje=s,
                  explicacion=f"{sens} cliente(s) sensible(s)" + (f": {', '.join(sorted(x for x in tipos if x))}" if tipos else "")))
    kva = float(t.potencia_kva)
    f.append(dict(factor="potencia", valor=kva, puntaje=min(100, kva / 75 * 100), explicacion=f"{kva:g} kVA nominales"))
    return f


def calcular(db: Session, periodo: str, zona_id: int | None = None) -> dict[str, Any]:
    pesos = parametros.obtener(db, "riesgo.pesos")
    umbrales = parametros.obtener(db, "riesgo.bandas")
    q = select(Transformador, PuntoInstalacion).outerjoin(
        PuntoInstalacion, PuntoInstalacion.id == Transformador.punto_instalacion_id).where(
        Transformador.estado == "INSTALADO")
    if zona_id:
        q = q.where(PuntoInstalacion.zona_id == zona_id)
    conteo: dict[str, int] = {}
    subidas = 0
    for t, p in db.execute(q):
        factores = evaluar_factores(db, t)

        def agregado(nombres, factores=factores):
            fs = [x for x in factores if x["factor"] in nombres]
            tot = sum(float(pesos.get(x["factor"], 0)) for x in fs) or 1
            for x in fs:
                x["peso"] = float(pesos.get(x["factor"], 0))
                x["aporte"] = x["puntaje"] * x["peso"] / tot
            return sum(x["aporte"] for x in fs)

        prob, cons = agregado(FACTORES_P), agregado(FACTORES_C)
        np_, nc = _nivel(prob), _nivel(cons)
        riesgo = np_ * nc
        banda = _banda(riesgo, umbrales)
        anterior = db.scalar(select(IndiceRiesgo.banda).where(IndiceRiesgo.transformador_id == t.id,
                                                              IndiceRiesgo.periodo < periodo)
                             .order_by(IndiceRiesgo.periodo.desc()).limit(1))
        idx = db.scalar(select(IndiceRiesgo).where(IndiceRiesgo.transformador_id == t.id,
                                                   IndiceRiesgo.periodo == periodo))
        if idx is None:
            idx = IndiceRiesgo(transformador_id=t.id, periodo=periodo)
            db.add(idx)
        else:
            for viejo in db.scalars(select(FactorRiesgo).where(FactorRiesgo.indice_id == idx.id)):
                db.delete(viejo)
        idx.zona_id, idx.alimentador_id = (p.zona_id, p.alimentador_id) if p else (None, None)
        idx.probabilidad, idx.consecuencia = round(prob, 2), round(cons, 2)
        idx.nivel_probabilidad, idx.nivel_consecuencia, idx.riesgo = np_, nc, riesgo
        idx.banda, idx.banda_anterior, idx.fecha_calculo = banda, anterior, ahora()
        top = sorted(factores, key=lambda x: -x["aporte"])[:3]
        idx.explicacion = "Principales factores: " + "; ".join(f"{x['factor'].replace('_', ' ')} ({x['explicacion']})"
                                                               for x in top)
        db.flush()
        for x in factores:
            db.add(FactorRiesgo(indice_id=idx.id, factor=x["factor"],
                                aporta_a="PROBABILIDAD" if x["factor"] in FACTORES_P else "CONSECUENCIA",
                                valor=x["valor"], puntaje=round(x["puntaje"], 2), peso=x["peso"],
                                aporte=round(x["aporte"], 2), explicacion=x["explicacion"]))
        conteo[banda] = conteo.get(banda, 0) + 1
        if anterior and ORDEN_BANDAS.index(banda) > ORDEN_BANDAS.index(anterior):
            subidas += 1
            notificar(db, usuarios_con_rol(db, "JEFE", idx.zona_id), f"Riesgo en aumento: {t.serie}",
                      f"El transformador {t.serie} pasó de riesgo {anterior} a {banda}. {idx.explicacion}",
                      f"/transformadores/{t.id}", "ADVERTENCIA")
    db.flush()
    return {"periodo": periodo, "bandas": conteo, "subidas_de_banda": subidas}


def historia_disponible(db: Session) -> dict[str, Any]:
    """Meses con resultados de cargabilidad e incidentes (condición para habilitar modelos de ML)."""
    meses = db.scalar(select(func.count(func.distinct(ResultadoCargabilidad.periodo)))) or 0
    return {"meses_historia": meses, "ml_habilitable": meses >= 12,
            "mensaje": "Se requieren al menos 12 meses de historia limpia para entrenar modelos de aprendizaje "
                       "automático; mientras tanto se usan reglas explicables." if meses < 12 else
                       "Hay historia suficiente para evaluar modelos de aprendizaje automático."}
