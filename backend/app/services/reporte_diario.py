"""Módulo 4 — Reporte diario de Operaciones (formato "Reporte de trabajos diario – Operaciones")."""
from __future__ import annotations

import io
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import auditoria, parametros
from app.core.archivos import backend as backend_archivos
from app.core.utilidades import (
    ErrorNegocio,
    a_local,
    no_encontrado,
    notificar,
    prohibido,
    punto_en_poligono,
    siguiente,
    usuarios_con_rol,
)
from app.db import ahora
from app.models import (
    OT,
    Aprobacion,
    Archivo,
    AsignacionMaterial,
    CatalogoActividad,
    CatalogoMaterial,
    Cuadrilla,
    Incidente,
    Persona,
    Poste,
    ReporteActividad,
    ReporteConfirmacion,
    ReporteDiario,
    ReporteMaterial,
    Transformador,
    Zona,
)
from app.schemas.operaciones import DecisionReporte, ReporteIn
from app.schemas.transformadores import EventoIn
from app.security.deps import Contexto
from app.services import transformadores as srv_trafo

EDITABLES = {"BORRADOR", "DEVUELTO"}


def persona_de(db: Session, ctx: Contexto) -> Persona | None:
    return db.get(Persona, ctx.usuario.persona_id) if ctx.usuario.persona_id else None


def _verificar_acceso(db: Session, ctx: Contexto, r: ReporteDiario, escritura: bool = False) -> None:
    if escritura:
        ctx.exige("reporte.registrar")
        p = persona_de(db, ctx)
        if p is None or p.cuadrilla_id != r.cuadrilla_id:
            raise prohibido("Solo la cuadrilla del reporte puede editarlo")
    else:
        p = persona_de(db, ctx)
        if not (p and p.cuadrilla_id == r.cuadrilla_id):
            ctx.exige("reporte.ver")
            ctx.exige_ambito(zona_id=r.zona_id)


