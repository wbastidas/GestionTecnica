"""Módulo 5 — Horas extras técnicas sustentadas con evidencia automática.

Recargos (Código del Trabajo, art. 55 — solo informativo para nómina; Talento Humano valida el
régimen aplicable a cada grupo): suplementarias 50 %, entre las 24:00 y las 06:00 100 %;
extraordinarias en sábados, domingos y feriados 100 %. Máximo 4 h diarias y 12 semanales."""
from __future__ import annotations

import io
from collections import Counter
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core import auditoria, parametros
from app.core.utilidades import (
    ErrorNegocio,
    a_local,
    distancia_m,
    no_encontrado,
    notificar,
    prohibido,
    solapamiento,
    tz_local,
    union_intervalos,
    usuarios_con_rol,
)
from app.db import ahora
from app.models import (
    OT,
    Aprobacion,
    CatalogoActividad,
    Cuadrilla,
    EventoAdms,
    EvidenciaHE,
    Feriado,
    Incidente,
    InspeccionSeguridad,
    Persona,
    ReporteActividad,
    ReporteConfirmacion,
    ReporteDiario,
    SolicitudHE,
    Termografia,
    Usuario,
    Zona,
)
from app.security.deps import Contexto
from app.services import ingesta

ESTADOS = ["GENERADA", "CONFIRMADA", "APROBADA_JEFE", "APROBADA", "EXPORTADA", "RECHAZADA"]


def _es_feriado(db: Session, d: date) -> bool:
    return d.weekday() >= 5 or db.get(Feriado, d) is not None


def recargos(db: Session, inicio: datetime, fin: datetime) -> tuple[float, float]:
    """Horas con recargo del 50 % y del 100 % (paso de 15 minutos)."""
    r50 = r100 = 0.0
    t = inicio
    paso = timedelta(minutes=15)
    while t < fin:
        fin_paso = min(t + paso, fin)
        h = (fin_paso - t).total_seconds() / 3600
        loc = a_local(t)
        if _es_feriado(db, loc.date()) or loc.hour < 6:
            r100 += h
        else:
            r50 += h
        t = fin_paso
    return round(r50, 2), round(r100, 2)


