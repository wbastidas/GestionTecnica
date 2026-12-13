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
        self._ops = 0

    def _purgar(self):
        """Borra vencidos cada 2000 operaciones (los contadores por minuto se acumularían sin límite)."""
        self._ops += 1
        if self._ops % 2000 == 0:
            ahora = time.time()
            for k in [k for k, (exp, _v) in self._d.items() if exp < ahora]:
                del self._d[k]

    def set(self, k: str, v: str, ttl: int):
        with self._lock:
            self._d[k] = (time.time() + ttl, v)
            self._purgar()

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
            self._purgar()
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


class _AlmacenArchivo:
    """Clave/valor en un archivo SQLite propio (no la base principal), compartido por todos los procesos de la API
    del mismo servidor. Pensado para Windows Server sin Redis.

    - WAL + synchronous=OFF: escrituras cortas sin esperar al disco; si el servidor se apaga de golpe se pierden,
      como mucho, las sesiones de los últimos segundos (los usuarios vuelven a iniciar sesión). Nada más vive aquí.
    - Una conexión por hilo (sqlite3 no comparte conexiones entre hilos) en modo autocommit: cada operación es
      atómica, incluido incr (UPSERT ... RETURNING, SQLite 3.35+; Python 3.12 en Windows trae 3.45).
    - Los vencidos se borran en lote de vez en cuando, sin tarea aparte."""

    def __init__(self, ruta: str):
        from pathlib import Path

        Path(ruta).parent.mkdir(parents=True, exist_ok=True)
        self.ruta = ruta
        self._local = threading.local()
        with self._con() as c:
            c.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL, exp REAL NOT NULL)")
            c.execute("CREATE INDEX IF NOT EXISTS ix_kv_exp ON kv (exp)")
        self._ops = 0

    def _con(self):
        import sqlite3

        c = getattr(self._local, "c", None)
        if c is None:
            c = sqlite3.connect(self.ruta, timeout=10, isolation_level=None, check_same_thread=True)
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=OFF")
            c.execute("PRAGMA busy_timeout=10000")
            self._local.c = c
        return c

    def _escribir(self, sql: str, params: tuple):
        """Escritura con BEGIN IMMEDIATE: toma el bloqueo al empezar y respeta busy_timeout.

        Sin esto, en modo WAL una sentencia que empieza leyendo y luego escribe puede fallar al instante con
        "database is locked" si otro proceso escribió entre medio (SQLite no espera en ese caso). Lo mostró la prueba
        de carga con 400 usuarios y 4 procesos (infra/pruebas/carga.py)."""
        c = self._con()
        c.execute("BEGIN IMMEDIATE")
        try:
            filas = c.execute(sql, params).fetchall()
            c.execute("COMMIT")
            return filas
        except BaseException:
            c.execute("ROLLBACK")
            raise

    def _limpiar(self):
        self._ops += 1
        if self._ops % 500 == 0:
            self._escribir("DELETE FROM kv WHERE exp < ?", (time.time(),))

    def set(self, k: str, v: str, ttl: int):
        self._escribir("INSERT INTO kv (k, v, exp) VALUES (?, ?, ?) "
                       "ON CONFLICT(k) DO UPDATE SET v = excluded.v, exp = excluded.exp", (k, v, time.time() + ttl))
        self._limpiar()

    def get(self, k: str) -> str | None:
        filas = self._con().execute("SELECT v, exp FROM kv WHERE k = ?", (k,)).fetchall()
        r = filas[0] if filas else None
        if not r or r[1] < time.time():
            return None
        return r[0]

    def delete(self, k: str):
        self._escribir("DELETE FROM kv WHERE k = ?", (k,))

    def incr(self, k: str, ttl: int) -> int:
        ahora = time.time()
        r = self._escribir(
            "INSERT INTO kv (k, v, exp) VALUES (?, '1', ?) ON CONFLICT(k) DO UPDATE SET "
            "v = CASE WHEN kv.exp < ? THEN '1' ELSE CAST(CAST(kv.v AS INTEGER) + 1 AS TEXT) END, "
            "exp = CASE WHEN kv.exp < ? THEN excluded.exp ELSE kv.exp END RETURNING v",
            (k, ahora + ttl, ahora, ahora))
        self._limpiar()
        return int(r[0][0])


_almacen = None


def almacen():
    global _almacen
    if _almacen is None:
        s = get_settings()
        tipo = s.almacen_sesiones_efectivo
        if tipo == "redis":
            _almacen = _AlmacenRedis(s.redis_url)
        elif tipo == "archivo":
            _almacen = _AlmacenArchivo(s.sesiones_archivo)
        else:
            _almacen = _AlmacenMemoria()
    return _almacen


# Una sesión usada sigue viva sin reescribirse en cada petición: solo se guarda si pasó este tiempo desde la última
# escritura (o si rota). Reduce las escrituras del almacén de una por petición a una por minuto por usuario.
TOCAR_CADA_S = 60
# Al rotar, el identificador anterior apunta al nuevo durante unos segundos (no es una sesión aparte: cerrar sesión
# borra la sesión real y el alias deja de servir).
ALIAS = "alias:"
GRACIA_ROTACION_S = 30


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
    if raw and raw.startswith(ALIAS):
        # Identificador recién rotado: peticiones paralelas que salieron con el anterior siguen valiendo unos segundos
        raw = almacen().get("ses:" + raw[len(ALIAS):])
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
    rotar = ahora - s.rotada > cfg.sesion_rotacion_min * 60
    if not rotar and ahora - s.ultimo_uso < TOCAR_CADA_S:
        return s
    s.ultimo_uso = ahora
    if rotar:
        anterior = s.sid
        s.sid = secrets.token_urlsafe(32)
        s.rotada = ahora
        almacen().set("ses:" + anterior, ALIAS + s.sid, GRACIA_ROTACION_S)
    almacen().set("ses:" + s.sid, json.dumps(asdict(s)), _ttl())
    return s


def eliminar(sid: str) -> None:
    almacen().delete("ses:" + sid)


_contador_local = _AlmacenMemoria()


def limite_usuario(usuario_id: int) -> bool:
    """True si el usuario superó su límite de peticiones por minuto.

    Con Redis el contador es común a todos los procesos y servidores. Con el almacén en archivo (Windows) se cuenta
    en la memoria de cada proceso: escribir el contador en el archivo en cada petición hacía que, con cientos de
    usuarios, las escrituras compitieran por el bloqueo de SQLite (latencias de 10 s y errores "database is locked"
    en la prueba de carga). El tope efectivo por usuario queda entre el valor configurado y ese valor por el número
    de instancias de la API; el proxy limita además por IP."""
    clave = f"rl:{usuario_id}:{int(time.time() // 60)}"
    contador = almacen() if get_settings().almacen_sesiones_efectivo == "redis" else _contador_local
    return contador.incr(clave, 70) > get_settings().limite_peticiones_usuario
