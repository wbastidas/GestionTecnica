"""Red eléctrica FICTICIA de la UN Milagro para desarrollo, pruebas y demostración.

Todos los nombres, series, cédulas, teléfonos, clientes y coordenadas son inventados. Se genera
de forma determinista (misma semilla = mismos datos) e incluye una "verdad oculta" (hurto por
transformador, cargas reales) para poder validar la calibración de cargabilidad."""
from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from pyproj import Transformer as Proj

TZ = ZoneInfo("America/Guayaquil")
A_UTM = Proj.from_crs(4326, 32717, always_xy=True)

CATEGORIAS = ("RESIDENCIAL", "COMERCIAL", "INDUSTRIAL", "ALUMBRADO")

CURVAS_BASE = {
    "RESIDENCIAL": [0.45, 0.40, 0.38, 0.37, 0.38, 0.45, 0.55, 0.60, 0.58, 0.55, 0.55, 0.60, 0.65, 0.62, 0.60, 0.60,
                    0.65, 0.75, 0.95, 1.00, 0.98, 0.90, 0.75, 0.58],
    "COMERCIAL": [0.25, 0.22, 0.20, 0.20, 0.20, 0.25, 0.35, 0.55, 0.80, 0.95, 1.00, 1.00, 0.95, 0.95, 1.00, 1.00,
                  0.95, 0.90, 0.85, 0.75, 0.60, 0.45, 0.35, 0.30],
    "INDUSTRIAL": [0.60, 0.60, 0.60, 0.60, 0.60, 0.65, 0.80, 0.95, 1.00, 1.00, 1.00, 1.00, 0.90, 0.95, 1.00, 1.00,
                   0.95, 0.90, 0.80, 0.75, 0.70, 0.65, 0.60, 0.60],
    "ALUMBRADO": [1, 1, 1, 1, 1, 1, 0.3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.6, 1, 1, 1, 1, 1],
}
MESES_LLUVIOSOS = {12, 1, 2, 3, 4, 5}


def temporada(mes: int) -> str:
    return "LLUVIOSA" if mes in MESES_LLUVIOSOS else "SECA"


@lru_cache(maxsize=64)
def curva(categoria: str, temp: str, tipo_dia: str) -> tuple[float, ...]:
    base = list(CURVAS_BASE[categoria])
    if categoria == "RESIDENCIAL":
        if temp == "LLUVIOSA":  # más climatización al mediodía y en la noche
            base = [v * (1.15 if 11 <= h <= 16 else 1.08) for h, v in enumerate(base)]
        if tipo_dia == "FIN_SEMANA":
            base = [v * (1.12 if 9 <= h <= 17 else 1.0) for h, v in enumerate(base)]
    elif categoria == "COMERCIAL" and tipo_dia == "FIN_SEMANA":
        base = [v * 0.7 for v in base]
    elif categoria == "INDUSTRIAL" and tipo_dia == "FIN_SEMANA":
        base = [v * 0.55 for v in base]
    return tuple(round(v, 4) for v in base)


def wkt(lat: float, lon: float) -> str:
    x, y = A_UTM.transform(lon, lat)
    return f"POINT ({x:.2f} {y:.2f})"


def mover(lat: float, lon: float, dn_m: float, de_m: float) -> tuple[float, float]:
    return lat + dn_m / 111_320.0, lon + de_m / (111_320.0 * math.cos(math.radians(lat)))


def semilla(*partes) -> int:
    return int(hashlib.sha256("|".join(map(str, partes)).encode()).hexdigest()[:12], 16)


@dataclass
class ZonaM:
    codigo: str
    nombre: str
    base: tuple[float, float]
    ciudad: str
    sectores: list[str]
    calles: list[str]


@dataclass
class SubestacionM:
    codigo_sig: str
    nombre: str
    zona: str
    lat: float
    lon: float


@dataclass
class AlimentadorM:
    codigo_sig: str
    nombre: str
    subestacion: str
    zona: str
    tension_kv: float = 13.8


