"""WhatsApp Business (webhook oficial de Meta) en modo de solo lectura: verificación, firma, ingesta y robustez."""
from __future__ import annotations

import hashlib
import hmac
import inspect
import json
import random
import time

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings

TOKEN = "token-verificacion-pruebas-0123456789"
SECRETO = "secreto-app-meta-pruebas-0123"
NUMERO = "109876543210"
URL = "/api/whatsapp-business/webhook"


@pytest.fixture()
def business(app, monkeypatch):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "whatsapp_modo", "ambos")
    monkeypatch.setattr(cfg, "whatsapp_business_verify_token", TOKEN)
    monkeypatch.setattr(cfg, "whatsapp_business_app_secret", SECRETO)
    monkeypatch.setattr(cfg, "whatsapp_business_numeros", NUMERO)
    return TestClient(app, base_url="https://testserver")


def firmar(cuerpo: bytes, secreto: str = SECRETO) -> dict[str, str]:
    return {"X-Hub-Signature-256": "sha256=" + hmac.new(secreto.encode(), cuerpo, hashlib.sha256).hexdigest(),
            "Content-Type": "application/json"}


def carga(mensajes: list[dict], numero: str = NUMERO, contactos: list[dict] | None = None) -> bytes:
    return json.dumps({"object": "whatsapp_business_account", "entry": [{"id": "WABA-FICTICIA", "changes": [{
        "field": "messages", "value": {"messaging_product": "whatsapp",
                                       "metadata": {"display_phone_number": "593990000000", "phone_number_id": numero},
                                       "contacts": contactos or [{"wa_id": "593991112233", "profile": {"name": "Vecina Ficticia"}}],
                                       "messages": mensajes}}]}]}).encode()


def texto(cuerpo: str, ts: int | None = None, de: str = "593991112233") -> dict:
    return {"from": de, "id": f"wamid.prueba.{random.random()}", "timestamp": str(ts or int(time.time())),
            "type": "text", "text": {"body": cuerpo}}


def test_desactivado_responde_404(app):
    c = TestClient(app, base_url="https://testserver")
    assert get_settings().whatsapp_modo == "web"
    assert c.get(URL, params={"hub.mode": "subscribe", "hub.verify_token": "x", "hub.challenge": "1"}).status_code == 404
    assert c.post(URL, content=b"{}").status_code == 404


def test_verificacion_de_suscripcion(business):
    ok = business.get(URL, params={"hub.mode": "subscribe", "hub.verify_token": TOKEN, "hub.challenge": "1158201444"})
    assert ok.status_code == 200 and ok.text == "1158201444"
    assert business.get(URL, params={"hub.mode": "subscribe", "hub.verify_token": "otro",
                                     "hub.challenge": "1"}).status_code == 403
    assert business.get(URL, params={"hub.mode": "unsubscribe", "hub.verify_token": TOKEN,
                                     "hub.challenge": "1"}).status_code == 403
    # El reto se devuelve tal cual: solo dígitos, para no reflejar contenido arbitrario
    assert business.get(URL, params={"hub.mode": "subscribe", "hub.verify_token": TOKEN,
                                     "hub.challenge": "<script>"}).status_code == 400


def test_firma_obligatoria(business):
    cuerpo = carga([texto("Sin luz en la Cdla. Los Pinos, Milagro")])
    assert business.post(URL, content=cuerpo).status_code == 401
    assert business.post(URL, content=cuerpo, headers=firmar(cuerpo, "otro-secreto")).status_code == 401
    alterado = cuerpo.replace(b"Pinos", b"Pinoz")
    assert business.post(URL, content=alterado, headers=firmar(cuerpo)).status_code == 401
    assert business.post(URL, content=cuerpo, headers={"X-Hub-Signature-256": "sha256="}).status_code == 401
    assert business.post(URL, content=cuerpo, headers={"X-Hub-Signature-256": "md5=abc"}).status_code == 401


def test_mensaje_crea_incidente_y_no_se_duplica(business):
    ts = int(time.time()) - 60
    cuerpo = carga([texto("*TIPO:* Sin energía\n*DIRECCION:* Cdla. Los Pinos\n*CIUDAD:* Milagro\n"
                          "*REFERENCIA:* junto a la escuela (prueba business)", ts)])
    r = business.post(URL, content=cuerpo, headers=firmar(cuerpo))
    assert r.status_code == 200, r.text
    assert r.json()["recibidos"] == 1 and r.json()["incidentes_nuevos"] + r.json()["agrupados"] == 1
    # Meta reintenta la misma entrega: no se duplica
    r = business.post(URL, content=cuerpo, headers=firmar(cuerpo))
    assert r.json()["repetidos"] == 1 and r.json()["recibidos"] == 0


