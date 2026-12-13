"""Módulo 6 — Centro de incidentes: una sola bandeja para formulario de guardias y WhatsApp."""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core import auditoria, parametros
from app.core.utilidades import (
    ErrorNegocio,
    a_local,
    caja,
    distancia_m,
    no_encontrado,
    notificar,
    prohibido,
    siguiente,
    usuarios_con_rol,
)
from app.db import ahora
from app.models import (
    Alimentador,
    Asignacion,
    Cliente,
    ClienteTransformador,
    Cuadrilla,
    EventoAdms,
    HistorialEstado,
    Incidente,
    IncidenteReporte,
    MensajeCrudo,
    MensajeProcesamiento,
    Persona,
    Poste,
    PuntoInstalacion,
    Transformador,
)
from app.services import interprete

ABIERTOS = ["NUEVO", "VALIDADO", "ASIGNADO", "EN_CAMINO", "EN_SITIO"]
TRANSICIONES = {
    "NUEVO": {"VALIDADO", "ASIGNADO", "DUPLICADO", "IMPROCEDENTE"},
    "VALIDADO": {"ASIGNADO", "DUPLICADO", "IMPROCEDENTE"},
    "ASIGNADO": {"EN_CAMINO", "ASIGNADO", "VALIDADO"},
    "EN_CAMINO": {"EN_SITIO", "ASIGNADO"},
    "EN_SITIO": {"RESUELTO"},
    "RESUELTO": {"CERRADO", "EN_SITIO"},
}
ESTADOS_CUADRILLA = {"EN_CAMINO", "EN_SITIO", "RESUELTO"}
CAMPO_FECHA = {"VALIDADO": "validado_en", "ASIGNADO": "asignado_en", "EN_CAMINO": "en_camino_en",
               "EN_SITIO": "en_sitio_en", "RESUELTO": "resuelto_en", "CERRADO": "cerrado_en"}


# ---------------- Recepción ----------------
def huella_mensaje(origen: str, grupo: str | None, remitente: str | None, fecha: datetime, texto: str) -> str:
    base = "|".join([origen, grupo or "", remitente or "", fecha.isoformat(), texto])
    return hashlib.sha256(base.encode()).hexdigest()


def recibir(db: Session, *, origen: str, texto: str, fecha: datetime, grupo: str | None = None,
            remitente: str | None = None, adjuntos: list | None = None, usuario_id: int | None = None,
            campos_formulario: dict | None = None) -> tuple[MensajeCrudo, Incidente | None, bool]:
    """Guarda el mensaje sin modificarlo y lo procesa. Devuelve (mensaje, incidente, nuevo)."""
    h = huella_mensaje(origen, grupo, remitente, fecha, texto)
    previo = db.scalar(select(MensajeCrudo).where(MensajeCrudo.huella == h))
    if previo:
        proc = db.scalar(select(MensajeProcesamiento).where(MensajeProcesamiento.mensaje_id == previo.id))
        return previo, db.get(Incidente, proc.incidente_id) if proc and proc.incidente_id else None, False
    # Primero todo lo que solo lee (interpretar y ubicar contra la copia del SIG) y después las
    # escrituras: con SQLite hay un único escritor y el bloqueo se toma en el primer INSERT, así que
    # cuanto menos trabajo quede entre el primer flush y el commit, más reportes por segundo soporta.
    it = interprete.interpretar(texto, parametros.obtener(db, "inc.palabras_riesgo"),
                                parametros.obtener(db, "inc.palabras_vulnerabilidad"))
    if campos_formulario:
        for k, v in campos_formulario.items():
            if v not in (None, "") and hasattr(it, k):
                setattr(it, k, v)
        it.es_reporte = True
        if campos_formulario.get("tipo"):
            it.tipo = campos_formulario["tipo"]
            it.prioridad, it.motivos_prioridad, it.vulnerable = interprete.prioridad(
                it.tipo, texto, parametros.obtener(db, "inc.palabras_riesgo"),
                parametros.obtener(db, "inc.palabras_vulnerabilidad"))
    datos = _ubicar(db, it) if it.es_reporte else None
    m = MensajeCrudo(origen=origen, grupo=grupo, remitente=remitente, fecha_hora=fecha, texto=texto,
                     adjuntos=adjuntos, huella=h, usuario_id=usuario_id)
    db.add(m)
    db.flush()
    proc = MensajeProcesamiento(mensaje_id=m.id, metodo=it.metodo, campos=it.dict(), es_reporte=it.es_reporte)
    db.add(proc)
    if not it.es_reporte:
        return m, None, False
    inc, nuevo = _incidente_desde(db, m, it, datos)
    proc.incidente_id = inc.id
    return m, inc, nuevo


