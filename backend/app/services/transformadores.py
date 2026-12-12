"""Módulo 1 — Trazabilidad del transformador: ciclo de vida, eventos de solo agregar y reglas clave."""
from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core import auditoria, parametros
from app.core.utilidades import ErrorNegocio, a_local, no_encontrado, notificar, prohibido, usuarios_con_rol
from app.db import ahora
from app.models import (
    OT,
    Alimentador,
    Aprobacion,
    Archivo,
    CatalogoEstructura,
    CatalogoMaterial,
    CatalogoPerdidas,
    EventoFoto,
    EventoTransformador,
    Poste,
    PruebaTaller,
    PuntoInstalacion,
    SolicitudBaja,
    Transformador,
)
from app.schemas.transformadores import (
    AnulacionIn,
    EventoIn,
    FichaParcial,
    IngresoBodegaIn,
    PruebaTallerIn,
    SolicitudBajaIn,
)
from app.security.deps import Contexto

# ---------------- Ciclo de vida ----------------
RECIBIDO, DISPONIBLE, RESERVADO, INSTALADO = "RECIBIDO", "DISPONIBLE", "RESERVADO", "INSTALADO"
RETIRADO, EN_TALLER, BAJA, HURTADO, SINIESTRADO = "RETIRADO", "EN_TALLER", "BAJA", "HURTADO", "SINIESTRADO"
ESTADOS = [RECIBIDO, DISPONIBLE, RESERVADO, INSTALADO, RETIRADO, EN_TALLER, BAJA, HURTADO, SINIESTRADO]

# tipo de evento -> (estados de origen permitidos, estado destino, permiso requerido)
TRANSICIONES: dict[str, tuple[set[str], str | None, str]] = {
    "RECEPCION_CONFORME": ({RECIBIDO}, DISPONIBLE, "trafo.recepcion"),
    "RESERVA": ({DISPONIBLE}, RESERVADO, "trafo.reservar"),
    "LIBERACION_RESERVA": ({RESERVADO}, DISPONIBLE, "trafo.reservar"),
    "INSTALACION": ({RESERVADO}, INSTALADO, "trafo.campo"),
    "RETIRO": ({INSTALADO}, RETIRADO, "trafo.campo"),
    "INGRESO_TALLER": ({RETIRADO, RECIBIDO, SINIESTRADO}, EN_TALLER, "trafo.taller"),
    "TALLER_APROBADO": ({EN_TALLER}, DISPONIBLE, "trafo.taller"),
    "BAJA": ({EN_TALLER, HURTADO, SINIESTRADO}, BAJA, "trafo.baja_director"),
    "HURTO": ({INSTALADO, DISPONIBLE, RESERVADO, RETIRADO}, HURTADO, "trafo.excepcion"),
    "SINIESTRO": ({INSTALADO, DISPONIBLE, RESERVADO, RETIRADO}, SINIESTRADO, "trafo.excepcion"),
    "MEDICION": ({INSTALADO}, None, "trafo.campo"),
    "INSPECCION": ({INSTALADO, DISPONIBLE, RETIRADO, EN_TALLER}, None, "trafo.campo"),
}
# Hurto/siniestro los registra la cuadrilla, el jefe o el bodeguero
# Hurto y siniestro: los registra quien encuentra el hecho (cuadrilla, bodega) o el jefe; también un rol con trafo.excepcion
PERMISOS_EXCEPCION = {"trafo.excepcion", "trafo.campo", "trafo.aprobar_movimiento", "trafo.ingreso"}
# Eventos que el jefe intermedio revisa (movimientos)
EVENTOS_REVISABLES = {"INSTALACION", "RETIRO", "HURTO", "SINIESTRO", "INGRESO_TALLER"}


def diagrama() -> dict[str, Any]:
    return {"estados": ESTADOS, "transiciones": [
        {"evento": ev, "desde": sorted(o), "hasta": d} for ev, (o, d, _) in TRANSICIONES.items() if d
    ] + [{"evento": "INGRESO_BODEGA", "desde": [], "hasta": RECIBIDO}]}


# ---------------- Ámbito ----------------
def ubicacion(db: Session, t: Transformador) -> tuple[int | None, int | None]:
    if t.punto_instalacion_id:
        p = db.get(PuntoInstalacion, t.punto_instalacion_id)
        if p:
            return p.zona_id, p.alimentador_id
    return None, None


