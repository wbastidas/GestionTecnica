"""Conectores simulados sobre el mundo ficticio (mismo contrato que los reales)."""
from __future__ import annotations

import math
import random
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache

from app.connectors.base import (
    EventoAdmsReg,
    MedicionHoraria,
    OTReg,
    PuntoGps,
    SigAlimentador,
    SigClienteReg,
    SigEstructura,
    SigPoste,
    SigSubestacion,
    SigTransformadorReg,
)
from app.connectors.simulado.mundo import (
    CATEGORIAS,
    TZ,
    Mundo,
    curva,
    energia_real_por_categoria,
    factor_dia,
    horas_locales,
    mover,
    mundo,
    normalizador_mes,
    semilla,
    temperatura,
    temporada,
    tipo_dia,
    wkt,
)

FECHA_BASE_SIG = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


class SigSimulado:
    """Variante 0 = estado de la carga inicial. Variante 1 = el SIG con cambios posteriores
    (algunos explicados por OT y otros no) para ejercitar las alarmas de discrepancia."""

    nombre = "sig"

    def __init__(self, variante: int = 0):
        self.m: Mundo = mundo()
        self.variante = variante

    def soporta_incremental(self) -> bool:
        return False  # se compara por huella

    def subestaciones(self):
        return [SigSubestacion(s.codigo_sig, s.nombre, s.zona, wkt(s.lat, s.lon)) for s in self.m.subestaciones]

    def alimentadores(self):
        return [SigAlimentador(a.codigo_sig, a.nombre, a.subestacion, a.tension_kv) for a in self.m.alimentadores]

    def postes(self, desde=None):
        return [SigPoste(p.codigo_sig, p.codigo, p.alimentador, wkt(p.lat, p.lon), p.direccion, p.sector, p.ciudad,
                         FECHA_BASE_SIG) for p in self.m.postes]

    def estructuras(self, desde=None):
        return [SigEstructura(f"E-{t.poste}", t.poste, t.estructura, FECHA_BASE_SIG) for t in self.m.trafos]

    def transformadores(self, desde=None):
        res = []
        for i, t in enumerate(self.m.trafos):
            reg = SigTransformadorReg(
                codigo_sig=t.codigo_sig, serie=t.serie, potencia_kva=t.kva, fases=t.fases, poste_codigo_sig=t.poste,
                alimentador_codigo_sig=t.alimentador, estructura_codigo=t.estructura,
                geometria_wkt=wkt(t.lat, t.lon), estado="EN_SERVICIO", fecha_edicion=FECHA_BASE_SIG,
                datos={"fabricante": t.fabricante, "anio_fabricacion": t.anio, "tipo": t.tipo,
                       "perdidas_vacio_w": t.perdidas_vacio_w, "perdidas_carga_w": t.perdidas_carga_w,
                       "tiene_medicion": t.medicion, "num_clientes": len(t.clientes)})
            if self.variante >= 1:
                editado = FECHA_BASE_SIG + timedelta(days=300)
                if i == 5:  # potencia distinta
                    reg.potencia_kva = 37.5 if t.kva != 37.5 else 50
                    reg.fecha_edicion = editado
                elif i == 12:  # desplazado ~60 m
                    la, lo = mover(t.lat, t.lon, 45, 40)
                    reg.geometria_wkt = wkt(la, lo)
                    reg.fecha_edicion = editado
                elif i == 20:  # eliminado del SIG
                    continue
                elif i == 30:  # cambio de estructura sin OT
                    reg.estructura_codigo = "EST-TR1-H" if t.estructura != "EST-TR1-H" else "EST-TR1-P"
                    reg.fecha_edicion = editado
                elif i == 40:
                    reg.datos["num_clientes"] = len(t.clientes) + 3
            res.append(reg)
        if self.variante >= 1:  # transformador nuevo en el SIG que no existe en el sistema
            t = self.m.trafos[60]
            la, lo = mover(t.lat, t.lon, 200, -150)
            res.append(SigTransformadorReg("T-90001", "SIG-NUEVO-0001", 25, 1, t.poste, t.alimentador, "EST-TR1-P",
                                           wkt(la, lo), "EN_SERVICIO", FECHA_BASE_SIG + timedelta(days=300),
                                           {"fabricante": "Desconocido", "num_clientes": 0}))
        return res

    def clientes(self, desde=None):
        res = []
        for c in self.m.clientes:
            res.append(SigClienteReg(c.codigo_unico, c.nombre, c.categoria, c.trafo,
                                     wkt(c.lat, c.lon) if c.lat else None, c.cedula or None, c.telefono or None,
                                     c.direccion, c.sector, c.ciudad, c.sensible, c.tipo_sensible, FECHA_BASE_SIG))
        return res