def _ubicar(db: Session, it: interprete.Interpretacion) -> dict[str, Any]:
    """Ubicación contra la copia local del SIG, con nivel de certeza."""
    res: dict[str, Any] = {"certeza_ubicacion": "SIN_UBICAR"}
    if it.codigo_unico:
        c = db.scalar(select(Cliente).where(Cliente.codigo_unico == it.codigo_unico))
        if c:
            res.update(cliente_id=c.id, lat=c.lat, lon=c.lon, certeza_ubicacion="EXACTA_CLIENTE")
            vin = db.scalar(select(ClienteTransformador).where(ClienteTransformador.cliente_id == c.id))
            if vin:
                t = db.scalar(select(Transformador).where(Transformador.codigo_sig == vin.transformador_codigo_sig))
                if t and t.punto_instalacion_id:
                    p = db.get(PuntoInstalacion, t.punto_instalacion_id)
                    res.update(transformador_id=t.id, punto_instalacion_id=p.id, alimentador_id=p.alimentador_id,
                               subestacion_id=p.subestacion_id, zona_id=p.zona_id)
                    if res["lat"] is None:
                        res.update(lat=p.lat, lon=p.lon)
            return res
    texto = " ".join(x for x in (it.direccion, it.referencia) if x)
    tokens = [t for t in interprete.normalizar(texto).replace(",", " ").split() if len(t) > 3
              and t not in {"calle", "avenida", "sector", "barrio", "ciudadela", "frente", "junto", "cerca", "entre"}]
    if not tokens:
        return res
    ciudad = interprete.normalizar(it.ciudad or "")
    candidatos = []
    conds = [or_(*[func.lower(Poste.sector).like(f"%{tk}%") for tk in tokens]),
             or_(*[func.lower(Poste.direccion).like(f"%{tk}%") for tk in tokens])]
    q = select(Poste).where(or_(*conds)).limit(400)
    for p in db.scalars(q):
        objetivo = interprete.normalizar(f"{p.direccion or ''} {p.sector or ''} {p.ciudad or ''}")
        score = sum(1 for tk in tokens if tk in objetivo)
        if ciudad and ciudad in interprete.normalizar(p.ciudad or ""):
            score += 0.5
        candidatos.append((score, p))
    if not candidatos:
        return res
    candidatos.sort(key=lambda x: -x[0])
    mejor = candidatos[0][0]
    if mejor < 1.5:
        return res
    empatados = [p for s, p in candidatos if s == mejor][:20]
    lat = sum(float(p.lat) for p in empatados) / len(empatados)
    lon = sum(float(p.lon) for p in empatados) / len(empatados)
    res.update(lat=lat, lon=lon, certeza_ubicacion="DIRECCION")
    al_ids = {p.alimentador_id for p in empatados if p.alimentador_id}
    if len(al_ids) == 1:
        al = db.get(Alimentador, al_ids.pop())
        res.update(alimentador_id=al.id, subestacion_id=al.subestacion_id, zona_id=al.zona_id)
    elif empatados[0].alimentador_id:
        res["zona_id"] = db.get(Alimentador, empatados[0].alimentador_id).zona_id
    return res