def verificar_ambito(db: Session, ctx: Contexto, t: Transformador) -> None:
    zona, alim = ubicacion(db, t)
    if zona is None and alim is None:
        return  # en bodega/taller: visible para todo el personal con permiso
    ctx.exige_ambito(zona_id=zona, alimentador_id=alim)


def obtener(db: Session, ctx: Contexto, transformador_id: int) -> Transformador:
    t = db.get(Transformador, transformador_id)
    if t is None:
        raise no_encontrado("Transformador")
    verificar_ambito(db, ctx, t)
    return t


# ---------------- Validaciones ----------------
def validar_fotos(db: Session, tipo_evento: str, fotos) -> None:
    minimas = parametros.obtener(db, "reporte.fotos_minimas").get(tipo_evento, [])
    tipos = {f.tipo for f in fotos}
    faltan = [m for m in minimas if m not in tipos]
    if faltan:
        raise ErrorNegocio("Faltan fotos obligatorias: " + ", ".join(faltan), "fotos_faltantes")
    for f in fotos:
        a = db.get(Archivo, f.archivo_id)
        if a is None or a.anulado:
            raise ErrorNegocio(f"La foto {f.archivo_id} no existe o fue anulada", "foto_invalida")
        if not a.tipo_mime.startswith("image/"):
            raise ErrorNegocio(f"El archivo {f.archivo_id} no es una imagen", "foto_invalida")


def validar_estructura(db: Session, t: Transformador, codigo: str | None, banco: bool, fecha: date) -> CatalogoEstructura:
    if not codigo:
        raise ErrorNegocio("Debe indicar la estructura del catálogo homologado de CNEL EP", "estructura_requerida")
    e = db.scalar(select(CatalogoEstructura).where(CatalogoEstructura.codigo == codigo))
    if e is None:
        raise ErrorNegocio(f"La estructura {codigo} no existe en el catálogo", "estructura_inexistente")
    if e.vigente_desde > fecha or (e.vigente_hasta and e.vigente_hasta < fecha):
        raise ErrorNegocio(f"La estructura {codigo} no está vigente", "estructura_no_vigente")
    problemas = []
    if e.fases != t.fases:
        problemas.append(f"es para {e.fases} fase(s) y el transformador tiene {t.fases}")
    if not (float(e.potencia_min_kva) <= float(t.potencia_kva) <= float(e.potencia_max_kva)):
        problemas.append(f"admite {float(e.potencia_min_kva):g}–{float(e.potencia_max_kva):g} kVA y el "
                         f"transformador es de {float(t.potencia_kva):g} kVA")
    if t.tipo not in (e.tipos_transformador or []):
        problemas.append(f"no admite transformadores tipo {t.tipo}")
    if banco and not e.permite_banco:
        problemas.append("no permite bancos de transformadores")
    if problemas:
        raise ErrorNegocio(f"Estructura {codigo} incompatible: " + "; ".join(problemas), "estructura_incompatible")
    return e


def _resolver_punto(db: Session, ev: EventoIn) -> PuntoInstalacion:
    if ev.punto_instalacion_id:
        p = db.get(PuntoInstalacion, ev.punto_instalacion_id)
        if p is None:
            raise no_encontrado("Punto de instalación")
        return p
    poste = None
    if ev.poste_id:
        poste = db.get(Poste, ev.poste_id)
    elif ev.poste_codigo:
        poste = db.scalar(select(Poste).where(Poste.codigo == ev.poste_codigo))
    if poste is None:
        raise ErrorNegocio("El poste no existe en la copia del SIG", "poste_inexistente")
    p = db.scalar(select(PuntoInstalacion).where(PuntoInstalacion.poste_id == poste.id).order_by(PuntoInstalacion.id))
    if p is None:
        alim = db.get(Alimentador, poste.alimentador_id) if poste.alimentador_id else None
        p = PuntoInstalacion(codigo=f"PI-{poste.codigo}", poste_id=poste.id, alimentador_id=poste.alimentador_id,
                             subestacion_id=alim.subestacion_id if alim else None,
                             zona_id=alim.zona_id if alim else None, lat=poste.lat, lon=poste.lon)
        db.add(p)
        db.flush()
    return p


