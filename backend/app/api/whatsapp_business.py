"""Webhook de WhatsApp Business (API oficial de Meta), solo lectura.

GET: verificación de la suscripción (hub.challenge). POST: mensajes entrantes firmados por Meta.
No usa sesión ni CSRF (lo llama Meta), por eso exige la firma X-Hub-Signature-256 en cada entrega.
Cuando el modo de WhatsApp no incluye «business», responde 404 como si no existiera.
"""
from __future__ import annotations

import hmac
import json
import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.services import whatsapp_business as srv

log = logging.getLogger("whatsapp_business")
router = APIRouter(prefix="/whatsapp-business", tags=["WhatsApp Business (solo lectura)"])
MAX_CUERPO = 1_000_000


def _activo() -> None:
    if not get_settings().whatsapp_lee_business:
        raise HTTPException(404, "No encontrado")


@router.get("/webhook", response_class=PlainTextResponse, include_in_schema=False)
def verificar(modo: str = Query("", alias="hub.mode"), token: str = Query("", alias="hub.verify_token"),
              reto: str = Query("", alias="hub.challenge", max_length=200)):
    _activo()
    esperado = get_settings().whatsapp_business_verify_token
    if modo != "subscribe" or not esperado or not hmac.compare_digest(token.encode(), esperado.encode()):
        raise HTTPException(403, "Verificación rechazada")
    if not reto.isdigit():
        raise HTTPException(400, "Reto inválido")
    return reto


@router.post("/webhook", include_in_schema=False)
async def recibir(request: Request, x_hub_signature_256: str | None = Header(default=None),
                  db: Session = Depends(get_db)):
    _activo()
    cuerpo = await request.body()
    if len(cuerpo) > MAX_CUERPO:
        raise HTTPException(413, "Cuerpo demasiado grande")
    if not srv.firma_valida(cuerpo, x_hub_signature_256, get_settings().whatsapp_business_app_secret):
        log.warning("Webhook de WhatsApp Business con firma inválida desde %s", request.client.host if request.client else "?")
        raise HTTPException(401, "Firma inválida")
    try:
        carga = json.loads(cuerpo)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(400, "Cuerpo inválido") from None
    res = srv.procesar(db, carga)
    db.commit()
    return {"ok": True, **res}