def guardar(db: Session, ctx: Contexto, datos: ReporteIn, reporte_id: int | None = None) -> ReporteDiario:
    ctx.exige("reporte.registrar")
    if reporte_id is None and datos.client_uuid:
        previo = db.scalar(select(ReporteDiario).where(ReporteDiario.client_uuid == datos.client_uuid))
        if previo:
            reporte_id = previo.id
    cuad = db.get(Cuadrilla, datos.cuadrilla_id)
    if cuad is None:
        raise no_encontrado("Cuadrilla")
    p = persona_de(db, ctx)
    if p is None or p.cuadrilla_id != cuad.id:
        raise prohibido("Solo los integrantes de la cuadrilla pueden llenar su reporte")
    integrantes = {datos.jefe_guardia_id: "JEFE_GUARDIA"}
    if datos.liniero1_id:
        integrantes[datos.liniero1_id] = "LINIERO_1_CONDUCTOR"
    if datos.liniero2_id:
        integrantes[datos.liniero2_id] = "LINIERO_2"
    for pid in integrantes:
        per = db.get(Persona, pid)
        if per is None or not per.activo:
            raise ErrorNegocio(f"La persona {pid} no existe o está inactiva")
    if reporte_id:
        r = db.get(ReporteDiario, reporte_id)
        if r is None:
            raise no_encontrado("Reporte")
        _verificar_acceso(db, ctx, r, escritura=True)
        if r.estado not in EDITABLES:
            raise ErrorNegocio(f"El reporte está {r.estado} y no se puede modificar")
        bloqueadas = [a for a in r.actividades if a.eventos_generados]
        for a in list(r.actividades):
            if not a.eventos_generados:
                r.actividades.remove(a)
        db.flush()
    else:
        r = ReporteDiario(client_uuid=datos.client_uuid, unidad=get_settings().nombre_unidad, zona_id=cuad.zona_id,
                          cuadrilla_id=cuad.id, creado_por=ctx.usuario.id, fecha=datos.fecha,
                          jefe_guardia_id=datos.jefe_guardia_id)
        db.add(r)
        bloqueadas = []
    r.fecha, r.jefe_guardia_id = datos.fecha, datos.jefe_guardia_id
    r.liniero1_id, r.liniero2_id = datos.liniero1_id, datos.liniero2_id
    r.hora_inicio, r.hora_fin = datos.hora_inicio, datos.hora_fin
    if datos.firma_archivo_id != r.firma_archivo_id:
        _validar_firma(db, ctx, datos.firma_archivo_id)
        r.firma_archivo_id = datos.firma_archivo_id
    db.flush()
    # Integrantes del día con confirmación individual
    actuales = {c.persona_id: c for c in r.confirmaciones}
    for pid, rol in integrantes.items():
        if pid not in actuales:
            r.confirmaciones.append(ReporteConfirmacion(persona_id=pid, rol_en_cuadrilla=rol))
    for pid, c in actuales.items():
        if pid not in integrantes:
            r.confirmaciones.remove(c)
    claves_bloq = {(a.actividad_id, a.hora_inicio) for a in bloqueadas}
    for a_in in datos.actividades:
        act = db.scalar(select(CatalogoActividad).where(CatalogoActividad.codigo == a_in.actividad_codigo))
        if act is None:
            raise ErrorNegocio(f"La actividad {a_in.actividad_codigo} no existe en el catálogo")
        if (act.id, a_in.hora_inicio) in claves_bloq:
            continue  # ya generó eventos; no se reemplaza
        poste = db.scalar(select(Poste).where(Poste.codigo == a_in.poste_codigo)) if a_in.poste_codigo else None
        a = ReporteActividad(
            ot_id=a_in.ot_id, actividad_id=act.id, detalle=a_in.detalle, hora_inicio=a_in.hora_inicio,
            hora_fin=a_in.hora_fin, direccion=a_in.direccion or (f"{poste.direccion}, {poste.sector}" if poste else None),
            tramite=a_in.tramite, incidente_id=a_in.incidente_id, poste_id=poste.id if poste else None,
            poste_codigo=a_in.poste_codigo, lat=a_in.lat, lon=a_in.lon, gps_precision_m=a_in.gps_precision_m,
            transformador_instalado_serie=a_in.transformador_instalado_serie,
            transformador_retirado_serie=a_in.transformador_retirado_serie, estructura_codigo=a_in.estructura_codigo,
            datos_evento={"protecciones": a_in.protecciones.model_dump(exclude_none=True) if a_in.protecciones else None,
                          "mediciones": a_in.mediciones.model_dump(exclude_none=True) if a_in.mediciones else None,
                          "fotos_evento": [f.model_dump() for f in a_in.fotos_evento],
                          "fotos_retiro": [f.model_dump() for f in a_in.fotos_retiro],
                          "declarar_banco": a_in.declarar_banco},
            fotos=a_in.fotos)
        for m in a_in.materiales:
            mat = db.scalar(select(CatalogoMaterial).where(CatalogoMaterial.codigo == m.material_codigo))
            if mat is None:
                raise ErrorNegocio(f"El material {m.material_codigo} no existe en el catálogo")
            a.materiales.append(ReporteMaterial(material_id=mat.id, tipo=m.tipo, cantidad=m.cantidad,
                                                transformador_serie=m.transformador_serie))
        r.actividades.append(a)
    db.flush()
    auditoria.registrar(db, "REPORTE_GUARDAR", usuario=ctx.usuario, entidad="reporte_diario", entidad_id=r.id,
                        ip=ctx.ip)
    return r


