"""Prueba integral contra el sistema levantado con docker compose (a través de Nginx + ModSecurity).

Uso:  python infra/pruebas/prueba_integral.py [https://localhost]
Requiere GT_AUTH_MODE=dev y los datos de demostración (GT_CARGAR_DEMO=true). Usa solo datos ficticios.
Comprueba: TLS y cabeceras, WAF, CSRF, carga y descarga de fotos (MinIO con URL firmada), formulario de guardias,
ciclo de atención de incidentes con segregación de funciones, reporte diario, horas extras con aprobación,
parámetros con doble aprobación, importación de catálogo y la integridad de la bitácora de auditoría."""
from __future__ import annotations

import io
import sys
import uuid
from datetime import datetime, timedelta, timezone

import httpx

BASE = (sys.argv[1] if len(sys.argv) > 1 else "https://localhost").rstrip("/")
TZ = timezone(timedelta(hours=-5))
fallas: list[str] = []


def ok(cond: bool, msg: str) -> None:
    print(("✓ " if cond else "✗ ") + msg)
    if not cond:
        fallas.append(msg)


def sesion(usuario: str) -> httpx.Client:
    c = httpx.Client(base_url=BASE, verify=False, timeout=60, trust_env=False)  # nosec B501 - prueba local, certificado autofirmado
    r = c.post("/api/auth/dev-login", json={"username": usuario})
    r.raise_for_status()
    c.headers["X-CSRF-Token"] = c.cookies.get("gt_csrf", "")
    return c


def jpeg() -> bytes:
    # JPEG mínimo válido de 1×1 píxel (sin dependencias)
    return bytes.fromhex(
        "ffd8ffe000104a46494600010100000100010000ffdb004300080606070605080707070909080a0c140d0c0b0b0c1912130f141d1a1f1e1d1a"
        "1c1c20242e2720222c231c1c2837292c30313434341f27393d38323c2e333432ffc0000b080001000101011100ffc4001f0000010501010101"
        "010100000000000000000102030405060708090a0bffc400b5100002010303020403050504040000017d01020300041105122131410613516107"
        "227114328191a1082342b1c11552d1f02433627282090a161718191a25262728292a3435363738393a434445464748494a535455565758595a"
        "636465666768696a737475767778797a838485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7"
        "c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9faffda0008010100003f00fbd3ffd9")


