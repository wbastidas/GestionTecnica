"""Inicio de sesión con Keycloak (OIDC, flujo de código con PKCE).
Keycloak federa con el Directorio Activo y exige doble factor (TOTP o WebAuthn)."""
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


def _endpoint(nombre: str) -> str:
    return f"{_base_interna()}/protocol/openid-connect/{nombre}"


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
    return f"{s.oidc_issuer.rstrip('/')}/protocol/openid-connect/auth?{urlencode(params)}"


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
        amr = claims.get("amr") or []
        if not any(m in amr for m in ("otp", "mfa", "hwk", "webauthn", "swk")):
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
    return f"{s.oidc_issuer.rstrip('/')}/protocol/openid-connect/logout?{urlencode(params)}"
