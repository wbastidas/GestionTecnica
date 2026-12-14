"""WhatsApp Business (API oficial de Meta) en modo de SOLO LECTURA.

Meta entrega por webhook los mensajes que llegan al número de WhatsApp Business de CNEL. Este módulo:
- verifica la firma X-Hub-Signature-256 (HMAC-SHA256 con el secreto de la aplicación) sobre el cuerpo exacto;
- extrae los mensajes (texto, leyendas de fotos o documentos, ubicaciones y respuestas de botones);
- los entrega a la misma ingesta que el lector de grupos (mensaje crudo sin modificar + interpretación).

Nunca envía mensajes, nunca marca como leído y no llama a la API de Meta: el sistema solo lee.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import parametros
from app.core.utilidades import notificar, usuarios_con_rol
from app.models import Incidente, IncidenteReporte, MensajeCrudo
from app.services import incidentes as srv

log = logging.getLogger("whatsapp_business")

TIPOS_CON_LEYENDA = ("image", "document", "video")


def _str(x: Any) -> str | None:
    return x if isinstance(x, str) and x.strip() else None


def firma_valida(cuerpo: bytes, cabecera: str | None, secreto: str) -> bool:
    if not secreto or not cabecera or not cabecera.startswith("sha256="):
        return False
    esperado = hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperado, cabecera.removeprefix("sha256=").strip().lower())


def _dic(x: Any) -> dict[str, Any]:
    return x if isinstance(x, dict) else {}


def _lista(x: Any) -> list[Any]:
    return x if isinstance(x, list) else []


def _texto(m: dict[str, Any]) -> tuple[str | None, list[dict[str, Any]]]:
    """Texto legible del mensaje y adjuntos (referencias, nunca descargas)."""
    tipo = m.get("type")
    adjuntos: list[dict[str, Any]] = []
    if tipo == "text":
        return _str(_dic(m.get("text")).get("body")), adjuntos
    if tipo in TIPOS_CON_LEYENDA or tipo in ("audio", "sticker"):
        media = _dic(m.get(tipo))
        adjuntos.append({"tipo": tipo, "media_id": str(media.get("id") or "")[:80],
                         "mime": str(media.get("mime_type") or "")[:80],
                         "nombre": str(media.get("filename") or "")[:200] or None})
        leyenda = _str(media.get("caption"))
        return (leyenda or f"[{tipo} sin texto]"), adjuntos
    if tipo == "location":
        loc = _dic(m.get("location"))
        try:
            lat, lon = float(loc["latitude"]), float(loc["longitude"])
        except (KeyError, TypeError, ValueError, OverflowError):
            return None, adjuntos
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return None, adjuntos
        adjuntos.append({"tipo": "ubicacion", "lat": lat, "lon": lon})
        partes = [str(loc.get(k)) for k in ("name", "address") if loc.get(k)]
        return "Ubicación compartida" + (": " + ", ".join(partes) if partes else ""), adjuntos
    if tipo == "interactive":
        i = _dic(m.get("interactive"))
        r = _dic(i.get("button_reply")) or _dic(i.get("list_reply"))
        return _str(r.get("title")), adjuntos
    if tipo == "button":
        return _str(_dic(m.get("button")).get("text")), adjuntos
    return None, adjuntos  # reacciones, contactos, sistema y tipos no admitidos: se ignoran


def extraer(carga: dict[str, Any], numeros: set[str] | None = None) -> list[dict[str, Any]]:
    """Mensajes entrantes del webhook (formato de la API de la nube de WhatsApp). Ignora estados de entrega."""
    res: list[dict[str, Any]] = []
    if not isinstance(carga, dict) or carga.get("object") != "whatsapp_business_account":
        return res
    for entrada in _lista(carga.get("entry")):
        for cambio in _lista(_dic(entrada).get("changes")):
            cambio = _dic(cambio)
            if cambio.get("field") != "messages":
                continue
            valor = _dic(cambio.get("value"))
            numero = str(_dic(valor.get("metadata")).get("phone_number_id") or "")
            if numeros and numero not in numeros:
                log.warning("Webhook de un número no autorizado (%s): ignorado", numero[-4:])
                continue
            nombres = {str(c.get("wa_id")): str(_dic(c.get("profile")).get("name") or "")
                       for c in _lista(valor.get("contacts")) if isinstance(c, dict)}
            for m in _lista(valor.get("messages")):
                if not isinstance(m, dict):
                    continue
                texto, adjuntos = _texto(m)
                if not texto:
                    continue
                try:
                    fecha = datetime.fromtimestamp(int(m.get("timestamp")), tz=UTC)
                except (TypeError, ValueError, OverflowError, OSError):
                    continue
                if abs((fecha - datetime.now(UTC)).days) > 30:
                    continue  # marcas de tiempo absurdas: no son entregas reales
                wa_id = str(m.get("from") or "")[:20]
                nombre = nombres.get(wa_id, "")[:80]
                res.append({"id": str(m.get("id") or "")[:200], "fecha": fecha, "texto": str(texto)[:10000],
                            "remitente": (f"{nombre} (+{wa_id})" if nombre else f"+{wa_id}")[:120],
                            "wa_id": wa_id, "adjuntos": adjuntos or None})
    return res


def _ubicar_reporte_previo(db: Session, remitente: str, fecha: datetime, lat: float, lon: float) -> Incidente | None:
    """Una ubicación enviada después del reporte completa el incidente del mismo remitente que no tenía
    ubicación (dentro de la ventana de repetidos)."""
    ventana = timedelta(hours=parametros.obtener(db, "inc.ventana_repetido_h"))
    inc = db.scalar(select(Incidente).join(IncidenteReporte, IncidenteReporte.incidente_id == Incidente.id)
                    .join(MensajeCrudo, MensajeCrudo.id == IncidenteReporte.mensaje_id)
                    .where(MensajeCrudo.remitente == remitente, MensajeCrudo.fecha_hora >= fecha - ventana,
                           Incidente.lat.is_(None), Incidente.estado.in_(srv.ABIERTOS))
                    .order_by(MensajeCrudo.fecha_hora.desc()).limit(1))
    if inc:
        inc.lat, inc.lon, inc.certeza_ubicacion = lat, lon, "GPS_REPORTANTE"
    return inc


def procesar(db: Session, carga: dict[str, Any]) -> dict[str, int]:
    cfg = get_settings()
    res = {"recibidos": 0, "repetidos": 0, "incidentes_nuevos": 0, "agrupados": 0, "no_reporte": 0, "ubicados": 0}
    criticos: list[Incidente] = []
    for m in extraer(carga, cfg.whatsapp_business_numeros_set):
        grupo = cfg.whatsapp_business_etiqueta
        h = srv.huella_mensaje("WHATSAPP", grupo, m["remitente"], m["fecha"], m["texto"])
        if db.scalar(select(MensajeCrudo.id).where(MensajeCrudo.huella == h)):
            res["repetidos"] += 1
            continue
        _, inc, nuevo = srv.recibir(db, origen="WHATSAPP", texto=m["texto"], fecha=m["fecha"], grupo=grupo,
                                    remitente=m["remitente"], adjuntos=m["adjuntos"])
        res["recibidos"] += 1
        ubic = next((a for a in m["adjuntos"] or [] if a.get("tipo") == "ubicacion"), None)
        if inc is None:
            res["no_reporte"] += 1
            if ubic and _ubicar_reporte_previo(db, m["remitente"], m["fecha"], ubic["lat"], ubic["lon"]):
                res["ubicados"] += 1
        else:
            res["incidentes_nuevos" if nuevo else "agrupados"] += 1
            if nuevo and inc.prioridad == 1:
                criticos.append(inc)
            if ubic and inc.lat is None:
                inc.lat, inc.lon, inc.certeza_ubicacion = ubic["lat"], ubic["lon"], "GPS_REPORTANTE"
                res["ubicados"] += 1
        db.flush()
    for inc in criticos:
        notificar(db, usuarios_con_rol(db, "OPERADOR", inc.zona_id), f"Incidente crítico {inc.codigo}",
                  f"{inc.tipo.replace('_', ' ').lower()} — {inc.direccion or 'sin dirección'} (WhatsApp Business)",
                  f"/incidentes/{inc.id}", "ERROR")
    return res