def _buscar_repetido(db: Session, datos: dict, desde: datetime) -> tuple[Incidente | None, str | None]:
    radio = float(parametros.obtener(db, "inc.radio_repetido_m"))
    q = select(Incidente).where(Incidente.estado.in_(ABIERTOS), Incidente.ultimo_reporte_en >= desde)
    if datos.get("cliente_id"):
        i = db.scalar(q.where(Incidente.cliente_id == datos["cliente_id"]).limit(1))
        if i:
            return i, "MISMO_CLIENTE"
    if datos.get("transformador_id"):
        i = db.scalar(q.where(Incidente.transformador_id == datos["transformador_id"]).limit(1))
        if i:
            return i, "MISMO_TRANSFORMADOR"
    if datos.get("lat") is not None:
        lat, lon = float(datos["lat"]), float(datos["lon"])
        a, b, c, d = caja(lat, lon, radio)
        cercanos = [(distancia_m(lat, lon, i.lat, i.lon), i) for i in db.scalars(
            q.where(Incidente.lat.between(a, b), Incidente.lon.between(c, d)))]
        cercanos = [x for x in cercanos if x[0] <= radio]
        if cercanos:
            return min(cercanos, key=lambda x: x[0])[1], f"DISTANCIA_{int(min(cercanos, key=lambda x: x[0])[0])}M"
    return None, None


def _incidente_desde(db: Session, m: MensajeCrudo, it: interprete.Interpretacion,
                     datos: dict[str, Any] | None = None) -> tuple[Incidente, bool]:
    if datos is None:
        datos = _ubicar(db, it)
    ventana = timedelta(hours=parametros.obtener(db, "inc.ventana_repetido_h"))
    existente, criterio = _buscar_repetido(db, datos, m.fecha_hora - ventana)
    if existente:
        db.add(IncidenteReporte(incidente_id=existente.id, mensaje_id=m.id, criterio_agrupacion=criterio))
        existente.num_reportes += 1
        existente.ultimo_reporte_en = max(existente.ultimo_reporte_en, m.fecha_hora)
        if it.prioridad < existente.prioridad:
            existente.prioridad = it.prioridad
            existente.motivos_prioridad = (existente.motivos_prioridad or []) + it.motivos_prioridad
        if it.vulnerable:
            existente.vulnerable = True
        _evaluar_falla_mayor(db, existente)
        return existente, False
    n = siguiente(db, f"incidente:{a_local(m.fecha_hora).year}")
    inc = Incidente(codigo=f"INC-{a_local(m.fecha_hora).year}-{n:06d}", tipo=it.tipo, prioridad=it.prioridad,
                    prioridad_automatica=it.prioridad, motivos_prioridad=it.motivos_prioridad, origen=m.origen,
                    reportado_por=it.reportado_por or m.remitente, reclamante_nombre=it.nombre,
                    telefono=it.telefono, referencia=it.referencia, direccion=it.direccion, ciudad=it.ciudad,
                    codigo_unico=it.codigo_unico, descripcion=it.descripcion or m.texto[:2000],
                    vulnerable=it.vulnerable, creado_en=m.fecha_hora, ultimo_reporte_en=m.fecha_hora, **datos)
    db.add(inc)
    db.flush()
    db.add(IncidenteReporte(incidente_id=inc.id, mensaje_id=m.id, criterio_agrupacion="ORIGINAL"))
    db.add(HistorialEstado(incidente_id=inc.id, estado_anterior=None, estado_nuevo="NUEVO",
                           comentario=f"Creado desde {m.origen.lower()}"))
    _vincular_adms(db, inc)
    _evaluar_falla_mayor(db, inc)
    if inc.prioridad <= 2:
        notificar(db, usuarios_con_rol(db, "OPERADOR"), f"Incidente {inc.codigo} prioridad {inc.prioridad}",
                  f"{inc.tipo.replace('_', ' ').lower()}: {inc.descripcion[:200]}", f"/incidentes/{inc.id}",
                  "ERROR" if inc.prioridad == 1 else "ADVERTENCIA")
    return inc, True


def _vincular_adms(db: Session, inc: Incidente) -> None:
    if not inc.alimentador_id or inc.evento_adms_id:
        return
    ev = db.scalar(select(EventoAdms).where(EventoAdms.alimentador_id == inc.alimentador_id,
                                            EventoAdms.tipo == "SALIDA", EventoAdms.fin.is_(None))
                   .order_by(EventoAdms.inicio.desc()).limit(1))
    if ev:
        inc.evento_adms_id = ev.id
        inc.motivos_prioridad = (inc.motivos_prioridad or []) + [f"Salida activa en ADMS ({ev.id_origen})"]


