"""Módulo 2 — Cargabilidad.

Método: asignación de carga por curvas típicas (paso 1), calibrada con la medición de cabecera del
alimentador (paso 2), factor de utilización en kVA (paso 3) y evaluación térmica con la
temperatura ambiente real (paso 4, IEEE C57.91 / IEC 60076-7)."""
from __future__ import annotations

import math
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core import parametros
from app.core.utilidades import ErrorNegocio, tz_local
from app.db import ahora
from app.models import (
    Cliente,
    ClienteTransformador,
    ConsumoClienteMensual,
    CurvaTipo,
    Incidente,
    MedicionCabeceraHoraria,
    MedicionTransformadorHoraria,
    PuntoInstalacion,
    ResultadoCargabilidad,
    TemperaturaHoraria,
    Transformador,
)
from app.services import termico

TAMANOS = {1: [10, 15, 25, 37.5, 50, 75, 100, 167], 3: [30, 45, 50, 75, 100, 112.5, 125, 150, 200, 300, 500]}
CATEGORIAS = ("RESIDENCIAL", "COMERCIAL", "INDUSTRIAL", "ALUMBRADO")


def validar_periodo(periodo: str) -> tuple[int, int]:
    try:
        anio, mes = map(int, periodo.split("-"))
        date(anio, mes, 1)
        return anio, mes
    except (ValueError, TypeError) as e:
        raise ErrorNegocio("Periodo inválido; use AAAA-MM") from e


def horas_periodo(periodo: str) -> list[datetime]:
    anio, mes = validar_periodo(periodo)
    tz = tz_local()
    t = datetime(anio, mes, 1, tzinfo=tz)
    fin = datetime(anio + (mes == 12), mes % 12 + 1, 1, tzinfo=tz)
    res = []
    while t < fin:
        res.append(t.astimezone(timezone.utc))
        t += timedelta(hours=1)
    return res


def _temporada(db: Session, mes: int) -> str:
    return "LLUVIOSA" if mes in parametros.obtener(db, "carga.temporada_lluviosa_meses") else "SECA"


def formas_normalizadas(db: Session, horas: list[datetime]) -> dict[str, list[float]]:
    """c_t(h) / Σ_h' c_t(h') para cada categoría sobre todas las horas del periodo (paso 1)."""
    curvas: dict[tuple, list[float]] = defaultdict(lambda: [0.0] * 24)
    for c in db.scalars(select(CurvaTipo)):
        curvas[(c.categoria, c.temporada, c.tipo_dia)][c.hora] = float(c.valor)
    tz = tz_local()
    res = {}
    for cat in CATEGORIAS:
        crudo = []
        for h in horas:
            loc = h.astimezone(tz)
            td = "FIN_SEMANA" if loc.weekday() >= 5 else "LABORABLE"
            cv = curvas.get((cat, _temporada(db, loc.month), td)) or curvas.get((cat, _temporada(db, loc.month), "LABORABLE"))
            crudo.append(cv[loc.hour] if cv else 1.0)
        s = sum(crudo) or 1.0
        res[cat] = [v / s for v in crudo]
    return res


def _siguiente_tamano(fases: int, kva_necesario: float) -> float | None:
    for t in TAMANOS[3 if fases == 3 else 1]:
        if t >= kva_necesario:
            return t
    return None