# ---------------- OT y Hunter (coherentes entre sí) ----------------
TIPOS_DIST = [("EMERGENCIA", 0.45), ("MANTENIMIENTO", 0.3), ("MANIOBRA", 0.15), ("CAMBIO_TRAFO", 0.1)]
TIPOS_COM = [("CORTE", 0.35), ("RECONEXION", 0.3), ("INSPECCION", 0.2), ("CAMBIO_MEDIDOR", 0.15)]


def _elegir(r: random.Random, opciones):
    u, acc = r.random(), 0.0
    for v, p in opciones:
        acc += p
        if u <= acc:
            return v
    return opciones[-1][0]


@lru_cache(maxsize=512)
def _jornada(cuadrilla: str, dia: date) -> tuple:
    """OT del día de una cuadrilla (determinista)."""
    m = mundo()
    c = next(x for x in m.cuadrillas if x.codigo == cuadrilla)
    r = random.Random(semilla("jornada", cuadrilla, dia.isoformat()))  # nosec B311 — datos ficticios reproducibles, no es criptografía
    postes = [p for p in m.postes if m.alim_por_codigo[p.alimentador].zona == c.zona]
    t = datetime(dia.year, dia.month, dia.day, 8, 0, tzinfo=TZ)
    ots = []
    n = r.randint(3, 5)
    extendida = r.random() < 0.4  # jornada con horas extras por emergencias nocturnas
    i = 0
    while True:
        i += 1
        if i > n and not (extendida and t.hour < 21):
            break
        if t.hour >= 23:
            break
        t += timedelta(minutes=r.randint(15, 40))  # traslado
        dur = timedelta(minutes=r.randint(45, 140))
        p = r.choice(postes)
        tipo = _elegir(r, TIPOS_COM if c.tipo == "COMERCIAL" else TIPOS_DIST)
        if t.hour >= 17 and c.tipo != "COMERCIAL":
            tipo = "EMERGENCIA"
        cli = None
        if c.tipo == "COMERCIAL":
            tr = next((x for x in m.trafos if x.poste == p.codigo_sig), None)
            cli = tr.clientes[0] if tr and tr.clientes else None
        ots.append(dict(id_origen=f"OT-{dia:%Y%m%d}-{cuadrilla}-{i:02d}", tipo=tipo, inicio=t, fin=t + dur,
                        poste=p, cliente=cli))
        t = t + dur
    return tuple(ots), extendida


