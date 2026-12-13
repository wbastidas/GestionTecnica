"""Aplicación FastAPI — Sistema de Gestión de Activos y Operaciones de Distribución (UN Milagro)."""
from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from sqlalchemy.exc import IntegrityError, OperationalError

from app.api import (
    admin,
    analitica,
    archivos,
    auth,
    contratacion,
    horas_extras,
    incidentes,
    inicio,
    operaciones,
    red,
    sig,
    transformadores,
    whatsapp_business,
)
from app.config import get_settings
from app.core import metricas
from app.security.limites import LimitesIP

log = logging.getLogger("gestion")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

ajustes = get_settings()


@asynccontextmanager
async def ciclo_de_vida(_app: FastAPI):
    # Prepara el almacenamiento al arrancar (buckets, retención, cifrado): una falla aparece de inmediato.
    if ajustes.storage_backend == "minio":
        from app.core.archivos import backend

        backend()
    # Hilos para las rutas síncronas (def): tope de peticiones simultáneas por proceso
    import anyio.to_thread

    anyio.to_thread.current_default_thread_limiter().total_tokens = ajustes.hilos_por_proceso
    yield


app = FastAPI(
    lifespan=ciclo_de_vida,
    title="Gestión de Activos y Operaciones de Distribución — " + ajustes.nombre_unidad,
    version="1.0.0",
    docs_url=None if ajustes.es_produccion else "/api/docs",
    redoc_url=None,
    openapi_url=None if ajustes.es_produccion else "/api/openapi.json",
)

app.add_middleware(LimitesIP)

# La API vive detrás del proxy inverso (Caddy o Nginx): estas cabeceras se repiten aquí por defensa en profundidad.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob: https://{minio} {teselas}; connect-src 'self' https://{minio} {teselas}; "
       "font-src 'self' data:; worker-src 'self' blob:; frame-ancestors 'none'; base-uri 'self'; "
       "form-action 'self'; object-src 'none'")


def _origen(url: str) -> str:
    from urllib.parse import urlsplit

    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}" if p.netloc else ""


CSP_FINAL = CSP.format(minio=ajustes.minio_endpoint_publico, teselas=_origen(ajustes.mapa_teselas_url))


@app.middleware("http")
async def cabeceras_seguridad(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex
    inicio = time.perf_counter()
    response = await call_next(request)
    metricas.observar(request, response.status_code, inicio)
    response.headers["X-Request-Id"] = rid
    response.headers.setdefault("Content-Security-Policy", CSP_FINAL)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "geolocation=(self), camera=(self), microphone=()"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    if request.url.path.startswith("/api/") and "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "no-store"
    if ajustes.cookie_secure:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.exception_handler(RequestValidationError)
async def validacion(request: Request, exc: RequestValidationError):
    errores = []
    for e in exc.errors():
        campo = ".".join(str(x) for x in e.get("loc", []) if x not in ("body", "query", "path"))
        errores.append({"campo": campo, "mensaje": e.get("msg")})
    return JSONResponse(status_code=422, content={"detail": {"codigo": "validacion",
                                                             "mensaje": "Revise los datos ingresados",
                                                             "errores": errores}})


@app.exception_handler(IntegrityError)
async def integridad(request: Request, exc: IntegrityError):
    log.warning("Integridad: %s", exc.orig)
    return JSONResponse(status_code=409, content={"detail": {
        "codigo": "conflicto", "mensaje": "El registro entra en conflicto con otro existente (duplicado o referencia)"}})


@app.exception_handler(OperationalError)
async def operacional(request: Request, exc: OperationalError):
    log.error("Base de datos: %s", exc.orig)
    texto = str(exc.orig)
    if "append-only" in texto or "solo agregar" in texto:
        return JSONResponse(status_code=409, content={"detail": {
            "codigo": "solo_agregar", "mensaje": "Los registros de historia no se pueden modificar ni borrar"}})
    if "database is locked" in texto or "Lock wait timeout" in texto or "Deadlock" in texto:
        # Muchos escritores a la vez (SQLite: uno solo escribe; MariaDB: bloqueo de filas): reintento seguro
        return JSONResponse(status_code=503, headers={"Retry-After": "2"}, content={"detail": {
            "codigo": "ocupado", "mensaje": "El sistema está ocupado; intente de nuevo en unos segundos"}})
    return JSONResponse(status_code=503, content={"detail": {"codigo": "bd", "mensaje": "Base de datos no disponible"}})


@app.exception_handler(OverflowError)
async def desborde(request: Request, exc: OverflowError):
    # Identificadores o números fuera del rango que admite la base de datos
    return JSONResponse(status_code=422, content={"detail": {"codigo": "fuera_de_rango",
                                                             "mensaje": "Valor numérico fuera de rango"}})


@app.exception_handler(Exception)
async def general(request: Request, exc: Exception):
    if isinstance(exc, HTTPException):
        raise exc
    rid = uuid.uuid4().hex[:12]
    log.exception("Error no controlado %s en %s", rid, request.url.path)
    return JSONResponse(status_code=500, content={"detail": {
        "codigo": "interno", "mensaje": f"Error interno. Referencia: {rid}"}})


for r in (auth.router, inicio.router, archivos.router, red.router, transformadores.router, sig.router,
          analitica.router, operaciones.router, horas_extras.router, incidentes.router, admin.router,
          contratacion.router):
    app.include_router(r, prefix="/api")
app.include_router(incidentes.interno, prefix="/api")
app.include_router(whatsapp_business.router, prefix="/api")


@app.get("/api/config", tags=["Infraestructura"], summary="Configuración pública para la interfaz")
def config():
    return {"unidad": ajustes.nombre_unidad, "mapa_teselas": ajustes.mapa_teselas_url or None,
            "autenticacion": ajustes.auth_mode, "zona_horaria": ajustes.zona_horaria}


@app.get("/api/salud", tags=["Infraestructura"])
def salud():
    from sqlalchemy import text

    from app.db import SessionLocal

    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    return {"estado": "ok", "unidad": ajustes.codigo_unidad}


@app.get("/metrics", include_in_schema=False)
def metrics(request: Request):
    """Métricas para Prometheus. Solo red interna: Nginx no publica esta ruta y aquí se rechaza lo que llega por él."""
    if request.headers.get("x-forwarded-for") or request.headers.get("x-real-ip"):
        raise HTTPException(404)
    cuerpo, tipo = metricas.exponer()
    return Response(cuerpo, media_type=tipo)