def _evidencias(db: Session, p: Persona, inicio: datetime, fin: datetime) -> tuple[list[dict], dict]:
    ev: list[dict] = []
    extra: dict[str, Any] = {"km": 0.0, "ultima_parada": None, "paradas_en_base": []}
    margen = timedelta(hours=1)
    usuario = db.scalar(select(Usuario).where(Usuario.persona_id == p.id))
    ots: list[OT] = []
    if p.cuadrilla_id:
        ots = list(db.scalars(select(OT).where(
            OT.cuadrilla_id == p.cuadrilla_id, OT.fecha_inicio.is_not(None),
            OT.fecha_inicio < fin, or_(OT.fecha_fin.is_(None), OT.fecha_fin > inicio))))
        for o in ots:
            ev.append(dict(tipo="OT", ref_id=o.id_origen, inicio=o.fecha_inicio, fin=o.fecha_fin or fin,
                           descripcion=f"OT {o.id_origen} ({o.tipo.replace('_', ' ').lower()}): {o.descripcion or ''}",
                           lat=o.lat, lon=o.lon, verificada=o.estado == "CERRADA",
                           detalle={"tipo": o.tipo, "area": o.area, "estado": o.estado}))
        # Reporte diario (módulo 4)
        for a, r in db.execute(
            select(ReporteActividad, ReporteDiario).join(ReporteDiario, ReporteDiario.id == ReporteActividad.reporte_id)
            .join(ReporteConfirmacion, ReporteConfirmacion.reporte_id == ReporteDiario.id)
            .where(ReporteConfirmacion.persona_id == p.id, ReporteActividad.hora_inicio < fin,
                   ReporteActividad.hora_fin > inicio, ReporteDiario.estado.in_(["ENVIADO", "REVISADO", "APROBADO"]))
        ):
            act = db.get(CatalogoActividad, a.actividad_id)
            ev.append(dict(tipo="REPORTE", ref_id=r.hoja_numero, inicio=a.hora_inicio, fin=a.hora_fin,
                           descripcion=f"Hoja {r.hoja_numero}: {act.descripcion}", lat=a.lat, lon=a.lon,
                           verificada=r.estado == "APROBADO",
                           detalle={"actividad": act.codigo, "evento_transformador": act.evento_transformador}))
        # Recorrido Hunter del vehículo de la cuadrilla
        cuad = db.get(Cuadrilla, p.cuadrilla_id)
        if cuad and cuad.vehiculo_placa:
            puntos = ingesta.recorrido(db, cuad.vehiculo_placa, inicio - margen, fin + margen)
            en_ventana = [x for x in puntos if inicio <= x.fecha_hora <= fin]
            extra["km"] = round(ingesta.km_recorridos(en_ventana), 1)
            zona = db.get(Zona, cuad.zona_id)
            radio = float(parametros.obtener(db, "he.radio_parada_m"))
            radio_base = float(parametros.obtener(db, "he.radio_base_m"))
            for par in ingesta.paradas(puntos, int(parametros.obtener(db, "he.parada_min"))):
                if par["fin"] < inicio or par["inicio"] > fin:
                    continue
                en_base = zona and zona.base_lat is not None and distancia_m(
                    par["lat"], par["lon"], zona.base_lat, zona.base_lon) <= radio_base
                ot_cerca = next((o for o in ots if o.lat is not None and distancia_m(
                    par["lat"], par["lon"], o.lat, o.lon) <= radio and solapamiento(
                    par["inicio"], par["fin"], o.fecha_inicio, o.fecha_fin or fin) > 0), None)
                if en_base:
                    extra["paradas_en_base"].append(par)
                else:
                    extra["ultima_parada"] = par["fin"]
                ev.append(dict(tipo="GPS", ref_id=cuad.vehiculo_placa, inicio=par["inicio"], fin=par["fin"],
                               descripcion=("Vehículo detenido en base" if en_base else
                                            f"Parada del vehículo {cuad.vehiculo_placa}" +
                                            (f" en el sitio de la OT {ot_cerca.id_origen}" if ot_cerca else "")),
                               lat=par["lat"], lon=par["lon"], verificada=bool(ot_cerca),
                               detalle={"en_base": bool(en_base), "ot": ot_cerca.id_origen if ot_cerca else None}))
        # Incidentes atendidos por la cuadrilla
        for i in db.scalars(select(Incidente).where(Incidente.cuadrilla_id == p.cuadrilla_id,
                                                    Incidente.en_sitio_en.is_not(None),
                                                    Incidente.en_sitio_en < fin,
                                                    or_(Incidente.resuelto_en.is_(None), Incidente.resuelto_en > inicio))):
            ev.append(dict(tipo="INCIDENTE", ref_id=i.codigo, inicio=i.en_camino_en or i.en_sitio_en,
                           fin=i.resuelto_en or fin, descripcion=f"Incidente {i.codigo}: {i.tipo.replace('_', ' ').lower()}",
                           lat=i.lat, lon=i.lon, verificada=i.resuelto_en is not None, detalle={"tipo": i.tipo}))
    # Centro de Control: incidentes y maniobras del ADMS atendidos por el operador
    if usuario:
        for e in db.scalars(select(EventoAdms).where(EventoAdms.operador_username == usuario.username,
                                                     EventoAdms.inicio < fin,
                                                     or_(EventoAdms.fin.is_(None), EventoAdms.fin > inicio))):
            ev.append(dict(tipo="ADMS", ref_id=e.id_origen, inicio=e.inicio, fin=e.fin or fin,
                           descripcion=f"{e.tipo.capitalize()} ADMS: {e.descripcion or ''}", lat=None, lon=None,
                           verificada=True, detalle={"acciones": len(e.acciones or [])}))
    # Termografía
    for tg in db.scalars(select(Termografia).where(Termografia.responsable_persona_id == p.id,
                                                   Termografia.fecha.between(inicio - margen, fin))):
        ev.append(dict(tipo="TERMOGRAFIA", ref_id=str(tg.id), inicio=tg.fecha - timedelta(minutes=20),
                       fin=tg.fecha + timedelta(minutes=20), descripcion=f"Termografía (ΔT {float(tg.delta_t_c):.1f} °C)",
                       lat=tg.lat, lon=tg.lon, verificada=tg.informe_archivo_id is not None, detalle={}))
    # Seguridad industrial
    for s in db.scalars(select(InspeccionSeguridad).where(InspeccionSeguridad.responsable_persona_id == p.id,
                                                          InspeccionSeguridad.fecha_inicio < fin,
                                                          or_(InspeccionSeguridad.fecha_fin.is_(None),
                                                              InspeccionSeguridad.fecha_fin > inicio))):
        ev.append(dict(tipo="SEGURIDAD", ref_id=str(s.id), inicio=s.fecha_inicio, fin=s.fecha_fin or fin,
                       descripcion=f"{s.tipo.capitalize()} de seguridad", lat=s.lat, lon=s.lon,
                       verificada=bool(s.firma_archivo_id and (s.ot_id or s.incidente_id)), detalle={}))
    return ev, extra