def calcular(db: Session, periodo: str, alimentador_ids: list[int] | None = None) -> dict[str, Any]:
    horas = horas_periodo(periodo)
    n_h = len(horas)
    idx = {h: i for i, h in enumerate(horas)}
    formas = formas_normalizadas(db, horas)
    bandas = parametros.obtener(db, "carga.bandas")
    perd_pct = float(parametros.obtener(db, "carga.perdidas_tecnicas_pct")) / 100
    k_umbral = float(parametros.obtener(db, "carga.k_alto_umbral"))
    reclamos_min = int(parametros.obtener(db, "carga.reclamos_bajo_voltaje"))
    p_term = parametros.obtener(db, "carga.termico")
    estacion = parametros.obtener(db, "carga.estacion_temperatura")

    q = (select(Transformador, PuntoInstalacion).join(PuntoInstalacion,
                                                      PuntoInstalacion.id == Transformador.punto_instalacion_id)
         .where(Transformador.estado == "INSTALADO", PuntoInstalacion.alimentador_id.is_not(None)))
    if alimentador_ids:
        q = q.where(PuntoInstalacion.alimentador_id.in_(alimentador_ids))
    filas = list(db.execute(q))
    if not filas:
        raise ErrorNegocio("No hay transformadores instalados para calcular")

    # Energía facturada por transformador y categoría (vínculo cliente-transformador del SIG)
    energia: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    n_clientes: dict[str, int] = defaultdict(int)
    for cod, cat, kwh in db.execute(
        select(ClienteTransformador.transformador_codigo_sig, Cliente.categoria, ConsumoClienteMensual.energia_kwh)
        .join(Cliente, Cliente.id == ClienteTransformador.cliente_id)
        .join(ConsumoClienteMensual, and_(ConsumoClienteMensual.cliente_id == Cliente.id,
                                          ConsumoClienteMensual.periodo == periodo))
    ):
        energia[cod][cat if cat in CATEGORIAS else "RESIDENCIAL"] += float(kwh)
        n_clientes[cod] += 1
    if not energia:
        raise ErrorNegocio(f"No hay consumos comerciales cargados para {periodo}")

    # Temperatura ambiente horaria
    temp = [None] * n_h
    for r in db.scalars(select(TemperaturaHoraria).where(TemperaturaHoraria.estacion == estacion,
                                                          TemperaturaHoraria.fecha_hora.between(horas[0], horas[-1]))):
        i = idx.get(r.fecha_hora)
        if i is not None:
            temp[i] = float(r.temp_c)
    disponibles = [t for t in temp if t is not None]
    t_def = statistics.mean(disponibles) if disponibles else 30.0
    temp = [t if t is not None else t_def for t in temp]

    # Reclamos de bajo voltaje (90 días) por transformador
    reclamos = dict(db.execute(
        select(Incidente.transformador_id, func.count()).where(
            Incidente.tipo == "BAJO_VOLTAJE", Incidente.creado_en >= ahora() - timedelta(days=90),
            Incidente.transformador_id.is_not(None)).group_by(Incidente.transformador_id)).all())

    por_alim: dict[int, list] = defaultdict(list)
    for t, p in filas:
        por_alim[p.alimentador_id].append((t, p))

    resultados: list[ResultadoCargabilidad] = []
    for alim_id, lista in por_alim.items():
        # Mediciones reales (registrador, totalizador o AMI)
        medidos: dict[int, list] = {}
        ids_med = [t.id for t, _ in lista if t.tiene_medicion]
        if ids_med:
            ser: dict[int, list] = defaultdict(lambda: [None] * n_h)
            for m in db.scalars(select(MedicionTransformadorHoraria).where(
                    MedicionTransformadorHoraria.transformador_id.in_(ids_med),
                    MedicionTransformadorHoraria.fecha_hora.between(horas[0], horas[-1]))):
                i = idx.get(m.fecha_hora)
                if i is not None:
                    ser[m.transformador_id][i] = (float(m.p_kw), float(m.q_kvar))
            for tid, s in ser.items():
                if sum(1 for v in s if v) >= 0.9 * n_h:
                    medidos[tid] = s
        # Paso 1: demanda horaria estimada por transformador
        est: dict[int, list[float]] = {}
        for t, _ in lista:
            if t.id in medidos:
                continue
            e = energia.get(t.codigo_sig or "", {})
            est[t.id] = [sum(e.get(c, 0.0) * formas[c][i] for c in CATEGORIAS) for i in range(n_h)]
        # Paso 2: calibración con cabecera
        cab = [None] * n_h
        for m in db.scalars(select(MedicionCabeceraHoraria).where(
                MedicionCabeceraHoraria.alimentador_id == alim_id,
                MedicionCabeceraHoraria.fecha_hora.between(horas[0], horas[-1]))):
            i = idx.get(m.fecha_hora)
            if i is not None:
                cab[i] = (float(m.p_kw), float(m.q_kvar))
        cobertura = sum(1 for c in cab if c) / n_h
        k = [1.0] * n_h
        fp = [0.92] * n_h
        for i in range(n_h):
            if cab[i] is None:
                continue
            p_cab, q_cab = cab[i]
            if p_cab <= 0:
                continue
            fp[i] = p_cab / math.hypot(p_cab, q_cab)
            p_med = sum(s[i][0] for s in medidos.values() if s[i])
            suma_est = sum(v[i] for v in est.values())
            if suma_est > 0:
                k[i] = max(0.0, (p_cab - perd_pct * p_cab - p_med) / suma_est)
        k_medio = statistics.mean(k) if cobertura > 0 else None
        # Energía por cliente para detectar posibles focos de hurto
        epc = {t.id: sum(energia.get(t.codigo_sig or "", {}).values()) / max(n_clientes.get(t.codigo_sig or "", 0), 1)
               for t, _ in lista}
        cuartil = statistics.quantiles(list(epc.values()), n=4)[0] if len(epc) >= 4 else 0

        for t, p in lista:
            sn = float(t.potencia_kva)
            if t.id in medidos:
                s_kva = [math.hypot(*v) if v else 0.0 for v in medidos[t.id]]
                confianza = "MEDIDO"
            else:
                s_kva = [k[i] * est[t.id][i] / fp[i] for i in range(n_h)]
                confianza = "CALIBRADO" if cobertura >= 0.8 else "ESTIMADO"
            fu = [s / sn for s in s_kva]
            fu_max = max(fu)
            fu_medio = statistics.mean(fu)
            sobre = sum(1 for v in fu if v > 1.0)
            # Paso 4: evaluación térmica
            pt = termico.ParamTermicos.desde(p_term, t.perdidas_vacio_w and float(t.perdidas_vacio_w),
                                             t.perdidas_carga_w and float(t.perdidas_carga_w))
            rt = termico.evaluar(fu, temp, pt)
            # Banda
            if fu_max > bandas["sobrecarga"]:
                banda = "SOBRECARGADO"
            elif fu_max >= bandas["alto"]:
                banda = "ALTO"
            elif fu_max >= bandas["subutilizado"]:
                banda = "NORMAL"
            else:
                banda = "SUBUTILIZADO"
            confirmada = banda == "SOBRECARGADO" and rt.feqa > 1.0
            motivos = []
            if confianza != "MEDIDO" and k_medio and k_medio > k_umbral and epc[t.id] <= cuartil:
                motivos.append(f"k medio del alimentador {k_medio:.2f} (energía no facturada) y consumo por "
                               "cliente en el cuartil más bajo")
            if reclamos.get(t.id, 0) >= reclamos_min:
                motivos.append(f"{reclamos[t.id]} reclamos de bajo voltaje en 90 días")
            # Curvas diarias
            dias: dict[date, list[float]] = defaultdict(lambda: [0.0] * 24)
            tz = tz_local()
            for i, h in enumerate(horas):
                loc = h.astimezone(tz)
                dias[loc.date()][loc.hour] = s_kva[i]
            dia_max = max(dias.values(), key=max)
            tipico = [statistics.mean(d[hh] for d in dias.values()) for hh in range(24)]
            r = db.scalar(select(ResultadoCargabilidad).where(ResultadoCargabilidad.transformador_id == t.id,
                                                               ResultadoCargabilidad.periodo == periodo))
            if r is None:
                r = ResultadoCargabilidad(transformador_id=t.id, periodo=periodo)
                db.add(r)
            r.alimentador_id, r.zona_id, r.potencia_kva = p.alimentador_id, p.zona_id, sn
            r.num_clientes = n_clientes.get(t.codigo_sig or "", 0)
            r.energia_facturada_kwh = round(sum(energia.get(t.codigo_sig or "", {}).values()), 2)
            r.fu_max, r.fu_medio, r.horas_sobre_100 = round(fu_max, 4), round(fu_medio, 4), sobre
            r.k_medio = round(k_medio, 4) if k_medio is not None and confianza != "MEDIDO" else None
            r.punto_caliente_max_c = round(rt.punto_caliente_max_c, 2)
            r.faa_equivalente = round(rt.feqa, 4)
            r.perdida_vida_horas = round(rt.perdida_vida_horas, 3)
            r.perdida_vida_pct = round(rt.perdida_vida_pct, 5)
            r.confianza, r.banda, r.sobrecarga_confirmada = confianza, banda, confirmada
            r.requiere_medicion_campo = bool(motivos)
            r.motivo_medicion = "; ".join(motivos) or None
            r.curva_dia_max = [round(v, 2) for v in dia_max]
            r.curva_dia_tipico = [round(v, 2) for v in tipico]
            r.sugerencia = None
            r.calculado_en = ahora()
            r._s_max = max(s_kva)  # type: ignore[attr-defined]
            r._fases = t.fases  # type: ignore[attr-defined]
            r._serie = t.serie  # type: ignore[attr-defined]
            resultados.append(r)

    _sugerencias(resultados, bandas)
    db.flush()
    conteo = defaultdict(int)
    for r in resultados:
        conteo[r.banda] += 1
    return {"periodo": periodo, "transformadores": len(resultados), "bandas": dict(conteo),
            "requieren_medicion": sum(1 for r in resultados if r.requiere_medicion_campo)}


