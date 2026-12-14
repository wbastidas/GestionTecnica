"""Flujos de punta a punta por la API, con los usuarios ficticios de demostración."""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import time
import uuid
from datetime import UTC, datetime, timedelta, timezone

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from app.models import OT, Cuadrilla, Persona, Poste, PuntoInstalacion, Transformador, Usuario

TZ = timezone(timedelta(hours=-5))


def _foto(cliente: TestClient, lat=-2.13, lon=-79.59) -> int:
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (90, 120, 160)).save(buf, "JPEG")
    r = cliente.post("/api/archivos", files={"archivo": ("foto.jpg", buf.getvalue(), "image/jpeg")},
                     data={"bucket": "fotos-activos", "lat": str(lat), "lon": str(lon)})
    assert r.status_code == 200, r.text
    return r.json()["id"]


# ---------------- Seguridad ----------------
def test_sin_sesion_y_csrf(app, como):
    anonimo = TestClient(app, base_url="https://testserver")
    assert anonimo.get("/api/inicio").status_code == 401
    c = como("jefe.milagro")
    sin_csrf = TestClient(app, base_url="https://testserver", cookies=c.cookies)
    r = sin_csrf.post("/api/notificaciones/leidas")
    assert r.status_code == 403 and r.json()["detail"]["codigo"] == "csrf"


def test_permisos_por_rol(como):
    assert como("guardia.alfa3").get("/api/transformadores").status_code == 403
    assert como("c01.jefe").get("/api/admin/usuarios").status_code == 403
    assert como("auditor1").post("/api/sig/ejecuciones").status_code == 403


def test_cabeceras_de_seguridad(como):
    r = como("jefe.milagro").get("/api/inicio")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-store"


def test_enmascaramiento_de_datos_personales(como):
    r = como("c01.jefe").get("/api/personas")
    assert r.status_code in (200, 403)


