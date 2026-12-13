"""Módulo 6 — Centro de incidentes: formulario de guardias, bandeja, tablero y entrada del lector de WhatsApp."""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.util import fila, paginar
from app.config import get_settings
from app.core import auditoria, parametros
from app.core.utilidades import ErrorNegocio, no_encontrado, notificar, usuarios_con_rol
from app.db import ahora, get_db
from app.models import (
    Asignacion,
    Cuadrilla,
    EstadoLectorWhatsapp,
    EventoAdms,
    HistorialEstado,
    Incidente,
    IncidenteReporte,
    MensajeCrudo,
    MensajeProcesamiento,
    Persona,
    TipoIncidente,
    Transformador,
    Usuario,
)
from app.security.deps import Contexto, contexto, requiere
from app.services import incidentes as srv

router = APIRouter(prefix="/incidentes", tags=["Módulo 6 — Centro de incidentes"])
MAX_FALLAS_TABLERO = 50  # posibles fallas mayores que muestra el tablero (las demás, en la bandeja)
interno = APIRouter(prefix="/internal/whatsapp", tags=["Interno — lector de WhatsApp"])

CERTEZA_FORMULARIO = "GPS_GUARDIA"


def _vigente():
    return or_(TipoIncidente.vigente_hasta.is_(None), TipoIncidente.vigente_hasta >= ahora().date())


def _inc(db: Session, i: Incidente, ver_personales: bool = False) -> dict:
    d = fila(i, ver_personales=ver_personales)
    d["cuadrilla"] = db.get(Cuadrilla, i.cuadrilla_id).codigo if i.cuadrilla_id else None
    d["transformador"] = db.get(Transformador, i.transformador_id).codigo_sig if i.transformador_id else None
    d["minutos_abierto"] = round((ahora() - i.creado_en).total_seconds() / 60) if i.estado in srv.ABIERTOS else None
    return d


def _filtrar_ambito(ctx: Contexto, q):
    if ctx.tiene("inc.gestionar") or ctx.tiene("inc.ver"):
        filtro = ctx.ambito.filtro(Incidente.zona_id, Incidente.alimentador_id, permitir_sin_ubicacion=True)
        if filtro is not None:
            q = q.where(filtro)
    return q


# ---------------- Formulario de guardias ----------------
class FormularioIn(BaseModel):
    tipo: str = Field(max_length=40)
    descripcion: str = Field(min_length=3, max_length=4000)
    direccion: str | None = Field(default=None, max_length=300)
    referencia: str | None = Field(default=None, max_length=300)
    ciudad: str | None = Field(default=None, max_length=80)
    codigo_unico: str | None = Field(default=None, pattern=r"^\d{6,13}$")
    nombre: str | None = Field(default=None, max_length=160)
    telefono: str | None = Field(default=None, pattern=r"^0?9\d{8}$")
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    fotos: list[int] = []
    fecha: datetime | None = None


@router.post("/formulario", summary="Reporte desde el formulario de guardias (funciona sin conexión vía bandeja local)")
def formulario(datos: FormularioIn, ctx: Contexto = Depends(requiere("inc.reportar")), db: Session = Depends(get_db)):
    if not db.scalar(select(TipoIncidente).where(TipoIncidente.codigo == datos.tipo, _vigente())):
        raise ErrorNegocio("Tipo de incidente no válido")
    fecha = datos.fecha or ahora()
    if fecha > ahora() + timedelta(minutes=5) or fecha < ahora() - timedelta(days=3):
        raise ErrorNegocio("La fecha del reporte no es válida")
    partes = [f"*TIPO:* {datos.tipo}", f"*DESCRIPCION:* {datos.descripcion}"]
    for campo in ("direccion", "referencia", "ciudad", "codigo_unico", "nombre", "telefono"):
        v = getattr(datos, campo)
        if v:
            partes.append(f"*{campo.upper()}:* {v}")
    texto = "\n".join(partes)
    campos = {k: getattr(datos, k) for k in ("tipo", "descripcion", "direccion", "referencia", "ciudad",
                                             "codigo_unico", "telefono")}
    campos["nombre"] = datos.nombre
    campos["reportado_por"] = ctx.usuario.nombre
    m, inc, nuevo = srv.recibir(db, origen="FORMULARIO", texto=texto, fecha=fecha, grupo="FORMULARIO",
                                remitente=ctx.usuario.username, usuario_id=ctx.usuario.id,
                                adjuntos=[{"archivo_id": a} for a in datos.fotos] or None, campos_formulario=campos)
    if inc and datos.lat is not None and datos.lon is not None and inc.certeza_ubicacion in ("SIN_UBICAR", "APROXIMADA"):
        srv.asociar_punto(db, inc, datos.lat, datos.lon, CERTEZA_FORMULARIO)
    auditoria.registrar(db, "INC_FORMULARIO", usuario=ctx.usuario, entidad="mensaje_crudo", entidad_id=m.id, ip=ctx.ip)
    db.commit()
    return {"mensaje_id": m.id, "incidente": {"id": inc.id, "codigo": inc.codigo, "nuevo": nuevo,
                                              "prioridad": inc.prioridad} if inc else None}


