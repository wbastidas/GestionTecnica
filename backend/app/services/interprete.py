"""Interpretación de mensajes de incidentes (formulario de guardias y WhatsApp).

1. Reglas para la plantilla con campos en negrita (*CAMPO:* valor).
2. Si el mensaje es libre, un clasificador de texto en español (palabras clave ponderadas) extrae tipo,
   dirección, teléfono y código único. Se puede reemplazar por un modelo entrenado con la misma interfaz."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field

CAMPOS_PLANTILLA = {
    "NOMBRES": "nombre", "NOMBRE": "nombre", "REFERENCIA": "referencia", "DIRECCION": "direccion",
    "CIUDAD": "ciudad", "CELULAR": "telefono", "TELEFONO": "telefono", "CEL": "telefono",
    "CODIGO UNICO": "codigo_unico", "CODIGO": "codigo_unico", "DESCRIPCION": "descripcion",
    "REPORTADO POR": "reportado_por", "REPORTA": "reportado_por", "SECTOR": "sector",
}
NULOS = {"ninguno", "ninguna", "no", "n/a", "na", "sin codigo", "no tiene", "-", "s/n", "no aplica"}

TIPOS = {
    # tipo: (prioridad base 1 crítica … 4 baja, palabras clave con peso)
    "CABLE_CAIDO": (1, {"cable caido": 5, "cable en el suelo": 5, "cables caidos": 5, "cable reventado": 4,
                        "cable roto": 3, "linea caida": 4, "cable colgando": 3, "cable bajo": 2}),
    "POSTE_CAIDO": (1, {"poste caido": 5, "poste chocado": 4, "poste inclinado": 3, "poste partido": 4,
                        "poste roto": 4, "se cayo el poste": 5}),
    "CHISPORROTEO_INCENDIO": (1, {"incendio": 5, "fuego": 4, "chisporroteo": 5, "chispa": 4, "chispea": 4,
                                  "llamas": 5, "humo": 3, "cortocircuito": 3, "corto circuito": 3, "quemando": 3}),
    "TRANSFORMADOR_DANADO": (2, {"transformador": 3, "trafo": 3, "exploto": 4, "explosion": 4, "estallo": 4,
                                 "transformador danado": 5, "transformador quemado": 5, "bote aceite": 3}),
    "SIN_ENERGIA_SECTORIAL": (2, {}),
    "SIN_ENERGIA_INDIVIDUAL": (3, {"sin energia": 4, "sin luz": 4, "no hay luz": 4, "no hay energia": 4,
                                   "se fue la luz": 4, "apagon": 4, "sin servicio": 3, "corte de luz": 3,
                                   "no tenemos luz": 4, "sin fluido": 3, "se fue la energia": 4}),
    "BAJO_VOLTAJE": (3, {"bajo voltaje": 5, "baja tension": 5, "voltaje bajo": 5, "luz baja": 4, "luz debil": 4,
                         "variacion de voltaje": 4, "focos bajos": 3, "parpadea": 2, "fluctuacion": 3,
                         "sube y baja": 3, "alto voltaje": 4}),
    "ALUMBRADO_PUBLICO": (4, {"alumbrado": 4, "lampara": 3, "luminaria": 4, "foco del poste": 4,
                              "calle oscura": 3, "reflector": 3, "foco publico": 4}),
    "CONEXION_ILEGAL": (4, {"conexion ilegal": 5, "robo de energia": 5, "colgado": 3, "colgados": 3,
                            "enganchado": 3, "guindado": 3, "hurto de energia": 5, "conexion clandestina": 5}),
}
SECTORIAL = ["sector", "todo el barrio", "toda la calle", "varias casas", "cuadra", "ciudadela", "cdla",
             "toda la cooperativa", "todo el recinto", "manzana", "vecinos", "todo el", "toda la"]
CIUDADES = ["milagro", "naranjito", "yaguachi", "marcelino mariduena", "simon bolivar", "el triunfo",
            "bucay", "roberto astudillo", "mariscal sucre", "virgen de fatima", "chobo"]


def normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", t).strip()


@dataclass
class Interpretacion:
    metodo: str
    es_reporte: bool
    tipo: str = "OTRO"
    prioridad: int = 4
    motivos_prioridad: list[str] = field(default_factory=list)
    nombre: str | None = None
    referencia: str | None = None
    direccion: str | None = None
    ciudad: str | None = None
    telefono: str | None = None
    codigo_unico: str | None = None
    descripcion: str | None = None
    reportado_por: str | None = None
    vulnerable: bool = False
    confianza_tipo: float = 0.0

    def dict(self):
        return asdict(self)


RE_CAMPO = re.compile(r"^\s*\*?\s*([A-Za-zÁÉÍÓÚÑáéíóúñ ]{3,20}?)\s*:\s*\*?\s*(.*)$")
RE_TELEFONO = re.compile(r"(?<!\d)(0?9\d{8})(?!\d)")
RE_CODIGO = re.compile(r"c(?:o|ó)d(?:igo)?\.?\s*(?:u|ú)nico\s*[:#]?\s*(\d{6,13})|(?:cuenta|contrato|cuc)\s*[:#]?\s*(\d{6,13})",
                       re.IGNORECASE)
RE_DIRECCION = re.compile(r"((?:calle|av\.?|avenida|cdla\.?|ciudadela|barrio|sector|coop\.?|cooperativa|recinto|"
                          r"urbanizacion|urb\.?|mz\.?|manzana)\s+[^.,;\n]{3,80})", re.IGNORECASE)


def _plantilla(texto: str) -> dict[str, str]:
    campos: dict[str, str] = {}
    for linea in texto.splitlines():
        m = RE_CAMPO.match(linea)
        if not m:
            continue
        clave = normalizar(m.group(1)).upper()
        destino = CAMPOS_PLANTILLA.get(clave)
        valor = m.group(2).strip().strip("*").strip()
        if destino and valor:
            campos[destino] = valor
    return campos


def clasificar(texto: str) -> tuple[str, float]:
    t = normalizar(texto)
    puntajes = {}
    for tipo, (_, palabras) in TIPOS.items():
        s = sum(peso for p, peso in palabras.items() if p in t)
        if s:
            puntajes[tipo] = s
    if not puntajes:
        return "OTRO", 0.0
    tipo = max(puntajes, key=lambda k: (puntajes[k], -TIPOS[k][0]))
    if tipo == "SIN_ENERGIA_INDIVIDUAL" and any(s in t for s in SECTORIAL):
        tipo = "SIN_ENERGIA_SECTORIAL"
    total = sum(puntajes.values())
    return tipo, round(puntajes.get(tipo, puntajes.get("SIN_ENERGIA_INDIVIDUAL", 0)) / total, 2)


def prioridad(tipo: str, texto: str, palabras_riesgo: list[str], palabras_vuln: list[str]) -> tuple[int, list[str], bool]:
    t = normalizar(texto)
    p = TIPOS.get(tipo, (4, {}))[0]
    motivos = [f"Tipo {tipo.replace('_', ' ').lower()} (prioridad base {p})"]
    riesgo = [w for w in palabras_riesgo if normalizar(w) in t]
    if riesgo:
        p = 1
        motivos.append("Palabras de riesgo: " + ", ".join(riesgo))
    vuln = [w for w in palabras_vuln if normalizar(w) in t]
    if vuln:
        p = max(1, p - 1)
        motivos.append("Persona vulnerable: " + ", ".join(vuln))
    return p, motivos, bool(vuln)


def interpretar(texto: str, palabras_riesgo: list[str], palabras_vuln: list[str]) -> Interpretacion:
    campos = _plantilla(texto)
    if len(campos) >= 3:
        it = Interpretacion(metodo="PLANTILLA", es_reporte=True, **{k: v for k, v in campos.items()
                                                                     if k in Interpretacion.__dataclass_fields__})
        base = campos.get("descripcion") or texto
    else:
        it = Interpretacion(metodo="CLASIFICADOR", es_reporte=False, descripcion=texto.strip()[:2000])
        base = texto
        m = RE_DIRECCION.search(texto)
        if m:
            it.direccion = m.group(1).strip()
        tn = normalizar(texto)
        for c in CIUDADES:
            if c in tn:
                it.ciudad = c.title()
                break
    if not it.telefono:
        m = RE_TELEFONO.search(texto)
        if m:
            it.telefono = m.group(1) if m.group(1).startswith("0") else "0" + m.group(1)
    else:
        it.telefono = re.sub(r"\D", "", it.telefono)[:10] or None
    if it.codigo_unico and normalizar(it.codigo_unico) in NULOS:
        it.codigo_unico = None
    if it.codigo_unico:
        it.codigo_unico = re.sub(r"\D", "", it.codigo_unico) or None
    if not it.codigo_unico:
        m = RE_CODIGO.search(texto)
        if m:
            it.codigo_unico = m.group(1) or m.group(2)
    it.tipo, it.confianza_tipo = clasificar(base + " " + (it.referencia or ""))
    if it.metodo == "CLASIFICADOR":
        it.es_reporte = it.tipo != "OTRO"
    it.prioridad, it.motivos_prioridad, it.vulnerable = prioridad(it.tipo, texto, palabras_riesgo, palabras_vuln)
    return it