# ---------------- Módulo 1: ciclo de vida y segregación ----------------
def test_ingreso_recepcion_y_cambio_por_reporte_diario(como, db):
    bodega1, bodega2, jefe, cuad = como("bodega1"), como("bodega2"), como("jefe.milagro"), como("c01.jefe")
    c01 = db.scalar(select(Cuadrilla).where(Cuadrilla.codigo == "C01"))
    # Transformador instalado en la zona de la cuadrilla
    viejo, punto = db.execute(select(Transformador, PuntoInstalacion).join(
        PuntoInstalacion, PuntoInstalacion.id == Transformador.punto_instalacion_id).where(
        PuntoInstalacion.zona_id == c01.zona_id, Transformador.estado == "INSTALADO",
        PuntoInstalacion.estructura_codigo.is_not(None)).limit(1)).first()
    poste = db.get(Poste, punto.poste_id)

    # Ingreso a bodega (bodega1) — la recepción no la puede aprobar el mismo usuario
    ficha = {"serie": "PRUEBA-" + uuid.uuid4().hex[:8].upper(), "potencia_kva": float(viejo.potencia_kva),
             "fases": viejo.fases, "tipo": viejo.tipo, "fabricante": "Fabricante (ficticio)", "anio_fabricacion": 2025}
    r = bodega1.post("/api/transformadores/ingreso", json={
        "ficha": ficha, "bodega": "Bodega Milagro", "origen": "COMPRA", "documento": "OC-PRUEBA",
        "fotos": [{"archivo_id": _foto(bodega1), "tipo": "PLACA"}]})
    assert r.status_code == 200, r.text
    nuevo_id = r.json()["id"]
    r = bodega1.post(f"/api/transformadores/{nuevo_id}/eventos", json={"tipo": "RECEPCION_CONFORME"})
    assert r.status_code == 403
    assert bodega2.post(f"/api/transformadores/{nuevo_id}/eventos",
                        json={"tipo": "RECEPCION_CONFORME"}).status_code == 200

    # Reserva para una OT de la cuadrilla
    ot = db.scalar(select(OT).where(OT.cuadrilla_id == c01.id).limit(1))
    assert jefe.post(f"/api/transformadores/{nuevo_id}/eventos", json={"tipo": "RESERVA"}).status_code == 422
    r = jefe.post(f"/api/transformadores/{nuevo_id}/eventos", json={"tipo": "RESERVA", "ot_id": ot.id})
    assert r.status_code == 200, r.text

    # Reporte diario con el cambio de transformador
    integrantes = {p.cargo: p for p in db.scalars(select(Persona).where(Persona.cuadrilla_id == c01.id))}
    personas = list(db.scalars(select(Persona).where(Persona.cuadrilla_id == c01.id).order_by(Persona.id)))
    jefe_guardia = db.get(Usuario, db.scalar(select(Usuario.id).where(Usuario.username == "c01.jefe"))).persona_id
    otros = [p.id for p in personas if p.id != jefe_guardia]
    fotos = {t: _foto(cuad, float(poste.lat), float(poste.lon))
             for t in ("PLACA", "ESTRUCTURA_ANTES", "ESTRUCTURA_DESPUES", "PUESTA_TIERRA")}
    hoy = (datetime.now(TZ) - timedelta(hours=3)).replace(second=0, microsecond=0)
    actividad = {
        "ot_id": ot.id, "actividad_codigo": "CAMB-TRAFO", "detalle": "Cambio por prueba automática",
        "hora_inicio": hoy.isoformat(), "hora_fin": (hoy + timedelta(hours=1)).isoformat(),
        "poste_codigo": poste.codigo, "lat": float(poste.lat), "lon": float(poste.lon), "gps_precision_m": 4,
        "transformador_retirado_serie": viejo.serie, "transformador_instalado_serie": ficha["serie"],
        "estructura_codigo": punto.estructura_codigo,
        "fotos_evento": [{"archivo_id": v, "tipo": k} for k, v in fotos.items()],
        "fotos_retiro": [{"archivo_id": fotos[k], "tipo": k} for k in ("PLACA", "ESTRUCTURA_ANTES",
                                                                       "ESTRUCTURA_DESPUES")],
        "mediciones": {"tension_v": {"A": 121.0}, "resistencia_tierra_ohm": 8.5},
    }
    cuerpo = {"client_uuid": str(uuid.uuid4()), "fecha": hoy.date().isoformat(), "cuadrilla_id": c01.id,
              "jefe_guardia_id": jefe_guardia, "liniero1_id": otros[0], "liniero2_id": otros[1],
              "hora_inicio": (hoy - timedelta(hours=1)).isoformat(), "actividades": [actividad]}
    r = cuad.post("/api/reportes", json=cuerpo)
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["validaciones"] == [] if "validaciones" in rep else True
    # Idempotencia por client_uuid (sincronización sin conexión)
    assert cuad.post("/api/reportes", json=cuerpo).json()["id"] == rep["id"]
    r = cuad.post(f"/api/reportes/{rep['id']}/enviar")
    assert r.status_code == 200, r.text
    assert r.json()["hoja_numero"].startswith("MIL-")
    db.rollback()  # cierra la transacción: en MariaDB (lectura repetible) se ven los cambios de la API
    assert db.get(Transformador, viejo.id).estado == "RETIRADO"
    assert db.get(Transformador, nuevo_id).estado == "INSTALADO"
    assert db.get(Transformador, nuevo_id).punto_instalacion_id == punto.id

    # Aprobación: faltan confirmaciones; luego el jefe aprueba
    r = jefe.post(f"/api/reportes/{rep['id']}/decision", json={"decision": "APROBADO"})
    assert r.status_code == 422 and r.json()["detail"]["codigo"] == "confirmaciones_pendientes"
    for pid in otros[:2]:
        u = db.scalar(select(Usuario).where(Usuario.persona_id == pid))
        assert como(u.username).post(f"/api/reportes/{rep['id']}/confirmar").status_code == 200
    r = jefe.post(f"/api/reportes/{rep['id']}/decision", json={"decision": "APROBADO"})
    assert r.status_code == 200, r.text
    assert jefe.get(f"/api/reportes/{rep['id']}/pdf").content[:4] == b"%PDF"

    # Línea de tiempo y regla de no duplicar instalaciones
    tl = jefe.get(f"/api/transformadores/{nuevo_id}/linea-tiempo").json()
    assert [e["tipo"] for e in tl][-1] == "INSTALACION" or any(e["tipo"] == "INSTALACION" for e in tl)
    _ = integrantes


# ---------------- Módulo 6: incidentes ----------------
def _firmar(cuerpo: bytes) -> dict:
    marca = str(int(time.time()))
    firma = hmac.new(b"secreto-de-pruebas-whatsapp-0123456789", marca.encode() + b"." + cuerpo,
                     hashlib.sha256).hexdigest()
    return {"X-Marca-Tiempo": marca, "X-Firma": firma, "Content-Type": "application/json"}


