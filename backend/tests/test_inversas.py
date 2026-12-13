"""Pruebas inversas (negativas): cada ruta de la API frente a cada rol, sin sesión, con identificadores
de otra zona y con entradas maliciosas. Lo que debe fallar falla con 401/403/404/422, nunca con 500."""
from __future__ import annotations

import re

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import get_settings
from app.security.deps import contexto

# Rutas que no usan la sesión, cada una con su propia protección
PUBLICAS = {
    "/api/config", "/api/salud", "/metrics",  # métricas: solo red interna (rechaza lo que llega por Nginx)
    "/api/auth/login", "/api/auth/callback", "/api/auth/dev-login", "/api/auth/usuarios-demo", "/api/auth/logout",
    "/api/archivos/local/{token}",  # enlace firmado con vencimiento
    "/api/internal/whatsapp/mensajes", "/api/internal/whatsapp/estado",  # HMAC; Nginx no lo publica
    "/api/whatsapp-business/webhook",  # firma de Meta; 404 si el modo no lo incluye
}
USUARIOS = ["admin", "director", "jefe.milagro", "operador1", "bodega1", "taller1", "sig1", "comercial1",
            "seguridad1", "guardia.alfa3", "auditor1", "planificacion1", "th1", "compras1", "c01.jefe"]
NO_EXISTE = "987654"
ENORME = "99999999999999999999999"


def rutas(app) -> list[tuple[str, str, APIRoute]]:
    res = []
    for x in app.routes:
        candidatos = [(x.path, x)] if isinstance(x, APIRoute) else [
            ("/api" + r.path, r) for r in getattr(getattr(x, "original_router", None), "routes", []) if isinstance(r, APIRoute)]
        for ruta, r in candidatos:
            for metodo in sorted(r.methods - {"HEAD", "OPTIONS"}):
                res.append((metodo, ruta, r))
    return res


def requisitos(dep) -> list[tuple[str, ...]]:
    res = []
    for d in dep.dependencies:
        if hasattr(d.call, "permisos_requeridos"):
            res.append(tuple(d.call.permisos_requeridos))
        res += requisitos(d)
    return res


def usa_sesion(dep) -> bool:
    return any(d.call is contexto or usa_sesion(d) for d in dep.dependencies)


def concreta(ruta: str, valor: str) -> str:
    return re.sub(r"\{[^}]+\}", valor, ruta)


def llamar(c: TestClient, metodo: str, url: str, **kw):
    if metodo in ("POST", "PUT", "PATCH"):
        kw.setdefault("json", {})
    return c.request(metodo, url, follow_redirects=False, **kw)


@pytest.fixture()
def sin_limite(monkeypatch):
    monkeypatch.setattr(get_settings(), "limite_peticiones_usuario", 100000)


def test_inventario_de_rutas(app):
    """Toda ruta usa la sesión o está en la lista de públicas revisadas una por una."""
    sueltas = sorted({ruta for _, ruta, r in rutas(app) if not usa_sesion(r.dependant) and ruta not in PUBLICAS})
    assert sueltas == [], f"Rutas sin sesión ni revisión: {sueltas}"
    assert len(rutas(app)) > 120


def test_sin_sesion_todo_responde_401(app):
    anonimo = TestClient(app, base_url="https://testserver")
    fallos = []
    for metodo, ruta, _r in rutas(app):
        if ruta in PUBLICAS:
            continue
        resp = llamar(anonimo, metodo, concreta(ruta, "1"))
        if resp.status_code != 401:
            fallos.append(f"{metodo} {ruta} → {resp.status_code}")
    assert fallos == []


def test_sesion_falsa_y_csrf(app, como):
    falso = TestClient(app, base_url="https://testserver", cookies={"gt_sesion": "a" * 43})
    assert falso.get("/api/auth/yo").status_code == 401
    c = como("admin")
    token = c.headers.pop("X-CSRF-Token")
    try:
        assert c.post("/api/contratacion/procesos", json={}).status_code == 403  # sin token CSRF
        assert c.post("/api/contratacion/procesos", json={}, headers={"X-CSRF-Token": "x" * 40}).status_code == 403
    finally:
        c.headers["X-CSRF-Token"] = token