@dataclass
class PosteM:
    codigo_sig: str
    codigo: str
    alimentador: str
    lat: float
    lon: float
    direccion: str
    sector: str
    ciudad: str


@dataclass
class TrafoM:
    codigo_sig: str
    serie: str
    kva: float
    fases: int
    tipo: str
    fabricante: str
    anio: int
    poste: str
    estructura: str
    alimentador: str
    lat: float
    lon: float
    hurto: float = 0.0  # fracción de energía no facturada (verdad oculta)
    medicion: str | None = None
    perdidas_vacio_w: float = 0
    perdidas_carga_w: float = 0
    clientes: list[str] = field(default_factory=list)


@dataclass
class ClienteM:
    codigo_unico: str
    nombre: str
    cedula: str
    telefono: str
    categoria: str
    trafo: str
    lat: float
    lon: float
    direccion: str
    sector: str
    ciudad: str
    kwh_mes: float
    sensible: bool = False
    tipo_sensible: str | None = None


@dataclass
class CuadrillaM:
    codigo: str
    nombre: str
    zona: str
    placa: str
    tipo: str


@dataclass
class PersonaM:
    cedula: str
    nombres: str
    cargo: str
    area: str
    cuadrilla: str | None
    zona: str
    username: str | None
    telefono: str


@dataclass
class Mundo:
    zonas: list[ZonaM]
    subestaciones: list[SubestacionM]
    alimentadores: list[AlimentadorM]
    postes: list[PosteM]
    trafos: list[TrafoM]
    clientes: list[ClienteM]
    cuadrillas: list[CuadrillaM]
    personas: list[PersonaM]

    def __post_init__(self):
        self.trafo_por_codigo = {t.codigo_sig: t for t in self.trafos}
        self.poste_por_codigo = {p.codigo_sig: p for p in self.postes}
        self.cliente_por_codigo = {c.codigo_unico: c for c in self.clientes}
        self.zona_por_codigo = {z.codigo: z for z in self.zonas}
        self.alim_por_codigo = {a.codigo_sig: a for a in self.alimentadores}


NOMBRES_M = ["José", "Luis", "Carlos", "Jorge", "Miguel", "Pedro", "Juan", "Byron", "Wilson", "Fausto", "Holger",
             "Segundo", "Bryan", "Galo", "Ángel"]
NOMBRES_F = ["María", "Ana", "Rosa", "Gloria", "Carmen", "Mercedes", "Teresa", "Jessica", "Narcisa", "Kerly",
             "Maritza", "Leonor", "Dayana", "Mónica", "Jacinta"]
APELLIDOS = ["Mendoza", "Zambrano", "Vera", "Cedeño", "Moreira", "Macías", "Bravo", "Alvarado", "Castro", "Mora",
             "Villamar", "Pincay", "Quinde", "Franco", "Rivera", "Tomalá", "Suárez", "León", "Chávez", "Burgos",
             "Ortiz", "Peñafiel", "Salazar", "Navarrete", "Aguirre", "Montoya", "Coello", "Plúas", "Briones", "Muñoz"]
FABRICANTES = ["Fabricante Andino (ficticio)", "TransCosta (ficticio)", "ElectroSur (ficticio)"]


def _nombre(r: random.Random) -> str:
    lista = NOMBRES_M if r.random() < 0.5 else NOMBRES_F
    a, b = r.sample(lista, 2)
    return f"{a} {b} {r.choice(APELLIDOS)} {r.choice(APELLIDOS)}"


def _cedula(r: random.Random) -> str:
    return "09" + "".join(str(r.randint(0, 9)) for _ in range(8))


def _telefono(r: random.Random) -> str:
    return "09" + "".join(str(r.randint(0, 9)) for _ in range(8))