def _sugerencias(resultados: list[ResultadoCargabilidad], bandas: dict) -> None:
    """Rotar con uno subcargado del mismo alimentador, repotenciar o dividir circuito."""
    usados: set[int] = set()
    por_alim: dict[int, list] = defaultdict(list)
    for r in resultados:
        por_alim[r.alimentador_id].append(r)
    for lista in por_alim.values():
        for r in sorted(lista, key=lambda x: -float(x.fu_max)):
            if r.banda not in ("SOBRECARGADO",) and not (r.banda == "ALTO" and float(r.faa_equivalente or 0) > 1):
                continue
            necesario = r._s_max / bandas["alto"]
            cand = None
            for c in lista:
                if (c.banda == "SUBUTILIZADO" and c.transformador_id not in usados and c._fases == r._fases
                        and float(c.potencia_kva) >= necesario and c._s_max <= float(r.potencia_kva) * bandas["alto"]):
                    if cand is None or float(c.potencia_kva) < float(cand.potencia_kva):
                        cand = c
            if cand:
                usados.add(cand.transformador_id)
                r.sugerencia = (f"Rotar con el transformador {cand._serie} ({float(cand.potencia_kva):g} kVA, "
                                f"FU máx {float(cand.fu_max) * 100:.0f} %) del mismo alimentador.")
                cand.sugerencia = f"Candidato para rotar con {r._serie} (sobrecargado)."
                continue
            nuevo = _siguiente_tamano(r._fases, necesario)
            if nuevo and nuevo > float(r.potencia_kva):
                r.sugerencia = (f"Repotenciar a {nuevo:g} kVA (demanda máxima estimada {r._s_max:.1f} kVA).")
            else:
                r.sugerencia = (f"Dividir el circuito secundario: la demanda máxima ({r._s_max:.1f} kVA) supera "
                                "el mayor tamaño normalizado.")
        for r in lista:
            if r.banda == "SUBUTILIZADO" and not r.sugerencia:
                r.sugerencia = "Subutilizado: candidato para rotación con un transformador sobrecargado."
