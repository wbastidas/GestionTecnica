"""Requisitos agregados en la revisión de cumplimiento: firma del jefe de guardia, pérdidas NTE INEN, materiales del
catálogo, métricas, administrador inicial, conservación de datos personales y prueba diaria del lector."""
from __future__ import annotations

import io
import uuid
from datetime import datetime, timedelta, timezone

from PIL import Image
from sqlalchemy import select

from app.db import SessionLocal, ahora
from app.models import Cuadrilla, EstadoLectorWhatsapp, Incidente, Persona, PuntoInstalacion, Transformador, Usuario

TZ = timezone(timedelta(hours=-5))


def _png(cliente, bucket="documentos") -> int:
    buf = io.BytesIO()
    img = Image.new("RGB", (300, 120), (255, 255, 255))
    for x in range(40, 260):
        img.putpixel((x, 60 + (x % 20) - 10), (10, 42, 92))
    img.save(buf, "PNG")
    r = cliente.post("/api/archivos", files={"archivo": ("firma.png", buf.getvalue(), "image/png")}, data={"bucket": bucket})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _reporte(db, cuadrilla: str, firma_id: int | None) -> dict:
    c = db.scalar(select(Cuadrilla).where(Cuadrilla.codigo == cuadrilla))
    jefe = db.scalar(select(Usuario).where(Usuario.username == f"{cuadrilla.lower()}.jefe")).persona_id
    otros = [p.id for p in db.scalars(select(Persona).where(Persona.cuadrilla_id == c.id).order_by(Persona.id)) if p.id != jefe]
    dia = (datetime.now(TZ) - timedelta(days=2)).replace(hour=9, minute=0, second=0, microsecond=0)
    return {"client_uuid": str(uuid.uuid4()), "fecha": dia.date().isoformat(), "cuadrilla_id": c.id,
            "jefe_guardia_id": jefe, "liniero1_id": otros[0], "hora_inicio": dia.isoformat(), "firma_archivo_id": firma_id,
            "actividades": [{"actividad_codigo": "MANT-RED", "detalle": "Mantenimiento (prueba)",
                             "hora_inicio": dia.isoformat(), "hora_fin": (dia + timedelta(hours=2)).isoformat()}]}


def test_firma_del_jefe_de_guardia_en_reporte_y_pdf(como, db):
    cuad, otro, jefe = como("c02.jefe"), como("c02.liniero1"), como("jefe.milagro")
    # Una firma subida por otra persona, o fuera del bucket de documentos, no se acepta
    ajena = _png(otro)
    r = cuad.post("/api/reportes", json=_reporte(db, "C02", ajena))
    assert r.status_code == 422 and "firma" in r.json()["detail"]["mensaje"].lower()
    r = cuad.post("/api/reportes", json=_reporte(db, "C02", _png(cuad, bucket="fotos-activos")))
    assert r.status_code == 422

    firma = _png(cuad)
    r = cuad.post("/api/reportes", json=_reporte(db, "C02", firma))
    assert r.status_code == 200, r.text
    rep = cuad.get(f"/api/reportes/{r.json()['id']}").json()
    assert rep["firma_archivo_id"] == firma and rep["firma_url"]
    pdf = cuad.get(f"/api/reportes/{rep['id']}/pdf").content
    assert pdf[:4] == b"%PDF" and b"/Image" in pdf
    _ = jefe


def test_perdidas_frente_a_nte_inen(como, db):
    from app.services.transformadores import comparar_perdidas

    # 25 kVA monofásico: máximos referenciales 98 W en vacío y 289 W con carga
    t = Transformador(fases=1, potencia_kva=25, tipo="CONVENCIONAL", perdidas_vacio_w=90, perdidas_carga_w=310)
    r = comparar_perdidas(db, t)
    assert r["norma"] == "NTE INEN 2114" and not r["interpolado"]
    assert r["vacio"]["cumple"] is True and r["carga"]["cumple"] is False and r["carga"]["exceso_pct"] > 0
    # Potencia no normalizada: se interpola entre 15 y 25 kVA
    r = comparar_perdidas(db, Transformador(fases=1, potencia_kva=20, tipo="CONVENCIONAL"))
    assert r["interpolado"] and abs(r["vacio"]["max_w"] - 83.0) < 0.01 and r["vacio"]["cumple"] is None
    # Trifásico usa NTE INEN 2115; los de potencia no se comparan
    assert comparar_perdidas(db, Transformador(fases=3, potencia_kva=75, tipo="CONVENCIONAL"))["norma"] == "NTE INEN 2115"
    assert comparar_perdidas(db, Transformador(fases=3, potencia_kva=5000, tipo="POTENCIA")) is None
    # La ficha lo publica y el catálogo se administra como los demás
    tid = db.scalar(select(Transformador.id).limit(1))
    assert "perdidas_norma" in como("jefe.milagro").get(f"/api/transformadores/{tid}").json()
    assert len(como("admin").get("/api/catalogos/perdidas-inen").json()) >= 30


