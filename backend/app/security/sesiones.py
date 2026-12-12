"""Sesiones del lado del servidor (patrón BFF): el navegador solo guarda un identificador
opaco en una cookie HttpOnly, Secure y SameSite. El identificador rota periódicamente."""
from __future__ import annotations

import json
import secrets
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from app.config import get_settings


@dataclass
class Sesion:
    sid: str
    usuario_id: int
    csrf: str
    creada: float
    ultimo_uso: float
    rotada: float
    oidc: dict[str, Any] = field(default_factory=dict)  # refresh_token, id_token (nunca llegan al navegador)


class _AlmacenMemoria:
    def __init__(self):
        self._d: dict[str, tuple[float, str]] = {}
        self._lock = threading.Lock()

    def set(self, k: str, v: str, ttl: int):
        with self._lock:
            self._d[k] = (time.time() + ttl, v)

    def get(self, k: str) -> str | None:
        with self._lock:
            e = self._d.get(k)
            if not e:
                return None
            if e[0] < time.time():
                self._d.pop(k, None)
                return None
            return e[1]

    def delete(self, k: str):
        with self._lock:
            self._d.pop(k, None)

    def incr(self, k: str, ttl: int) -> int:
        with self._lock:
            exp, v = self._d.get(k, (time.time() + ttl, "0"))
            if exp < time.time():
                exp, v = time.time() + ttl, "0"
            n = int(v) + 1
            self._d[k] = (exp, str(n))
            return n


class _AlmacenRedis:
    def __init__(self, url: str):
        import redis

        self.r = redis.Redis.from_url(url, decode_responses=True)

    def set(self, k, v, ttl):
        self.r.set(k, v, ex=ttl)

    def get(self, k):
        return self.r.get(k)

    def delete(self, k):
        self.r.delete(k)

    def incr(self, k, ttl):
        p = self.r.pipeline()
        p.incr(k)
        p.expire(k, ttl, nx=True)
        return int(p.execute()[0])


_almacen = None


def almacen():
    global _almacen
    if _almacen is None:
        s = get_settings()
        _almacen = _AlmacenRedis(s.redis_url) if s.usar_redis else _AlmacenMemoria()
    return _almacen


def _ttl() -> int:
    return get_settings().sesion_inactividad_min * 60


def crear(usuario_id: int, oidc: dict | None = None) -> Sesion:
    t = time.time()
    s = Sesion(sid=secrets.token_urlsafe(32), usuario_id=usuario_id, csrf=secrets.token_urlsafe(24),
               creada=t, ultimo_uso=t, rotada=t, oidc=oidc or {})
    almacen().set("ses:" + s.sid, json.dumps(asdict(s)), _ttl())
    return s


def obtener(sid: str | None) -> Sesion | None:
    if not sid or len(sid) > 100:
        return None
    raw = almacen().get("ses:" + sid)
    if not raw:
        return None
    s = Sesion(**json.loads(raw))
    cfg = get_settings()
    ahora = time.time()
    if ahora - s.creada > cfg.sesion_max_horas * 3600 or ahora - s.ultimo_uso > _ttl():
        eliminar(sid)
        return None
    return s


def tocar(s: Sesion) -> Sesion:
    """Actualiza último uso y rota el identificador si corresponde. Devuelve la sesión vigente."""
    cfg = get_settings()
    ahora = time.time()
    s.ultimo_uso = ahora
    if ahora - s.rotada > cfg.sesion_rotacion_min * 60:
        eliminar(s.sid)
        s.sid = secrets.token_urlsafe(32)
        s.rotada = ahora
    almacen().set("ses:" + s.sid, json.dumps(asdict(s)), _ttl())
    return s


def eliminar(sid: str) -> None:
    almacen().delete("ses:" + sid)


def limite_usuario(usuario_id: int) -> bool:
    """True si el usuario superó su límite de peticiones por minuto."""
    clave = f"rl:{usuario_id}:{int(time.time() // 60)}"
    return almacen().incr(clave, 70) > get_settings().limite_peticiones_usuario
