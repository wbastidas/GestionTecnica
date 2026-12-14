"""Procedimientos de contratación pública de Ecuador: etapas de las fases preparatoria y precontractual hasta la
adjudicación, con los documentos mínimos de cada una.

Base normativa: LOSNCP reformada (4.º Suplemento RO 140, 7-X-2025) y su Reglamento General (D.E. 193, con las
reformas hasta el D.E. 461, RO 337, 30-VII-2026). El objetivo es controlar el estado y el avance documental, no
reemplazar el criterio del área jurídica. Las plantillas se copian al proceso cuando se crea, así que un cambio
posterior en este catálogo no altera los procesos en curso.

Procedimientos eliminados por la reforma (no se ofrecen): menor cuantía, cotización, lista corta y contratación
directa de consultoría.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# Umbrales fijos del régimen vigente (USD, presupuesto referencial sin impuestos)
UMBRAL_INFIMA = 10_000          # LOSNCP 50; RG 269-273: tope anual por objeto
UMBRAL_COMISION = 100_000       # RG 88: comisión técnica desde este monto
UMBRAL_DIRECTORES = 500_000     # RG 88: directores financiero y jurídico con voz; RG 93: 3 años de existencia legal

TIPOS_OBJETO = {"BIEN": "Bien", "SERVICIO": "Servicio", "OBRA": "Obra", "CONSULTORIA": "Consultoría"}
BS = frozenset({"BIEN", "SERVICIO"})

CATEGORIAS_ESPECIAL = {  # LOSNCP 38
    1: "Medicamentos y bienes estratégicos de salud",
    2: "Defensa y seguridad",
    3: "Comunicación social",
    4: "Asesoría y patrocinio jurídico",
    5: "Repuestos y accesorios no catalogados",
    6: "Contratación interadministrativa",
    7: "Sistema financiero y de seguros, y subsidiarias en sectores estratégicos",
    8: "Banco Central",
    9: "Promoción turística",
}


@dataclass(frozen=True)
class Doc:
    codigo: str
    nombre: str
    base: str
    obligatorio: bool = True
    # Condición para que el documento forme parte del proceso:
    #   bs (bienes o servicios), obra, consultoria, comision (>= 100 000), sin_comision (< 100 000)
    condicion: str | None = None


@dataclass(frozen=True)
class Etapa:
    codigo: str
    nombre: str
    fase: str  # PREPARATORIA o PRECONTRACTUAL
    base: str
    docs: tuple[Doc, ...]


@dataclass(frozen=True)
class Procedimiento:
    codigo: str
    nombre: str
    base: str
    objetos: frozenset[str]
    etapas: tuple[Etapa, ...]
    monto_max: float | None = None     # error si se supera
    monto_min: float | None = None     # alerta si no se supera (debería ser ínfima cuantía o catálogo)
    requiere_categoria: bool = False
    exige_presupuesto: bool = True
    nota: str = ""
    cancelable_hasta: str | None = "PRE_OFERTAS"  # etapa que no debe haberse completado para cancelar


# ---------------------------------------------------------------------------------------------------------------
# Documentos reutilizables
# ---------------------------------------------------------------------------------------------------------------
INFORME_NECESIDAD = Doc("INFORME_NECESIDAD", "Informe de necesidad con análisis preliminar de mejor valor por dinero",
                        "RG 65")
CERT_PAC = Doc("CERT_PAC", "Certificación de constar en el PAC", "LOSNCP 22; RG 64 y 66")
CERT_NO_CATALOGO = Doc("CERT_NO_CATALOGO", "Certificado de no existencia en el catálogo electrónico",
                       "LOSNCP 46; RG 66", condicion="bs")
AUT_FUERA_CATALOGO = Doc("AUT_FUERA_CATALOGO", "Autorización del SERCOP para compra fuera de catálogo (si aplica)",
                         "LOSNCP 46; RG 174", obligatorio=False, condicion="bs")
CONSULTA_MERCADO = Doc("CONSULTA_MERCADO", "Resultados de consultas preliminares al mercado (si se realizaron)",
                       "RG 62.1", obligatorio=False)
ET_TDR = Doc("ET_TDR", "Especificaciones técnicas o términos de referencia (sin marcas, con CPC)", "LOSNCP 23; RG 73")
ESTUDIO_MERCADO = Doc("ESTUDIO_MERCADO", "Estudio de mercado (contrataciones de los últimos 2 años, precios, "
                      "desglose por ítem)", "RG 73", condicion="bs")
PROFORMAS = Doc("PROFORMAS", "Proformas con fecha, plazo y vigencia (procurar al menos 3)", "RG 73", condicion="bs")
ESTUDIOS_OBRA = Doc("ESTUDIOS_OBRA", "Estudios completos, definitivos, actualizados y aprobados", "LOSNCP 23",
                    condicion="obra")
APU = Doc("APU", "Presupuesto referencial con análisis de precios unitarios", "RG 73", condicion="obra")
ESTUDIO_COSTOS = Doc("ESTUDIO_COSTOS", "Estudio de costos de la consultoría", "RG 164", condicion="consultoria")
CERT_PRESUPUESTARIA = Doc("CERT_PRESUPUESTARIA", "Certificación presupuestaria con partidas", "LOSNCP 24; RG 79")
PLIEGO = Doc("PLIEGO", "Pliego elaborado con el modelo obligatorio del SERCOP", "LOSNCP 26 y 28; RG 80-84")
RESOLUCION_INICIO = Doc("RESOLUCION_INICIO", "Resolución de inicio (aprueba pliego y cronograma)", "RG 82 y 88")
COMISION = Doc("COMISION_TECNICA", "Conformación de la comisión técnica", "RG 88", condicion="comision")
SERVIDOR = Doc("SERVIDOR_RESPONSABLE", "Designación del servidor responsable del proceso", "RG 88",
               condicion="sin_comision")
PUBLICACION = Doc("PUBLICACION", "Publicación y convocatoria en el Portal de Compras Públicas", "RG 21 y 22")
ACTA_PREGUNTAS = Doc("ACTA_PREGUNTAS", "Acta de preguntas, respuestas y aclaraciones", "LOSNCP 28; RG 90-92")
ACTA_APERTURA = Doc("ACTA_APERTURA", "Acta de apertura de ofertas", "RG 95-98")
ACTA_CONVALIDACION = Doc("ACTA_CONVALIDACION", "Solicitud y acta de convalidación de errores (si hubo)",
                         "RG 100-103", obligatorio=False)
INFORME_CALIFICACION = Doc("INFORME_CALIFICACION", "Acta o informe de verificación y calificación de ofertas",
                           "RG 104-109")
INFORME_RECOMENDACION = Doc("INFORME_RECOMENDACION", "Informe de recomendación (adjudicar, desierto o cancelar) "
                            "con orden de prelación", "LOSNCP 30; RG 88 y 112")
RESOLUCION_ADJUDICACION = Doc("RESOLUCION_ADJUDICACION", "Resolución motivada de adjudicación", "LOSNCP 30; RG 111-112")


def _etapas_preparatorias(*extra_pliego: Doc, estudios: tuple[Doc, ...] | None = None) -> tuple[Etapa, ...]:
    return (
        Etapa("PREP_NECESIDAD", "Necesidad y planificación", "PREPARATORIA", "LOSNCP 22; RG 61-66",
              (INFORME_NECESIDAD, CERT_PAC, CERT_NO_CATALOGO, AUT_FUERA_CATALOGO, CONSULTA_MERCADO)),
        Etapa("PREP_ESTUDIOS", "Estudios y presupuesto referencial", "PREPARATORIA", "LOSNCP 23; RG 73",
              estudios or (ET_TDR, ESTUDIO_MERCADO, PROFORMAS, ESTUDIOS_OBRA, APU, ESTUDIO_COSTOS)),
        Etapa("PREP_PRESUPUESTO", "Certificación presupuestaria", "PREPARATORIA", "LOSNCP 24; RG 79",
              (CERT_PRESUPUESTARIA,)),
        Etapa("PREP_PLIEGO", "Pliego y resolución de inicio", "PREPARATORIA", "LOSNCP 26 y 28; RG 80-88",
              (PLIEGO, *extra_pliego, RESOLUCION_INICIO, COMISION, SERVIDOR)),
    )


CONVOCATORIA = Etapa("PRE_CONVOCATORIA", "Publicación y convocatoria", "PRECONTRACTUAL", "RG 21 y 22", (PUBLICACION,))
PREGUNTAS = Etapa("PRE_PREGUNTAS", "Preguntas, respuestas y aclaraciones", "PRECONTRACTUAL", "LOSNCP 28; RG 90-92",
                  (ACTA_PREGUNTAS,))
OFERTAS = Etapa("PRE_OFERTAS", "Presentación y apertura de ofertas", "PRECONTRACTUAL", "RG 95-99", (ACTA_APERTURA,))
CONVALIDACION = Etapa("PRE_CONVALIDACION", "Convalidación de errores", "PRECONTRACTUAL", "RG 100-103",
                      (ACTA_CONVALIDACION,))
CALIFICACION = Etapa("PRE_CALIFICACION", "Verificación y calificación", "PRECONTRACTUAL", "RG 104-109",
                     (INFORME_CALIFICACION,))
ADJUDICACION = Etapa("PRE_ADJUDICACION", "Recomendación y adjudicación", "PRECONTRACTUAL", "LOSNCP 30-32; RG 111-114",
                     (INFORME_RECOMENDACION, RESOLUCION_ADJUDICACION))


def _precontractual(*intermedias: Etapa) -> tuple[Etapa, ...]:
    return (CONVOCATORIA, PREGUNTAS, OFERTAS, CONVALIDACION, CALIFICACION, *intermedias, ADJUDICACION)


PROCEDIMIENTOS: dict[str, Procedimiento] = {}


def _registrar(p: Procedimiento) -> None:
    PROCEDIMIENTOS[p.codigo] = p


_registrar(Procedimiento(
    "CATALOGO", "Catálogo electrónico", "LOSNCP 43-46", BS,
    (
        Etapa("PREP_NECESIDAD", "Necesidad y planificación", "PREPARATORIA", "LOSNCP 22 y 46",
              (INFORME_NECESIDAD, CERT_PAC)),
        Etapa("PREP_PRESUPUESTO", "Certificación presupuestaria", "PREPARATORIA", "LOSNCP 24", (CERT_PRESUPUESTARIA,)),
        Etapa("CAT_ORDEN", "Orden de compra en el catálogo", "PRECONTRACTUAL", "LOSNCP 43-46",
              (Doc("ORDEN_COMPRA", "Orden de compra generada en el catálogo electrónico", "LOSNCP 43-46"),)),
    ),
    exige_presupuesto=False, cancelable_hasta=None,
    nota="Consulta obligatoria antes de cualquier otro procedimiento para bienes y servicios (LOSNCP 46). "
         "No requiere presupuesto referencial.",
))

_registrar(Procedimiento(
    "INFIMA", "Ínfima cuantía", "LOSNCP 50; RG 269-273", frozenset(TIPOS_OBJETO),
    (
        Etapa("INF_REQUERIMIENTO", "Requerimiento y autorización", "PREPARATORIA", "RG 269",
              (Doc("JUSTIFICACION", "Justificación del requerimiento", "RG 269"), ET_TDR,
               Doc("AUTORIZACION", "Autorización de la máxima autoridad o su delegado", "RG 269"))),
        Etapa("INF_AVISO", "Aviso público y proformas", "PRECONTRACTUAL", "RG 269",
              (Doc("AVISO_PUBLICO", "Aviso público con el proyecto de orden de compra (modelo obligatorio)", "RG 269"),
               Doc("RAZON_PROFORMAS", "Razón de las proformas recibidas (procurar 3)", "RG 269"))),
        Etapa("INF_SELECCION", "Selección y orden de compra", "PRECONTRACTUAL", "RG 269",
              (Doc("INFORME_SELECCION", "Selección por mejor valor por dinero y verificación de inhabilidades",
                   "RG 269; LOSNCP 75-76"),
               Doc("CERT_PRESUPUESTARIA", "Certificación presupuestaria (al seleccionar al proveedor)", "RG 269"),
               Doc("ORDEN_COMPRA", "Orden de compra", "RG 269"),
               Doc("REPORTE_PORTAL", "Reporte en el Portal (5 días término)", "RG 269"))),
    ),
    monto_max=UMBRAL_INFIMA, cancelable_hasta=None,
    nota="Tope de USD 10 000 en el año por objeto, sumando contrataciones separadas (RG 270 y 273). Sin pliego ni PAC.",
))

_registrar(Procedimiento(
    "SUBASTA", "Subasta inversa electrónica", "LOSNCP 47; RG 257-263", BS,
    _etapas_preparatorias() + _precontractual(
        Etapa("PRE_PUJA", "Puja o negociación", "PRECONTRACTUAL", "RG 258-263",
              (Doc("ACTA_PUJA", "Reporte de la puja o acta de negociación (rebaja mínima del 5 %)", "RG 258-263"),))),
    monto_min=UMBRAL_INFIMA,
    nota="Solo bienes y servicios normalizados; prohibida para obras (RG 257-258). No se piden requisitos del sujeto.",
))

_registrar(Procedimiento(
    "LICITACION", "Licitación", "LOSNCP 48", frozenset({"BIEN", "SERVICIO", "OBRA"}),
    _etapas_preparatorias() + _precontractual(), monto_min=UMBRAL_INFIMA,
    nota="Cuando la subasta inversa no es idónea. En obras hasta USD 100 000 aplica el margen de licitación "
         "preferente (RG 268).",
))

_registrar(Procedimiento(
    "CONSULTORIA", "Concurso público de consultoría", "LOSNCP 42; RG 164-171", frozenset({"CONSULTORIA"}),
    _etapas_preparatorias(estudios=(ET_TDR, ESTUDIO_COSTOS)) + _precontractual(
        Etapa("PRE_NEGOCIACION", "Negociación", "PRECONTRACTUAL", "RG 171",
              (Doc("ACTA_NEGOCIACION", "Acta de negociación con el oferente en orden de prelación", "RG 171"),))),
    monto_min=UMBRAL_INFIMA,
    nota="Ofertas en sobre técnico y sobre económico; el costo pesa como máximo 20 % (RG 168 y 171).",
))

_registrar(Procedimiento(
    "FERIA_INCLUSIVA", "Feria inclusiva", "LOSNCP 51; RG 274-281", BS,
    _etapas_preparatorias() + _precontractual(), monto_min=UMBRAL_INFIMA,
    nota="Bienes y servicios no catalogados, de producción nacional y origen local; no aplica a obras (RG 274).",
))

_registrar(Procedimiento(
    "PRECIO_FIJO", "Contrato integral por precio fijo", "LOSNCP 54-56", frozenset({"OBRA"}),
    _etapas_preparatorias(Doc("RESOLUCION_RAZONADA", "Resolución razonada de la máxima autoridad para precio fijo",
                              "LOSNCP 54")) + _precontractual(),
    monto_min=UMBRAL_INFIMA,
    nota="Obras sobre 0,000007 × PIE con estudios completos; sin complementarios ni reajuste (LOSNCP 54).",
))

_registrar(Procedimiento(
    "REGIMEN_ESPECIAL", "Régimen especial", "LOSNCP 38", frozenset(TIPOS_OBJETO),
    _etapas_preparatorias() + _precontractual(
        Etapa("PRE_NEGOCIACION", "Negociación (si aplica)", "PRECONTRACTUAL", "LOSNCP 38",
              (Doc("ACTA_NEGOCIACION", "Acta de negociación (si aplica)", "LOSNCP 38", obligatorio=False),))),
    requiere_categoria=True,
    nota="Nueve categorías (LOSNCP 38). Todo se publica en el Portal. En interadministrativos la subcontratación "
         "no supera el 30 %.",
))

_registrar(Procedimiento(
    "EMERGENCIA", "Contratación en situación de emergencia", "LOSNCP 58-60; RG 303-309", frozenset(TIPOS_OBJETO),
    (
        Etapa("EME_DECLARATORIA", "Declaratoria de emergencia", "PREPARATORIA", "LOSNCP 58; RG 303-309",
              (Doc("RESOLUCION_EMERGENCIA", "Resolución motivada de la máxima autoridad (indelegable)", "LOSNCP 58"),
               Doc("PUBLICACION_DECLARATORIA", "Publicación de la declaratoria (3 días término)", "RG 303-309"))),
        Etapa("EME_PROFORMAS", "Necesidad y proformas", "PRECONTRACTUAL", "RG 303-309",
              (Doc("PUBLICACION_NECESIDAD", "Publicación de la necesidad en la herramienta del SERCOP", "RG 303-309"),
               Doc("PROFORMAS", "Proformas recibidas", "RG 303-309"))),
        Etapa("EME_SELECCION", "Selección y contratación", "PRECONTRACTUAL", "RG 303-309",
              (Doc("INFORME_SELECCION", "Selección del proveedor (actividad relacionada con el objeto)", "RG 303-309"),
               Doc("CERT_PRESUPUESTARIA", "Certificación presupuestaria (después de seleccionar, antes de contratar)",
                   "RG 303-309"),
               Doc("CONTRATO_EMERGENCIA", "Contrato, orden de compra o factura", "RG 303-309"),
               Doc("PUBLICACION_CONTRATO", "Publicación del contrato (3 días término)", "RG 303-309"))),
    ),
    cancelable_hasta=None,
    nota="Plazo máximo de 60 días; la declaratoria es previa a cualquier contratación. El informe final se publica "
         "al cerrar la emergencia (RG 309).",
))


# ---------------------------------------------------------------------------------------------------------------
def aplica(doc: Doc, tipo_objeto: str, presupuesto: float) -> bool:
    c = doc.condicion
    if c is None:
        return True
    if c == "bs":
        return tipo_objeto in BS
    if c == "obra":
        return tipo_objeto == "OBRA"
    if c == "consultoria":
        return tipo_objeto == "CONSULTORIA"
    if c == "comision":
        return presupuesto >= UMBRAL_COMISION
    if c == "sin_comision":
        return presupuesto < UMBRAL_COMISION
    return True


@dataclass
class Plantilla:
    etapas: list[dict] = field(default_factory=list)
    documentos: list[dict] = field(default_factory=list)


def plantilla(procedimiento: str, tipo_objeto: str, presupuesto: float) -> Plantilla:
    """Etapas y documentos que corresponden a un proceso concreto."""
    p = PROCEDIMIENTOS[procedimiento]
    res = Plantilla()
    orden_doc = 0
    for i, e in enumerate(p.etapas, start=1):
        res.etapas.append({"orden": i, "codigo": e.codigo, "nombre": e.nombre, "fase": e.fase, "base_legal": e.base})
        for d in e.docs:
            if not aplica(d, tipo_objeto, presupuesto):
                continue
            orden_doc += 1
            res.documentos.append({"etapa_codigo": e.codigo, "orden": orden_doc, "codigo": d.codigo, "nombre": d.nombre,
                                   "base_legal": d.base, "obligatorio": d.obligatorio})
    return res


def como_dict() -> list[dict]:
    """Catálogo para la pantalla (procedimientos, objetos admitidos, etapas y documentos)."""
    return [{
        "codigo": p.codigo, "nombre": p.nombre, "base_legal": p.base, "objetos": sorted(p.objetos),
        "monto_max": p.monto_max, "monto_min": p.monto_min, "requiere_categoria": p.requiere_categoria,
        "exige_presupuesto": p.exige_presupuesto, "nota": p.nota,
        "etapas": [{"codigo": e.codigo, "nombre": e.nombre, "fase": e.fase, "base_legal": e.base,
                    "documentos": [{"codigo": d.codigo, "nombre": d.nombre, "base_legal": d.base,
                                    "obligatorio": d.obligatorio, "condicion": d.condicion} for d in e.docs]}
                   for e in p.etapas],
    } for p in PROCEDIMIENTOS.values()]


def sugerir(tipo_objeto: str, presupuesto: float | None, en_catalogo: bool = False) -> list[str]:
    """Procedimientos que corresponden por objeto y monto (orientativo)."""
    if en_catalogo and tipo_objeto in BS:
        return ["CATALOGO"]
    if presupuesto is not None and presupuesto <= UMBRAL_INFIMA:
        return ["INFIMA"]
    if tipo_objeto == "CONSULTORIA":
        return ["CONSULTORIA"]
    if tipo_objeto == "OBRA":
        return ["LICITACION", "PRECIO_FIJO"]
    return ["SUBASTA", "LICITACION", "FERIA_INCLUSIVA"]