def ocupacion(db: Session, punto_id: int, excluir: int | None = None) -> int:
    q = select(func.count()).select_from(Transformador).where(
        Transformador.punto_instalacion_id == punto_id, Transformador.estado == INSTALADO)
    if excluir:
        q = q.where(Transformador.id != excluir)
    return db.scalar(q) or 0


# ---------------- Registro de eventos ----------------
def _ultimo_evento(db: Session, t: Transformador, tipo: str | None = None) -> EventoTransformador | None:
    q = select(EventoTransformador).where(EventoTransformador.transformador_id == t.id)
    if tipo:
        q = q.where(EventoTransformador.tipo == tipo)
    return db.scalar(q.order_by(EventoTransformador.fecha.desc(), EventoTransformador.id.desc()).limit(1))


def _crear_evento(db: Session, t: Transformador, tipo: str, usuario_id: int, *, estado_nuevo: str | None,
                  **campos) -> EventoTransformador:
    ev = EventoTransformador(transformador_id=t.id, tipo=tipo, fecha=campos.pop("fecha", None) or ahora(),
                             estado_anterior=t.estado if estado_nuevo else None, estado_nuevo=estado_nuevo,
                             registrado_por=usuario_id, **campos)
    db.add(ev)
    db.flush()
    if estado_nuevo:
        t.estado = estado_nuevo
    return ev


def ingreso_bodega(db: Session, ctx: Contexto, datos: IngresoBodegaIn) -> Transformador:
    ctx.exige("trafo.ingreso")
    if datos.client_uuid:
        previo = db.scalar(select(EventoTransformador).where(EventoTransformador.client_uuid == datos.client_uuid))
        if previo:
            return db.get(Transformador, previo.transformador_id)
    if db.scalar(select(Transformador).where(Transformador.serie == datos.ficha.serie)):
        raise ErrorNegocio(f"Ya existe un transformador con la serie {datos.ficha.serie}. Si regresa de campo, "
                           "registre el retiro; si es otro equipo, verifique la placa.", "serie_duplicada")
    validar_fotos(db, "INGRESO_BODEGA", datos.fotos)
    t = Transformador(**datos.ficha.model_dump(), estado=RECIBIDO, bodega=datos.bodega)
    db.add(t)
    db.flush()
    # El evento es de solo agregar: se crea completo (sin estado anterior, nuevo = recibido) y no se modifica
    ev = EventoTransformador(transformador_id=t.id, tipo="INGRESO_BODEGA", fecha=ahora(), estado_anterior=None,
                             estado_nuevo=RECIBIDO, registrado_por=ctx.usuario.id, client_uuid=datos.client_uuid,
                             observacion=datos.observacion,
                             datos={"origen": datos.origen, "documento": datos.documento, "bodega": datos.bodega})
    db.add(ev)
    db.flush()
    for f in datos.fotos:
        db.add(EventoFoto(evento_id=ev.id, archivo_id=f.archivo_id, tipo_foto=f.tipo))
    auditoria.registrar(db, "TRAFO_INGRESO_BODEGA", usuario=ctx.usuario, entidad="transformador", entidad_id=t.id,
                        detalle={"serie": t.serie, "bodega": datos.bodega}, ip=ctx.ip)
    return t