@router.get("/tipos")
def tipos(ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    return [fila(t) for t in db.scalars(select(TipoIncidente).where(_vigente())
                                        .order_by(TipoIncidente.nombre))]


@router.get("/mis-reportes", summary="Reportes enviados por el guardia")
def mis_reportes(ctx: Contexto = Depends(requiere("inc.reportar")), db: Session = Depends(get_db)):
    filas = db.execute(select(MensajeCrudo, MensajeProcesamiento).join(
        MensajeProcesamiento, MensajeProcesamiento.mensaje_id == MensajeCrudo.id)
        .where(MensajeCrudo.usuario_id == ctx.usuario.id).order_by(MensajeCrudo.id.desc()).limit(50))
    res = []
    for m, p in filas:
        inc = db.get(Incidente, p.incidente_id) if p.incidente_id else None
        res.append({"fecha": m.fecha_hora, "texto": m.texto, "incidente": inc.codigo if inc else None,
                    "estado": inc.estado if inc else None})
    return res


# ---------------- Bandeja ----------------
@router.get("", summary="Bandeja única de incidentes")
def bandeja(estado: str | None = None, tipo: str | None = None, prioridad: int | None = None, origen: str | None = None,
            zona_id: int | None = None, asignados: bool = False, q: str | None = None, desde: datetime | None = None,
            pagina: int = 1, tam: int = 50, ctx: Contexto = Depends(requiere("inc.ver", "inc.cuadrilla")),
            db: Session = Depends(get_db)):
    consulta = select(Incidente)
    if asignados or (ctx.tiene("inc.cuadrilla") and not ctx.tiene("inc.gestionar")):
        p = db.get(Persona, ctx.usuario.persona_id) if ctx.usuario.persona_id else None
        consulta = consulta.where(Incidente.cuadrilla_id == (p.cuadrilla_id if p and p.cuadrilla_id else -1))
    else:
        consulta = _filtrar_ambito(ctx, consulta)
    if estado:
        estados = srv.ABIERTOS if estado == "ABIERTOS" else estado.split(",")
        consulta = consulta.where(Incidente.estado.in_(estados))
    if tipo:
        consulta = consulta.where(Incidente.tipo == tipo)
    if prioridad:
        consulta = consulta.where(Incidente.prioridad == prioridad)
    if origen:
        consulta = consulta.where(Incidente.origen == origen)
    if zona_id:
        consulta = consulta.where(Incidente.zona_id == zona_id)
    if desde:
        consulta = consulta.where(Incidente.creado_en >= desde)
    if q:
        consulta = consulta.where(or_(Incidente.codigo.like(f"%{q}%"), Incidente.direccion.like(f"%{q}%"),
                                      Incidente.descripcion.like(f"%{q}%"), Incidente.codigo_unico == q))
    consulta = consulta.order_by(Incidente.prioridad, Incidente.creado_en.desc())
    return paginar(db, consulta, pagina, tam, lambda i: _inc(db, i))


@router.get("/tablero", summary="Indicadores del centro de incidentes")
def tablero(horas: int = 24, ctx: Contexto = Depends(requiere("inc.ver")), db: Session = Depends(get_db)):
    desde = ahora() - timedelta(hours=min(max(horas, 1), 24 * 31))
    base = _filtrar_ambito(ctx, select(Incidente))
    sub = base.subquery()
    abiertos = db.execute(select(sub.c.estado, func.count()).where(sub.c.estado.in_(srv.ABIERTOS))
                          .group_by(sub.c.estado)).all()
    por_tipo = db.execute(select(sub.c.tipo, func.count()).where(sub.c.creado_en >= desde)
                          .group_by(sub.c.tipo).order_by(func.count().desc())).all()
    por_prioridad = db.execute(select(sub.c.prioridad, func.count()).where(sub.c.estado.in_(srv.ABIERTOS))
                               .group_by(sub.c.prioridad)).all()
    por_origen = db.execute(select(sub.c.origen, func.count()).where(sub.c.creado_en >= desde)
                            .group_by(sub.c.origen)).all()
    # Solo las marcas de tiempo (no la fila completa): el tablero se consulta seguido y en un día malo hay miles
    # de incidentes en el período.
    marcas = db.execute(select(sub.c.creado_en, sub.c.validado_en, sub.c.asignado_en, sub.c.en_camino_en,
                               sub.c.en_sitio_en, sub.c.resuelto_en, sub.c.cerrado_en)
                        .where(sub.c.creado_en >= desde)).all()
    tiempos = [srv.tiempos(SimpleNamespace(**m._mapping)) for m in marcas]

    def prom(k):
        v = [t[k] for t in tiempos if t[k] is not None]
        return round(sum(v) / len(v), 1) if v else None

    # Las fallas mayores más urgentes primero; el detalle completo está en la bandeja
    fallas = [_inc(db, i) for i in db.scalars(base.where(Incidente.posible_falla_mayor.is_(True),
                                                         Incidente.estado.in_(srv.ABIERTOS))
                                              .order_by(Incidente.prioridad, Incidente.ultimo_reporte_en.desc())
                                              .limit(MAX_FALLAS_TABLERO))]
    sin_asignar_criticos = db.scalar(select(func.count()).select_from(sub).where(
        sub.c.estado.in_(["NUEVO", "VALIDADO"]), sub.c.prioridad <= 2))
    lector = db.scalar(select(EstadoLectorWhatsapp).order_by(EstadoLectorWhatsapp.id.desc()).limit(1))
    return {
        "desde": desde, "abiertos": dict(abiertos), "total_abiertos": sum(n for _, n in abiertos),
        "por_tipo": [{"tipo": t, "n": n} for t, n in por_tipo], "por_prioridad": dict(por_prioridad),
        "por_origen": dict(por_origen), "recibidos": len(marcas),
        "tiempos_promedio_min": {k: prom(k) for k in ("validacion", "asignacion", "traslado", "atencion",
                                                      "total_resolucion")},
        "posibles_fallas_mayores": fallas, "criticos_sin_asignar": sin_asignar_criticos,
        "lector": _lector(db, lector),
    }


def _lector(db: Session, e: EstadoLectorWhatsapp | None) -> dict:
    cfg = get_settings()
    if not cfg.whatsapp_lee_web:
        # Solo WhatsApp Business: el estado es la llegada de mensajes por el webhook de Meta
        ultimo = db.scalar(select(func.max(MensajeCrudo.recibido_en)).where(
            MensajeCrudo.origen == "WHATSAPP", MensajeCrudo.grupo == cfg.whatsapp_business_etiqueta))
        horas = parametros.obtener(db, "inc.lector_sin_mensajes_h")
        sin = ultimo is None or ahora() - ultimo > timedelta(hours=horas)
        return {"estado": "BUSINESS", "modo": "business", "ultimo_latido": ultimo, "alerta": sin,
                "detalle": "WhatsApp Business (webhook de Meta, solo lectura): " + (
                    f"sin mensajes en {horas} h" if sin else "recibiendo mensajes")}
    limite = parametros.obtener(db, "inc.lector_sin_latido_min")
    if e is None:
        return {"estado": "SIN_DATOS", "alerta": True, "detalle": "El lector de WhatsApp no ha reportado"}
    atrasado = (ahora() - e.fecha) > timedelta(minutes=limite)
    return {"estado": "SIN_LATIDO" if atrasado else e.estado, "ultimo_latido": e.fecha, "detalle": e.detalle,
            "mensajes_leidos": e.mensajes_leidos, "alerta": atrasado or e.estado != "CONECTADO"}


@router.get("/mapa", summary="Incidentes abiertos y mapa de calor de los últimos días")
def mapa(dias: int = 30, ctx: Contexto = Depends(requiere("inc.ver")), db: Session = Depends(get_db)):
    base = _filtrar_ambito(ctx, select(Incidente)).where(Incidente.lat.is_not(None))
    abiertos = [{"id": i.id, "codigo": i.codigo, "tipo": i.tipo, "prioridad": i.prioridad, "estado": i.estado,
                 "lat": float(i.lat), "lon": float(i.lon), "certeza": i.certeza_ubicacion,
                 "num_reportes": i.num_reportes, "falla_mayor": i.posible_falla_mayor}
                for i in db.scalars(base.where(Incidente.estado.in_(srv.ABIERTOS)))]
    calor = [[float(a), float(b)] for a, b in db.execute(
        select(Incidente.lat, Incidente.lon).where(Incidente.lat.is_not(None),
                                                   Incidente.creado_en >= ahora() - timedelta(days=min(dias, 365))))]
    salidas = [fila(e) for e in db.scalars(select(EventoAdms).where(EventoAdms.fin.is_(None),
                                                                     EventoAdms.tipo.in_(["SALIDA", "APERTURA"])))]
    return {"abiertos": abiertos, "calor": calor, "salidas_adms": salidas}


@router.get("/lector", summary="Estado del lector de WhatsApp")
def lector(ctx: Contexto = Depends(requiere("inc.ver", "admin.conectores")), db: Session = Depends(get_db)):
    ultimos = list(db.scalars(select(EstadoLectorWhatsapp).order_by(EstadoLectorWhatsapp.id.desc()).limit(50)))
    return {"actual": _lector(db, ultimos[0] if ultimos else None), "historial": [fila(e) for e in ultimos]}


@router.get("/{incidente_id}")
def detalle(incidente_id: int, ctx: Contexto = Depends(requiere("inc.ver", "inc.cuadrilla")),
            db: Session = Depends(get_db)):
    i = _obtener(db, ctx, incidente_id)
    d = _inc(db, i)
    mensajes = []
    ids = {m for m in db.scalars(select(IncidenteReporte.mensaje_id).where(IncidenteReporte.incidente_id == i.id))}
    for m in db.scalars(select(MensajeCrudo).where(MensajeCrudo.id.in_(ids)).order_by(MensajeCrudo.fecha_hora)):
        p = db.scalar(select(MensajeProcesamiento).where(MensajeProcesamiento.mensaje_id == m.id))
        x = fila(m, excluir={"huella"})
        x["remitente"] = m.remitente if ctx.tiene("datos_personales.ver") and m.origen == "FORMULARIO" else \
            (m.remitente[:3] + "•••" if m.remitente else None)
        x["metodo"] = p.metodo if p else None
        x["criterio"] = db.scalar(select(IncidenteReporte.criterio_agrupacion).where(
            IncidenteReporte.incidente_id == i.id, IncidenteReporte.mensaje_id == m.id))
        mensajes.append(x)
    d["mensajes"] = mensajes
    d["historial"] = []
    for h in db.scalars(select(HistorialEstado).where(HistorialEstado.incidente_id == i.id).order_by(HistorialEstado.id)):
        x = fila(h)
        x["usuario"] = db.get(Usuario, h.usuario_id).nombre if h.usuario_id else "Sistema"
        d["historial"].append(x)
    d["asignaciones"] = [fila(a) for a in db.scalars(select(Asignacion).where(Asignacion.incidente_id == i.id))]
    d["tiempos"] = srv.tiempos(i)
    d["evento_adms"] = fila(db.get(EventoAdms, i.evento_adms_id)) if i.evento_adms_id else None
    d["duplicados"] = [{"id": x.id, "codigo": x.codigo} for x in db.scalars(
        select(Incidente).where(Incidente.duplicado_de_id == i.id))]
    d["transiciones"] = sorted(srv.TRANSICIONES.get(i.estado, set()))
    if i.transformador_id:
        d["recurrencia"] = db.scalar(select(func.count()).select_from(Incidente).where(
            Incidente.transformador_id == i.transformador_id, Incidente.id != i.id,
            Incidente.creado_en >= ahora() - timedelta(days=parametros.obtener(db, "inc.dias_recurrencia"))))
    return d


def _obtener(db: Session, ctx: Contexto, incidente_id: int) -> Incidente:
    i = db.get(Incidente, incidente_id)
    if i is None:
        raise no_encontrado("Incidente")
    if ctx.tiene("inc.cuadrilla") and not ctx.tiene("inc.ver"):
        p = db.get(Persona, ctx.usuario.persona_id) if ctx.usuario.persona_id else None
        if not p or p.cuadrilla_id != i.cuadrilla_id:
            raise no_encontrado("Incidente")
    elif i.zona_id:
        ctx.exige_ambito(zona_id=i.zona_id, alimentador_id=i.alimentador_id)
    return i


class CambioEstado(BaseModel):
    estado: str = Field(max_length=20)
    comentario: str | None = Field(default=None, max_length=2000)
    cuadrilla_id: int | None = None
    duplicado_de_id: int | None = None
    prioridad: int | None = Field(default=None, ge=1, le=4)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)