def validar(db: Session, r: ReporteDiario) -> list[str]:
    """Validaciones del envío: poste existente, coordenadas en el área de concesión, cantidades coherentes,
    materiales de bodega asignados a la cuadrilla y horarios."""
    errores = []
    poligono = parametros.obtener(db, "reporte.area_concesion")
    if not r.actividades:
        errores.append("El reporte no tiene actividades")
    for i, a in enumerate(r.actividades, 1):
        act = db.get(CatalogoActividad, a.actividad_id)
        pref = f"Actividad {i} ({act.codigo})"
        if a.poste_codigo and a.poste_id is None:
            errores.append(f"{pref}: el poste {a.poste_codigo} no existe en la copia del SIG")
        if a.lat is not None and a.lon is not None and not punto_en_poligono(float(a.lat), float(a.lon), poligono):
            errores.append(f"{pref}: las coordenadas están fuera del área de concesión")
        if a.hora_fin and a.hora_fin <= a.hora_inicio:
            errores.append(f"{pref}: la hora de fin debe ser posterior a la de inicio")
        loc = a_local(a.hora_inicio).date()
        if abs((loc - r.fecha).days) > 1:
            errores.append(f"{pref}: la hora no corresponde a la fecha del reporte")
        if a.ot_id:
            ot = db.get(OT, a.ot_id)
            if ot is None or (ot.cuadrilla_id and ot.cuadrilla_id != r.cuadrilla_id):
                errores.append(f"{pref}: la OT no está asignada a esta cuadrilla")
        if act.evento_transformador in ("INSTALACION", "CAMBIO") and not a.transformador_instalado_serie:
            errores.append(f"{pref}: indique la serie del transformador instalado")
        if act.evento_transformador in ("RETIRO", "CAMBIO") and not a.transformador_retirado_serie:
            errores.append(f"{pref}: indique la serie del transformador retirado")
        if act.evento_transformador and not a.poste_id:
            errores.append(f"{pref}: las actividades con transformador requieren el poste")
        for m in a.materiales:
            mat = db.get(CatalogoMaterial, m.material_id)
            if mat.es_transformador and not m.transformador_serie:
                errores.append(f"{pref}: el transformador como material debe tomarse del inventario por serie")
            if mat.unidad.lower() in ("u", "unidad", "und") and float(m.cantidad) != int(m.cantidad):
                errores.append(f"{pref}: la cantidad de {mat.codigo} debe ser un número entero")
    # Materiales nuevos: no se puede usar más de lo asignado por bodega a la cuadrilla
    usados: dict[int, float] = defaultdict(float)
    for a in r.actividades:
        for m in a.materiales:
            if m.tipo == "NUEVO":
                usados[m.material_id] += float(m.cantidad)
    for mid, cant in usados.items():
        mat = db.get(CatalogoMaterial, mid)
        if mat.es_transformador:
            continue
        asignado = float(db.scalar(select(func.coalesce(func.sum(AsignacionMaterial.cantidad), 0)).where(
            AsignacionMaterial.cuadrilla_id == r.cuadrilla_id, AsignacionMaterial.material_id == mid)) or 0)
        consumido = float(db.scalar(
            select(func.coalesce(func.sum(ReporteMaterial.cantidad), 0))
            .join(ReporteActividad, ReporteActividad.id == ReporteMaterial.actividad_id)
            .join(ReporteDiario, ReporteDiario.id == ReporteActividad.reporte_id)
            .where(ReporteDiario.cuadrilla_id == r.cuadrilla_id, ReporteDiario.id != r.id,
                   ReporteDiario.estado.in_(["ENVIADO", "REVISADO", "APROBADO"]),
                   ReporteMaterial.material_id == mid, ReporteMaterial.tipo == "NUEVO")) or 0)
        if consumido + cant > asignado + 1e-9:
            errores.append(f"Material {mat.codigo}: se reportan {cant:g} {mat.unidad} nuevos pero la cuadrilla solo "
                           f"tiene {asignado - consumido:g} asignados por bodega")
    return errores