def registrar_evento(db: Session, ctx: Contexto, transformador_id: int, ev_in: EventoIn) -> EventoTransformador:
    if ev_in.client_uuid:  # idempotencia para sincronización sin conexión
        previo = db.scalar(select(EventoTransformador).where(EventoTransformador.client_uuid == ev_in.client_uuid))
        if previo:
            return previo
    t = db.execute(select(Transformador).where(Transformador.id == transformador_id).with_for_update()).scalar_one_or_none()
    if t is None:
        raise no_encontrado("Transformador")
    verificar_ambito(db, ctx, t)
    origenes, destino, permiso = TRANSICIONES[ev_in.tipo]
    if ev_in.tipo in ("HURTO", "SINIESTRO"):
        if not (ctx.permisos & PERMISOS_EXCEPCION):
            raise prohibido("No puede registrar hurto o siniestro")
    else:
        ctx.exige(permiso)
    if t.estado not in origenes:
        raise ErrorNegocio(f"Transición no permitida: {ev_in.tipo} desde el estado {t.estado}. Estados de origen "
                           f"permitidos: {', '.join(sorted(origenes))}", "transicion_invalida")
    if ev_in.materiales:  # materiales del catálogo homologado y vigente
        codigos = {m.material_codigo for m in ev_in.materiales}
        hoy = a_local(ahora()).date()
        validos = set(db.scalars(select(CatalogoMaterial.codigo).where(
            CatalogoMaterial.codigo.in_(codigos), CatalogoMaterial.vigente_desde <= hoy,
            or_(CatalogoMaterial.vigente_hasta.is_(None), CatalogoMaterial.vigente_hasta >= hoy))))
        if codigos - validos:
            raise ErrorNegocio(f"Materiales fuera del catálogo vigente: {', '.join(sorted(codigos - validos))}")
    fecha = ev_in.fecha or ahora()
    if fecha > ahora():
        raise ErrorNegocio("La fecha del evento no puede estar en el futuro")
    campos: dict[str, Any] = dict(
        fecha=fecha, client_uuid=ev_in.client_uuid, ot_id=ev_in.ot_id, cuadrilla_id=ev_in.cuadrilla_id,
        responsables=ev_in.responsables, lat=ev_in.lat, lon=ev_in.lon, gps_precision_m=ev_in.gps_precision_m,
        protecciones=ev_in.protecciones.model_dump(exclude_none=True) if ev_in.protecciones else None,
        mediciones=ev_in.mediciones.model_dump(exclude_none=True) if ev_in.mediciones else None,
        materiales=[m.model_dump() for m in ev_in.materiales] if ev_in.materiales else None,
        observacion=ev_in.observacion, datos=ev_in.datos,
    )
    if ev_in.ot_id and db.get(OT, ev_in.ot_id) is None:
        raise ErrorNegocio("La OT indicada no existe", "ot_inexistente")

    if ev_in.tipo == "RECEPCION_CONFORME":
        ingreso = _ultimo_evento(db, t, "INGRESO_BODEGA")
        if ingreso and ingreso.registrado_por == ctx.usuario.id:
            raise prohibido("Segregación de funciones: quien registró el ingreso no puede aprobar la recepción")
    elif ev_in.tipo == "RESERVA":
        if not ev_in.ot_id:
            raise ErrorNegocio("La reserva requiere la OT a la que se destina", "ot_requerida")
    elif ev_in.tipo == "INSTALACION":
        validar_fotos(db, "INSTALACION", ev_in.fotos)
        if ev_in.lat is None or ev_in.lon is None:
            raise ErrorNegocio("La instalación requiere las coordenadas GPS del dispositivo", "gps_requerido")
        reserva = _ultimo_evento(db, t, "RESERVA")
        if not ev_in.ot_id and reserva:
            campos["ot_id"] = reserva.ot_id
        punto = _resolver_punto(db, ev_in)
        if ev_in.declarar_banco and not punto.es_banco:
            punto.es_banco = True
            punto.max_transformadores = 3
        ctx.exige_ambito(zona_id=punto.zona_id, alimentador_id=punto.alimentador_id)
        validar_estructura(db, t, ev_in.estructura_codigo, punto.es_banco, fecha.date())
        ocup = ocupacion(db, punto.id, excluir=t.id)
        limite = punto.max_transformadores if punto.es_banco else 1
        if ocup >= limite:
            raise ErrorNegocio(f"El punto {punto.codigo} ya tiene {ocup} transformador(es) activo(s). Registre "
                               "primero el retiro o declare un banco de transformadores.", "punto_ocupado")
        punto.estructura_codigo = ev_in.estructura_codigo
        campos.update(punto_instalacion_id=punto.id, poste_id=punto.poste_id,
                      estructura_codigo=ev_in.estructura_codigo, alimentador_id=punto.alimentador_id,
                      subestacion_id=punto.subestacion_id, zona_id=punto.zona_id)
        t.punto_instalacion_id = punto.id
        t.bodega = None
        if punto.codigo_sig and not t.codigo_sig:
            pass  # el código SIG se asigna cuando el Área SIG lo registre (llega en la verificación)
    elif ev_in.tipo == "RETIRO":
        validar_fotos(db, "RETIRO", ev_in.fotos)
        punto = db.get(PuntoInstalacion, t.punto_instalacion_id) if t.punto_instalacion_id else None
        if punto:
            campos.update(punto_instalacion_id=punto.id, poste_id=punto.poste_id, alimentador_id=punto.alimentador_id,
                          subestacion_id=punto.subestacion_id, zona_id=punto.zona_id,
                          estructura_codigo=punto.estructura_codigo)
        t.punto_instalacion_id = None
        t.bodega = (ev_in.datos or {}).get("bodega", "Bodega de retirados")
    elif ev_in.tipo == "INGRESO_TALLER":
        validar_fotos(db, "INGRESO_TALLER", ev_in.fotos)
        t.bodega = None
    elif ev_in.tipo in ("HURTO", "SINIESTRO"):
        if not ev_in.observacion or len(ev_in.observacion) < 10:
            raise ErrorNegocio("Describa el hecho (denuncia, circunstancias) en la observación")
        if t.punto_instalacion_id:
            punto = db.get(PuntoInstalacion, t.punto_instalacion_id)
            campos.update(punto_instalacion_id=punto.id, poste_id=punto.poste_id,
                          alimentador_id=punto.alimentador_id, zona_id=punto.zona_id)
        t.punto_instalacion_id = None

    ev = _crear_evento(db, t, ev_in.tipo, ctx.usuario.id, estado_nuevo=destino, **campos)
    for f in ev_in.fotos:
        db.add(EventoFoto(evento_id=ev.id, archivo_id=f.archivo_id, tipo_foto=f.tipo))
    auditoria.registrar(db, f"TRAFO_{ev_in.tipo}", usuario=ctx.usuario, entidad="transformador", entidad_id=t.id,
                        detalle={"evento_id": ev.id, "estado": t.estado}, ip=ctx.ip)
    if ev_in.tipo in EVENTOS_REVISABLES:
        zona = campos.get("zona_id")
        notificar(db, usuarios_con_rol(db, "JEFE", zona), f"Movimiento por revisar: {ev_in.tipo.lower()}",
                  f"Transformador {t.serie}: {ev_in.tipo.replace('_', ' ').lower()}",
                  f"/transformadores/{t.id}")
    return ev