def test_materiales_del_evento_deben_estar_en_catalogo(como, db):
    c01 = db.scalar(select(Cuadrilla).where(Cuadrilla.codigo == "C01"))
    t = db.scalar(select(Transformador).join(PuntoInstalacion, PuntoInstalacion.id == Transformador.punto_instalacion_id)
                  .where(PuntoInstalacion.zona_id == c01.zona_id, Transformador.estado == "INSTALADO").limit(1))
    cuad = como("c01.jefe")
    r = cuad.post(f"/api/transformadores/{t.id}/eventos", json={
        "tipo": "MEDICION", "mediciones": {"tension_v": {"A": 120.5, "B": 119.8}, "corriente_a": {"A": 40.1}},
        "materiales": [{"material_codigo": "NO-EXISTE", "cantidad": 1}]})
    assert r.status_code == 422 and "NO-EXISTE" in r.json()["detail"]["mensaje"]
    cu = uuid.uuid4()
    cuerpo = {"client_uuid": str(cu), "tipo": "MEDICION", "mediciones": {"corriente_a": {"A": 40.1}}}
    r1 = cuad.post(f"/api/transformadores/{t.id}/eventos", json=cuerpo)
    assert r1.status_code == 200, r1.text
    # Reenvío desde la bandeja sin conexión: el mismo client_uuid no duplica el evento
    assert cuad.post(f"/api/transformadores/{t.id}/eventos", json=cuerpo).json()["id"] == r1.json()["id"]


def test_metricas_solo_red_interna(app, como):
    from fastapi.testclient import TestClient

    c = TestClient(app)
    como("admin").get("/api/inicio")
    r = c.get("/metrics")
    assert r.status_code == 200
    assert "gt_conector_ultima_ejecucion_ok" in r.text and "gt_incidentes_abiertos" in r.text
    assert "gt_http_peticiones_total" in r.text
    assert c.get("/metrics", headers={"X-Forwarded-For": "200.1.1.1"}).status_code == 404


def test_administrador_inicial_solo_si_no_hay_ninguno(db):
    from app.seed.base import crear_admin_inicial

    assert crear_admin_inicial(db, "intruso") is False
    assert db.scalar(select(Usuario).where(Usuario.username == "intruso")) is None


def test_conservacion_de_datos_personales(db):
    from app.tasks.tareas import conservar_datos_personales

    inc = db.scalar(select(Incidente).where(Incidente.estado == "CERRADO", Incidente.telefono.is_not(None)).limit(1))
    assert inc is not None
    inc_id = inc.id
    inc.cerrado_en = ahora() - timedelta(days=800)
    db.commit()
    assert conservar_datos_personales() >= 1
    with SessionLocal() as nueva:  # sesión nueva: ve lo que confirmó la tarea
        inc = nueva.get(Incidente, inc_id)
        assert inc.telefono is None and inc.reclamante_nombre is None


def test_prueba_diaria_del_lector(db, monkeypatch):
    from app.tasks import tareas

    db.add(EstadoLectorWhatsapp(estado="CONECTADO", detalle="prueba"))
    db.commit()
    monkeypatch.setattr(tareas.parametros, "obtener", lambda _db, clave: 0 if clave == "inc.lector_sin_mensajes_h" else 10)
    assert tareas._sin_mensajes(db) is True
    db.commit()
    assert tareas._sin_mensajes(db) is False  # una alerta por día como máximo


def test_hurto_lo_registra_la_cuadrilla_y_lo_revisa_otro(como, db):
    c01 = db.scalar(select(Cuadrilla).where(Cuadrilla.codigo == "C01"))
    t = db.scalar(select(Transformador).join(PuntoInstalacion, PuntoInstalacion.id == Transformador.punto_instalacion_id)
                  .where(PuntoInstalacion.zona_id == c01.zona_id, Transformador.estado == "INSTALADO")
                  .order_by(Transformador.id.desc()).limit(1))
    cuad, jefe, taller = como("c01.jefe"), como("jefe.milagro"), como("taller1")
    assert "HURTO" in cuad.get(f"/api/transformadores/{t.id}").json()["transiciones_posibles"]
    r = taller.post(f"/api/transformadores/{t.id}/eventos", json={"tipo": "HURTO", "observacion": "Prueba sin permiso"})
    assert r.status_code == 403
    r = cuad.post(f"/api/transformadores/{t.id}/eventos", json={"tipo": "HURTO", "observacion": "corto"})
    assert r.status_code == 422  # debe describir el hecho
    r = cuad.post(f"/api/transformadores/{t.id}/eventos", json={
        "tipo": "HURTO", "observacion": "Poste sin transformador al llegar; denuncia en trámite (prueba)"})
    assert r.status_code == 200, r.text
    evento = r.json()["id"]
    assert cuad.get(f"/api/transformadores/{t.id}").json()["estado"] == "HURTADO"
    # Quien registra no revisa su propio movimiento; el jefe sí
    assert cuad.post(f"/api/transformadores/eventos/{evento}/revision", json={"decision": "APROBADO"}).status_code in (403, 422)
    r = jefe.post(f"/api/transformadores/eventos/{evento}/revision", json={"decision": "APROBADO"})
    assert r.status_code == 200, r.text