@pytest.mark.parametrize("usuario", USUARIOS)
def test_matriz_de_permisos(app, como, sin_limite, usuario):
    """Sin el permiso de la ruta: 403. Con el permiso: nunca 500 (identificadores inexistentes para no alterar
    datos). Para todos: identificadores enormes no rompen el servidor."""
    c = como(usuario)
    permisos = set(c.get("/api/auth/yo").json()["permisos"])
    fallos = []
    for metodo, ruta, r in rutas(app):
        if ruta in PUBLICAS or not usa_sesion(r.dependant):
            continue
        exigidos = requisitos(r.dependant)
        autorizado = all(any(p in permisos for p in grupo) for grupo in exigidos)
        resp = llamar(c, metodo, concreta(ruta, NO_EXISTE))
        if not autorizado and resp.status_code != 403:
            fallos.append(f"{metodo} {ruta} sin permiso {exigidos} → {resp.status_code}")
        if resp.status_code >= 500:
            fallos.append(f"{metodo} {ruta} → {resp.status_code} {resp.text[:120]}")
        if "{" in ruta:
            resp = llamar(c, metodo, concreta(ruta, ENORME))
            if resp.status_code >= 500:
                fallos.append(f"{metodo} {ruta} con id enorme → {resp.status_code}")
    assert fallos == [], "\n".join(fallos)


def test_acceso_entre_zonas(como, db):
    """Un jefe de zona no ve incidentes, transformadores ni reportes de otra zona."""
    from app.models import Incidente, PuntoInstalacion, ReporteDiario, Transformador, Zona

    mil = db.scalar(select(Zona.id).where(Zona.codigo == "MIL-U"))
    otro = como("jefe.naranjito")
    propio = como("jefe.milagro")
    inc = db.scalar(select(Incidente.id).where(Incidente.zona_id == mil).limit(1))
    trafo = db.scalar(select(Transformador.id).join(PuntoInstalacion, PuntoInstalacion.id == Transformador.punto_instalacion_id)
                      .where(PuntoInstalacion.zona_id == mil).limit(1))
    rep = db.scalar(select(ReporteDiario.id).where(ReporteDiario.zona_id == mil).limit(1))
    casos = [("/api/incidentes/{}", inc), ("/api/transformadores/{}", trafo), ("/api/reportes/{}", rep)]
    probados = 0
    for plantilla, ident in casos:
        if ident is None:
            continue
        probados += 1
        assert otro.get(plantilla.format(ident)).status_code in (403, 404), plantilla
        assert propio.get(plantilla.format(ident)).status_code == 200, plantilla
    assert probados >= 2
    # Cambiar el estado de un incidente ajeno tampoco
    if inc:
        r = otro.post(f"/api/incidentes/{inc}/estado", json={"estado": "CERRADO", "comentario": "intento ajeno"})
        assert r.status_code in (403, 404, 422)


MALICIOSOS = ["' OR 1=1 --", "\"; DROP TABLE usuario; --", "<script>alert(1)</script>", "../../../../etc/passwd",
              "%00", "‮\u0000�", "𝓍" * 50, "a" * 5000, "-1", "1e309", "NaN", "{{7*7}}", "${jndi:ldap://x}"]


def test_entradas_maliciosas_en_listados(app, como, sin_limite):
    """Cada parámetro de consulta de cada listado recibe cadenas maliciosas: 2xx/4xx, nunca 500."""
    c = como("admin")
    fallos = []
    for metodo, ruta, r in rutas(app):
        if metodo != "GET" or "{" in ruta or ruta in PUBLICAS or not usa_sesion(r.dependant):
            continue
        nombres = [p.alias or p.name for p in r.dependant.query_params]
        for d in r.dependant.dependencies:
            nombres += [p.alias or p.name for p in d.query_params]
        for nombre in set(nombres):
            for valor in MALICIOSOS:
                resp = c.get(ruta, params={nombre: valor})
                if resp.status_code >= 500:
                    fallos.append(f"GET {ruta}?{nombre}={valor[:20]!r} → {resp.status_code}")
                    break
    assert fallos == [], "\n".join(fallos)


def test_cuerpos_maliciosos(como, sin_limite):
    c = como("compras1")
    for cuerpo in ({"objeto": "<img src=x onerror=alert(1)> " * 3, "tipo_objeto": "BIEN", "procedimiento": "SUBASTA",
                    "presupuesto_referencial": 50000, "unidad_requirente": "' OR 1=1 --"},
                   {"objeto": "x" * 600, "tipo_objeto": "BIEN", "procedimiento": "SUBASTA", "unidad_requirente": "abc"},
                   {"objeto": "Prueba numérica extrema", "tipo_objeto": "BIEN", "procedimiento": "SUBASTA",
                    "presupuesto_referencial": 1e308, "unidad_requirente": "abc"},
                   {"objeto": ["lista"], "tipo_objeto": None}):
        r = c.post("/api/contratacion/procesos", json=cuerpo)
        assert r.status_code in (200, 422), r.text
        if r.status_code == 200:  # se guarda como texto: la interfaz lo muestra escapado
            assert r.json()["objeto"].startswith("<img")
    r = c.post("/api/contratacion/procesos", content=b"{no es json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422
