"""Inicio de sesión OIDC (flujo de código con PKCE) contra Keycloak o cualquier proveedor estándar.

- GT_OIDC_PROVEEDOR=keycloak (por defecto): rutas fijas de Keycloak bajo el emisor (/protocol/openid-connect/...).
- GT_OIDC_PROVEEDOR=descubrimiento: las rutas salen de {emisor}/.well-known/openid-configuration. Sirve para
  AD FS de Windows Server 2016+ (emisor https://adfs.ejemplo/adfs), Entra ID u otros.
El doble factor se verifica en la declaración "amr" del token con los valores de GT_OIDC_MFA_VALORES
(Keycloak: otp, webauthn...; AD FS: http://schemas.microsoft.com/claims/multipleauthn)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
import time
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from jwt import PyJWKSet

from app.config import get_settings
from app.security.sesiones import Sesion

log = logging.getLogger(__name__)
_jwks: dict[str, Any] = {"t": 0, "keys": None}


def _base_interna() -> str:
    s = get_settings()
    return (s.oidc_issuer_interno or s.oidc_issuer).rstrip("/")


_descubierto: dict[str, Any] = {"t": 0, "doc": None}
_NOMBRES = {"auth": "authorization_endpoint", "token": "token_endpoint", "certs": "jwks_uri",
            "logout": "end_session_endpoint"}


def _documento() -> dict[str, Any]:
    if _descubierto["doc"] is None or time.time() - _descubierto["t"] > 3600:
        r = httpx.get(f"{_base_interna()}/.well-known/openid-configuration", timeout=10)
        r.raise_for_status()
        _descubierto.update(doc=r.json(), t=time.time())
    return _descubierto["doc"]


def _endpoint(nombre: str, publico: bool = False) -> str:
    s = get_settings()
    if s.oidc_proveedor == "descubrimiento":
        url = _documento().get(_NOMBRES[nombre])
        if not url:
            raise ValueError(f"El proveedor OIDC no publica {_NOMBRES[nombre]}")
        return url
    base = s.oidc_issuer.rstrip("/") if publico else _base_interna()
    return f"{base}/protocol/openid-connect/{nombre}"


def mfa_valido(amr: list[str] | str | None) -> bool:
    valores = {v.strip() for v in get_settings().oidc_mfa_valores.split(",") if v.strip()}
    if isinstance(amr, str):
        amr = [amr]
    return any(m in valores for m in (amr or []))


def pkce() -> tuple[str, str]:
    verificador = secrets.token_urlsafe(48)
    reto = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
    return verificador, reto


def url_autorizacion(state: str, nonce: str, reto: str, reautenticar: bool = False) -> str:
    s = get_settings()
    params = {
        "client_id": s.oidc_client_id, "response_type": "code", "scope": "openid profile email",
        "redirect_uri": s.oidc_redirect_uri, "state": state, "nonce": nonce,
        "code_challenge": reto, "code_challenge_method": "S256",
    }
    if reautenticar:
        # Tras enrolar el segundo factor, Keycloak no lo cuenta en "amr": se pide un ingreso completo con OTP
        params["prompt"] = "login"
    # El navegador usa la URL pública del emisor
    return f"{_endpoint('auth', publico=True)}?{urlencode(params)}"


def _claves() -> dict:
    if _jwks["keys"] is None or time.time() - _jwks["t"] > 3600:
        r = httpx.get(_endpoint("certs"), timeout=10)
        r.raise_for_status()
        _jwks.update(keys=r.json(), t=time.time())
    return _jwks["keys"]


def _clave_de(token: str):
    """Clave pública de Keycloak con la que se firmó el token (por "kid"); si no está, recarga una vez (rotación)."""
    kid = jwt.get_unverified_header(token).get("kid")
    for _intento in range(2):
        for k in PyJWKSet.from_dict(_claves()).keys:
            if k.key_id == kid and k.public_key_use in (None, "sig"):
                return k.key
        _jwks["keys"] = None
    raise ValueError("El token está firmado con una clave desconocida")


def _verificar_at_hash(claims: dict[str, Any], access_token: str | None) -> None:
    """OpenID Connect: at_hash = mitad izquierda del SHA-256 del access token, en base64url sin relleno."""
    if "at_hash" not in claims or not access_token:
        return
    resumen = hashlib.sha256(access_token.encode()).digest()
    esperado = base64.urlsafe_b64encode(resumen[: len(resumen) // 2]).rstrip(b"=").decode()
    if not hmac.compare_digest(esperado, claims["at_hash"]):
        raise ValueError("at_hash inválido")


def intercambiar_codigo(code: str, verificador: str, nonce: str) -> dict[str, Any]:
    s = get_settings()
    r = httpx.post(_endpoint("token"), data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": s.oidc_redirect_uri,
        "client_id": s.oidc_client_id, "client_secret": s.oidc_client_secret, "code_verifier": verificador,
    }, timeout=15)
    r.raise_for_status()
    tokens = r.json()
    claims = jwt.decode(tokens["id_token"], _clave_de(tokens["id_token"]), algorithms=["RS256"],
                        audience=s.oidc_client_id, issuer=s.oidc_issuer.rstrip("/"), leeway=30,
                        options={"require": ["exp", "iat", "iss", "aud", "sub"]})
    _verificar_at_hash(claims, tokens.get("access_token"))
    if claims.get("nonce") != nonce:
        raise ValueError("nonce inválido")
    if s.oidc_exigir_mfa:
        if not mfa_valido(claims.get("amr")):
            raise PermissionError("Se requiere doble factor de autenticación")
    return {"claims": claims, "refresh_token": tokens.get("refresh_token"), "id_token": tokens["id_token"]}


def renovar(sesion: Sesion) -> bool:
    s = get_settings()
    try:
        r = httpx.post(_endpoint("token"), data={
            "grant_type": "refresh_token", "refresh_token": sesion.oidc["refresh_token"],
            "client_id": s.oidc_client_id, "client_secret": s.oidc_client_secret,
        }, timeout=10)
        if r.status_code != 200:
            return False
        sesion.oidc["refresh_token"] = r.json().get("refresh_token", sesion.oidc["refresh_token"])
        return True
    except httpx.HTTPError:
        log.warning("No se pudo renovar la sesión con Keycloak")
        return False


def url_cierre(id_token: str | None) -> str:
    s = get_settings()
    params = {"post_logout_redirect_uri": s.url_publica, "client_id": s.oidc_client_id}
    if id_token:
        params["id_token_hint"] = id_token
    return f"{_endpoint('logout', publico=True)}?{urlencode(params)}"
