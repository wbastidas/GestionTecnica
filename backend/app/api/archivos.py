"""Archivos: subida con validación, enlaces firmados de pocos minutos y anulación (nunca borrado)."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from itsdangerous import BadSignature, URLSafeTimedSerializer
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import archivos, auditoria
from app.core.utilidades import no_encontrado, prohibido
from app.db import ahora, get_db
from app.models import Archivo
from app.security.deps import Contexto, contexto

router = APIRouter(prefix="/archivos", tags=["Archivos"])

PERMISO_BUCKET = {
    "fotos-activos": {"trafo.campo", "trafo.ingreso", "trafo.taller", "trafo.recepcion", "reporte.registrar",
                      "trafo.excepcion", "trafo.aprobar_movimiento"},
    "informes-termografia": {"termografia.registrar", "trafo.taller"},
    "evidencias-he": {"he.solicitar", "seg.registrar"},
    "incidentes-media": {"inc.reportar", "inc.gestionar", "inc.cuadrilla"},
    "documentos": {"trafo.taller", "trafo.solicitar_baja", "sig.gestionar", "seg.registrar", "reporte.registrar",
                   "trafo.excepcion", "trafo.aprobar_movimiento", "contratos.gestionar"},
}


@router.post("", summary="Subir un archivo (foto o PDF)")
async def subir(archivo: UploadFile = File(...), bucket: str = Form("fotos-activos"),
                lat: float | None = Form(None), lon: float | None = Form(None),
                precision_m: float | None = Form(None), fecha_captura: datetime | None = Form(None),
                ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    if not (ctx.permisos & PERMISO_BUCKET.get(bucket, set())):
        raise prohibido("No puede subir archivos a este destino")
    limite = get_settings().archivo_max_mb * 1024 * 1024
    datos = await archivo.read(limite + 1)
    a = archivos.guardar(db, datos, bucket=bucket, usuario_id=ctx.usuario.id, nombre=archivo.filename, lat=lat,
                         lon=lon, precision=precision_m, fecha_captura=fecha_captura)
    auditoria.registrar(db, "ARCHIVO_SUBIR", usuario=ctx.usuario, entidad="archivo", entidad_id=a.id,
                        detalle={"sha256": a.sha256, "bucket": bucket}, ip=ctx.ip)
    db.commit()
    return {"id": a.id, "sha256": a.sha256, "tipo_mime": a.tipo_mime, "tamano": a.tamano, "lat": a.lat, "lon": a.lon}


@router.get("/{archivo_id}", summary="Metadatos y enlace firmado (expira en pocos minutos)")
def obtener(archivo_id: int, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    a = db.get(Archivo, archivo_id)
    if a is None:
        raise no_encontrado("Archivo")
    if not ctx.permisos:
        raise prohibido()
    auditoria.registrar(db, "ARCHIVO_VER", usuario=ctx.usuario, entidad="archivo", entidad_id=a.id, ip=ctx.ip)
    db.commit()
    return {"id": a.id, "sha256": a.sha256, "tipo_mime": a.tipo_mime, "tamano": a.tamano,
            "fecha_captura": a.fecha_captura, "subido_en": a.subido_en, "lat": a.lat and float(a.lat),
            "lon": a.lon and float(a.lon), "anulado": a.anulado, "motivo_anulacion": a.motivo_anulacion,
            "url": archivos.url_firmada(a)}


class Anulacion(BaseModel):
    motivo: str = Field(min_length=10, max_length=400)


@router.post("/{archivo_id}/anular", summary="Anular una foto con motivo (no se borra)")
def anular(archivo_id: int, datos: Anulacion, ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    a = db.get(Archivo, archivo_id)
    if a is None:
        raise no_encontrado("Archivo")
    if a.usuario_id != ctx.usuario.id and "trafo.aprobar_movimiento" not in ctx.permisos:
        raise prohibido("Solo quien subió el archivo o un jefe puede anularlo")
    a.anulado, a.motivo_anulacion, a.anulado_por = True, datos.motivo, ctx.usuario.id
    auditoria.registrar(db, "ARCHIVO_ANULAR", usuario=ctx.usuario, entidad="archivo", entidad_id=a.id,
                        detalle={"motivo": datos.motivo}, ip=ctx.ip)
    db.commit()
    return {"ok": True}


@router.get("/local/{token}", include_in_schema=False)
def local(token: str):
    """Solo para almacenamiento local de desarrollo: emula el enlace firmado de MinIO."""
    s = get_settings()
    if s.storage_backend != "local":
        raise HTTPException(404)
    try:
        bucket, clave = URLSafeTimedSerializer(s.secret_key, salt="archivo").loads(
            token, max_age=s.minio_url_firmada_minutos * 60)
    except BadSignature as e:
        raise HTTPException(403, detail={"codigo": "enlace_vencido", "mensaje": "Enlace vencido"}) from e
    datos = archivos.backend().leer(bucket, clave)
    tipo = archivos.detectar_tipo(datos) or "application/octet-stream"
    return Response(datos, media_type=tipo, headers={"Cache-Control": "private, max-age=60",
                                                     "Content-Disposition": "inline"})


_ = ahora  # noqa