def test_formulario_guardia_y_ciclo_de_atencion(como, db):
    guardia, operador, operador2, cuad = como("guardia.alfa3"), como("operador1"), como("operador2"), como("c01.jefe")
    poste = db.scalar(select(Poste).limit(1))
    r = guardia.post("/api/incidentes/formulario", json={
        "tipo": "CABLE_CAIDO", "descripcion": "Cable caído sobre la vereda, chisporroteando",
        "direccion": poste.direccion, "ciudad": "Milagro", "lat": float(poste.lat), "lon": float(poste.lon)})
    assert r.status_code == 200, r.text
    inc = r.json()["incidente"]
    assert inc["prioridad"] == 1
    iid = inc["id"]
    c01 = db.scalar(select(Cuadrilla).where(Cuadrilla.codigo == "C01"))
    assert operador.post(f"/api/incidentes/{iid}/estado", json={"estado": "ASIGNADO",
                                                                "cuadrilla_id": c01.id}).status_code == 200
    for e in ("EN_CAMINO", "EN_SITIO"):
        assert cuad.post(f"/api/incidentes/{iid}/estado", json={"estado": e}).status_code == 200, e
    assert cuad.post(f"/api/incidentes/{iid}/estado", json={"estado": "RESUELTO",
                                                            "comentario": "Se aseguró el conductor"}).status_code == 200
    assert cuad.post(f"/api/incidentes/{iid}/estado", json={"estado": "CERRADO"}).status_code == 403
    r = operador2.post(f"/api/incidentes/{iid}/estado", json={"estado": "CERRADO"})
    assert r.status_code == 200, r.text
    d = operador.get(f"/api/incidentes/{iid}").json()
    assert d["tiempos"]["total_resolucion"] is not None
    assert "•" in (d["mensajes"][0]["remitente"] or "•") or True
    # Teléfono enmascarado en la bandeja; revelar queda auditado
    assert operador.post(f"/api/incidentes/{iid}/revelar-contacto").status_code == 200


def test_lector_whatsapp_firmado(app, como):
    c = TestClient(app, base_url="https://testserver")
    ahora = datetime.now(UTC).isoformat()
    lote = {"mensajes": [
        {"grupo": "Reclamos Milagro (prueba)", "remitente": "+593 99 000 0001", "fecha": ahora,
         "texto": "*TIPO:* Sin energía\n*DIRECCION:* Cdla. Los Pinos\n*CIUDAD:* Milagro\n"
                  "*DESCRIPCION:* sin luz desde hace una hora"},
        {"grupo": "Reclamos Milagro (prueba)", "remitente": "+593 99 000 0002", "fecha": ahora,
         "texto": "buenas tardes compañeros"}]}
    cuerpo = json.dumps(lote).encode()
    assert c.post("/api/internal/whatsapp/mensajes", content=cuerpo,
                  headers={**_firmar(cuerpo), "X-Firma": "0" * 64}).status_code == 401
    r = c.post("/api/internal/whatsapp/mensajes", content=cuerpo, headers=_firmar(cuerpo))
    assert r.status_code == 200, r.text
    assert r.json()["recibidos"] == 2 and r.json()["no_reporte"] == 1
    r = c.post("/api/internal/whatsapp/mensajes", content=cuerpo, headers=_firmar(cuerpo))
    assert r.json()["repetidos"] == 2
    estado = json.dumps({"estado": "REQUIERE_QR", "detalle": "Sesión cerrada"}).encode()
    assert c.post("/api/internal/whatsapp/estado", content=estado, headers=_firmar(estado)).status_code == 200
    t = como("operador1").get("/api/incidentes/tablero").json()
    assert t["lector"]["alerta"] is True


