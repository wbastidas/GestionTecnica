"""Inicio y cierre de sesión."""
from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import auditoria
from app.db import get_db
from app.models import Notificacion, Usuario, Zona
from app.security import oidc, sesiones
from app.security.deps import COOKIE_SESION, Contexto, borrar_cookies, contexto, ip_cliente, permisos_de, poner_cookies
from app.security.permisos import VISTA_INICIAL

router = APIRouter(prefix="/auth", tags=["Autenticación"])
COOKIE_ESTADO = "gt_oidc"


def _firmador() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key, salt="oidc-estado")


def _redirigir_a_keycloak(reautenticar: bool = False) -> RedirectResponse:
    s = get_settings()
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    verificador, reto = oidc.pkce()
    resp = RedirectResponse(oidc.url_autorizacion(state, nonce, reto, reautenticar), status_code=302)
    resp.set_cookie(COOKIE_ESTADO, _firmador().dumps({"s": state, "n": nonce, "v": verificador, "r": reautenticar}),
                    httponly=True, secure=s.cookie_secure, samesite="lax", max_age=600, path="/api/auth")
    return resp


@router.get("/login", summary="Redirige a Keycloak (OIDC con PKCE)")
def login():
    if get_settings().auth_mode != "oidc":
        return RedirectResponse("/login")
    return _redirigir_a_keycloak()


@router.get("/callback", summary="Retorno de Keycloak")
def callback(request: Request, code: str, state: str, db: Session = Depends(get_db)):
    s = get_settings()
    try:
        datos = _firmador().loads(request.cookies.get(COOKIE_ESTADO, ""), max_age=600)
    except BadSignature as e:
        raise HTTPException(400, detail={"codigo": "estado_invalido", "mensaje": "Reintente el inicio de sesión"}) from e
    if not secrets.compare_digest(datos["s"], state):
        raise HTTPException(400, detail={"codigo": "estado_invalido", "mensaje": "Estado OIDC inválido"})
    try:
        r = oidc.intercambiar_codigo(code, datos["v"], datos["n"])
    except PermissionError as e:
        if not datos.get("r"):
            # Primer ingreso: el usuario acaba de enrolar su OTP; se le pide ingresar de nuevo con el código
            return _redirigir_a_keycloak(reautenticar=True)
        raise HTTPException(403, detail={"codigo": "mfa_requerido", "mensaje": str(e)}) from e
    claims = r["claims"]
    u = db.scalar(select(Usuario).where(Usuario.oidc_sub == claims["sub"]))
    if u is None:
        u = db.scalar(select(Usuario).where(Usuario.username == claims.get("preferred_username")))
        if u is not None and u.oidc_sub is None:
            u.oidc_sub = claims["sub"]
    if u is None or not u.activo:
        auditoria.registrar(db, "LOGIN_RECHAZADO", detalle={"usuario": claims.get("preferred_username")},
                            ip=ip_cliente(request))
        db.commit()
        raise HTTPException(403, detail={"codigo": "sin_acceso",
                                         "mensaje": "Su usuario no tiene acceso al sistema; solicítelo al administrador"})
    ses = sesiones.crear(u.id, {"refresh_token": r["refresh_token"], "id_token": r["id_token"]})
    auditoria.registrar(db, "LOGIN", usuario=u, detalle={"metodo": "oidc", "amr": claims.get("amr")},
                        ip=ip_cliente(request))
    db.commit()
    resp = RedirectResponse(s.url_publica.rstrip("/") + "/", status_code=302)
    poner_cookies(resp, ses)
    resp.delete_cookie(COOKIE_ESTADO, path="/api/auth")
    return resp


class DevLogin(BaseModel):
    username: str


@router.post("/dev-login", summary="Inicio de sesión de desarrollo (deshabilitado en producción)")
def dev_login(datos: DevLogin, request: Request, response: Response, db: Session = Depends(get_db)):
    s = get_settings()
    if s.auth_mode != "dev" or s.es_produccion:
        raise HTTPException(404)
    u = db.scalar(select(Usuario).where(Usuario.username == datos.username, Usuario.activo.is_(True)))
    if u is None:
        raise HTTPException(401, detail={"codigo": "no_autenticado", "mensaje": "Usuario de prueba inexistente"})
    ses = sesiones.crear(u.id)
    poner_cookies(response, ses)
    auditoria.registrar(db, "LOGIN", usuario=u, detalle={"metodo": "dev"}, ip=ip_cliente(request))
    db.commit()
    return {"ok": True}


@router.get("/usuarios-demo", summary="Usuarios de prueba (solo desarrollo)")
def usuarios_demo(db: Session = Depends(get_db)):
    s = get_settings()
    if s.auth_mode != "dev" or s.es_produccion:
        raise HTTPException(404)
    res = []
    for u in db.scalars(select(Usuario).where(Usuario.activo.is_(True)).order_by(Usuario.username)):
        roles, _ = permisos_de(db, u.id)
        res.append({"username": u.username, "nombre": u.nombre, "roles": sorted(roles)})
    return res


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    s = sesiones.obtener(request.cookies.get(COOKIE_SESION))
    url = None
    if s:
        if s.oidc.get("id_token"):
            url = oidc.url_cierre(s.oidc["id_token"])
        auditoria.registrar(db, "LOGOUT", usuario=db.get(Usuario, s.usuario_id), ip=ip_cliente(request))
        db.commit()
        sesiones.eliminar(s.sid)
    borrar_cookies(response)
    return {"ok": True, "redirigir": url}


@router.get("/yo", summary="Usuario actual, roles, permisos, ámbito y vista inicial")
def yo(ctx: Contexto = Depends(contexto), db: Session = Depends(get_db)):
    vista = "/"
    for rol, ruta in VISTA_INICIAL.items():
        if rol in ctx.roles:
            vista = ruta
            break
    no_leidas = db.query(Notificacion).filter(Notificacion.usuario_id == ctx.usuario.id,
                                              Notificacion.leida.is_(False)).count()
    zonas = [{"id": z.id, "codigo": z.codigo, "nombre": z.nombre} for z in db.scalars(select(Zona))
             if ctx.ambito.permite(zona_id=z.id)]
    return {
        "id": ctx.usuario.id, "username": ctx.usuario.username, "nombre": ctx.usuario.nombre,
        "persona_id": ctx.usuario.persona_id, "roles": sorted(ctx.roles), "permisos": sorted(ctx.permisos),
        "ambito": {"todo": ctx.ambito.todo, "zonas": zonas}, "vista_inicial": vista,
        "notificaciones_no_leidas": no_leidas, "unidad": get_settings().nombre_unidad,
        "modo_autenticacion": get_settings().auth_mode,
    }