def _alertas(db: Session, sol: SolicitudHE, ev: list[dict], extra: dict, p: Persona) -> list[dict]:
    al = []
    minimo = float(parametros.obtener(db, "he.porcentaje_minimo"))
    if not ev:
        al.append({"codigo": "SIN_EVIDENCIA", "severidad": "ALTA", "mensaje": "No hay evidencia en el horario solicitado"})
    elif float(sol.porcentaje_respaldo) < minimo:
        al.append({"codigo": "BAJO_RESPALDO", "severidad": "ALTA",
                   "mensaje": f"Solo {float(sol.porcentaje_respaldo):.0f} % de las horas está respaldado (mínimo {minimo:g} %)"})
    otras = list(db.scalars(select(SolicitudHE).where(
        SolicitudHE.persona_id == p.id, SolicitudHE.id != (sol.id or 0), SolicitudHE.estado != "RECHAZADA",
        SolicitudHE.inicio < sol.fin, SolicitudHE.fin > sol.inicio)))
    if otras:
        al.append({"codigo": "SOLAPADA", "severidad": "ALTA",
                   "mensaje": f"Se solapa con {len(otras)} solicitud(es): " + ", ".join(f"#{o.id}" for o in otras)})
    lim_km = float(parametros.obtener(db, "he.distancia_incoherente_km")) * 1000
    geo = [e for e in ev if e.get("lat") is not None and e["tipo"] in ("GPS", "REPORTE", "TERMOGRAFIA", "SEGURIDAD")]
    for i, a in enumerate(geo):
        for b in geo[i + 1:]:
            if solapamiento(a["inicio"], a["fin"] or sol.fin, b["inicio"], b["fin"] or sol.fin) > 0.05:
                d = distancia_m(a["lat"], a["lon"], b["lat"], b["lon"])
                if d > lim_km:
                    al.append({"codigo": "DOS_LUGARES", "severidad": "ALTA",
                               "mensaje": f"Evidencias simultáneas a {d / 1000:.1f} km: {a['descripcion']} / {b['descripcion']}"})
                    break
    for par in extra["paradas_en_base"]:
        for e in ev:
            if e["tipo"] == "OT" and e["detalle"].get("area") != "CONTROL" and solapamiento(
                    par["inicio"], par["fin"], e["inicio"], e["fin"]) >= 0.25:
                al.append({"codigo": "VEHICULO_EN_BASE", "severidad": "ALTA",
                           "mensaje": f"El vehículo estuvo en base de {a_local(par['inicio']):%H:%M} a "
                                      f"{a_local(par['fin']):%H:%M} mientras la {e['descripcion'].split(':')[0]} "
                                      "indica trabajo en campo"})
                break
    # Límites legales (art. 55): 4 h diarias y 12 semanales de horas suplementarias
    dia = float(sol.horas_solicitadas) + sum(float(o.horas_solicitadas) for o in db.scalars(select(SolicitudHE).where(
        SolicitudHE.persona_id == p.id, SolicitudHE.fecha == sol.fecha, SolicitudHE.id != (sol.id or 0),
        SolicitudHE.estado != "RECHAZADA")))
    lunes = sol.fecha - timedelta(days=sol.fecha.weekday())
    semana = float(sol.horas_solicitadas) + sum(float(o.horas_solicitadas) for o in db.scalars(select(SolicitudHE).where(
        SolicitudHE.persona_id == p.id, SolicitudHE.fecha.between(lunes, lunes + timedelta(days=6)),
        SolicitudHE.id != (sol.id or 0), SolicitudHE.estado != "RECHAZADA")))
    max_dia, max_sem = float(parametros.obtener(db, "he.max_dia")), float(parametros.obtener(db, "he.max_semana"))
    if not _es_feriado(db, sol.fecha) and dia > max_dia:
        al.append({"codigo": "LIMITE_DIA", "severidad": "ALTA",
                   "mensaje": f"{dia:g} h suplementarias en el día superan el máximo legal de {max_dia:g} h"})
    if semana > max_sem:
        al.append({"codigo": "LIMITE_SEMANA", "severidad": "ALTA",
                   "mensaje": f"{semana:g} h en la semana superan el máximo legal de {max_sem:g} h"})
    if p.regimen_laboral != "CODIGO_TRABAJO":
        al.append({"codigo": "REGIMEN", "severidad": "MEDIA",
                   "mensaje": f"Régimen {p.regimen_laboral}: Talento Humano debe validar la regla aplicable"})
    return al


