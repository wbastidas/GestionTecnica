"""Prueba de carga con usuarios concurrentes (datos y usuarios ficticios; requiere GT_AUTH_MODE=dev).

    python infra/pruebas/carga.py --base https://localhost --usuarios 400 --duracion 180 --pausa 1.0

Cada usuario virtual inicia su propia sesión (usuarios carga.* de usuarios_carga.py) y repite, con una pausa
aleatoria entre peticiones (por defecto 0,5 a 1,5 s; una persona real tarda 5 a 30 s), lo que hace su perfil:
  jefe      launchpad, lista y ficha de transformadores, cargabilidad, riesgo, bandeja de incidentes
  operador  bandeja y tablero de incidentes, detalle, notificaciones
  guardia   envía reportes por el formulario (ESCRITURA en la base) y consulta sus reportes
  director  launchpad, riesgo, matriz, cargabilidad
Informa peticiones por segundo, latencias p50/p95/p99 por tipo de petición y errores por código.
Todos los usuarios virtuales salen de la misma IP: suba los límites por IP del proxy y de la API durante la prueba
(GT_LIMITE_API_MIN, GT_LIMITE_AUTH_MIN, GT_LIMITE_IP_GENERAL y GT_LIMITE_IP_AUTH); los límites se prueban aparte (tests/test_windows.py, ataques).
"""
from __future__ import annotations

import argparse
import asyncio
import random
import statistics
import time
from collections import Counter, defaultdict

import httpx

PERFILES = ["jefe", "operador", "guardia", "director"]  # mismo orden que usuarios_carga.py (i % 4)


class Medidor:
    def __init__(self):
        self.tiempos: dict[str, list[float]] = defaultdict(list)
        self.codigos: Counter = Counter()
        self.errores: Counter = Counter()

    def anotar(self, nombre: str, t: float, codigo: int, cuerpo: str = ""):
        self.tiempos[nombre].append(t)
        self.codigos[codigo] += 1
        if codigo >= 400 or codigo == 0:
            self.errores[f"{nombre} → {codigo} {cuerpo[:80]}"] += 1


async def pedir(cli: httpx.AsyncClient, med: Medidor, nombre: str, metodo: str, ruta: str, **kw):
    t0 = time.perf_counter()
    try:
        r = await cli.request(metodo, ruta, **kw)
        med.anotar(nombre, time.perf_counter() - t0, r.status_code, r.text if r.status_code >= 400 else "")
        return r
    except httpx.HTTPError as e:
        med.anotar(nombre, time.perf_counter() - t0, 0, type(e).__name__)
        return None


async def usuario(n: int, base: str, fin: float, pausa: float, med: Medidor, ids: list[int]):
    perfil = PERFILES[n % 4]
    username = f"carga.{perfil}.{n:03d}"
    async with httpx.AsyncClient(base_url=base, verify=False, timeout=60) as cli:  # nosec B501 - prueba local
        r = await pedir(cli, med, "login", "POST", "/api/auth/dev-login", json={"username": username})
        if r is None or r.status_code != 200:
            return
        cli.headers["X-CSRF-Token"] = cli.cookies.get("gt_csrf") or ""
        await asyncio.sleep(random.uniform(0, 5))  # los usuarios no llegan todos en el mismo segundo
        i = 0
        while time.monotonic() < fin:
            i += 1
            if perfil == "jefe":
                acc = [("inicio", "GET", "/api/inicio"),
                       ("trafos_lista", "GET", f"/api/transformadores?pagina={random.randint(1, 8)}"),
                       ("trafo_ficha", "GET", f"/api/transformadores/{random.choice(ids)}"),
                       ("cargabilidad", "GET", "/api/cargabilidad"),
                       ("incidentes", "GET", "/api/incidentes")]
            elif perfil == "operador":
                acc = [("incidentes", "GET", "/api/incidentes"), ("tablero", "GET", "/api/incidentes/tablero"),
                       ("incidente", "GET", f"/api/incidentes/{random.randint(1, 15)}"),
                       ("notificaciones", "GET", "/api/notificaciones")]
            elif perfil == "guardia":
                acc = [("mis_reportes", "GET", "/api/incidentes/mis-reportes")]
                if i % 3 == 1:
                    await pedir(cli, med, "formulario(escritura)", "POST", "/api/incidentes/formulario", json={
                        "tipo": "SIN_ENERGIA_INDIVIDUAL", "descripcion": f"Prueba de carga {n}-{i}: sin luz en el sector (ficticio)",
                        "direccion": f"Calle ficticia {random.randint(1, 250)}", "ciudad": "Milagro",
                        "lat": -2.13 - random.random() / 50, "lon": -79.6 + random.random() / 50})
            else:
                acc = [("inicio", "GET", "/api/inicio"), ("riesgo", "GET", "/api/riesgo"),
                       ("matriz", "GET", "/api/riesgo/matriz"), ("cargabilidad", "GET", "/api/cargabilidad")]
            nombre, metodo, ruta = random.choice(acc)
            await pedir(cli, med, nombre, metodo, ruta)
            await asyncio.sleep(random.uniform(pausa * 0.5, pausa * 1.5))


def percentil(v: list[float], p: float) -> float:
    v = sorted(v)
    return v[min(len(v) - 1, int(len(v) * p))] * 1000


async def principal(a) -> int:
    med = Medidor()
    async with httpx.AsyncClient(base_url=a.base, verify=False) as c:  # nosec B501
        await c.post("/api/auth/dev-login", json={"username": "carga.jefe.001"})
        r = await c.get("/api/transformadores?pagina=1")
        ids = [t["id"] for t in r.json().get("items", [])] or [1]
    fin = time.monotonic() + a.duracion
    t0 = time.monotonic()
    await asyncio.gather(*(usuario(n, a.base, fin, a.pausa, med, ids) for n in range(1, a.usuarios + 1)))
    total_t = time.monotonic() - t0
    total = sum(len(v) for v in med.tiempos.values())
    print(f"\nUsuarios concurrentes: {a.usuarios} · duración {total_t:.0f} s · peticiones {total} "
          f"· {total / total_t:.0f} peticiones/s")
    print(f"{'petición':24} {'n':>7} {'p50 ms':>8} {'p95 ms':>8} {'p99 ms':>8} {'máx ms':>8}")
    for k, v in sorted(med.tiempos.items()):
        print(f"{k:24} {len(v):7} {statistics.median(v) * 1000:8.0f} {percentil(v, .95):8.0f} "
              f"{percentil(v, .99):8.0f} {max(v) * 1000:8.0f}")
    print("Códigos:", dict(sorted(med.codigos.items())))
    errores = sum(n for k, n in med.codigos.items() if k >= 500 or k == 0)
    for k, n in med.errores.most_common(8):
        print(f"  {n:5} × {k}")
    tasa = errores / max(total, 1)
    print(f"Errores de servidor/red: {errores} ({tasa:.3%})")
    return 0 if tasa < 0.001 else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="https://localhost")
    p.add_argument("--usuarios", type=int, default=300)
    p.add_argument("--duracion", type=int, default=120)
    p.add_argument("--pausa", type=float, default=1.0, help="pausa media entre peticiones de cada usuario (s)")
    raise SystemExit(asyncio.run(principal(p.parse_args())))