def recalcular_estado(db: Session, t: Transformador) -> None:
    """El estado actual se deriva del último evento válido (no anulado)."""
    anulados = set(db.scalars(select(EventoTransformador.anula_evento_id).where(
        EventoTransformador.transformador_id == t.id, EventoTransformador.anula_evento_id.is_not(None))))
    estado, punto = None, None
    for ev in db.scalars(select(EventoTransformador).where(EventoTransformador.transformador_id == t.id)
                         .order_by(EventoTransformador.fecha, EventoTransformador.id)):
        if ev.id in anulados or ev.tipo == "ANULACION" or not ev.estado_nuevo:
            continue
        estado = ev.estado_nuevo
        if ev.tipo in ("INSTALACION", "CARGA_INICIAL_SIG"):
            punto = ev.punto_instalacion_id
        elif ev.tipo in ("RETIRO", "HURTO", "SINIESTRO", "BAJA"):
            punto = None
    t.estado = estado or RECIBIDO
    t.punto_instalacion_id = punto if t.estado == INSTALADO else None


def anular_evento(db: Session, ctx: Contexto, transformador_id: int, datos: AnulacionIn) -> EventoTransformador:
    ctx.exige("trafo.anular_evento")
    t = obtener(db, ctx, transformador_id)
    ev = db.get(EventoTransformador, datos.evento_id)
    if ev is None or ev.transformador_id != t.id:
        raise no_encontrado("Evento")
    if ev.tipo in ("ANULACION", "CARGA_INICIAL_SIG", "BAJA"):
        raise ErrorNegocio("Este tipo de evento no se puede anular")
    if db.scalar(select(EventoTransformador.id).where(EventoTransformador.anula_evento_id == ev.id)):
        raise ErrorNegocio("El evento ya fue anulado")
    if ev.estado_nuevo:
        ultimo = db.scalar(select(EventoTransformador).where(
            EventoTransformador.transformador_id == t.id, EventoTransformador.estado_nuevo.is_not(None),
            EventoTransformador.tipo != "ANULACION",
            ~EventoTransformador.id.in_(select(EventoTransformador.anula_evento_id).where(
                EventoTransformador.anula_evento_id.is_not(None))),
        ).order_by(EventoTransformador.fecha.desc(), EventoTransformador.id.desc()).limit(1))
        if ultimo is None or ultimo.id != ev.id:
            raise ErrorNegocio("Solo se puede anular el último cambio de estado vigente; anule primero los posteriores")
    if ev.registrado_por == ctx.usuario.id and "trafo.aprobar_movimiento" not in ctx.permisos:
        raise prohibido("Una anulación requiere a un jefe distinto de quien registró el evento")
    anul = EventoTransformador(transformador_id=t.id, tipo="ANULACION", fecha=ahora(), anula_evento_id=ev.id,
                               motivo_anulacion=datos.motivo, registrado_por=ctx.usuario.id,
                               estado_anterior=t.estado)
    db.add(anul)
    db.flush()
    recalcular_estado(db, t)
    anul.estado_nuevo = None
    anul.datos = {"estado_resultante": t.estado}
    auditoria.registrar(db, "TRAFO_ANULACION", usuario=ctx.usuario, entidad="transformador", entidad_id=t.id,
                        detalle={"evento_anulado": ev.id, "motivo": datos.motivo}, ip=ctx.ip)
    return anul


