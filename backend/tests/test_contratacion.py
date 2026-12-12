"""Control de procesos de contratación pública: reglas, flujo documental, cierre y permisos."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

from app.services import contratacion_catalogo as cat

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def subir_pdf(cliente) -> int:
    r = cliente.post("/api/archivos", files={"archivo": ("doc.pdf", PDF, "application/pdf")},
                     data={"bucket": "documentos"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def nuevo(cliente, **extra) -> dict:
    datos = {"objeto": "Adquisición de prueba de crucetas metálicas (ficticio)", "tipo_objeto": "BIEN",
             "procedimiento": "SUBASTA", "presupuesto_referencial": 150000, "cpc": "4291100",
             "unidad_requirente": "Distribución (prueba)", "client_uuid": str(uuid.uuid4())}
    datos.update(extra)
    r = cliente.post("/api/contratacion/procesos", json=datos)
    assert r.status_code == 200, r.text
    return r.json()


def ficha(cliente, pid: int) -> dict:
    r = cliente.get(f"/api/contratacion/procesos/{pid}")
    assert r.status_code == 200, r.text
    return r.json()


def docs_de(f: dict, etapa: str) -> list[dict]:
    return next(e for e in f["etapas"] if e["codigo"] == etapa)["documentos"]


def completar_etapa(carga, revisa, pid: int) -> None:
    """Carga y aprueba (con otra persona) los documentos de la etapa actual; los opcionales, «no aplica»."""
    f = ficha(carga, pid)
    for d in docs_de(f, f["etapa_actual"]):
        if d["estado"] in ("APROBADO", "NO_APLICA"):
            continue
        if not d["obligatorio"]:
            r = carga.post(f"/api/contratacion/procesos/{pid}/documentos/{d['id']}/no-aplica",
                           json={"motivo": "No se requiere en esta prueba"})
            assert r.status_code == 200, r.text
            continue
        r = carga.post(f"/api/contratacion/procesos/{pid}/documentos/{d['id']}",
                       json={"archivo_id": subir_pdf(carga), "referencia": f"MEM-{d['codigo']}"})
        assert r.status_code == 200, r.text
        r = revisa.post(f"/api/contratacion/procesos/{pid}/documentos/{d['id']}/revision",
                        json={"decision": "APROBADO"})
        assert r.status_code == 200, r.text


# ---------------------------------------------------------------------------------------------------------------
# Catálogo
# ---------------------------------------------------------------------------------------------------------------
def test_catalogo_procedimientos_vigentes():
    assert set(cat.PROCEDIMIENTOS) >= {"CATALOGO", "INFIMA", "SUBASTA", "LICITACION", "CONSULTORIA",
                                       "FERIA_INCLUSIVA", "PRECIO_FIJO", "REGIMEN_ESPECIAL", "EMERGENCIA"}
    nombres = " ".join(p.nombre.lower() for p in cat.PROCEDIMIENTOS.values())
    for eliminado in ("menor cuantía", "cotización", "lista corta"):
        assert eliminado not in nombres
    # Comisión técnica desde USD 100 000; por debajo, servidor designado
    alto = {d["codigo"] for d in cat.plantilla("LICITACION", "OBRA", 150000).documentos}
    bajo = {d["codigo"] for d in cat.plantilla("LICITACION", "OBRA", 50000).documentos}
    assert "COMISION_TECNICA" in alto and "COMISION_TECNICA" not in bajo
    assert "SUBASTA" not in cat.sugerir("OBRA", 200000, False)
    assert cat.sugerir("BIEN", 5000, True)[0] == "CATALOGO"


@pytest.mark.parametrize("datos,mensaje", [
    ({"procedimiento": "SUBASTA", "tipo_objeto": "OBRA"}, "subasta"),
    ({"procedimiento": "MENOR_CUANTIA"}, "Menor cuantía"),
    ({"procedimiento": "INFIMA", "presupuesto_referencial": 12000}, "10,000"),
    ({"procedimiento": "LICITACION", "presupuesto_referencial": None}, "presupuesto"),
    ({"procedimiento": "REGIMEN_ESPECIAL", "categoria_especial": None}, "categoría"),
    ({"procedimiento": "LICITACION", "tipo_objeto": "CONSULTORIA"}, "concurso"),
    ({"cpc": "42-91;DROP"}, "CPC"),
])
def test_validaciones_de_creacion(como, datos, mensaje):
    c = como("compras1")
    base = {"objeto": "Proceso inválido de prueba (ficticio)", "tipo_objeto": "BIEN", "procedimiento": "SUBASTA",
            "presupuesto_referencial": 50000, "unidad_requirente": "Prueba"}
    base.update(datos)
    r = c.post("/api/contratacion/procesos", json=base)
    assert r.status_code == 422, r.text
    assert mensaje.lower() in r.text.lower()


def test_creacion_idempotente_y_codigo(como):
    c = como("compras1")
    u = str(uuid.uuid4())
    a = nuevo(c, client_uuid=u)
    b = nuevo(c, client_uuid=u)
    assert a["id"] == b["id"] and a["codigo"].startswith("CP-")
    f = ficha(c, a["id"])
    assert f["etapa_actual"] == "PREP_NECESIDAD" and f["estado"] == "EN_PREPARACION"
    assert f["avance"] == 0 and len(f["etapas"]) == 11


# ---------------------------------------------------------------------------------------------------------------
# Flujo documental y segregación de funciones
# ---------------------------------------------------------------------------------------------------------------
def test_no_avanza_sin_documentos_y_segregacion(como):
    c1, c2 = como("compras1"), como("compras2")
    p = nuevo(c1)
    r = c1.post(f"/api/contratacion/procesos/{p['id']}/avanzar")
    assert r.status_code == 422 and "documentos_pendientes" in r.text
    d = docs_de(ficha(c1, p["id"]), "PREP_NECESIDAD")[0]
    r = c1.post(f"/api/contratacion/procesos/{p['id']}/documentos/{d['id']}", json={"archivo_id": subir_pdf(c1)})
    assert r.status_code == 200
    # Quien carga no aprueba
    r = c1.post(f"/api/contratacion/procesos/{p['id']}/documentos/{d['id']}/revision", json={"decision": "APROBADO"})
    assert r.status_code == 403
    # Observación sin explicación: rechazada
    r = c2.post(f"/api/contratacion/procesos/{p['id']}/documentos/{d['id']}/revision", json={"decision": "OBSERVADO"})
    assert r.status_code == 422
    r = c2.post(f"/api/contratacion/procesos/{p['id']}/documentos/{d['id']}/revision",
                json={"decision": "OBSERVADO", "comentario": "Falta la firma del requirente"})
    assert r.status_code == 200
    f = ficha(c1, p["id"])
    assert any(a["codigo"] == "observados" for a in f["alertas"])
    # Un documento obligatorio no puede marcarse «no aplica»
    r = c1.post(f"/api/contratacion/procesos/{p['id']}/documentos/{d['id']}/no-aplica",
                json={"motivo": "No quiero cargarlo"})
    assert r.status_code == 422


def test_archivo_ajeno_o_de_otro_repositorio(como):
    c1, c2 = como("compras1"), como("compras2")
    p = nuevo(c1)
    d = docs_de(ficha(c1, p["id"]), "PREP_NECESIDAD")[0]
    ajeno = subir_pdf(c2)
    r = c1.post(f"/api/contratacion/procesos/{p['id']}/documentos/{d['id']}", json={"archivo_id": ajeno})
    assert r.status_code == 422
    # Fecha futura
    r = c1.post(f"/api/contratacion/procesos/{p['id']}/documentos/{d['id']}",
                json={"archivo_id": subir_pdf(c1), "fecha_documento": "2999-01-01"})
    assert r.status_code == 422
    # Documento de otro proceso (IDOR)
    q = nuevo(c1)
    r = c1.post(f"/api/contratacion/procesos/{q['id']}/documentos/{d['id']}", json={"archivo_id": subir_pdf(c1)})
    assert r.status_code == 404


def test_flujo_completo_hasta_adjudicacion(como):
    c1, c2 = como("compras1"), como("compras2")
    p = nuevo(c1)
    pid = p["id"]
    hoy = __import__("datetime").date.today()
    fechas = {e: str(hoy + timedelta(days=i * 3)) for i, e in enumerate(
        ["PRE_CONVOCATORIA", "PRE_PREGUNTAS", "PRE_OFERTAS", "PRE_CALIFICACION", "PRE_ADJUDICACION"])}
    assert c1.put(f"/api/contratacion/procesos/{pid}/cronograma", json={"fechas": fechas}).status_code == 200
    # Fechas fuera de orden: rechazadas
    r = c1.put(f"/api/contratacion/procesos/{pid}/cronograma",
               json={"fechas": {"PRE_CONVOCATORIA": str(hoy + timedelta(days=60))}})
    assert r.status_code == 422
    # Archivar no aplica tras la convocatoria; cancelar sí antes de las ofertas
    while True:
        f = ficha(c1, pid)
        completar_etapa(c1, c2, pid)
        if f["etapa_actual"] == "PRE_ADJUDICACION":
            break
        r = c1.post(f"/api/contratacion/procesos/{pid}/avanzar")
        assert r.status_code == 200, r.text
        if r.json()["codigo"] == "PRE_OFERTAS":
            # El cronograma ya no se modifica después de las preguntas (RG 97)
            r2 = c1.put(f"/api/contratacion/procesos/{pid}/cronograma",
                        json={"fechas": {"PRE_ADJUDICACION": str(hoy + timedelta(days=40))}})
            assert r2.status_code == 422 and "RG 97" in r2.text
    f = ficha(c1, pid)
    assert f["estado"] == "EN_CURSO" and f["avance"] == 100
    # Reclamo en curso impide adjudicar (RG 111)
    assert c1.post(f"/api/contratacion/procesos/{pid}/reclamo",
                   json={"activo": True, "detalle": "Reclamo de oferente (ficticio)"}).status_code == 200
    adj = {"resultado": "ADJUDICADO", "adjudicatario_nombre": "Proveedor Ficticio S.A.",
           "adjudicatario_ruc": "0999999999001", "monto_adjudicado": 140000}
    r = c1.post(f"/api/contratacion/procesos/{pid}/cierre", json=adj)
    assert r.status_code == 422 and "RG 111" in r.text
    c1.post(f"/api/contratacion/procesos/{pid}/reclamo", json={"activo": False})
    r = c1.post(f"/api/contratacion/procesos/{pid}/cierre", json={**adj, "adjudicatario_ruc": "123"})
    assert r.status_code == 422
    r = c1.post(f"/api/contratacion/procesos/{pid}/cierre", json=adj)
    assert r.status_code == 200, r.text
    f = ficha(c1, pid)
    assert f["estado"] == "ADJUDICADO" and all(e["estado"] == "COMPLETADA" for e in f["etapas"])
    # Cerrado: no admite cambios
    d = docs_de(f, "PREP_NECESIDAD")[0]
    r = c1.post(f"/api/contratacion/procesos/{pid}/documentos/{d['id']}", json={"archivo_id": subir_pdf(c1)})
    assert r.status_code == 422
    assert c1.post(f"/api/contratacion/procesos/{pid}/cierre", json=adj).status_code == 422


def test_cierres_anticipados(como):
    c1, c2 = como("compras1"), como("compras2")
    # Archivar en la fase preparatoria
    p = nuevo(c1)
    r = c1.post(f"/api/contratacion/procesos/{p['id']}/cierre", json={"resultado": "DESIERTO",
                                                                      "motivo": "Sin ofertas presentadas"})
    assert r.status_code == 422  # todavía no hay convocatoria
    r = c1.post(f"/api/contratacion/procesos/{p['id']}/cierre", json={"resultado": "ARCHIVADO", "motivo": "corto"})
    assert r.status_code == 422
    r = c1.post(f"/api/contratacion/procesos/{p['id']}/cierre",
                json={"resultado": "ARCHIVADO", "motivo": "La necesidad fue cubierta por otra unidad"})
    assert r.status_code == 200
    # Cancelar exige estar en la fase precontractual y la resolución motivada
    q = nuevo(c1)
    for _ in range(4):
        completar_etapa(c1, c2, q["id"])
        assert c1.post(f"/api/contratacion/procesos/{q['id']}/avanzar").status_code == 200
    cancelar = {"resultado": "CANCELADO", "motivo": "Cambió la necesidad institucional (LOSNCP 32)"}
    assert c1.post(f"/api/contratacion/procesos/{q['id']}/cierre", json=cancelar).status_code == 422
    r = c1.post(f"/api/contratacion/procesos/{q['id']}/cierre",
                json={**cancelar, "resolucion_archivo_id": subir_pdf(c1)})
    assert r.status_code == 200, r.text
    assert ficha(c1, q["id"])["estado"] == "CANCELADO"


def test_alerta_subdivision_infima(como):
    c = como("compras1")
    cpc = "3699999"
    for _ in range(3):
        p = nuevo(c, procedimiento="INFIMA", presupuesto_referencial=4000, cpc=cpc)
    alertas = {a["codigo"] for a in ficha(c, p["id"])["alertas"]}
    assert "subdivision" in alertas


def test_etapa_vencida_y_aviso(como, db):
    from app.models import ProcesoEtapa
    from app.services import contratacion as srv

    c = como("compras1")
    p = nuevo(c)
    etapa = db.query(ProcesoEtapa).filter_by(proceso_id=p["id"], codigo="PREP_NECESIDAD").one()
    etapa.fecha_limite = srv.hoy() - timedelta(days=2)
    db.commit()
    f = ficha(c, p["id"])
    assert any(a["codigo"] == "vencida" for a in f["alertas"])
    lista = c.get("/api/contratacion/procesos", params={"solo_vencidos": True}).json()
    assert any(x["id"] == p["id"] for x in lista["items"])
    n1 = srv.avisar_vencidas(db)
    db.commit()
    assert n1 >= 1 and srv.avisar_vencidas(db) == 0  # una sola vez por día


# ---------------------------------------------------------------------------------------------------------------
# Permisos (pruebas inversas)
# ---------------------------------------------------------------------------------------------------------------
def test_permisos_contratacion(como):
    c1 = como("compras1")
    p = nuevo(c1)
    # Lectura: director y auditor sí; cuadrilla y operador no
    for u in ("director", "auditor1"):
        assert como(u).get(f"/api/contratacion/procesos/{p['id']}").status_code == 200
        assert como(u).post("/api/contratacion/procesos", json={}).status_code == 403
    for u in ("c01.jefe", "operador1", "bodega1"):
        assert como(u).get("/api/contratacion/procesos").status_code == 403
        assert como(u).get(f"/api/contratacion/procesos/{p['id']}").status_code == 403
    assert como("auditor1").post(f"/api/contratacion/procesos/{p['id']}/avanzar").status_code == 403
    assert c1.get("/api/contratacion/procesos/999999").status_code == 404
    # Campos extra: rechazados
    r = c1.post("/api/contratacion/procesos", json={"objeto": "x" * 20, "tipo_objeto": "BIEN",
                                                   "procedimiento": "SUBASTA", "unidad_requirente": "abc",
                                                   "estado": "ADJUDICADO"})
    assert r.status_code == 422


def test_tablero_y_catalogo(como):
    c = como("director")
    t = c.get("/api/contratacion/tablero")
    assert t.status_code == 200
    k = c.get("/api/contratacion/catalogo").json()
    assert any(x["codigo"] == "EMERGENCIA" for x in k["procedimientos"])
    s = c.get("/api/contratacion/sugerencia", params={"tipo_objeto": "CONSULTORIA", "presupuesto": 50000})
    assert s.status_code == 200 and "CONSULTORIA" in s.text