def _resumen(ev: list[dict], extra: dict, sol: SolicitudHE) -> str:
    ots = Counter(e["detalle"]["tipo"] for e in ev if e["tipo"] == "OT")
    partes = [f"{n} OT de {t.replace('_', ' ').lower()}" for t, n in ots.most_common()]
    cambios = sum(1 for e in ev if e["tipo"] == "REPORTE" and e["detalle"].get("evento_transformador"))
    if cambios:
        partes.append(f"{cambios} {'cambio' if cambios == 1 else 'cambios'} de transformador")
    for tipo, txt in (("ADMS", "evento(s) ADMS atendidos"), ("INCIDENTE", "incidente(s) atendidos"),
                      ("TERMOGRAFIA", "termografía(s)"), ("SEGURIDAD", "actividad(es) de seguridad")):
        n = sum(1 for e in ev if e["tipo"] == tipo)
        if n:
            partes.append(f"{n} {txt}")
    if extra["km"]:
        partes.append(f"{extra['km']:g} km recorridos")
    if extra["ultima_parada"]:
        partes.append(f"última parada a las {a_local(extra['ultima_parada']):%H:%M}")
    texto = ", ".join(partes) if partes else "Sin evidencia registrada"
    return f"{texto}. {float(sol.porcentaje_respaldo):.0f} % de las horas respaldadas."


def generar(db: Session, ctx: Contexto | None, persona_id: int, inicio: datetime, fin: datetime,
            motivo: str | None = None, generada_por: int | None = None) -> SolicitudHE:
    p = db.get(Persona, persona_id)
    if p is None:
        raise no_encontrado("Persona")
    if ctx is not None:
        propio = ctx.usuario.persona_id == p.id
        if not (propio and ctx.tiene("he.solicitar")) and not ctx.tiene("he.aprobar_jefe"):
            raise prohibido("Solo puede generar sus propias horas extras")
        if not propio:
            ctx.exige_ambito(zona_id=p.zona_id)
    if fin <= inicio:
        raise ErrorNegocio("La hora de fin debe ser posterior a la de inicio")
    if (fin - inicio) > timedelta(hours=16):
        raise ErrorNegocio("Una solicitud no puede superar 16 horas")
    if fin > ahora() + timedelta(minutes=5):
        raise ErrorNegocio("No se pueden solicitar horas futuras")
    horas = round((fin - inicio).total_seconds() / 3600, 2)
    sol = SolicitudHE(persona_id=p.id, fecha=a_local(inicio).date(), inicio=inicio, fin=fin, horas_solicitadas=horas,
                      motivo=motivo, zona_id=p.zona_id,
                      generada_por=generada_por or (ctx.usuario.id if ctx else None))
    _evaluar(db, sol, p)
    db.add(sol)
    db.flush()
    auditoria.registrar(db, "HE_GENERAR", usuario=ctx.usuario if ctx else None, entidad="solicitud_he",
                        entidad_id=sol.id, detalle={"horas": horas, "respaldo": float(sol.porcentaje_respaldo)})
    return sol


def _evaluar(db: Session, sol: SolicitudHE, p: Persona) -> None:
    ev, extra = _evidencias(db, p, sol.inicio, sol.fin)
    intervalos = [(max(e["inicio"], sol.inicio), min(e["fin"] or sol.fin, sol.fin)) for e in ev
                  if e["inicio"] and not (e["tipo"] == "GPS" and e["detalle"].get("en_base"))]
    intervalos = [(a, b) for a, b in intervalos if b > a]
    cubiertas = sum((b - a).total_seconds() for a, b in union_intervalos(intervalos)) / 3600
    sol.horas_respaldadas = round(cubiertas, 2)
    sol.porcentaje_respaldo = round(100 * cubiertas / float(sol.horas_solicitadas), 1) if sol.horas_solicitadas else 0
    sol.horas_recargo_50, sol.horas_recargo_100 = recargos(db, sol.inicio, sol.fin)
    sol.requiere_director = float(sol.horas_solicitadas) > float(parametros.obtener(db, "he.umbral_director_horas"))
    sol.evidencias = [EvidenciaHE(tipo=e["tipo"], ref_id=e["ref_id"], inicio=e["inicio"], fin=e["fin"],
                                  descripcion=e["descripcion"][:2000], lat=e["lat"], lon=e["lon"],
                                  verificada=e["verificada"], detalle=e["detalle"]) for e in ev]
    sol.alertas = _alertas(db, sol, ev, extra, p)
    sol.resumen = _resumen(ev, extra, sol)