def _generar_eventos(db: Session, ctx: Contexto, r: ReporteDiario) -> None:
    """Si la actividad es instalación, retiro o cambio de transformador se crea el evento del módulo 1."""
    for a in r.actividades:
        act = db.get(CatalogoActividad, a.actividad_id)
        if not act.evento_transformador or a.eventos_generados:
            continue
        de = a.datos_evento or {}
        base = dict(ot_id=a.ot_id, cuadrilla_id=r.cuadrilla_id, poste_id=a.poste_id, lat=a.lat, lon=a.lon,
                    gps_precision_m=a.gps_precision_m, responsables=_responsables(db, r),
                    observacion=f"Reporte diario {r.hoja_numero}: {a.detalle or act.descripcion}")
        generados = []
        if act.evento_transformador in ("RETIRO", "CAMBIO"):
            t = db.scalar(select(Transformador).where(Transformador.serie == a.transformador_retirado_serie))
            if t is None:
                raise ErrorNegocio(f"No existe el transformador retirado {a.transformador_retirado_serie}")
            fotos = de.get("fotos_retiro") or de.get("fotos_evento") or []
            ev = srv_trafo.registrar_evento(db, ctx, t.id, EventoIn(
                tipo="RETIRO", fecha=a.hora_inicio, fotos=fotos, mediciones=de.get("mediciones"), **base))
            generados.append(ev.id)
        if act.evento_transformador in ("INSTALACION", "CAMBIO"):
            t = db.scalar(select(Transformador).where(Transformador.serie == a.transformador_instalado_serie))
            if t is None:
                raise ErrorNegocio(f"No existe el transformador instalado {a.transformador_instalado_serie} en el "
                                   "inventario")
            ev = srv_trafo.registrar_evento(db, ctx, t.id, EventoIn(
                tipo="INSTALACION", fecha=a.hora_fin or a.hora_inicio, fotos=de.get("fotos_evento") or [],
                estructura_codigo=a.estructura_codigo, protecciones=de.get("protecciones"),
                mediciones=de.get("mediciones"), declarar_banco=bool(de.get("declarar_banco")), **base))
            generados.append(ev.id)
        a.eventos_generados = generados


def _responsables(db: Session, r: ReporteDiario) -> list[str]:
    ids = [r.jefe_guardia_id, r.liniero1_id, r.liniero2_id]
    return [db.get(Persona, i).nombres for i in ids if i]


def enviar(db: Session, ctx: Contexto, reporte_id: int) -> ReporteDiario:
    r = db.get(ReporteDiario, reporte_id)
    if r is None:
        raise no_encontrado("Reporte")
    _verificar_acceso(db, ctx, r, escritura=True)
    if r.estado not in EDITABLES:
        raise ErrorNegocio(f"El reporte ya está {r.estado}")
    errores = validar(db, r)
    if errores:
        raise ErrorNegocio("No se puede enviar: " + " | ".join(errores), "validacion_reporte")
    if not r.hoja_numero:
        unidad = get_settings().codigo_unidad
        n = siguiente(db, f"hoja:{unidad}:{r.fecha.isoformat()}")
        r.hoja_numero = f"{unidad}-{r.fecha:%Y%m%d}-{n:03d}"
    _generar_eventos(db, ctx, r)
    p = persona_de(db, ctx)
    for c in r.confirmaciones:  # quien envía confirma su participación
        if p and c.persona_id == p.id and not c.confirmado_en:
            c.confirmado_en, c.confirmado_por_usuario = ahora(), ctx.usuario.id
    r.estado, r.enviado_en = "ENVIADO", ahora()
    auditoria.registrar(db, "REPORTE_ENVIAR", usuario=ctx.usuario, entidad="reporte_diario", entidad_id=r.id,
                        detalle={"hoja": r.hoja_numero}, ip=ctx.ip)
    notificar(db, usuarios_con_rol(db, "JEFE", r.zona_id), "Reporte diario por revisar",
              f"Hoja {r.hoja_numero} de la cuadrilla {db.get(Cuadrilla, r.cuadrilla_id).codigo}",
              f"/reportes/{r.id}")
    return r


def confirmar(db: Session, ctx: Contexto, reporte_id: int) -> ReporteConfirmacion:
    r = db.get(ReporteDiario, reporte_id)
    if r is None:
        raise no_encontrado("Reporte")
    p = persona_de(db, ctx)
    c = next((c for c in r.confirmaciones if p and c.persona_id == p.id), None)
    if c is None:
        raise prohibido("Usted no figura como integrante de este reporte")
    c.confirmado_en, c.confirmado_por_usuario = ahora(), ctx.usuario.id
    auditoria.registrar(db, "REPORTE_CONFIRMAR", usuario=ctx.usuario, entidad="reporte_diario", entidad_id=r.id)
    return c


