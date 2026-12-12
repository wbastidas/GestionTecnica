"""Control de estado y avance documental de los procesos de contratación pública (LOSNCP / RGLOSNCP).

Reglas:
- Las etapas se recorren en orden. Para pasar a la siguiente, todos los documentos obligatorios de la etapa actual
  deben estar aprobados (o marcados como no aplicables, si son opcionales).
- Quien carga un documento no lo aprueba (segregación de funciones).
- No se adjudica con un reclamo o una supervisión del SERCOP en curso (RG 111).
- La cancelación solo procede antes de la presentación de ofertas (LOSNCP 32).
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import archivos, auditoria
from app.core.utilidades import ErrorNegocio, a_local, no_encontrado, notificar, prohibido, siguiente, usuarios_con_rol
from app.db import ahora
from app.models import Archivo, ProcesoContratacion, ProcesoDocumento, ProcesoEtapa, Secuencia, Usuario
from app.services import contratacion_catalogo as cat

ABIERTOS = ("EN_PREPARACION", "EN_CURSO")
LISTOS = ("APROBADO", "NO_APLICA")
RE_CPC = re.compile(r"^[0-9][0-9.]{3,19}$")
RE_RUC = re.compile(r"^[0-9]{13}$")


def hoy() -> date:
    return a_local(ahora()).date()


# ---------------------------------------------------------------------------------------------------------------
# Creación
# ---------------------------------------------------------------------------------------------------------------
def validar_datos(d: dict[str, Any]) -> cat.Procedimiento:
    p = cat.PROCEDIMIENTOS.get(d.get("procedimiento") or "")
    if p is None:
        raise ErrorNegocio("Procedimiento desconocido. Los vigentes son: " + ", ".join(
            x.nombre for x in cat.PROCEDIMIENTOS.values()) + ". Menor cuantía, cotización y lista corta ya no existen.")
    tipo = d.get("tipo_objeto")
    if tipo not in cat.TIPOS_OBJETO:
        raise ErrorNegocio("Tipo de objeto inválido (bien, servicio, obra o consultoría)")
    if tipo not in p.objetos:
        motivo = {
            "SUBASTA": "La subasta inversa no procede para obras ni consultoría (RG 257-258)",
            "CATALOGO": "El catálogo electrónico es solo para bienes y servicios (LOSNCP 43-46)",
            "CONSULTORIA": "El concurso público es solo para consultoría (LOSNCP 42)",
            "PRECIO_FIJO": "El contrato integral por precio fijo es solo para obras (LOSNCP 54)",
            "FERIA_INCLUSIVA": "La feria inclusiva no aplica a obras ni consultoría (RG 274)",
            "LICITACION": "La consultoría se contrata por concurso público (LOSNCP 42)",
        }.get(p.codigo, f"{p.nombre} no admite {cat.TIPOS_OBJETO[tipo].lower()}")
        raise ErrorNegocio(motivo)
    pr = d.get("presupuesto_referencial")
    if pr is not None and float(pr) < 0:
        raise ErrorNegocio("El presupuesto referencial no puede ser negativo")
    if p.exige_presupuesto and (pr is None or float(pr) <= 0):
        raise ErrorNegocio("Indique el presupuesto referencial sin impuestos (RG 75)")
    if p.monto_max is not None and pr is not None and float(pr) > p.monto_max:
        raise ErrorNegocio(f"{p.nombre}: el presupuesto no puede superar USD {p.monto_max:,.0f} ({p.base})")
    if p.requiere_categoria and d.get("categoria_especial") not in cat.CATEGORIAS_ESPECIAL:
        raise ErrorNegocio("Indique la categoría de régimen especial (LOSNCP 38, numerales 1 a 9)")
    cpc = d.get("cpc")
    if cpc and not RE_CPC.match(cpc):
        raise ErrorNegocio("El CPC solo admite dígitos y puntos")
    return p


def crear(db: Session, ctx, d: dict[str, Any]) -> ProcesoContratacion:
    if d.get("client_uuid"):
        previo = db.scalar(select(ProcesoContratacion).where(ProcesoContratacion.client_uuid == d["client_uuid"]))
        if previo:
            return previo
    p = validar_datos(d)
    responsable = d.get("responsable_id") or ctx.usuario.id
    if responsable != ctx.usuario.id:
        u = db.get(Usuario, responsable)
        if u is None or not u.activo:
            raise ErrorNegocio("El responsable debe ser un usuario activo")
    anio = d.get("anio") or hoy().year
    pr = float(d["presupuesto_referencial"]) if d.get("presupuesto_referencial") is not None else 0.0
    proc = ProcesoContratacion(
        codigo=f"CP-{anio}-{siguiente(db, f'contratacion:{anio}'):04d}", codigo_portal=d.get("codigo_portal"),
        objeto=d["objeto"].strip(), tipo_objeto=d["tipo_objeto"], procedimiento=p.codigo,
        categoria_especial=d.get("categoria_especial") if p.requiere_categoria else None, cpc=d.get("cpc"),
        presupuesto_referencial=d.get("presupuesto_referencial"), anio=anio,
        unidad_requirente=d["unidad_requirente"].strip(), responsable_id=responsable, client_uuid=d.get("client_uuid"),
        creado_por=ctx.usuario.id)
    db.add(proc)
    db.flush()
    plantilla = cat.plantilla(p.codigo, proc.tipo_objeto, pr)
    for i, e in enumerate(plantilla.etapas):
        db.add(ProcesoEtapa(proceso_id=proc.id, estado="EN_CURSO" if i == 0 else "PENDIENTE",
                            fecha_inicio=ahora() if i == 0 else None, **e))
    for doc in plantilla.documentos:
        db.add(ProcesoDocumento(proceso_id=proc.id, **doc))
    proc.etapa_actual = plantilla.etapas[0]["codigo"]
    proc.fase = plantilla.etapas[0]["fase"]
    db.flush()
    auditoria.registrar(db, "CONTRATACION_CREAR", usuario=ctx.usuario, entidad="proceso_contratacion",
                        entidad_id=proc.id, detalle={"codigo": proc.codigo, "procedimiento": p.codigo,
                                                     "presupuesto": pr}, ip=ctx.ip)
    return proc


def actualizar(db: Session, ctx, proc: ProcesoContratacion, d: dict[str, Any]) -> None:
    """Datos generales editables mientras el proceso esté abierto (el procedimiento y el objeto no cambian)."""
    _abierto(proc)
    cambios = {}
    for k in ("codigo_portal", "cpc", "unidad_requirente", "responsable_id"):
        if k in d and d[k] != getattr(proc, k):
            if k == "cpc" and d[k] and not RE_CPC.match(d[k]):
                raise ErrorNegocio("El CPC solo admite dígitos y puntos")
            cambios[k] = [getattr(proc, k), d[k]]
            setattr(proc, k, d[k])
    if "presupuesto_referencial" in d and d["presupuesto_referencial"] != proc.presupuesto_referencial:
        if proc.fase != "PREPARATORIA":
            raise ErrorNegocio("El presupuesto referencial no cambia después de la convocatoria (LOSNCP 28)")
        validar_datos({"procedimiento": proc.procedimiento, "tipo_objeto": proc.tipo_objeto,
                       "presupuesto_referencial": d["presupuesto_referencial"],
                       "categoria_especial": proc.categoria_especial, "cpc": proc.cpc})
        cambios["presupuesto_referencial"] = [proc.presupuesto_referencial, d["presupuesto_referencial"]]
        proc.presupuesto_referencial = d["presupuesto_referencial"]
        _ajustar_comision(db, proc)
    if cambios:
        auditoria.registrar(db, "CONTRATACION_EDITAR", usuario=ctx.usuario, entidad="proceso_contratacion",
                            entidad_id=proc.id, detalle={k: [str(a), str(b)] for k, (a, b) in cambios.items()}, ip=ctx.ip)


def _ajustar_comision(db: Session, proc: ProcesoContratacion) -> None:
    """Si el presupuesto cruza USD 100 000, cambia el documento de comisión técnica o servidor responsable."""
    pr = float(proc.presupuesto_referencial or 0)
    p = cat.PROCEDIMIENTOS[proc.procedimiento]
    for e in p.etapas:
        for doc in e.docs:
            if doc.condicion not in ("comision", "sin_comision"):
                continue
            fila = db.scalar(select(ProcesoDocumento).where(ProcesoDocumento.proceso_id == proc.id,
                                                            ProcesoDocumento.codigo == doc.codigo))
            corresponde = cat.aplica(doc, proc.tipo_objeto, pr)
            if corresponde and fila is None:
                orden = db.scalar(select(func.max(ProcesoDocumento.orden)).where(
                    ProcesoDocumento.proceso_id == proc.id)) or 0
                db.add(ProcesoDocumento(proceso_id=proc.id, etapa_codigo=e.codigo, orden=orden + 1, codigo=doc.codigo,
                                        nombre=doc.nombre, base_legal=doc.base, obligatorio=doc.obligatorio))
            elif not corresponde and fila is not None:
                if fila.estado == "APROBADO":
                    raise ErrorNegocio(f"El documento «{fila.nombre}» ya fue aprobado; no se puede cambiar el monto")
                fila.estado, fila.obligatorio = "NO_APLICA", False
                fila.observacion = "No corresponde con el presupuesto vigente (RG 88)"
    db.flush()


# ---------------------------------------------------------------------------------------------------------------
# Documentos
# ---------------------------------------------------------------------------------------------------------------
def _abierto(proc: ProcesoContratacion) -> None:
    if proc.estado not in ABIERTOS:
        raise ErrorNegocio(f"El proceso está {proc.estado.lower().replace('_', ' ')}; no admite cambios")


def _documento(db: Session, proc: ProcesoContratacion, doc_id: int) -> ProcesoDocumento:
    doc = db.get(ProcesoDocumento, doc_id)
    if doc is None or doc.proceso_id != proc.id:
        raise no_encontrado("Documento")
    return doc


def _validar_archivo(db: Session, ctx, archivo_id: int) -> Archivo:
    a = db.get(Archivo, archivo_id)
    if (a is None or a.anulado or a.bucket != "documentos" or a.usuario_id != ctx.usuario.id
            or not (a.tipo_mime == "application/pdf" or a.tipo_mime.startswith("image/"))):
        raise ErrorNegocio("El archivo no es válido: súbalo usted mismo como PDF o imagen al repositorio de documentos")
    return a


def cargar_documento(db: Session, ctx, proc: ProcesoContratacion, doc_id: int, archivo_id: int,
                     referencia: str | None, fecha_documento: date | None, observacion: str | None) -> ProcesoDocumento:
    _abierto(proc)
    doc = _documento(db, proc, doc_id)
    if doc.estado in ("APROBADO", "NO_APLICA"):
        raise ErrorNegocio("El documento ya fue aprobado o marcado como no aplicable")
    _validar_archivo(db, ctx, archivo_id)
    if fecha_documento and fecha_documento > hoy():
        raise ErrorNegocio("La fecha del documento no puede ser futura")
    doc.archivo_id, doc.referencia, doc.fecha_documento, doc.observacion = archivo_id, referencia, fecha_documento, observacion
    doc.estado, doc.cargado_por, doc.cargado_en = "CARGADO", ctx.usuario.id, ahora()
    doc.revisado_por = doc.revisado_en = doc.comentario_revision = None
    db.flush()
    auditoria.registrar(db, "CONTRATACION_DOCUMENTO_CARGAR", usuario=ctx.usuario, entidad="proceso_documento",
                        entidad_id=doc.id, detalle={"proceso": proc.codigo, "documento": doc.codigo,
                                                    "archivo_id": archivo_id}, ip=ctx.ip)
    revisores = [u for u in usuarios_con_rol(db, "CONTRATACION") if u != ctx.usuario.id]
    notificar(db, revisores, "Documento por revisar", f"{proc.codigo}: {doc.nombre}", f"/contratacion/{proc.id}")
    return doc


def revisar_documento(db: Session, ctx, proc: ProcesoContratacion, doc_id: int, decision: str,
                      comentario: str | None) -> ProcesoDocumento:
    _abierto(proc)
    doc = _documento(db, proc, doc_id)
    if doc.estado != "CARGADO":
        raise ErrorNegocio("Solo se revisan documentos cargados y pendientes de revisión")
    if doc.cargado_por == ctx.usuario.id:
        raise prohibido("Segregación de funciones: no puede revisar un documento que usted cargó")
    if decision not in ("APROBADO", "OBSERVADO"):
        raise ErrorNegocio("La decisión debe ser APROBADO u OBSERVADO")
    if decision == "OBSERVADO" and (not comentario or len(comentario.strip()) < 5):
        raise ErrorNegocio("Explique la observación para que se corrija el documento")
    doc.estado, doc.revisado_por, doc.revisado_en, doc.comentario_revision = decision, ctx.usuario.id, ahora(), comentario
    db.flush()
    auditoria.registrar(db, "CONTRATACION_DOCUMENTO_REVISAR", usuario=ctx.usuario, entidad="proceso_documento",
                        entidad_id=doc.id, detalle={"proceso": proc.codigo, "documento": doc.codigo,
                                                    "decision": decision}, ip=ctx.ip)
    if decision == "OBSERVADO":
        notificar(db, [doc.cargado_por, proc.responsable_id], "Documento observado",
                  f"{proc.codigo}: {doc.nombre} — {comentario}", f"/contratacion/{proc.id}", "ADVERTENCIA")
    return doc


def no_aplica(db: Session, ctx, proc: ProcesoContratacion, doc_id: int, motivo: str) -> ProcesoDocumento:
    _abierto(proc)
    doc = _documento(db, proc, doc_id)
    if doc.obligatorio:
        raise ErrorNegocio("Un documento obligatorio no puede marcarse como no aplicable")
    if doc.estado == "APROBADO":
        raise ErrorNegocio("El documento ya fue aprobado")
    if not motivo or len(motivo.strip()) < 5:
        raise ErrorNegocio("Indique por qué no aplica")
    doc.estado, doc.observacion = "NO_APLICA", motivo
    doc.cargado_por, doc.cargado_en = ctx.usuario.id, ahora()
    db.flush()
    auditoria.registrar(db, "CONTRATACION_DOCUMENTO_NO_APLICA", usuario=ctx.usuario, entidad="proceso_documento",
                        entidad_id=doc.id, detalle={"proceso": proc.codigo, "documento": doc.codigo, "motivo": motivo},
                        ip=ctx.ip)
    return doc


# ---------------------------------------------------------------------------------------------------------------
# Etapas y cierre
# ---------------------------------------------------------------------------------------------------------------
def _etapas(db: Session, proc: ProcesoContratacion) -> list[ProcesoEtapa]:
    return list(db.scalars(select(ProcesoEtapa).where(ProcesoEtapa.proceso_id == proc.id).order_by(ProcesoEtapa.orden)))


def _docs(db: Session, proc: ProcesoContratacion) -> list[ProcesoDocumento]:
    return list(db.scalars(select(ProcesoDocumento).where(ProcesoDocumento.proceso_id == proc.id)
                           .order_by(ProcesoDocumento.orden)))


def faltantes(docs: list[ProcesoDocumento], etapa_codigo: str | None = None) -> list[ProcesoDocumento]:
    return [d for d in docs if d.obligatorio and d.estado not in LISTOS
            and (etapa_codigo is None or d.etapa_codigo == etapa_codigo)]


def fijar_fechas(db: Session, ctx, proc: ProcesoContratacion, fechas: dict[str, date | None]) -> None:
    """Cronograma: fecha límite de cada etapa. Después de las preguntas no se modifica (RG 97)."""
    _abierto(proc)
    etapas = {e.codigo: e for e in _etapas(db, proc)}
    preguntas = etapas.get("PRE_PREGUNTAS")
    cambios = {}
    for codigo, fecha in fechas.items():
        e = etapas.get(codigo)
        if e is None:
            raise ErrorNegocio(f"Etapa desconocida: {codigo}")
        if e.fecha_limite == fecha:
            continue
        if e.estado == "COMPLETADA":
            raise ErrorNegocio(f"La etapa «{e.nombre}» ya terminó")
        if preguntas and preguntas.estado == "COMPLETADA" and e.fase == "PRECONTRACTUAL":
            raise ErrorNegocio("El cronograma no se modifica después de la etapa de preguntas (RG 97)")
        cambios[codigo] = [str(e.fecha_limite), str(fecha)]
        e.fecha_limite = fecha
    ordenadas = [e.fecha_limite for e in sorted(etapas.values(), key=lambda x: x.orden) if e.fecha_limite]
    if ordenadas != sorted(ordenadas):
        raise ErrorNegocio("Las fechas límite deben seguir el orden de las etapas")
    if cambios:
        auditoria.registrar(db, "CONTRATACION_CRONOGRAMA", usuario=ctx.usuario, entidad="proceso_contratacion",
                            entidad_id=proc.id, detalle=cambios, ip=ctx.ip)


def avanzar(db: Session, ctx, proc: ProcesoContratacion) -> ProcesoEtapa:
    _abierto(proc)
    etapas = _etapas(db, proc)
    actual = next(e for e in etapas if e.codigo == proc.etapa_actual)
    pendientes = faltantes(_docs(db, proc), actual.codigo)
    if pendientes:
        raise ErrorNegocio("Faltan documentos aprobados en esta etapa: " + "; ".join(d.nombre for d in pendientes),
                           "documentos_pendientes")
    siguientes = [e for e in etapas if e.orden > actual.orden]
    if not siguientes:
        raise ErrorNegocio("Es la última etapa: registre el resultado (adjudicación, desierto o cancelación)")
    nueva = siguientes[0]
    actual.estado, actual.fecha_fin = "COMPLETADA", ahora()
    nueva.estado, nueva.fecha_inicio = "EN_CURSO", ahora()
    proc.etapa_actual, proc.fase = nueva.codigo, nueva.fase
    if nueva.fase == "PRECONTRACTUAL":
        proc.estado = "EN_CURSO"
    db.flush()
    auditoria.registrar(db, "CONTRATACION_AVANZAR", usuario=ctx.usuario, entidad="proceso_contratacion",
                        entidad_id=proc.id, detalle={"de": actual.codigo, "a": nueva.codigo}, ip=ctx.ip)
    return nueva


def reclamo(db: Session, ctx, proc: ProcesoContratacion, activo: bool, detalle: str | None) -> None:
    _abierto(proc)
    if activo and (not detalle or len(detalle.strip()) < 5):
        raise ErrorNegocio("Describa el reclamo o la supervisión notificada por el SERCOP")
    proc.reclamo_activo, proc.reclamo_detalle = activo, detalle
    auditoria.registrar(db, "CONTRATACION_RECLAMO", usuario=ctx.usuario, entidad="proceso_contratacion",
                        entidad_id=proc.id, detalle={"activo": activo, "detalle": detalle}, ip=ctx.ip)


def cerrar(db: Session, ctx, proc: ProcesoContratacion, d: dict[str, Any]) -> None:
    _abierto(proc)
    resultado = d.get("resultado")
    p = cat.PROCEDIMIENTOS[proc.procedimiento]
    etapas = _etapas(db, proc)
    docs = _docs(db, proc)
    motivo = (d.get("motivo") or "").strip()
    if resultado == "ADJUDICADO":
        if proc.reclamo_activo:
            raise ErrorNegocio("No se puede adjudicar con un reclamo o supervisión del SERCOP en curso (RG 111)")
        if proc.etapa_actual != etapas[-1].codigo:
            raise ErrorNegocio("Solo se adjudica en la última etapa del procedimiento")
        pendientes = faltantes(docs)
        if pendientes:
            raise ErrorNegocio("Faltan documentos aprobados: " + "; ".join(d.nombre for d in pendientes),
                               "documentos_pendientes")
        nombre, ruc, monto = (d.get("adjudicatario_nombre") or "").strip(), d.get("adjudicatario_ruc") or "", d.get("monto_adjudicado")
        if len(nombre) < 3 or not RE_RUC.match(ruc):
            raise ErrorNegocio("Indique el adjudicatario y su RUC (13 dígitos)")
        if monto is None or float(monto) <= 0:
            raise ErrorNegocio("Indique el monto adjudicado sin impuestos")
        proc.adjudicatario_nombre, proc.adjudicatario_ruc, proc.monto_adjudicado = nombre, ruc, monto
        etapas[-1].estado, etapas[-1].fecha_fin = "COMPLETADA", ahora()
    elif resultado in ("DESIERTO", "CANCELADO"):
        if proc.fase != "PRECONTRACTUAL":
            raise ErrorNegocio("Antes de la convocatoria no hay nada que declarar: archive el proceso")
        if resultado == "CANCELADO":
            limite = next((e for e in etapas if e.codigo == p.cancelable_hasta), None) if p.cancelable_hasta else None
            if limite is None:
                raise ErrorNegocio(f"{p.nombre} no tiene cancelación; declare desierto o archive")
            if limite.estado == "COMPLETADA":
                raise ErrorNegocio("La cancelación solo procede antes de la presentación de ofertas (LOSNCP 32)")
        if len(motivo) < 10:
            raise ErrorNegocio("Indique la causal y la motivación (LOSNCP 31 y 32)")
        if not d.get("resolucion_archivo_id"):
            raise ErrorNegocio("Adjunte la resolución motivada")
        _validar_archivo(db, ctx, d["resolucion_archivo_id"])
        proc.resolucion_cierre_archivo_id = d["resolucion_archivo_id"]
    elif resultado == "ARCHIVADO":
        if proc.fase != "PREPARATORIA":
            raise ErrorNegocio("Después de la convocatoria el proceso termina adjudicado, desierto o cancelado")
        if len(motivo) < 10:
            raise ErrorNegocio("Indique por qué se archiva el proceso")
    else:
        raise ErrorNegocio("Resultado inválido: ADJUDICADO, DESIERTO, CANCELADO o ARCHIVADO")
    proc.estado, proc.fecha_cierre, proc.motivo_cierre = resultado, hoy(), motivo or None
    db.flush()
    auditoria.registrar(db, "CONTRATACION_CERRAR", usuario=ctx.usuario, entidad="proceso_contratacion",
                        entidad_id=proc.id, detalle={"resultado": resultado, "monto": str(proc.monto_adjudicado),
                                                     "adjudicatario_ruc": proc.adjudicatario_ruc}, ip=ctx.ip)


# ---------------------------------------------------------------------------------------------------------------
# Lectura: avance y alertas
# ---------------------------------------------------------------------------------------------------------------
def avance(docs: list[ProcesoDocumento]) -> float:
    obligatorios = [d for d in docs if d.obligatorio]
    if not obligatorios:
        return 100.0
    return round(100 * sum(d.estado in LISTOS for d in obligatorios) / len(obligatorios), 1)


def alertas(db: Session, proc: ProcesoContratacion, etapas: list[ProcesoEtapa],
            docs: list[ProcesoDocumento]) -> list[dict[str, str]]:
    res: list[dict[str, str]] = []
    p = cat.PROCEDIMIENTOS[proc.procedimiento]
    pr = float(proc.presupuesto_referencial or 0)
    abierto = proc.estado in ABIERTOS

    def a(sev: str, codigo: str, mensaje: str) -> None:
        res.append({"severidad": sev, "codigo": codigo, "mensaje": mensaje})

    if proc.reclamo_activo:
        a("ALTA", "reclamo", f"Reclamo o supervisión del SERCOP en curso: no se puede adjudicar. {proc.reclamo_detalle}")
    if p.monto_min is not None and 0 < pr <= p.monto_min:
        a("MEDIA", "monto_bajo", "Presupuesto de hasta USD 10 000: corresponde catálogo electrónico o ínfima cuantía")
    if pr >= cat.UMBRAL_DIRECTORES and p.codigo not in ("INFIMA", "CATALOGO", "EMERGENCIA"):
        a("INFO", "directores", "Desde USD 500 000 los directores financiero y jurídico integran la comisión con voz "
          "y sin voto, y el oferente persona jurídica necesita 3 años de existencia legal (RG 88 y 93)")
    if p.codigo == "INFIMA" and proc.cpc:
        suma = float(db.scalar(select(func.coalesce(func.sum(ProcesoContratacion.presupuesto_referencial), 0)).where(
            ProcesoContratacion.procedimiento == "INFIMA", ProcesoContratacion.cpc == proc.cpc,
            ProcesoContratacion.anio == proc.anio,
            ProcesoContratacion.estado.notin_(("CANCELADO", "DESIERTO", "ARCHIVADO")))) or 0)
        if suma > cat.UMBRAL_INFIMA:
            a("ALTA", "subdivision", f"Las ínfimas cuantías del CPC {proc.cpc} en {proc.anio} suman USD {suma:,.2f}: "
              "superan USD 10 000 en el año (posible subdivisión, RG 270 y 273)")
    fechas = {d.codigo: d.fecha_documento for d in docs if d.fecha_documento}
    if fechas.get("CERT_PRESUPUESTARIA") and fechas.get("RESOLUCION_INICIO") and \
            fechas["CERT_PRESUPUESTARIA"] > fechas["RESOLUCION_INICIO"]:
        a("ALTA", "certificacion", "La certificación presupuestaria es posterior a la resolución de inicio (LOSNCP 24)")
    if abierto:
        for e in etapas:
            if e.estado != "COMPLETADA" and e.fecha_limite and e.fecha_limite < hoy():
                a("ALTA", "vencida", f"Etapa «{e.nombre}» vencida desde el {e.fecha_limite:%d/%m/%Y}")
        observados = [d for d in docs if d.estado == "OBSERVADO"]
        if observados:
            a("MEDIA", "observados", "Documentos observados: " + "; ".join(d.nombre for d in observados))
    if proc.monto_adjudicado is not None and pr and float(proc.monto_adjudicado) > pr:
        a("MEDIA", "monto_adjudicado", "El monto adjudicado supera el presupuesto referencial")
    return res


def detalle(db: Session, proc: ProcesoContratacion) -> dict[str, Any]:
    from app.api.util import fila

    etapas, docs = _etapas(db, proc), _docs(db, proc)
    ids = {proc.responsable_id, proc.creado_por} | {d.cargado_por for d in docs} | {d.revisado_por for d in docs}
    nombres = {u.id: u.nombre for u in db.scalars(select(Usuario).where(Usuario.id.in_([i for i in ids if i])))}
    p = cat.PROCEDIMIENTOS[proc.procedimiento]
    res = fila(proc)
    res.update(procedimiento_nombre=p.nombre, procedimiento_base=p.base, procedimiento_nota=p.nota,
               tipo_objeto_nombre=cat.TIPOS_OBJETO[proc.tipo_objeto],
               categoria_nombre=cat.CATEGORIAS_ESPECIAL.get(proc.categoria_especial or 0),
               responsable=nombres.get(proc.responsable_id), avance=avance(docs),
               alertas=alertas(db, proc, etapas, docs))
    archivos_por_id = {a.id: a for a in db.scalars(select(Archivo).where(Archivo.id.in_(
        [d.archivo_id for d in docs if d.archivo_id] + [proc.resolucion_cierre_archivo_id or 0])))}
    if proc.resolucion_cierre_archivo_id in archivos_por_id:
        res["resolucion_cierre_url"] = archivos.url_firmada(archivos_por_id[proc.resolucion_cierre_archivo_id])
    lista = []
    for e in etapas:
        de = []
        for d in (x for x in docs if x.etapa_codigo == e.codigo):
            fd = fila(d)
            fd["cargado_por_nombre"] = nombres.get(d.cargado_por)
            fd["revisado_por_nombre"] = nombres.get(d.revisado_por)
            if d.archivo_id in archivos_por_id:
                fd["archivo_url"] = archivos.url_firmada(archivos_por_id[d.archivo_id])
                fd["archivo_nombre"] = archivos_por_id[d.archivo_id].nombre_original
            de.append(fd)
        fe = fila(e)
        fe["avance"] = avance([x for x in docs if x.etapa_codigo == e.codigo])
        fe["vencida"] = bool(e.estado != "COMPLETADA" and e.fecha_limite and e.fecha_limite < hoy()
                             and proc.estado in ABIERTOS)
        fe["documentos"] = de
        lista.append(fe)
    res["etapas"] = lista
    return res


def resumen_lista(db: Session, procesos: list[ProcesoContratacion]) -> dict[int, dict[str, Any]]:
    """Avance, etapa y vencimiento de varios procesos en pocas consultas (para la lista)."""
    if not procesos:
        return {}
    ids = [p.id for p in procesos]
    docs: dict[int, list[ProcesoDocumento]] = {}
    for d in db.scalars(select(ProcesoDocumento).where(ProcesoDocumento.proceso_id.in_(ids))):
        docs.setdefault(d.proceso_id, []).append(d)
    etapas: dict[int, list[ProcesoEtapa]] = {}
    for e in db.scalars(select(ProcesoEtapa).where(ProcesoEtapa.proceso_id.in_(ids)).order_by(ProcesoEtapa.orden)):
        etapas.setdefault(e.proceso_id, []).append(e)
    res = {}
    for p in procesos:
        es = etapas.get(p.id, [])
        actual = next((e for e in es if e.codigo == p.etapa_actual), None)
        ds = docs.get(p.id, [])
        res[p.id] = {
            "avance": avance(ds), "etapa_nombre": actual.nombre if actual else None,
            "etapa_numero": actual.orden if actual else None, "etapas_total": len(es),
            "por_revisar": sum(d.estado == "CARGADO" for d in ds),
            "observados": sum(d.estado == "OBSERVADO" for d in ds),
            "vencida": bool(p.estado in ABIERTOS and actual and actual.fecha_limite and actual.fecha_limite < hoy()),
            "fecha_limite": actual.fecha_limite if actual and p.estado in ABIERTOS else None,
        }
    return res


def avisar_vencidas(db: Session) -> int:
    """Tarea diaria: avisa al responsable de cada proceso con la etapa actual vencida (una vez por día)."""
    n = 0
    hoy_ = hoy()
    filas = db.execute(select(ProcesoContratacion, ProcesoEtapa).join(
        ProcesoEtapa, (ProcesoEtapa.proceso_id == ProcesoContratacion.id)
        & (ProcesoEtapa.codigo == ProcesoContratacion.etapa_actual)).where(
        ProcesoContratacion.estado.in_(ABIERTOS), ProcesoEtapa.fecha_limite < hoy_))
    for proc, etapa in filas:
        clave = f"contratacion_vencida:{etapa.id}:{hoy_.isoformat()}"
        if db.get(Secuencia, clave):
            continue
        db.add(Secuencia(clave=clave, valor=1))
        notificar(db, [proc.responsable_id], "Etapa de contratación vencida",
                  f"{proc.codigo} — {etapa.nombre}: venció el {etapa.fecha_limite:%d/%m/%Y}",
                  f"/contratacion/{proc.id}", "ADVERTENCIA")
        n += 1
    return n
