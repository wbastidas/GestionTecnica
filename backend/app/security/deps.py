"""Dependencias de FastAPI: usuario actual, permisos, ámbito y CSRF.
La autorización se revisa en el servidor en cada petición, nunca solo en la pantalla."""
from __future__ import annotations

import hmac
from dataclasses import dataclass, field

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Permiso, Rol, RolPermiso, Usuario, UsuarioRol
from app.security import sesiones
from app.security.ambito import AmbitoUsuario, resolver_ambito

COOKIE_SESION = "gt_sesion"
COOKIE_CSRF = "gt_csrf"
METODOS_SEGUROS = {"GET", "HEAD", "OPTIONS"}


@dataclass
class Contexto:
    usuario: Usuario
    roles: set[str]
    permisos: set[str]
    ambito: AmbitoUsuario
    ip: str | None = None
    sesion: sesiones.Sesion | None = field(default=None, repr=False)

    def tiene(self, permiso: str) -> bool:
        return permiso in self.permisos

    def exige(self, permiso: str) -> None:
        if permiso not in self.permisos:
            raise HTTPException(403, detail={"codigo": "prohibido", "mensaje": f"Requiere el permiso {permiso}"})

    def exige_ambito(self, zona_id: int | None = None, alimentador_id: int | None = None) -> None:
        if not self.ambito.permite(zona_id=zona_id, alimentador_id=alimentador_id):
            raise HTTPException(403, detail={"codigo": "fuera_de_ambito",
                                             "mensaje": "El registro está fuera de su ámbito"})


def permisos_de(db: Session, usuario_id: int) -> tuple[set[str], set[str]]:
    roles = set(db.scalars(
        select(Rol.codigo).join(UsuarioRol, UsuarioRol.rol_id == Rol.id).where(UsuarioRol.usuario_id == usuario_id)
    ))
    permisos = set(db.scalars(
        select(Permiso.codigo).join(RolPermiso, RolPermiso.permiso_id == Permiso.id)
        .join(UsuarioRol, UsuarioRol.rol_id == RolPermiso.rol_id).where(UsuarioRol.usuario_id == usuario_id)
    ))
    return roles, permisos


def poner_cookies(response: Response, s: sesiones.Sesion) -> None:
    cfg = get_settings()
    max_age = cfg.sesion_max_horas * 3600
    response.set_cookie(COOKIE_SESION, s.sid, httponly=True, secure=cfg.cookie_secure, samesite="strict",
                        max_age=max_age, path="/")
    # El token CSRF es legible por la aplicación (doble envío) pero no sirve sin la cookie de sesión
    response.set_cookie(COOKIE_CSRF, s.csrf, httponly=False, secure=cfg.cookie_secure, samesite="strict",
                        max_age=max_age, path="/")


def borrar_cookies(response: Response) -> None:
    response.delete_cookie(COOKIE_SESION, path="/")
    response.delete_cookie(COOKIE_CSRF, path="/")


def ip_cliente(request: Request) -> str | None:
    # El proxy inverso fija X-Real-IP; solo se acepta si la conexión viene de un proxy de confianza
    from app.security.limites import ip_real

    return ip_real(request.client.host if request.client else None, request.headers.get("x-real-ip"))


def contexto(request: Request, response: Response, db: Session = Depends(get_db)) -> Contexto:
    s = sesiones.obtener(request.cookies.get(COOKIE_SESION))
    if s is None:
        raise HTTPException(401, detail={"codigo": "no_autenticado", "mensaje": "Inicie sesión"})
    if request.method not in METODOS_SEGUROS:
        token = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(token, s.csrf):
            raise HTTPException(403, detail={"codigo": "csrf", "mensaje": "Token CSRF inválido"})
    usuario = db.get(Usuario, s.usuario_id)
    if usuario is None or not usuario.activo:
        sesiones.eliminar(s.sid)
        raise HTTPException(401, detail={"codigo": "no_autenticado", "mensaje": "Usuario inactivo"})
    if sesiones.limite_usuario(usuario.id):
        raise HTTPException(429, detail={"codigo": "limite", "mensaje": "Demasiadas peticiones, espere un momento"})
    sid_anterior = s.sid
    s = sesiones.tocar(s)
    if s.sid != sid_anterior:
        # Rotación: si hay sesión OIDC se renueva contra Keycloak (detecta usuarios deshabilitados)
        if s.oidc.get("refresh_token"):
            from app.security.oidc import renovar

            if not renovar(s):
                sesiones.eliminar(s.sid)
                raise HTTPException(401, detail={"codigo": "sesion_expirada", "mensaje": "La sesión expiró"})
        poner_cookies(response, s)
    roles, permisos = permisos_de(db, usuario.id)
    return Contexto(usuario=usuario, roles=roles, permisos=permisos, ambito=resolver_ambito(db, usuario.id),
                    ip=ip_cliente(request), sesion=s)


def requiere(*permisos: str):
    """Dependencia que exige al menos uno de los permisos indicados."""

    def _dep(ctx: Contexto = Depends(contexto)) -> Contexto:
        if not any(p in ctx.permisos for p in permisos):
            raise HTTPException(403, detail={"codigo": "prohibido",
                                             "mensaje": "Requiere permiso: " + " o ".join(permisos)})
        return ctx

    _dep.permisos_requeridos = permisos  # type: ignore[attr-defined]  # para la matriz de permisos de las pruebas
    return _dep