def test_estados_y_numeros_ajenos_se_ignoran(business):
    estados = json.dumps({"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": NUMERO}, "statuses": [{"id": "x", "status": "read"}]}}]}]}).encode()
    r = business.post(URL, content=estados, headers=firmar(estados))
    assert r.status_code == 200 and r.json()["recibidos"] == 0
    ajeno = carga([texto("Poste caído en la vía (otro número)")], numero="999")
    r = business.post(URL, content=ajeno, headers=firmar(ajeno))
    assert r.status_code == 200 and r.json()["recibidos"] == 0


def test_ubicacion_completa_el_reporte(business, db):
    from app.models import Incidente

    de = "593990000777"
    ts = int(time.time()) - 30
    reporte = carga([texto("*TIPO:* Poste caído\n*DESCRIPCION:* cables en el suelo frente a la tienda (ficticio)", ts, de)],
                    contactos=[{"wa_id": de, "profile": {"name": "Reportante Ficticio"}}])
    r = business.post(URL, content=reporte, headers=firmar(reporte)).json()
    assert r["recibidos"] == 1
    ubic = carga([{"from": de, "id": "wamid.ubic", "timestamp": str(ts + 20), "type": "location",
                   "location": {"latitude": -2.1345, "longitude": -79.5871, "name": "Tienda ficticia"}}],
                 contactos=[{"wa_id": de, "profile": {"name": "Reportante Ficticio"}}])
    r = business.post(URL, content=ubic, headers=firmar(ubic)).json()
    assert r["recibidos"] == 1 and r["ubicados"] == 1
    inc = db.query(Incidente).filter(Incidente.reportado_por.like("%593990000777%")).order_by(Incidente.id.desc()).first()
    assert float(inc.lat) == pytest.approx(-2.1345) and inc.certeza_ubicacion == "GPS_REPORTANTE"


@pytest.mark.parametrize("basura", [
    b"", b"null", b"[]", b"123", b'"texto"', b"{", b"\xff\xfe",
    b'{"object":"whatsapp_business_account","entry":null}',
    b'{"object":"whatsapp_business_account","entry":[null,1,"x",{"changes":[null,{"field":"messages","value":null}]}]}',
    b'{"object":"whatsapp_business_account","entry":[{"changes":[{"field":"messages","value":{"metadata":{"phone_number_id":"109876543210"},"messages":[1,null,{"type":"text"},{"type":"text","text":{"body":"x"},"timestamp":"no-es-numero"},{"type":"location","location":{"latitude":"999","longitude":0},"timestamp":"1"},{"type":"text","text":{"body":"x"},"timestamp":"99999999999999999999"}]}}]}]}',
])
def test_cargas_malformadas_nunca_dan_500(business, basura):
    r = business.post(URL, content=basura, headers=firmar(basura))
    assert r.status_code in (200, 400), (r.status_code, r.text)


def test_fuzz_estructuras_aleatorias(business):
    rnd = random.Random(20261212)

    def valor(n=0):
        opciones = [None, rnd.randint(-10**12, 10**12), rnd.random(), "x" * rnd.randint(0, 50), True, [], {}]
        if n < 4:
            opciones += [[valor(n + 1) for _ in range(rnd.randint(0, 3))],
                         {rnd.choice(["type", "text", "body", "from", "timestamp", "location", "messages", "value",
                                      "changes", "entry", "field", "metadata", "contacts"]): valor(n + 1)
                          for _ in range(rnd.randint(0, 4))}]
        return rnd.choice(opciones)

    for _ in range(150):
        estructura = {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages",
                                                                                      "value": valor()}]}]}
        cuerpo = json.dumps(estructura).encode()
        r = business.post(URL, content=cuerpo, headers=firmar(cuerpo))
        assert r.status_code == 200, r.text


def test_el_modulo_nunca_envia_mensajes():
    from app.api import whatsapp_business as api
    from app.services import whatsapp_business as srv

    fuente = inspect.getsource(srv) + inspect.getsource(api)
    for prohibido in ("graph.facebook.com", "httpx", "requests", "urllib", "/messages\"", "mark_as_read"):
        assert prohibido not in fuente