@lru_cache(maxsize=2)
def mundo(semilla_base: int = 2026, trafos_por_alimentador: int = 48) -> Mundo:
    r = random.Random(semilla_base)  # nosec B311 — datos ficticios reproducibles, no es criptografía
    zonas = [
        ZonaM("MIL-U", "Milagro Urbano", (-2.1330, -79.5920), "Milagro",
              ["La Lolita", "Las Piñas", "Los Pinos", "Centro", "Bellavista", "San Miguel", "Las Damas",
               "Chirijo", "Valdez", "Los Álamos", "Paquisha", "San Francisco"],
              ["calle 21 de Agosto", "Av. Chirijos", "calle García Moreno", "calle Bolívar", "calle 9 de Octubre",
               "calle Juan Montalvo", "Av. 17 de Septiembre", "calle Pedro Carbo", "calle Rocafuerte",
               "calle Sucre"]),
        ZonaM("NAR", "Naranjito y Marcelino Maridueña", (-2.2165, -79.4655), "Naranjito",
              ["Centro", "Las Palmas", "San José", "El Recreo", "La Florida", "Cooperativa 24 de Mayo"],
              ["Av. Jaime Roldós", "calle Olmedo", "calle Malecón", "calle 10 de Agosto", "calle Guayas"]),
        ZonaM("YAG", "Yaguachi", (-2.0960, -79.6935), "Yaguachi",
              ["Centro", "San Francisco", "Cone", "Los Ceibos", "Virgen de Fátima"],
              ["calle Sucre", "calle Eloy Alfaro", "Av. San Jacinto", "calle Colón", "calle Ayacucho"]),
    ]
    ses = [
        SubestacionM("SE-01", "S/E Milagro Norte", "MIL-U", -2.1205, -79.5880),
        SubestacionM("SE-02", "S/E Milagro Sur", "MIL-U", -2.1475, -79.6010),
        SubestacionM("SE-03", "S/E Naranjito", "NAR", -2.2140, -79.4700),
        SubestacionM("SE-04", "S/E Yaguachi", "YAG", -2.0985, -79.6900),
    ]
    alims: list[AlimentadorM] = []
    for se in ses:
        for k in (1, 2):
            alims.append(AlimentadorM(f"{se.codigo_sig}-A{k}", f"{se.nombre.replace('S/E ', '')} {k}",
                                      se.codigo_sig, se.zona))
    postes: list[PosteM] = []
    trafos: list[TrafoM] = []
    clientes: list[ClienteM] = []
    n_poste = n_trafo = n_cli = 0
    zon = {z.codigo: z for z in zonas}
    for ia, al in enumerate(alims):
        se = next(s for s in ses if s.codigo_sig == al.subestacion)
        z = zon[al.zona]
        ang = math.radians(r.uniform(0, 360))
        sector_base = r.randrange(len(z.sectores))
        for i in range(trafos_por_alimentador):
            avance = 150 + i * r.uniform(60, 110)
            lateral = r.uniform(-450, 450)
            dn = avance * math.cos(ang) - lateral * math.sin(ang)
            de = avance * math.sin(ang) + lateral * math.cos(ang)
            lat, lon = mover(se.lat, se.lon, dn, de)
            sector = z.sectores[(sector_base + i // 8) % len(z.sectores)]
            calle = r.choice(z.calles)
            # Poste con transformador + postes vecinos
            for extra in range(3):
                n_poste += 1
                plat, plon = (lat, lon) if extra == 0 else mover(lat, lon, r.uniform(-40, 40), r.uniform(-40, 40))
                postes.append(PosteM(f"P-{n_poste:06d}", f"{al.zona}-{n_poste:05d}", al.codigo_sig, plat, plon,
                                     f"{calle} y {r.choice(z.calles)}", sector, z.ciudad))
            poste = postes[-3]
            n_trafo += 1
            trifasico = r.random() < 0.15
            if trifasico:
                kva = r.choice([30, 45, 50, 75, 100, 125])
                tipo = r.choice(["CONVENCIONAL", "PADMOUNTED"]) if kva >= 75 else "CONVENCIONAL"
                estructura = "EST-TR3-PAD" if tipo == "PADMOUNTED" else ("EST-TR3-H" if kva >= 75 else "EST-TR3-P")
            else:
                kva = r.choice([10, 15, 25, 25, 25, 37.5, 37.5, 50])
                tipo = r.choice(["CONVENCIONAL", "AUTOPROTEGIDO", "AUTOPROTEGIDO"])
                estructura = "EST-TR1-P" if kva <= 37.5 else "EST-TR1-H"
            anio = r.choice(range(1990, 2025))
            fab = r.choice(FABRICANTES)
            t = TrafoM(
                codigo_sig=f"T-{n_trafo:05d}", serie=f"{fab[:3].upper()}-{anio}-{100000 + semilla(n_trafo) % 899999}",
                kva=kva, fases=3 if trifasico else 1, tipo=tipo, fabricante=fab, anio=anio,
                poste=poste.codigo_sig, estructura=estructura, alimentador=al.codigo_sig, lat=lat, lon=lon,
                perdidas_vacio_w=round(kva * (3.2 if trifasico else 2.9) + 30, 1),
                perdidas_carga_w=round(kva * (14.5 if trifasico else 13.0) + 60, 1),
            )
            # Verdad oculta: sobrecarga por clientes adicionales y hurto concentrado
            factor_clientes = 0.55
            u = r.random()
            if u < 0.07:
                factor_clientes = r.uniform(1.9, 2.6)  # transformador sobrecargado
            elif u < 0.22:
                factor_clientes = 0.18  # subutilizado
            if r.random() < (0.45 if ia == 5 else 0.05):  # el alimentador 6 tiene hurto concentrado
                t.hurto = r.uniform(0.5, 1.2)
            if r.random() < 0.03:
                t.medicion = "REGISTRADOR"
            n_clientes = max(1, int(kva * factor_clientes * r.uniform(0.85, 1.2)))
            for _ in range(n_clientes):
                n_cli += 1
                if trifasico and r.random() < 0.06:
                    cat, kwh = "INDUSTRIAL", r.uniform(800, 2500) * kva / 75
                elif r.random() < 0.12:
                    cat, kwh = "COMERCIAL", r.uniform(250, 1100)
                else:
                    cat, kwh = "RESIDENCIAL", r.uniform(110, 300)
                clat, clon = mover(lat, lon, r.uniform(-120, 120), r.uniform(-120, 120))
                sens = r.random() < 0.01
                c = ClienteM(
                    codigo_unico=f"{1000000000 + n_cli * 7919 % 899999999}", nombre=_nombre(r), cedula=_cedula(r),
                    telefono=_telefono(r), categoria=cat, trafo=t.codigo_sig, lat=clat, lon=clon,
                    direccion=f"{calle} #{r.randint(100, 2500)}", sector=sector, ciudad=z.ciudad,
                    kwh_mes=round(kwh, 1), sensible=sens,
                    tipo_sensible=r.choice(["ELECTRODEPENDIENTE", "SALUD", "BOMBEO_AGUA"]) if sens else None)
                clientes.append(c)
                t.clientes.append(c.codigo_unico)
            if r.random() < 0.5:  # luminarias del alumbrado público conectadas al transformador
                n_cli += 1
                c = ClienteM(f"AP{n_cli:08d}", "Alumbrado público", "", "", "ALUMBRADO", t.codigo_sig, lat, lon,
                             f"{calle}", sector, z.ciudad, round(r.uniform(150, 450), 1))
                clientes.append(c)
                t.clientes.append(c.codigo_unico)
            trafos.append(t)

    cuadrillas = [
        CuadrillaM("C01", "Cuadrilla de emergencia Milagro 1", "MIL-U", "GSB-1101", "DISTRIBUCION"),
        CuadrillaM("C02", "Cuadrilla de mantenimiento Milagro 2", "MIL-U", "GSB-1102", "DISTRIBUCION"),
        CuadrillaM("C03", "Cuadrilla Naranjito", "NAR", "GSB-1103", "DISTRIBUCION"),
        CuadrillaM("C04", "Cuadrilla Yaguachi", "YAG", "GSB-1104", "DISTRIBUCION"),
        CuadrillaM("CC1", "Cuadrilla comercial Milagro", "MIL-U", "GSB-1105", "COMERCIAL"),
    ]
    personas: list[PersonaM] = []
    for c in cuadrillas:
        for j, cargo in enumerate(["Jefe de guardia", "Liniero 1 (conductor)", "Liniero 2"]):
            usuario = f"{c.codigo.lower()}.{['jefe', 'liniero1', 'liniero2'][j]}"
            personas.append(PersonaM(_cedula(r), _nombre(r), cargo, "COMERCIAL" if c.tipo == "COMERCIAL"
                                     else "DISTRIBUCION", c.codigo, c.zona, usuario, _telefono(r)))
    for cargo, area, usuario in [("Operador de Centro de Control", "CONTROL", "operador1"),
                                 ("Operador de Centro de Control", "CONTROL", "operador2"),
                                 ("Técnico de termografía", "TERMOGRAFIA", "taller1"),
                                 ("Técnico de seguridad industrial", "SEGURIDAD", "seguridad1"),
                                 ("Bodeguero", "BODEGA", "bodega1"), ("Bodeguero", "BODEGA", "bodega2"),
                                 ("Jefe de zona Milagro", "DISTRIBUCION", "jefe.milagro"),
                                 ("Jefe de zona Naranjito", "DISTRIBUCION", "jefe.naranjito")]:
        personas.append(PersonaM(_cedula(r), _nombre(r), cargo, area, None, "MIL-U", usuario, _telefono(r)))
    return Mundo(zonas, ses, alims, postes, trafos, clientes, cuadrillas, personas)


# ---------------- Series temporales simuladas ----------------
def tipo_dia(d: date) -> str:
    return "FIN_SEMANA" if d.weekday() >= 5 else "LABORABLE"


def horas_locales(desde: datetime, hasta: datetime):
    t = desde.astimezone(TZ).replace(minute=0, second=0, microsecond=0)
    fin = hasta.astimezone(TZ)
    while t < fin:
        yield t
        t += timedelta(hours=1)


@lru_cache(maxsize=512)
def normalizador_mes(categoria: str, anio: int, mes: int) -> float:
    """Suma de la curva típica sobre todas las horas del mes (denominador de la fórmula del paso 1)."""
    d = date(anio, mes, 1)
    total = 0.0
    while d.month == mes:
        total += sum(curva(categoria, temporada(mes), tipo_dia(d)))
        d += timedelta(days=1)
    return total


def factor_dia(fecha: date) -> float:
    return 1 + 0.08 * math.sin(semilla("dia", fecha.isoformat()) % 628 / 100)


def temperatura(estacion: str, t_local: datetime) -> float:
    temp = temporada(t_local.month)
    media, amp = (27.5, 4.5) if temp == "LLUVIOSA" else (25.0, 4.0)
    ruido = (semilla(estacion, t_local.date().isoformat()) % 200) / 100 - 1
    return round(media + ruido + amp * math.cos(2 * math.pi * (t_local.hour - 14) / 24), 2)


def energia_real_por_categoria(t: TrafoM, m: Mundo, mes: int) -> dict[str, float]:
    est = 1.08 if temporada(mes) == "LLUVIOSA" else 1.0
    e: dict[str, float] = {c: 0.0 for c in CATEGORIAS}
    for cod in t.clientes:
        c = m.cliente_por_codigo[cod]
        e[c.categoria] += c.kwh_mes * est
    return {k: v * (1 + t.hurto) for k, v in e.items()}


def potencia_real_trafo(t: TrafoM, m: Mundo, t_local: datetime) -> float:
    e = energia_real_por_categoria(t, m, t_local.month)
    p = 0.0
    for cat, energia in e.items():
        if energia:
            cv = curva(cat, temporada(t_local.month), tipo_dia(t_local.date()))
            p += energia * cv[t_local.hour] / normalizador_mes(cat, t_local.year, t_local.month)
    return p * factor_dia(t_local.date())