@router.post("/{incidente_id}/estado")
def estado(incidente_id: int, datos: CambioEstado, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    i = srv.cambiar_estado(db, ctx, incidente_id, **datos.model_dump())
    db.commit()
    return _inc(db, i)


class Prioridad(BaseModel):
    prioridad: int = Field(ge=1, le=4)
    motivo: str = Field(min_length=3, max_length=500)


@router.post("/{incidente_id}/prioridad", summary="Ajuste manual de prioridad (queda registrado)")
def prioridad(incidente_id: int, datos: Prioridad, ctx: Contexto = Depends(requiere("inc.gestionar")),
              db: Session = Depends(get_db)):
    i = _obtener(db, ctx, incidente_id)
    db.add(HistorialEstado(incidente_id=i.id, estado_anterior=i.estado, estado_nuevo=i.estado, usuario_id=ctx.usuario.id,
                           comentario=f"Prioridad {i.prioridad} → {datos.prioridad}: {datos.motivo}"))
    auditoria.registrar(db, "INC_PRIORIDAD", usuario=ctx.usuario, entidad="incidente", entidad_id=i.id,
                        detalle={"de": i.prioridad, "a": datos.prioridad, "motivo": datos.motivo}, ip=ctx.ip)
    i.prioridad = datos.prioridad
    db.commit()
    return _inc(db, i)


class Ubicacion(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


@router.post("/{incidente_id}/ubicar", summary="Ubicación manual en el mapa")
def ubicar(incidente_id: int, datos: Ubicacion, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    i = srv.ubicar_manual(db, ctx, incidente_id, datos.lat, datos.lon)
    db.commit()
    return _inc(db, i)


@router.post("/{incidente_id}/revelar-contacto", summary="Ver el teléfono del reclamante (queda en auditoría)")
def revelar(incidente_id: int, ctx: Contexto = Depends(requiere("datos_personales.ver")), db: Session = Depends(get_db)):
    i = _obtener(db, ctx, incidente_id)
    auditoria.registrar(db, "DATO_PERSONAL_VER", usuario=ctx.usuario, entidad="incidente", entidad_id=i.id,
                        detalle={"campo": "telefono"}, ip=ctx.ip)
    db.commit()
    return {"telefono": i.telefono, "reclamante_nombre": i.reclamante_nombre}


# ---------------- Entrada interna del lector de WhatsApp (firmada con HMAC) ----------------
async def _verificar_firma(request: Request, x_marca_tiempo: str = Header(...), x_firma: str = Header(...)) -> dict:
    cuerpo = await request.body()
    try:
        marca = int(x_marca_tiempo)
    except ValueError:
        raise HTTPException(401, "Firma inválida") from None
    if abs(time.time() - marca) > 300:
        raise HTTPException(401, "Firma vencida")
    esperado = hmac.new(get_settings().whatsapp_hmac_secret.encode(), f"{marca}.".encode() + cuerpo,
                        hashlib.sha256).hexdigest()
    if not hmac.compare_digest(esperado, x_firma):
        raise HTTPException(401, "Firma inválida")
    try:
        return json.loads(cuerpo or b"{}")
    except json.JSONDecodeError:
        raise HTTPException(400, "Cuerpo inválido") from None


class MensajeWhatsapp(BaseModel):
    grupo: str = Field(max_length=120)
    remitente: str | None = Field(default=None, max_length=120)
    fecha: datetime
    texto: str = Field(max_length=10000)
    adjuntos: list[dict] | None = None


class LoteWhatsapp(BaseModel):
    mensajes: list[MensajeWhatsapp] = Field(max_length=500)


@interno.post("/mensajes", summary="Mensajes leídos por el lector (solo lectura de los grupos)")
def mensajes(cuerpo: dict = Depends(_verificar_firma), db: Session = Depends(get_db)):
    lote = LoteWhatsapp.model_validate(cuerpo)
    res = {"recibidos": 0, "repetidos": 0, "incidentes_nuevos": 0, "agrupados": 0, "no_reporte": 0}
    nuevos_criticos: list[Incidente] = []
    for m in lote.mensajes:
        h = srv.huella_mensaje("WHATSAPP", m.grupo, m.remitente, m.fecha, m.texto)
        if db.scalar(select(MensajeCrudo.id).where(MensajeCrudo.huella == h)):
            res["repetidos"] += 1
            continue
        _, inc, nuevo = srv.recibir(db, origen="WHATSAPP", texto=m.texto, fecha=m.fecha, grupo=m.grupo,
                                    remitente=m.remitente, adjuntos=m.adjuntos)
        res["recibidos"] += 1
        if inc is None:
            res["no_reporte"] += 1
        elif nuevo:
            res["incidentes_nuevos"] += 1
            if inc.prioridad == 1:
                nuevos_criticos.append(inc)
        else:
            res["agrupados"] += 1
    for inc in nuevos_criticos:
        notificar(db, usuarios_con_rol(db, "OPERADOR", inc.zona_id), f"Incidente crítico {inc.codigo}",
                  f"{inc.tipo.replace('_', ' ').lower()} — {inc.direccion or 'sin dirección'}",
                  f"/incidentes/{inc.id}", "ERROR")
    db.add(EstadoLectorWhatsapp(estado="CONECTADO", detalle="Lote recibido", mensajes_leidos=res["recibidos"]))
    db.commit()
    return res


class EstadoLector(BaseModel):
    estado: str = Field(pattern="^(CONECTADO|REQUIERE_QR|DESCONECTADO|ERROR)$")
    detalle: str | None = Field(default=None, max_length=1000)


@interno.post("/estado", summary="Latido del lector (conectado, requiere QR, desconectado)")
def estado_lector(cuerpo: dict = Depends(_verificar_firma), db: Session = Depends(get_db)):
    e = EstadoLector.model_validate(cuerpo)
    previo = db.scalar(select(EstadoLectorWhatsapp).order_by(EstadoLectorWhatsapp.id.desc()).limit(1))
    db.add(EstadoLectorWhatsapp(estado=e.estado, detalle=e.detalle))
    if e.estado != "CONECTADO" and (previo is None or previo.estado != e.estado):
        destinatarios = usuarios_con_rol(db, "ADMIN") + usuarios_con_rol(db, "OPERADOR")
        notificar(db, destinatarios, "Lector de WhatsApp sin conexión",
                  f"Estado {e.estado}: {e.detalle or ''}. Los reportes de WhatsApp no están entrando al sistema.",
                  "/incidentes/lector", "ERROR")
    db.commit()
    return {"ok": True}