def main() -> int:
    anon = httpx.Client(base_url=BASE, verify=False, timeout=30, trust_env=False)  # nosec B501
    # ---- Transporte, cabeceras y WAF ----
    r = anon.get("/")
    ok(r.status_code == 200 and "Content-Security-Policy" in r.headers and "Strict-Transport-Security" in r.headers,
       "PWA servida por HTTPS con CSP y HSTS")
    ok(anon.get("/api/inicio").status_code == 401, "API exige sesión")
    ok(anon.post("/api/internal/whatsapp/estado").status_code == 404, "Canal interno del lector no expuesto")
    ok(anon.get("/api/salud", params={"id": "1' OR 1=1--"}).status_code == 403, "WAF bloquea inyección SQL")
    ok(anon.get("/", params={"q": "<script>alert(1)</script>"}).status_code == 403, "WAF bloquea XSS")

    admin, admin2 = sesion("admin"), sesion("admin2")
    sin_csrf = httpx.Client(base_url=BASE, verify=False, trust_env=False, cookies=admin.cookies)  # nosec B501
    ok(sin_csrf.post("/api/notificaciones/leidas").status_code == 403, "Escritura sin token CSRF rechazada")

    # ---- Fotos: carga (con GPS) y descarga por URL firmada de MinIO ----
    cuad = sesion("c01.jefe")
    r = cuad.post("/api/archivos", files={"archivo": ("placa.jpg", jpeg(), "image/jpeg")},
                  data={"bucket": "fotos-activos", "lat": "-2.1330", "lon": "-79.5920"})
    ok(r.status_code == 200, f"Carga de foto ({r.status_code})")
    if r.status_code == 200:
        meta = cuad.get(f"/api/archivos/{r.json()['id']}").json()
        img = httpx.get(meta["url"], verify=False, trust_env=False)  # nosec B501
        ok(img.status_code == 200 and img.content[:2] == b"\xff\xd8", "Descarga de la foto por URL firmada (MinIO)")
        ok(httpx.get(meta["url"] + "x", verify=False, trust_env=False).status_code in (400, 403),  # nosec B501
           "URL firmada alterada es rechazada")

    # ---- Formulario de guardias y ciclo de atención ----
    guardia, op1, op2 = sesion("guardia.alfa3"), sesion("operador1"), sesion("operador2")
    r = guardia.post("/api/incidentes/formulario", json={
        "tipo": "CABLE_CAIDO", "descripcion": 'Cable caído en la vereda -- "frente a la tienda", hay niños cerca',
        "direccion": "calle 21 de Agosto #1200", "referencia": "junto a la iglesia", "ciudad": "Milagro",
        "telefono": "0991234567", "lat": -2.1330, "lon": -79.5920, "fecha": datetime.now(TZ).isoformat()})
    ok(r.status_code == 200, f"Formulario de guardia con texto libre pasa el WAF ({r.status_code})")
    if r.status_code == 200 and r.json()["incidente"]:
        iid = r.json()["incidente"]["id"]
        ok(r.json()["incidente"]["prioridad"] == 1, "Cable caído con niños → prioridad crítica")
        c01 = next(c for c in op1.get("/api/cuadrillas").json() if c["codigo"] == "C01")
        ok(op1.post(f"/api/incidentes/{iid}/estado", json={"estado": "ASIGNADO", "cuadrilla_id": c01["id"]}).status_code == 200,
           "Operador asigna la cuadrilla")
        for e in ("EN_CAMINO", "EN_SITIO"):
            cuad.post(f"/api/incidentes/{iid}/estado", json={"estado": e})
        ok(cuad.post(f"/api/incidentes/{iid}/estado", json={"estado": "RESUELTO", "comentario": "Conductor asegurado"}).status_code == 200,
           "Cuadrilla resuelve")
        ok(cuad.post(f"/api/incidentes/{iid}/estado", json={"estado": "CERRADO"}).status_code == 403,
           "La cuadrilla no puede cerrar (segregación)")
        ok(op2.post(f"/api/incidentes/{iid}/estado", json={"estado": "CERRADO"}).status_code == 200, "Otro operador cierra")
        d = op1.get(f"/api/incidentes/{iid}").json()
        ok("*" in (d.get("telefono") or "*"), "Teléfono enmascarado en el detalle")
    ok(op1.get("/api/incidentes/tablero").json()["lector"]["estado"] in ("CONECTADO", "SIN_LATIDO", "SIN_DATOS"),
       "Tablero con estado del lector de WhatsApp")

    # ---- Reporte diario (borrador) ----
    actividades = cuad.get("/api/catalogos/actividades").json()
    act = next((a for a in actividades if not a.get("evento_transformador")), actividades[0])
    personas = c01["integrantes"] if 'c01' in dir() else []
    hoy = datetime.now(TZ).replace(second=0, microsecond=0) - timedelta(hours=2)
    yo = cuad.get("/api/auth/yo").json()
    r = cuad.post("/api/reportes", json={
        "client_uuid": str(uuid.uuid4()), "fecha": hoy.date().isoformat(), "cuadrilla_id": c01["id"],
        "jefe_guardia_id": yo["persona_id"], "hora_inicio": (hoy - timedelta(hours=1)).isoformat(),
        "actividades": [{"actividad_codigo": act["codigo"], "detalle": "Mantenimiento preventivo (prueba integral)",
                         "hora_inicio": hoy.isoformat(), "hora_fin": (hoy + timedelta(minutes=45)).isoformat(),
                         "lat": -2.1330, "lon": -79.5920, "gps_precision_m": 5}]})
    ok(r.status_code == 200, f"Reporte diario guardado ({r.status_code} {r.text[:150] if r.status_code != 200 else ''})")
    _ = personas

    # ---- Horas extras ----
    lin = sesion("c01.liniero1")
    ayer = (datetime.now(TZ) - timedelta(days=1)).replace(hour=17, minute=0, second=0, microsecond=0)
    r = lin.post("/api/horas-extras", json={"inicio": ayer.isoformat(), "fin": (ayer + timedelta(hours=2)).isoformat(),
                                           "motivo": "Emergencia (prueba integral)"})
    ok(r.status_code == 200, f"Solicitud de horas extras armada con evidencia ({r.status_code})")
    if r.status_code == 200:
        sid = r.json()["id"]
        lin.post(f"/api/horas-extras/{sid}/confirmar", json={"motivo": "Atención de emergencia"})
        ok(lin.post(f"/api/horas-extras/{sid}/decision", json={"decision": "APROBADO"}).status_code == 403,
           "El trabajador no aprueba sus propias horas")
        r = sesion("jefe.milagro").post(f"/api/horas-extras/{sid}/decision",
                                        json={"decision": "APROBADO", "comentario": "Verificado con OT y GPS"})
        ok(r.status_code == 200, "El jefe aprueba")

    # ---- Parámetros con doble aprobación ----
    p = admin.get("/api/admin/parametros").json()
    num = next(x for x in p if isinstance(x["valor"], int) and not isinstance(x["valor"], bool) and not x["cambio_pendiente"])
    r = admin.post("/api/admin/parametros/cambios", json={"clave": num["clave"], "valor": num["valor"],
                                                          "motivo": "Prueba integral de doble aprobación"})
    ok(r.status_code == 200, "Cambio de parámetro propuesto")
    if r.status_code == 200:
        cid = r.json()["id"]
        ok(admin.post(f"/api/admin/parametros/cambios/{cid}/decision", json={"decision": "APROBADO"}).status_code == 403,
           "Quien propone no aprueba")
        ok(admin2.post(f"/api/admin/parametros/cambios/{cid}/decision", json={"decision": "APROBADO"}).status_code == 200,
           "Otro administrador aprueba")

    # ---- Importación de catálogo (Excel) ----
    try:
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.append(["codigo", "descripcion", "unidad", "es_transformador"])
        ws.append(["MAT-PRUEBA-INT", "Material de prueba integral (ficticio)", "u", "NO"])
        buf = io.BytesIO()
        wb.save(buf)
        r = admin.post("/api/admin/catalogos/materiales/importar", files={
            "archivo": ("materiales.xlsx", buf.getvalue(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        ok(r.status_code == 200, f"Importación de catálogo desde Excel ({r.status_code} {r.text[:150] if r.status_code != 200 else ''})")
    except ImportError:
        print("· openpyxl no instalado: se omite la importación de catálogo")

    # ---- Auditoría ----
    v = sesion("auditor1").get("/api/admin/auditoria/verificar").json()
    ok(v.get("integra") is True, f"Cadena de auditoría íntegra ({v.get('revisados')} registros)")

    print(f"\n{'TODO CORRECTO' if not fallas else f'{len(fallas)} FALLAS'}")
    return 1 if fallas else 0


if __name__ == "__main__":
    import warnings

    warnings.filterwarnings("ignore")
    sys.exit(main())