def revisar_evento(db: Session, ctx: Contexto, evento_id: int, decision: str, comentario: str | None) -> Aprobacion:
    ctx.exige("trafo.aprobar_movimiento")
    ev = db.get(EventoTransformador, evento_id)
    if ev is None:
        raise no_encontrado("Evento")
    if ev.tipo not in EVENTOS_REVISABLES:
        raise ErrorNegocio("Este evento no requiere revisión")
    ctx.exige_ambito(zona_id=ev.zona_id, alimentador_id=ev.alimentador_id) if ev.zona_id else None
    if ev.registrado_por == ctx.usuario.id:
        raise prohibido("Segregación de funciones: no puede aprobar un movimiento que usted registró")
    if db.scalar(select(Aprobacion.id).where(Aprobacion.entidad == "evento_transformador",
                                             Aprobacion.entidad_id == ev.id)):
        raise ErrorNegocio("El movimiento ya fue revisado")
    ap = Aprobacion(entidad="evento_transformador", entidad_id=ev.id, nivel="JEFE", decision=decision,
                    comentario=comentario, usuario_id=ctx.usuario.id)
    db.add(ap)
    auditoria.registrar(db, "TRAFO_REVISION_MOVIMIENTO", usuario=ctx.usuario, entidad="evento_transformador",
                        entidad_id=ev.id, detalle={"decision": decision}, ip=ctx.ip)
    if decision != "APROBADO":
        notificar(db, [ev.registrado_por], "Movimiento observado",
                  f"El jefe observó el evento {ev.tipo} #{ev.id}: {comentario or ''}. Registre la corrección.",
                  f"/transformadores/{ev.transformador_id}", "ADVERTENCIA")
    return ap


# ---------------- Taller y baja ----------------
def registrar_prueba(db: Session, ctx: Contexto, transformador_id: int, datos: PruebaTallerIn) -> PruebaTaller:
    ctx.exige("trafo.taller")
    t = obtener(db, ctx, transformador_id)
    if t.estado != EN_TALLER:
        raise ErrorNegocio("Solo se registran pruebas de transformadores en taller")
    if datos.resultado == "PROPUESTA_BAJA" and not datos.informe_archivo_id:
        raise ErrorNegocio("La propuesta de baja requiere el informe de taller adjunto", "informe_requerido")
    p = PruebaTaller(transformador_id=t.id, fecha=ahora(), pruebas=datos.pruebas, diagnostico=datos.diagnostico,
                     resultado=datos.resultado, reparacion=datos.reparacion,
                     informe_archivo_id=datos.informe_archivo_id, registrado_por=ctx.usuario.id)
    db.add(p)
    if datos.aceite_rigidez_kv is not None:
        t.aceite_rigidez_kv = datos.aceite_rigidez_kv
        t.aceite_fecha_analisis = ahora()
    if datos.aceite_dga is not None:
        t.aceite_dga = datos.aceite_dga
        t.aceite_fecha_analisis = ahora()
    db.flush()
    if datos.resultado == "APROBADO":
        _crear_evento(db, t, "TALLER_APROBADO", ctx.usuario.id, estado_nuevo=DISPONIBLE,
                      datos={"prueba_taller_id": p.id}, observacion=datos.diagnostico)
        t.bodega = "Bodega principal"
    auditoria.registrar(db, "TRAFO_PRUEBA_TALLER", usuario=ctx.usuario, entidad="transformador", entidad_id=t.id,
                        detalle={"resultado": datos.resultado, "prueba_id": p.id}, ip=ctx.ip)
    return p