class OTSimulado:
    nombre = "ot"

    def _a_reg(self, c, o) -> OTReg:
        ahora = datetime.now(UTC)
        fin = o["fin"].astimezone(UTC)
        ini = o["inicio"].astimezone(UTC)
        estado = "CERRADA" if fin < ahora else ("EN_EJECUCION" if ini < ahora else "ASIGNADA")
        p = o["poste"]
        return OTReg(o["id_origen"], o["tipo"], "COMERCIAL" if c.tipo == "COMERCIAL" else "DISTRIBUCION", estado,
                     f"{o['tipo'].replace('_', ' ').capitalize()} en {p.direccion}, {p.sector}", c.codigo,
                     ini - timedelta(minutes=30), ini if estado != "ASIGNADA" else None,
                     fin if estado == "CERRADA" else None, p.codigo, o["cliente"], f"{p.direccion}, {p.sector}",
                     p.lat, p.lon, {"prioridad": "ALTA" if o["tipo"] == "EMERGENCIA" else "NORMAL",
                                    "inicio_programado": ini.isoformat(), "fin_programado": fin.isoformat()})

    def ots(self, desde, hasta, cuadrilla_codigo=None):
        m = mundo()
        res = []
        d = desde.astimezone(TZ).date()
        while d <= hasta.astimezone(TZ).date():
            for c in m.cuadrillas:
                if cuadrilla_codigo and c.codigo != cuadrilla_codigo:
                    continue
                for o in _jornada(c.codigo, d)[0]:
                    res.append(self._a_reg(c, o))
            d += timedelta(days=1)
        return res

    def ot(self, id_origen):
        try:
            _, fecha, cuad, _ = id_origen.split("-")
            d = datetime.strptime(fecha, "%Y%m%d").date()
        except ValueError:
            return None
        c = next((x for x in mundo().cuadrillas if x.codigo == cuad), None)
        if not c:
            return None
        for o in _jornada(cuad, d)[0]:
            if o["id_origen"] == id_origen:
                return self._a_reg(c, o)
        return None


class HunterSimulado:
    nombre = "hunter"

    def recorrido(self, placa, desde, hasta):
        m = mundo()
        c = next((x for x in m.cuadrillas if x.placa == placa), None)
        if not c:
            return []
        base = m.zona_por_codigo[c.zona].base
        puntos: list[PuntoGps] = []
        d = desde.astimezone(TZ).date()
        while d <= hasta.astimezone(TZ).date():
            ots, _ = _jornada(c.codigo, d)
            en_base_ultima = semilla("base", c.codigo, d.isoformat()) % 7 == 0  # inconsistencia de demostración
            pos = base
            t = datetime(d.year, d.month, d.day, 7, 30, tzinfo=TZ)
            puntos.append(PuntoGps(t, *base, 0, "ENCENDIDO"))
            for k, o in enumerate(ots):
                destino = (o["poste"].lat, o["poste"].lon)
                if en_base_ultima and k == len(ots) - 1:
                    destino = base
                _trayecto(puntos, pos, destino, t, o["inicio"])
                tt = o["inicio"]
                while tt < o["fin"]:
                    puntos.append(PuntoGps(tt, destino[0], destino[1], 0, "PARADA"))
                    tt += timedelta(minutes=10)
                pos, t = destino, o["fin"]
            fin_base = t + timedelta(minutes=30)
            _trayecto(puntos, pos, base, t, fin_base)
            puntos.append(PuntoGps(fin_base, *base, 0, "APAGADO"))
            d += timedelta(days=1)
        return [p for p in puntos if desde <= p.fecha_hora <= hasta]