def decidir(db: Session, ctx: Contexto, reporte_id: int, d: DecisionReporte) -> ReporteDiario:
    ctx.exige("reporte.aprobar")
    r = db.get(ReporteDiario, reporte_id)
    if r is None:
        raise no_encontrado("Reporte")
    ctx.exige_ambito(zona_id=r.zona_id)
    p = persona_de(db, ctx)
    if r.creado_por == ctx.usuario.id or (p and p.id in {c.persona_id for c in r.confirmaciones}):
        raise prohibido("Segregación de funciones: no puede revisar un reporte en el que participó")
    if r.estado not in ("ENVIADO", "REVISADO"):
        raise ErrorNegocio(f"El reporte está {r.estado}")
    if d.decision == "DEVUELTO" and not d.observacion:
        raise ErrorNegocio("La devolución requiere una observación")
    if d.decision == "APROBADO":
        pendientes = [c for c in r.confirmaciones if not c.confirmado_en]
        if pendientes:
            nombres = ", ".join(db.get(Persona, c.persona_id).nombres for c in pendientes)
            raise ErrorNegocio(f"Faltan confirmaciones de integrantes: {nombres}", "confirmaciones_pendientes")
        r.aprobado_por, r.aprobado_en = ctx.usuario.id, ahora()
    r.revisado_por = ctx.usuario.id
    r.estado = d.decision
    r.observacion_revision = d.observacion
    db.add(Aprobacion(entidad="reporte_diario", entidad_id=r.id, nivel="JEFE", decision=d.decision,
                      comentario=d.observacion, usuario_id=ctx.usuario.id))
    auditoria.registrar(db, "REPORTE_" + d.decision, usuario=ctx.usuario, entidad="reporte_diario", entidad_id=r.id,
                        ip=ctx.ip)
    if d.decision == "DEVUELTO":
        notificar(db, [r.creado_por], "Reporte devuelto", f"Hoja {r.hoja_numero}: {d.observacion}",
                  f"/reportes/{r.id}", "ADVERTENCIA")
    return r


# ---------------- PDF con el diseño del formato actual ----------------
def _validar_firma(db: Session, ctx: Contexto, archivo_id: int | None) -> None:
    """La firma del jefe de guardia es una imagen capturada en pantalla por quien registra el reporte."""
    if archivo_id is None:
        return
    a = db.get(Archivo, archivo_id)
    if a is None or a.anulado or not a.tipo_mime.startswith("image/") or a.bucket != "documentos" or a.usuario_id != ctx.usuario.id:
        raise ErrorNegocio("La firma no es válida: debe capturarse en pantalla desde este usuario")