CAMPOS_ACEITE = ("metodo", "gestor_autorizado", "volumen_l")


def solicitar_baja(db: Session, ctx: Contexto, transformador_id: int, datos: SolicitudBajaIn) -> SolicitudBaja:
    if not (ctx.tiene("trafo.solicitar_baja") or ctx.tiene("trafo.aprobar_movimiento")):
        raise prohibido()
    t = obtener(db, ctx, transformador_id)
    if t.estado not in (EN_TALLER, HURTADO, SINIESTRADO):
        raise ErrorNegocio("La baja solo procede desde taller, o por hurto o siniestro", "baja_invalida")
    if datos.motivo == "TALLER":
        if t.estado != EN_TALLER:
            raise ErrorNegocio("El transformador no está en taller")
        p = db.get(PruebaTaller, datos.prueba_taller_id) if datos.prueba_taller_id else None
        if p is None or p.transformador_id != t.id or p.resultado != "PROPUESTA_BAJA":
            raise ErrorNegocio("La baja exige un informe de taller con resultado PROPUESTA_BAJA", "informe_requerido")
    faltan = [c for c in CAMPOS_ACEITE if not datos.disposicion_aceite.get(c)]
    if faltan and float(t.aceite_volumen_l or 1) > 0:
        raise ErrorNegocio("Registre la disposición del aceite: " + ", ".join(faltan), "aceite_requerido")
    if db.get(Archivo, datos.informe_archivo_id) is None:
        raise ErrorNegocio("El informe adjunto no existe")
    if db.scalar(select(SolicitudBaja.id).where(SolicitudBaja.transformador_id == t.id,
                                                SolicitudBaja.estado.in_(["PENDIENTE_JEFE", "PENDIENTE_DIRECTOR"]))):
        raise ErrorNegocio("Ya existe una solicitud de baja en trámite")
    s = SolicitudBaja(transformador_id=t.id, motivo=datos.motivo, prueba_taller_id=datos.prueba_taller_id,
                      informe_archivo_id=datos.informe_archivo_id, disposicion_aceite=datos.disposicion_aceite,
                      solicitado_por=ctx.usuario.id)
    db.add(s)
    db.flush()
    notificar(db, usuarios_con_rol(db, "JEFE"), "Baja de transformador por aprobar",
              f"Se solicita la baja del transformador {t.serie} ({datos.motivo}).", f"/transformadores/{t.id}")
    auditoria.registrar(db, "TRAFO_SOLICITUD_BAJA", usuario=ctx.usuario, entidad="transformador", entidad_id=t.id,
                        detalle={"solicitud_id": s.id}, ip=ctx.ip)
    return s


def resolver_baja(db: Session, ctx: Contexto, solicitud_id: int, decision: str, comentario: str | None) -> SolicitudBaja:
    s = db.get(SolicitudBaja, solicitud_id)
    if s is None:
        raise no_encontrado("Solicitud de baja")
    t = db.get(Transformador, s.transformador_id)
    if s.solicitado_por == ctx.usuario.id:
        raise prohibido("Segregación de funciones: quien solicita la baja no puede aprobarla")
    previas = list(db.scalars(select(Aprobacion).where(Aprobacion.entidad == "solicitud_baja",
                                                        Aprobacion.entidad_id == s.id)))
    if any(a.usuario_id == ctx.usuario.id for a in previas):
        raise prohibido("Las dos aprobaciones deben ser de personas distintas")
    if s.estado == "PENDIENTE_JEFE":
        ctx.exige("trafo.baja_jefe")
        nivel = "JEFE"
    elif s.estado == "PENDIENTE_DIRECTOR":
        ctx.exige("trafo.baja_director")
        nivel = "DIRECTOR"
    else:
        raise ErrorNegocio("La solicitud ya fue resuelta")
    db.add(Aprobacion(entidad="solicitud_baja", entidad_id=s.id, nivel=nivel, decision=decision,
                      comentario=comentario, usuario_id=ctx.usuario.id))
    if decision != "APROBADO":
        s.estado = "RECHAZADA"
    elif nivel == "JEFE":
        s.estado = "PENDIENTE_DIRECTOR"
        notificar(db, usuarios_con_rol(db, "DIRECTOR"), "Baja por aprobar (dirección)",
                  f"La jefatura aprobó la baja del transformador {t.serie}.", f"/transformadores/{t.id}")
    else:
        ev = _crear_evento(db, t, "BAJA", ctx.usuario.id, estado_nuevo=BAJA,
                           datos={"solicitud_baja_id": s.id, "motivo": s.motivo,
                                  "disposicion_aceite": s.disposicion_aceite})
        t.punto_instalacion_id = None
        t.bodega = None
        s.estado = "APROBADA"
        s.evento_id = ev.id
    auditoria.registrar(db, "TRAFO_BAJA_" + nivel, usuario=ctx.usuario, entidad="solicitud_baja", entidad_id=s.id,
                        detalle={"decision": decision}, ip=ctx.ip)
    return s


