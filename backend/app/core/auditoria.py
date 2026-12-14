"""Auditoría de solo agregar con cadena de huellas SHA-256."""
from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import ahora
from app.models import Auditoria, Secuencia

log = logging.getLogger("auditoria")


def _huella(anterior: str | None, contenido: dict[str, Any]) -> str:
    texto = (anterior or "") + json.dumps(contenido, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(texto.encode()).hexdigest()


def registrar(
    db: Session,
    accion: str,
    *,
    usuario=None,
    entidad: str | None = None,
    entidad_id: Any = None,
    detalle: dict[str, Any] | None = None,
    ip: str | None = None,
) -> Auditoria:
    """Agrega un registro de auditoría en la misma transacción del cambio auditado."""
    # Serializa la cadena: bloquea la fila de secuencia de auditoría
    sec = db.execute(
        select(Secuencia).where(Secuencia.clave == "auditoria_cadena").with_for_update()
    ).scalar_one_or_none()
    if sec is None:
        sec = Secuencia(clave="auditoria_cadena", valor=0)
        db.add(sec)
        db.flush()
    sec.valor += 1
    anterior = db.scalar(select(Auditoria.huella).order_by(Auditoria.id.desc()).limit(1))
    fecha = ahora()
    if detalle is not None:  # normaliza a JSON puro para que la huella sea reproducible al leer
        detalle = json.loads(json.dumps(detalle, default=str, ensure_ascii=False))
    contenido = {
        "fecha": fecha.isoformat(), "usuario_id": getattr(usuario, "id", None), "accion": accion,
        "entidad": entidad, "entidad_id": None if entidad_id is None else str(entidad_id), "detalle": detalle,
    }
    reg = Auditoria(
        fecha=fecha,
        usuario_id=getattr(usuario, "id", None),
        username=getattr(usuario, "username", None),
        accion=accion,
        entidad=entidad,
        entidad_id=None if entidad_id is None else str(entidad_id),
        detalle=detalle,
        ip=ip,
        huella_anterior=anterior,
        huella=_huella(anterior, contenido),
    )
    db.add(reg)
    db.flush()
    # También a la salida estándar (recolectada por Loki y enviada a Wazuh)
    log.info(json.dumps({"auditoria": contenido, "ip": ip}, default=str, ensure_ascii=False))
    return reg


def verificar_cadena(db: Session, limite: int = 100000) -> dict[str, Any]:
    """Recorre la auditoría y verifica que nadie haya alterado registros."""
    anterior = None
    revisados = 0
    for reg in db.scalars(select(Auditoria).order_by(Auditoria.id).limit(limite)):
        contenido = {
            "fecha": reg.fecha.isoformat(), "usuario_id": reg.usuario_id, "accion": reg.accion,
            "entidad": reg.entidad, "entidad_id": reg.entidad_id, "detalle": reg.detalle,
        }
        if reg.huella_anterior != anterior or reg.huella != _huella(anterior, contenido):
            return {"integra": False, "registro_id": reg.id, "revisados": revisados}
        anterior = reg.huella
        revisados += 1
    return {"integra": True, "revisados": revisados}
