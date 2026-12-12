"""Parámetros configurables (los cambios requieren doble aprobación)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.models import Parametro

# clave: (valor, descripción, módulo)
PARAMETROS_POR_DEFECTO: dict[str, tuple[Any, str, str]] = {
    # Módulo 1B
    "sig.distancia_umbral_m": (30, "Distancia para alarma de ubicación desplazada (m)", "SIG"),
    "sig.plazo_alarma_horas": ({"ALTA": 48, "MEDIA": 120, "BAJA": 240}, "Plazo de atención por severidad (h)", "SIG"),
    "sig.escalamiento_horas": (24, "Horas tras el vencimiento para escalar al siguiente nivel", "SIG"),
    "sig.ventana_ot_horas": (72, "Ventana para buscar una OT/evento que explique un cambio del SIG (h)", "SIG"),
    "sig.limite_demanda_min": (30, "Minutos mínimos entre consultas bajo demanda al SIG", "SIG"),
    "sig.hora_programada": ("02:00", "Hora de la verificación programada", "SIG"),
    # Módulo 2
    "carga.bandas": ({"subutilizado": 0.30, "alto": 0.80, "sobrecarga": 1.00}, "Bandas de factor de utilización", "CARGA"),
    "carga.perdidas_tecnicas_pct": (7.0, "Pérdidas técnicas estimadas del alimentador (%)", "CARGA"),
    "carga.k_alto_umbral": (1.15, "k(h) medio a partir del cual se sospecha hurto concentrado", "CARGA"),
    "carga.reclamos_bajo_voltaje": (2, "Reclamos de bajo voltaje en 90 días para pedir medición", "CARGA"),
    "carga.termico": ({
        "elevacion_aceite_nominal_c": 55.0, "gradiente_punto_caliente_c": 25.0, "relacion_perdidas_r": 4.5,
        "exponente_n": 0.8, "exponente_m": 0.8, "tau_aceite_h": 3.0, "vida_normal_h": 180000.0,
        "punto_caliente_referencia_c": 110.0},
        "Parámetros térmicos IEEE C57.91 (ONAN, 65 °C de elevación)", "CARGA"),
    "carga.temporada_lluviosa_meses": ([12, 1, 2, 3, 4, 5], "Meses de temporada lluviosa en la Costa", "CARGA"),
    "carga.estacion_temperatura": ("MILAGRO", "Estación de temperatura (INAMHI o propia)", "CARGA"),
    # Módulo 3
    "riesgo.pesos": ({
        "edad": 0.15, "envejecimiento_termico": 0.20, "sobrecarga_reciente": 0.15, "historial_fallas": 0.15,
        "termografia": 0.10, "reclamos": 0.10, "aceite": 0.15,
        "clientes_afectados": 0.45, "clientes_sensibles": 0.35, "potencia": 0.20},
        "Pesos de los factores de riesgo", "RIESGO"),
    "riesgo.vida_util_anios": (30, "Vida útil de referencia del transformador (años)", "RIESGO"),
    "riesgo.bandas": ({"MEDIO": 5, "ALTO": 10, "CRITICO": 16}, "Umbrales de riesgo (P×C, 1-25)", "RIESGO"),
    # Módulo 4
    "reporte.area_concesion": ([[-1.95, -79.85], [-1.95, -79.15], [-2.45, -79.15], [-2.45, -79.85]],
                               "Polígono (lat, lon) del área de concesión de la UN", "REPORTE"),
    "reporte.fotos_minimas": ({"INSTALACION": ["PLACA", "ESTRUCTURA_ANTES", "ESTRUCTURA_DESPUES", "PUESTA_TIERRA"],
                               "RETIRO": ["PLACA", "ESTRUCTURA_ANTES", "ESTRUCTURA_DESPUES"],
                               "INGRESO_BODEGA": ["PLACA"], "INGRESO_TALLER": ["PLACA"]},
                              "Fotos obligatorias por tipo de evento", "TRAFO"),
    # Módulo 5
    "he.jornada": ({"inicio": "08:00", "fin": "16:30"}, "Jornada ordinaria (hora local)", "HE"),
    "he.porcentaje_minimo": (70, "Porcentaje mínimo de horas respaldadas", "HE"),
    "he.umbral_director_horas": (3, "Horas por solicitud sobre las que aprueba el director", "HE"),
    "he.max_dia": (4, "Máximo de horas suplementarias por día (Código del Trabajo art. 55)", "HE"),
    "he.max_semana": (12, "Máximo de horas suplementarias por semana (Código del Trabajo art. 55)", "HE"),
    "he.radio_parada_m": (250, "Radio para considerar que una parada GPS coincide con una OT (m)", "HE"),
    "he.radio_base_m": (150, "Radio de la base para marcar vehículo detenido en base (m)", "HE"),
    "he.parada_min": (5, "Minutos detenido para considerar parada GPS", "HE"),
    "he.distancia_incoherente_km": (5, "Distancia entre evidencias simultáneas que indica dos lugares (km)", "HE"),
    # Módulo 6
    "inc.radio_repetido_m": (300, "Distancia para agrupar reportes repetidos (m)", "INC"),
    "inc.ventana_repetido_h": (12, "Ventana de tiempo para agrupar reportes (h)", "INC"),
    "inc.reportes_falla_mayor": (3, "Reportes en el mismo transformador/alimentador que sugieren falla mayor", "INC"),
    "inc.dias_recurrencia": (30, "Días para considerar reclamos recurrentes del mismo punto", "INC"),
    "inc.lector_intervalo_min": (3, "Intervalo de lectura de WhatsApp (min)", "INC"),
    "inc.lector_sin_latido_min": (10, "Minutos sin latido del lector para alertar", "INC"),
    "inc.lector_sin_mensajes_h": (24, "Horas sin mensajes nuevos con el lector conectado: posible cambio de WhatsApp Web "
                                      "(prueba diaria del lector)", "INC"),
    # Protección de datos personales (LOPDP): plazo de conservación del contacto del reclamante
    "datos.conservacion_contacto_dias": (730, "Días después del cierre de un incidente para anonimizar el nombre y el "
                                              "teléfono del reclamante (0 = no anonimizar)", "DATOS"),
    "inc.palabras_riesgo": (["cable caido", "cable en el suelo", "incendio", "fuego", "chispa", "chisporroteo",
                             "explosion", "exploto", "humo", "electrocut", "poste caido", "llamas"],
                            "Palabras de riesgo (prioridad crítica)", "INC"),
    "inc.palabras_vulnerabilidad": (["tercera edad", "adulta mayor", "adulto mayor", "enfermo", "enferma",
                                     "electrodependiente", "oxigeno", "dialisis", "discapacidad", "bebe",
                                     "recien nacido", "postrado", "postrada", "hospital", "centro de salud"],
                                    "Palabras de vulnerabilidad (sube prioridad)", "INC"),
}


def obtener(db: Session, clave: str) -> Any:
    p = db.get(Parametro, clave)
    if p is not None:
        return p.valor
    if clave in PARAMETROS_POR_DEFECTO:
        return PARAMETROS_POR_DEFECTO[clave][0]
    raise KeyError(clave)


def sembrar(db: Session) -> None:
    for clave, (valor, desc, modulo) in PARAMETROS_POR_DEFECTO.items():
        if db.get(Parametro, clave) is None:
            db.add(Parametro(clave=clave, valor=valor, descripcion=desc, modulo=modulo))
    db.flush()