def _evaluar_falla_mayor(db: Session, inc: Incidente) -> None:
    umbral = int(parametros.obtener(db, "inc.reportes_falla_mayor"))
    ventana = timedelta(hours=parametros.obtener(db, "inc.ventana_repetido_h"))
    motivo = None
    if inc.num_reportes >= umbral:
        motivo = f"{inc.num_reportes} reportes del mismo punto"
    elif inc.alimentador_id:
        n = db.scalar(select(func.count()).select_from(Incidente).where(
            Incidente.alimentador_id == inc.alimentador_id, Incidente.estado.in_(ABIERTOS),
            Incidente.ultimo_reporte_en >= ahora() - ventana)) or 0
        if n >= umbral:
            motivo = f"{n} incidentes abiertos en el mismo alimentador"
    if motivo and not inc.posible_falla_mayor:
        inc.posible_falla_mayor = True
        inc.prioridad = min(inc.prioridad, 2)
        inc.motivos_prioridad = (inc.motivos_prioridad or []) + [f"Posible falla mayor: {motivo}"]
        if inc.tipo == "SIN_ENERGIA_INDIVIDUAL":
            inc.tipo = "SIN_ENERGIA_SECTORIAL"


# ---------------- Gestión ----------------
def cambiar_estado(db: Session, ctx, incidente_id: int, estado: str, comentario: str | None = None,
                   cuadrilla_id: int | None = None, duplicado_de_id: int | None = None,
                   prioridad: int | None = None, lat: float | None = None, lon: float | None = None) -> Incidente:
    inc = db.get(Incidente, incidente_id)
    if inc is None:
        raise no_encontrado("Incidente")
    es_cuadrilla = False
    if estado in ESTADOS_CUADRILLA and ctx.tiene("inc.cuadrilla") and not ctx.tiene("inc.gestionar"):
        p = db.get(Persona, ctx.usuario.persona_id) if ctx.usuario.persona_id else None
        if not p or p.cuadrilla_id != inc.cuadrilla_id:
            raise prohibido("El incidente no está asignado a su cuadrilla")
        es_cuadrilla = True
    elif estado == "CERRADO":
        ctx.exige("inc.cerrar")
    else:
        ctx.exige("inc.gestionar")
    if inc.zona_id and not es_cuadrilla:
        ctx.exige_ambito(zona_id=inc.zona_id, alimentador_id=inc.alimentador_id)
    if estado not in TRANSICIONES.get(inc.estado, set()):
        raise ErrorNegocio(f"No se puede pasar de {inc.estado} a {estado}", "transicion_invalida")
    if estado in ("DUPLICADO", "IMPROCEDENTE") and not comentario:
        raise ErrorNegocio("Indique el motivo")
    if estado == "CERRADO":
        ultimo = db.scalar(select(HistorialEstado).where(HistorialEstado.incidente_id == inc.id,
                                                         HistorialEstado.estado_nuevo == "RESUELTO")
                           .order_by(HistorialEstado.id.desc()).limit(1))
        if ultimo and ultimo.usuario_id == ctx.usuario.id:
            raise prohibido("Segregación de funciones: quien resolvió no puede cerrar el incidente")
    if estado == "ASIGNADO":
        cuad = db.get(Cuadrilla, cuadrilla_id) if cuadrilla_id else None
        if cuad is None or not cuad.activa:
            raise ErrorNegocio("Indique una cuadrilla activa")
        inc.cuadrilla_id = cuad.id
        db.add(Asignacion(incidente_id=inc.id, cuadrilla_id=cuad.id, asignado_por=ctx.usuario.id))
        if inc.validado_en is None:
            inc.validado_en = ahora()
        destinatarios = list(db.scalars(select(Persona.id).where(Persona.cuadrilla_id == cuad.id)))
        from app.models import Usuario

        notificar(db, list(db.scalars(select(Usuario.id).where(Usuario.persona_id.in_(destinatarios)))),
                  f"Incidente asignado {inc.codigo}", f"{inc.tipo.replace('_', ' ').lower()} — {inc.direccion or ''}",
                  f"/incidentes/{inc.id}", "ADVERTENCIA")
    if estado == "DUPLICADO":
        destino = db.get(Incidente, duplicado_de_id) if duplicado_de_id else None
        if destino is None or destino.id == inc.id:
            raise ErrorNegocio("Indique el incidente principal")
        inc.duplicado_de_id = destino.id
        destino.num_reportes += inc.num_reportes
        destino.prioridad = min(destino.prioridad, inc.prioridad)
        _evaluar_falla_mayor(db, destino)
    if estado in ("RESUELTO", "CERRADO", "IMPROCEDENTE", "DUPLICADO") and comentario:
        inc.motivo_cierre = comentario
    if prioridad is not None:
        if not ctx.tiene("inc.gestionar"):
            raise prohibido("Solo el operador puede cambiar la prioridad")
        inc.prioridad = prioridad
    if lat is not None and lon is not None:
        inc.lat, inc.lon, inc.certeza_ubicacion = lat, lon, "MANUAL"
    campo = CAMPO_FECHA.get(estado)
    if campo:
        setattr(inc, campo, ahora())
    db.add(HistorialEstado(incidente_id=inc.id, estado_anterior=inc.estado, estado_nuevo=estado,
                           usuario_id=ctx.usuario.id, comentario=comentario))
    auditoria.registrar(db, "INC_ESTADO", usuario=ctx.usuario, entidad="incidente", entidad_id=inc.id,
                        detalle={"de": inc.estado, "a": estado}, ip=ctx.ip)
    inc.estado = estado
    return inc