def reevaluar(db: Session, ctx: Contexto, solicitud_id: int) -> SolicitudHE:
    sol = obtener(db, ctx, solicitud_id)
    if sol.estado not in ("GENERADA", "CONFIRMADA"):
        raise ErrorNegocio("Solo se reevalúan solicitudes no aprobadas")
    _evaluar(db, sol, db.get(Persona, sol.persona_id))
    return sol


def obtener(db: Session, ctx: Contexto, solicitud_id: int) -> SolicitudHE:
    sol = db.get(SolicitudHE, solicitud_id)
    if sol is None:
        raise no_encontrado("Solicitud de horas extras")
    if ctx.usuario.persona_id != sol.persona_id:
        ctx.exige("he.ver") if not ctx.tiene("he.aprobar_jefe") else None
        ctx.exige_ambito(zona_id=sol.zona_id)
    return sol


def confirmar(db: Session, ctx: Contexto, solicitud_id: int, motivo: str | None) -> SolicitudHE:
    sol = obtener(db, ctx, solicitud_id)
    if ctx.usuario.persona_id != sol.persona_id:
        raise prohibido("Solo el trabajador confirma su solicitud")
    if sol.estado != "GENERADA":
        raise ErrorNegocio(f"La solicitud está {sol.estado}")
    sol.estado, sol.confirmada_en = "CONFIRMADA", ahora()
    if motivo:
        sol.motivo = motivo
    auditoria.registrar(db, "HE_CONFIRMAR", usuario=ctx.usuario, entidad="solicitud_he", entidad_id=sol.id, ip=ctx.ip)
    p = db.get(Persona, sol.persona_id)
    u = db.scalar(select(Usuario).where(Usuario.persona_id == p.id))
    jefes = [u.jefe_id] if u and u.jefe_id else usuarios_con_rol(db, "JEFE", sol.zona_id)
    notificar(db, jefes, "Horas extras por aprobar", f"{p.nombres}: {float(sol.horas_solicitadas):g} h. {sol.resumen}",
              f"/horas-extras/{sol.id}")
    return sol


def decidir(db: Session, ctx: Contexto, solicitud_id: int, decision: str, comentario: str | None) -> SolicitudHE:
    sol = obtener(db, ctx, solicitud_id)
    if ctx.usuario.persona_id == sol.persona_id or sol.generada_por == ctx.usuario.id:
        raise prohibido("Segregación de funciones: no puede aprobar horas extras propias o que usted generó")
    if decision not in ("APROBADO", "RECHAZADO"):
        raise ErrorNegocio("Decisión inválida")
    if sol.estado == "CONFIRMADA":
        ctx.exige("he.aprobar_jefe")
        ctx.exige_ambito(zona_id=sol.zona_id)
        nivel = "JEFE"
        if decision == "APROBADO":
            altas = [a for a in (sol.alertas or []) if a["severidad"] == "ALTA"]
            if altas and not comentario:
                raise ErrorNegocio("La solicitud tiene alertas; justifique la aprobación en el comentario")
            sol.estado = "APROBADA_JEFE" if sol.requiere_director else "APROBADA"
    elif sol.estado == "APROBADA_JEFE":
        ctx.exige("he.aprobar_director")
        nivel = "DIRECTOR"
        if db.scalar(select(Aprobacion.id).where(Aprobacion.entidad == "solicitud_he",
                                                 Aprobacion.entidad_id == sol.id,
                                                 Aprobacion.usuario_id == ctx.usuario.id)):
            raise prohibido("Las aprobaciones de jefe y director deben ser de personas distintas")
        if decision == "APROBADO":
            sol.estado = "APROBADA"
    else:
        raise ErrorNegocio(f"La solicitud está {sol.estado} y no admite aprobación")
    if decision == "RECHAZADO":
        if not comentario:
            raise ErrorNegocio("El rechazo requiere un comentario")
        sol.estado = "RECHAZADA"
    db.add(Aprobacion(entidad="solicitud_he", entidad_id=sol.id, nivel=nivel, decision=decision,
                      comentario=comentario, usuario_id=ctx.usuario.id))
    auditoria.registrar(db, f"HE_{nivel}_{decision}", usuario=ctx.usuario, entidad="solicitud_he", entidad_id=sol.id,
                        ip=ctx.ip)
    if sol.estado == "APROBADA_JEFE":
        notificar(db, usuarios_con_rol(db, "DIRECTOR"), "Horas extras sobre umbral por aprobar",
                  sol.resumen or "", f"/horas-extras/{sol.id}")
    return sol


