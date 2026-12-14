"""Límites de peticiones por dirección IP dentro de la API (defensa en profundidad).

El proxy inverso (Caddy en Windows, Nginx en contenedores) es la primera barrera contra inundaciones y fuerza
bruta. Esta capa repite los límites más importantes por si el proxy se configura mal o alguien llega a la API
por la red interna:

- Rutas de inicio de sesión (/api/auth/...): GT_LIMITE_IP_AUTH por minuto y por IP, en el almacén compartido
  (todos los procesos de la API cuentan juntos). Frena la fuerza bruta y la creación masiva de sesiones.
- Cualquier otra ruta: GT_LIMITE_IP_GENERAL por minuto y por IP, contado en memoria de cada proceso (sin costo
  de escritura). Con N procesos el tope real es N veces el valor; está pensado contra inundaciones, no como cuota.
- Cuerpo de petición: se rechaza con 413 todo cuerpo declarado mayor que GT_CUERPO_MAX_MB.

La IP sale de X-Real-IP solo si la conexión viene de un proxy de confianza (GT_PROXIES_CONFIABLES).
"""
from __future__ import annotations

import ipaddress
import json
import threading
import time
from collections import defaultdict
from functools import lru_cache

from app.config import get_settings


@lru_cache
def _redes_confiables():
    redes = []
    for x in get_settings().proxies_confiables.split(","):
        x = x.strip()
        if x:
            redes.append(ipaddress.ip_network(x, strict=False))
    return tuple(redes)


def es_proxy_confiable(host: str | None) -> bool:
    if not host:
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host == "testclient"  # cliente de pruebas de Starlette
    return any(ip in r for r in _redes_confiables())


def ip_real(cliente: str | None, cabecera_real_ip: str | None) -> str | None:
    if cabecera_real_ip and es_proxy_confiable(cliente):
        return cabecera_real_ip.strip()[:64]
    return cliente


class _Ventana:
    """Contador por minuto en memoria del proceso."""

    def __init__(self):
        self._d: dict[tuple[str, int], int] = defaultdict(int)
        self._lock = threading.Lock()
        self._minuto = 0

    def contar(self, clave: str) -> int:
        m = int(time.time() // 60)
        with self._lock:
            if m != self._minuto:
                self._d.clear()  # solo interesa el minuto en curso
                self._minuto = m
            self._d[(clave, m)] += 1
            return self._d[(clave, m)]


def _respuesta(status: int, codigo: str, mensaje: str, reintentar: int | None = None):
    cuerpo = json.dumps({"detail": {"codigo": codigo, "mensaje": mensaje}}, ensure_ascii=False).encode()
    cab = [(b"content-type", b"application/json"), (b"content-length", str(len(cuerpo)).encode()),
           (b"cache-control", b"no-store")]
    if reintentar:
        cab.append((b"retry-after", str(reintentar).encode()))
    return cab, cuerpo


class LimitesIP:
    """Middleware ASGI puro (no copia el cuerpo ni crea objetos Request)."""

    def __init__(self, app):
        self.app = app
        self.ventana = _Ventana()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        cfg = get_settings()
        cabeceras = dict(scope.get("headers") or [])
        largo = cabeceras.get(b"content-length")
        if largo and largo.isdigit() and int(largo) > cfg.cuerpo_max_mb * 1024 * 1024:
            return await self._enviar(send, 413, "muy_grande", "La petición supera el tamaño permitido")
        cliente = scope.get("client")
        real = cabeceras.get(b"x-real-ip")
        ip = ip_real(cliente[0] if cliente else None, real.decode("latin-1") if real else None) or "?"
        ruta = scope.get("path", "")
        if ruta.startswith("/api/auth/") and ruta not in ("/api/auth/yo", "/api/auth/logout"):
            from app.security.sesiones import almacen

            if almacen().incr(f"rlip:auth:{ip}:{int(time.time() // 60)}", 70) > cfg.limite_ip_auth:
                return await self._enviar(send, 429, "limite", "Demasiados intentos de inicio de sesión, espere un "
                                                               "minuto", 60)
        elif ruta.startswith("/api/") and self.ventana.contar(ip) > cfg.limite_ip_general:
            return await self._enviar(send, 429, "limite", "Demasiadas peticiones desde su red, espere un momento", 30)
        scope.setdefault("state", {})["ip_real"] = ip
        return await self.app(scope, receive, send)

    @staticmethod
    async def _enviar(send, status, codigo, mensaje, reintentar=None):
        cab, cuerpo = _respuesta(status, codigo, mensaje, reintentar)
        await send({"type": "http.response.start", "status": status, "headers": cab})
        await send({"type": "http.response.body", "body": cuerpo})