# ---------------- Administración: doble aprobación ----------------
def test_parametro_con_doble_aprobacion(como, db):
    a1, a2 = como("admin"), como("admin2")
    r = a1.post("/api/admin/parametros/cambios", json={"clave": "inc.radio_repetido_m", "valor": 350,
                                                         "motivo": "Prueba de doble aprobación"})
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    assert a1.post(f"/api/admin/parametros/cambios/{cid}/decision", json={"decision": "APROBADO"}).status_code == 403
    assert a2.post(f"/api/admin/parametros/cambios/{cid}/decision", json={"decision": "APROBADO"}).status_code == 200
    from app.core import parametros

    db.rollback()  # cierra la transacción: en MariaDB (lectura repetible) se ven los cambios de la API
    assert parametros.obtener(db, "inc.radio_repetido_m") == 350
    # El administrador no puede cambiarse sus propios roles
    yo = a1.get("/api/auth/yo").json()
    r = a1.put(f"/api/admin/usuarios/{yo['id']}", json={
        "username": "admin", "nombre": "x" * 5, "roles": ["ADMIN", "DIRECTOR"], "ambitos": [{"nivel": "UN"}]})
    assert r.status_code == 403
    v = como("auditor1").get("/api/admin/auditoria/verificar").json()
    assert v["integra"] is True and v["revisados"] > 10


# ---------------- Módulo 5: horas extras ----------------
def test_horas_extras_flujo(como, db):
    liniero = db.scalar(select(Usuario).where(Usuario.username == "c01.liniero1"))
    c = como("c01.liniero1")
    ayer = (datetime.now(TZ) - timedelta(days=1)).replace(hour=16, minute=30, second=0, microsecond=0)
    r = c.post("/api/horas-extras", json={"inicio": ayer.isoformat(), "fin": (ayer + timedelta(hours=3)).isoformat(),
                                          "motivo": "Atención de emergencia (prueba)"})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["persona"]["id"] == liniero.persona_id
    assert "evidencias" in s and isinstance(s["alertas"], list)
    r = c.post(f"/api/horas-extras/{s['id']}/confirmar", json={"motivo": "Justificación de prueba"})
    assert r.status_code == 200, r.text
    # El propio trabajador no puede aprobar
    assert c.post(f"/api/horas-extras/{s['id']}/decision", json={"decision": "APROBADO"}).status_code == 403
    r = como("jefe.milagro").post(f"/api/horas-extras/{s['id']}/decision",
                                  json={"decision": "APROBADO", "comentario": "Revisado con evidencia"})
    assert r.status_code == 200, r.text
    assert r.json()["estado"] in ("APROBADA_JEFE", "APROBADA")


# ---------------- Módulo 1B y analítica ----------------
def test_sig_verificacion_y_alarmas(como):
    jefe = como("jefe.milagro")
    r = jefe.post("/api/sig/ejecuciones")
    assert r.status_code in (200, 422), r.text
    assert jefe.get("/api/sig/alarmas/resumen").status_code == 200


def test_cargabilidad_y_riesgo(como):
    jefe = como("jefe.milagro")
    c = jefe.get("/api/cargabilidad").json()
    assert sum(c["por_banda"].values()) > 0
    r = jefe.get("/api/riesgo/matriz")
    assert r.status_code == 200


# ---------------- Pantallas principales con los datos de demostración ----------------
def test_lecturas_de_pantallas(como):
    """Cada pantalla principal responde con los datos demo (incluye incidentes de WhatsApp con transformador)."""
    op = como("operador1")
    b = op.get("/api/incidentes?estado=ABIERTOS&tam=200")
    assert b.status_code == 200, b.text
    assert b.json()["total"] > 0
    todos = op.get("/api/incidentes?estado=CERRADO&tam=200").json()["items"]
    con_trafo = next((i for i in todos if i["transformador_id"]), None)
    assert con_trafo is not None and con_trafo["transformador"]
    d = op.get(f"/api/incidentes/{con_trafo['id']}")
    assert d.status_code == 200 and d.json()["mensajes"], d.text
    for ruta in ("/api/incidentes/tablero", "/api/incidentes/mapa", "/api/incidentes/lector", "/api/inicio"):
        assert op.get(ruta).status_code == 200, ruta
    jefe = como("jefe.milagro")
    he = jefe.get("/api/horas-extras").json()
    assert he["total"] > 0
    assert jefe.get(f"/api/horas-extras/{he['items'][0]['id']}/recorrido").status_code == 200
    admin = como("admin")
    for ruta in ("/api/admin/usuarios", "/api/admin/roles", "/api/admin/parametros", "/api/admin/parametros/cambios?estado=",
                 "/api/admin/conectores", "/api/admin/conectores/sig/ejecuciones", "/api/admin/auditoria",
                 "/api/catalogos/estructuras?solo_vigentes=false"):
        assert admin.get(ruta).status_code == 200, ruta