def editar_ficha(db: Session, ctx: Contexto, transformador_id: int, datos: FichaParcial) -> Transformador:
    ctx.exige("trafo.editar_ficha")
    t = obtener(db, ctx, transformador_id)
    cambios = {}
    for k, v in datos.model_dump(exclude_unset=True, exclude={"motivo"}).items():
        anterior = getattr(t, k)
        if anterior != v:
            cambios[k] = {"antes": str(anterior) if anterior is not None else None, "despues": v}
            setattr(t, k, v)
    if cambios:
        _crear_evento(db, t, "CORRECCION_FICHA", ctx.usuario.id, estado_nuevo=None,
                      datos={"cambios": cambios}, observacion=datos.motivo)
        auditoria.registrar(db, "TRAFO_EDITAR_FICHA", usuario=ctx.usuario, entidad="transformador", entidad_id=t.id,
                            detalle={"cambios": cambios, "motivo": datos.motivo}, ip=ctx.ip)
    return t


def comparar_perdidas(db: Session, t: Transformador) -> dict | None:
    """Compara las pérdidas del protocolo de fábrica con los máximos de NTE INEN 2114 (1F) o 2115 (3F).

    Para potencias no normalizadas se interpola linealmente entre las potencias vecinas de la tabla."""
    if t.tipo == "POTENCIA" or t.potencia_kva is None:
        return None
    hoy = a_local(ahora()).date()
    filas = db.scalars(select(CatalogoPerdidas).where(
        CatalogoPerdidas.fases == (1 if t.fases == 1 else 3), CatalogoPerdidas.vigente_desde <= hoy,
        or_(CatalogoPerdidas.vigente_hasta.is_(None), CatalogoPerdidas.vigente_hasta >= hoy))
        .order_by(CatalogoPerdidas.potencia_kva)).all()
    if not filas:
        return None
    kva = float(t.potencia_kva)
    pts = [(float(f.potencia_kva), float(f.perdidas_vacio_max_w), float(f.perdidas_carga_max_w)) for f in filas]
    if kva < pts[0][0] or kva > pts[-1][0]:
        return {"norma": filas[0].norma, "aplica": False,
                "motivo": f"{kva:g} kVA está fuera del rango de la tabla ({pts[0][0]:g}–{pts[-1][0]:g} kVA)"}
    exacta = next((p for p in pts if p[0] == kva), None)
    if exacta:
        vacio_max, carga_max, interpolado = exacta[1], exacta[2], False
    else:
        a = max(p for p in pts if p[0] < kva)
        b = min(p for p in pts if p[0] > kva)
        r = (kva - a[0]) / (b[0] - a[0])
        vacio_max, carga_max, interpolado = a[1] + r * (b[1] - a[1]), a[2] + r * (b[2] - a[2]), True

    def evaluar(real, maximo):
        if real is None:
            return {"real_w": None, "max_w": round(maximo, 1), "cumple": None, "exceso_pct": None}
        real = float(real)
        return {"real_w": real, "max_w": round(maximo, 1), "cumple": real <= maximo,
                "exceso_pct": round((real / maximo - 1) * 100, 1)}

    return {"norma": filas[0].norma, "aplica": True, "interpolado": interpolado, "fuente": filas[0].fuente,
            "vacio": evaluar(t.perdidas_vacio_w, vacio_max), "carga": evaluar(t.perdidas_carga_w, carga_max)}