def exportar(db: Session, ctx: Contexto, ids: list[int] | None = None) -> tuple[bytes, int]:
    """Exporta a Talento Humano las solicitudes aprobadas (XLSX) y las marca como exportadas."""
    ctx.exige("he.exportar")
    from openpyxl import Workbook

    q = select(SolicitudHE).where(SolicitudHE.estado == "APROBADA")
    if ids:
        q = q.where(SolicitudHE.id.in_(ids))
    sols = list(db.scalars(q.order_by(SolicitudHE.fecha)))
    wb = Workbook()
    ws = wb.active
    ws.title = "Horas extras aprobadas"
    ws.append(["Solicitud", "Cédula", "Nombres", "Cargo", "Régimen", "Fecha", "Inicio", "Fin", "Horas",
               "Horas recargo 50 %", "Horas recargo 100 %", "% respaldo", "Resumen", "Aprobaciones"])
    for s in sols:
        p = db.get(Persona, s.persona_id)
        aps = "; ".join(f"{a.nivel} {db.get(Usuario, a.usuario_id).username} {a_local(a.fecha):%d/%m/%Y}"
                        for a in db.scalars(select(Aprobacion).where(Aprobacion.entidad == "solicitud_he",
                                                                     Aprobacion.entidad_id == s.id)))
        ws.append([s.id, p.cedula, p.nombres, p.cargo, p.regimen_laboral, s.fecha.isoformat(),
                   f"{a_local(s.inicio):%H:%M}", f"{a_local(s.fin):%H:%M}", float(s.horas_solicitadas),
                   float(s.horas_recargo_50), float(s.horas_recargo_100), float(s.porcentaje_respaldo), s.resumen, aps])
        s.estado, s.exportada_en = "EXPORTADA", ahora()
    buf = io.BytesIO()
    wb.save(buf)
    auditoria.registrar(db, "HE_EXPORTAR", usuario=ctx.usuario, entidad="solicitud_he",
                        detalle={"ids": [s.id for s in sols]}, ip=ctx.ip)
    return buf.getvalue(), len(sols)


def generar_automatico(db: Session, dia: date) -> int:
    """Arma las solicitudes del día para quien trabajó después de la jornada (el trabajador solo confirma)."""
    jornada_fin = time.fromisoformat(parametros.obtener(db, "he.jornada")["fin"])
    sistema = db.scalar(select(Usuario.id).where(Usuario.username == "sistema"))
    tz = tz_local()
    fin_jornada = datetime.combine(dia, jornada_fin, tzinfo=tz)
    n = 0
    for p in db.scalars(select(Persona).where(Persona.activo.is_(True), Persona.cuadrilla_id.is_not(None))):
        ultima = db.scalar(select(OT.fecha_fin).where(OT.cuadrilla_id == p.cuadrilla_id, OT.fecha_fin > fin_jornada,
                                                      OT.fecha_fin < fin_jornada + timedelta(hours=10))
                           .order_by(OT.fecha_fin.desc()).limit(1))
        if not ultima or ultima - fin_jornada < timedelta(minutes=30):
            continue
        if db.scalar(select(SolicitudHE.id).where(SolicitudHE.persona_id == p.id, SolicitudHE.fecha == dia)):
            continue
        fin = fin_jornada + timedelta(minutes=15 * -(-int((ultima - fin_jornada).total_seconds() // 60) // 15))
        generar(db, None, p.id, fin_jornada.astimezone(ultima.tzinfo), fin, "Generada automáticamente desde OT",
                generada_por=sistema)
        n += 1
    db.commit()
    return n