def ubicar_manual(db: Session, ctx, incidente_id: int, lat: float, lon: float) -> Incidente:
    """El operador marca el punto en el mapa; se asocia el transformador más cercano."""
    ctx.exige("inc.gestionar")
    inc = db.get(Incidente, incidente_id)
    if inc is None:
        raise no_encontrado("Incidente")
    asociar_punto(db, inc, lat, lon, "MANUAL")
    db.add(HistorialEstado(incidente_id=inc.id, estado_anterior=inc.estado, estado_nuevo=inc.estado,
                           usuario_id=ctx.usuario.id, comentario=f"Ubicado manualmente en {lat:.6f}, {lon:.6f}"))
    return inc


def asociar_punto(db: Session, inc: Incidente, lat: float, lon: float, certeza: str) -> None:
    """Fija la ubicación y asocia el punto de instalación/transformador más cercano (≤ 400 m)."""
    inc.lat, inc.lon, inc.certeza_ubicacion = lat, lon, certeza
    a, b, c, d = caja(lat, lon, 400)
    puntos = [(distancia_m(lat, lon, p.lat, p.lon), p) for p in db.scalars(
        select(PuntoInstalacion).where(PuntoInstalacion.lat.between(a, b), PuntoInstalacion.lon.between(c, d)))]
    if puntos:
        _, p = min(puntos, key=lambda x: x[0])
        t = db.scalar(select(Transformador).where(Transformador.punto_instalacion_id == p.id,
                                                  Transformador.estado == "INSTALADO"))
        inc.transformador_id = t.id if t else None
        inc.punto_instalacion_id, inc.alimentador_id = p.id, p.alimentador_id
        inc.subestacion_id, inc.zona_id = p.subestacion_id, p.zona_id
        _vincular_adms(db, inc)


def tiempos(inc: Incidente) -> dict[str, float | None]:
    """Tiempo de cada tramo (minutos) para los indicadores de atención."""
    def mins(a, b):
        return round((b - a).total_seconds() / 60, 1) if a and b else None

    return {"validacion": mins(inc.creado_en, inc.validado_en), "asignacion": mins(inc.creado_en, inc.asignado_en),
            "traslado": mins(inc.en_camino_en, inc.en_sitio_en), "atencion": mins(inc.en_sitio_en, inc.resuelto_en),
            "total_resolucion": mins(inc.creado_en, inc.resuelto_en), "cierre": mins(inc.resuelto_en, inc.cerrado_en)}