def _trayecto(puntos, origen, destino, t0, t1):
    pasos = max(1, int((t1 - t0).total_seconds() // 300))
    for k in range(1, pasos):
        f = k / pasos
        lat = origen[0] + (destino[0] - origen[0]) * f
        lon = origen[1] + (destino[1] - origen[1]) * f
        dist_km = math.dist(origen, destino) * 111
        vel = round(dist_km / max((t1 - t0).total_seconds() / 3600, 0.05), 1)
        puntos.append(PuntoGps(t0 + timedelta(minutes=5 * k), lat, lon, min(vel, 70), "MOVIMIENTO"))


# ---------------- ADMS / SCADA ----------------
@lru_cache(maxsize=256)
def _energia_alimentador(alim: str, mes: int, medidos: bool) -> dict[str, float]:
    """Energía real (con hurto) por categoría de un alimentador; opcionalmente solo transformadores medidos."""
    m = mundo()
    tot = {c: 0.0 for c in CATEGORIAS}
    for t in m.trafos:
        if t.alimentador != alim or (medidos and not t.medicion):
            continue
        for k, v in energia_real_por_categoria(t, m, mes).items():
            tot[k] += v
    return tot


def potencia_desde_energia(e: dict[str, float], t_local: datetime) -> float:
    p = 0.0
    for cat, energia in e.items():
        if energia:
            cv = curva(cat, temporada(t_local.month), tipo_dia(t_local.date()))
            p += energia * cv[t_local.hour] / normalizador_mes(cat, t_local.year, t_local.month)
    return p * factor_dia(t_local.date())


class AdmsSimulado:
    nombre = "adms"
    PERDIDAS = 0.07

    def medicion_cabecera(self, alimentador_codigo_sig, desde, hasta):
        res = []
        for t in horas_locales(desde, hasta):
            e = _energia_alimentador(alimentador_codigo_sig, t.month, False)
            p = potencia_desde_energia(e, t) * (1 + self.PERDIDAS)
            fp = 0.93 - 0.03 * math.cos(2 * math.pi * (t.hour - 14) / 24)
            q = p * math.tan(math.acos(fp))
            res.append(MedicionHoraria(t.astimezone(UTC), round(p, 2), round(q, 2)))
        return res

    def medicion_transformador(self, codigo_sig, desde, hasta):
        m = mundo()
        tr = m.trafo_por_codigo[codigo_sig]
        res = []
        for t in horas_locales(desde, hasta):
            e = energia_real_por_categoria(tr, m, t.month)
            p = potencia_desde_energia(e, t)
            res.append(MedicionHoraria(t.astimezone(UTC), round(p, 2), round(p * 0.4, 2)))
        return res

    def eventos(self, desde, hasta):
        m = mundo()
        res = []
        d = desde.astimezone(TZ).date()
        while d <= hasta.astimezone(TZ).date():
            r = random.Random(semilla("adms", d.isoformat()))  # nosec B311 — datos ficticios reproducibles, no es criptografía
            for k in range(r.randint(2, 5)):
                a = r.choice(m.alimentadores)
                ini = datetime(d.year, d.month, d.day, r.randint(0, 23), r.randint(0, 59), tzinfo=TZ)
                operador = "operador1" if 7 <= ini.hour < 19 else "operador2"
                tipo = r.choice(["SALIDA", "MANIOBRA", "MANIOBRA"])
                dur = timedelta(minutes=r.randint(10, 180))
                res.append(EventoAdmsReg(
                    f"ADMS-{d:%Y%m%d}-{k}", tipo, a.codigo_sig, ini.astimezone(UTC),
                    (ini + dur).astimezone(UTC), f"{tipo.capitalize()} en {a.nombre}", operador,
                    [{"hora": (ini + timedelta(minutes=5)).isoformat(), "accion": "Apertura de reconectador"},
                     {"hora": (ini + dur).isoformat(), "accion": "Cierre y normalización"}],
                    r.randint(50, 1500) if tipo == "SALIDA" else None))
            d += timedelta(days=1)
        return [e for e in res if desde <= e.inicio <= hasta]

    def salidas_activas(self):
        m = mundo()
        ahora = datetime.now(UTC)
        a = m.alimentadores[2]
        return [EventoAdmsReg(f"ADMS-ACTIVA-{ahora:%Y%m%d}", "SALIDA", a.codigo_sig, ahora - timedelta(hours=1), None,
                              f"Salida de {a.nombre} por falla (simulada)", "operador1", [], 820)]


class ComercialSimulado:
    nombre = "comercial"

    def consumos(self, periodo):
        anio, mes = map(int, periodo.split("-"))
        est = 1.08 if temporada(mes) == "LLUVIOSA" else 1.0
        return [(c.codigo_unico, round(c.kwh_mes * est, 1)) for c in mundo().clientes]

    def temperaturas(self, estacion, desde, hasta):
        return [(t.astimezone(UTC), temperatura(estacion, t)) for t in horas_locales(desde, hasta)]