def pdf(db: Session, r: ReporteDiario) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Image as RLImage
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=10 * mm, rightMargin=10 * mm,
                            topMargin=10 * mm, bottomMargin=10 * mm,
                            title=f"Reporte de trabajos diario {r.hoja_numero or ''}")
    est = getSampleStyleSheet()
    peq = est["BodyText"].clone("peq", fontSize=7, leading=8)
    cuad = db.get(Cuadrilla, r.cuadrilla_id)
    zona = db.get(Zona, r.zona_id)

    def nom(pid):
        return db.get(Persona, pid).nombres if pid else ""

    horario = ""
    if r.hora_inicio:
        horario = f"{a_local(r.hora_inicio):%H:%M} – {a_local(r.hora_fin):%H:%M}" if r.hora_fin else f"{a_local(r.hora_inicio):%H:%M}"
    cab = Table([
        [Paragraph("<b>CNEL EP</b><br/>Unidad de Negocio Milagro", est["BodyText"]),
         Paragraph("<b>REPORTE DE TRABAJOS DIARIO – OPERACIONES</b>", est["Title"]),
         Paragraph(f"<b>Hoja N°</b> {r.hoja_numero or 'BORRADOR'}", est["BodyText"])],
        [f"Fecha: {r.fecha:%d/%m/%Y}", f"Horario: {horario}", f"Unidad: {r.unidad}   Zona: {zona.nombre}"],
        [f"Cuadrilla: {cuad.codigo} – {cuad.nombre}", f"Vehículo: {cuad.vehiculo_placa or ''}", f"Estado: {r.estado}"],
    ], colWidths=[80 * mm, 120 * mm, 77 * mm])
    cab.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                             ("FONTSIZE", (0, 1), (-1, -1), 8)]))
    filas = [["N° OT", "Actividades", "Dirección / territorio", "N° trámite / INC / cell", "N° poste",
              "Coord. X (lat)", "Coord. Y (lon)", "Hora", "Materiales retirados", "Reutilizados", "Nuevos"]]
    for a in r.actividades:
        act = db.get(CatalogoActividad, a.actividad_id)
        ot = db.get(OT, a.ot_id) if a.ot_id else None
        inc = db.get(Incidente, a.incidente_id) if a.incidente_id else None
        mats = defaultdict(list)
        for m in a.materiales:
            mat = db.get(CatalogoMaterial, m.material_id)
            txt = f"{float(m.cantidad):g} {mat.unidad} {mat.descripcion}"
            if m.transformador_serie:
                txt += f" (serie {m.transformador_serie})"
            mats[m.tipo].append(txt)
        hora = f"{a_local(a.hora_inicio):%H:%M}" + (f"–{a_local(a.hora_fin):%H:%M}" if a.hora_fin else "")
        filas.append([ot.id_origen if ot else "", Paragraph(f"{act.descripcion}. {a.detalle or ''}", peq),
                      Paragraph(a.direccion or "", peq), (inc.codigo if inc else a.tramite) or "",
                      a.poste_codigo or "", f"{float(a.lat):.6f}" if a.lat is not None else "",
                      f"{float(a.lon):.6f}" if a.lon is not None else "", hora,
                      Paragraph("<br/>".join(mats["RETIRADO"]), peq), Paragraph("<br/>".join(mats["REUTILIZADO"]), peq),
                      Paragraph("<br/>".join(mats["NUEVO"]), peq)])
    tabla = Table(filas, repeatRows=1, colWidths=[24 * mm, 45 * mm, 34 * mm, 22 * mm, 18 * mm, 18 * mm, 18 * mm,
                                                  16 * mm, 28 * mm, 26 * mm, 28 * mm])
    tabla.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.black), ("FONTSIZE", (0, 0), (-1, -1), 7),
                               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dde6f0")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    conf = {c.persona_id: c for c in r.confirmaciones}

    def firma(pid, titulo, imagen=None):
        c = conf.get(pid)
        estado = f"Confirmado {a_local(c.confirmado_en):%d/%m %H:%M}" if c and c.confirmado_en else "Sin confirmar"
        texto = Paragraph(f"{'' if imagen else '<br/><br/>'}______________________<br/><b>{titulo}</b><br/>{nom(pid)}<br/>{estado}", peq)
        return [imagen, texto] if imagen else texto

    img_firma = None
    if r.firma_archivo_id:
        arch = db.get(Archivo, r.firma_archivo_id)
        if arch and not arch.anulado:
            try:
                img_firma = RLImage(io.BytesIO(backend_archivos().leer(arch.bucket, arch.clave)), width=45 * mm, height=14 * mm,
                                    kind="proportional")
            except Exception:  # noqa: BLE001 — el PDF se genera aunque el almacenamiento no responda
                img_firma = None

    firmas = Table([[firma(r.jefe_guardia_id, "Jefe de guardia", img_firma), firma(r.liniero1_id, "Liniero 1 – conductor"),
                     firma(r.liniero2_id, "Liniero 2 – no conductor"),
                     Paragraph(f"<br/><br/>______________________<br/><b>Revisado por</b><br/>"
                               f"{'Aprobado ' + a_local(r.aprobado_en).strftime('%d/%m/%Y %H:%M') if r.aprobado_en else ''}",
                               peq)]], colWidths=[69 * mm] * 4)
    elementos = [cab, Spacer(1, 4 * mm), tabla, Spacer(1, 6 * mm), firmas]
    if r.observacion_revision:
        elementos += [Spacer(1, 3 * mm), Paragraph(f"<b>Observación de revisión:</b> {r.observacion_revision}", peq)]
    doc.build(elementos)
    return buf.getvalue()
